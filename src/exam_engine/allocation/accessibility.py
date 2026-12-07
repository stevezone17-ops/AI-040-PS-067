"""ALG-12: Special-needs seating reservation and +20 minute effective window."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from exam_engine.allocation.policies import SPECIAL_NEEDS_EXTENSION_MINUTES
from exam_engine.domain.entities import Course, ExamSession, Hall, SeatAssignment, TimeInterval
from exam_engine.domain.state import ProblemRegistry


@dataclass
class HallDraft:
    """Mutable working allocation for a single hall during ALG-09 / ALG-10 packing."""

    hall: Hall
    duration_hours: int
    slot_a: Course
    count_a: int
    slot_b: Course | None = None
    count_b: int = 0
    sn_count_a: int = 0
    sn_count_b: int = 0

    @property
    def total_assigned(self) -> int:
        """Total students currently placed in this hall."""
        return self.count_a + self.count_b

    @property
    def remaining_capacity(self) -> int:
        """Remaining declared hall capacity."""
        return self.hall.capacity - self.total_assigned

    def set_slot_b(self, course: Course, count: int, sn_count: int = 0) -> None:
        """Assign Slot B (even columns) in this hall."""
        self.slot_b = course
        self.count_b = count
        self.sn_count_b = sn_count

    def add_to_slot_b(self, extra_count: int, extra_sn: int = 0) -> None:
        """Increase Slot B headcount (used when topping up SN courses)."""
        self.count_b += extra_count
        self.sn_count_b += extra_sn


def course_sn_count(course_code: str, registry: ProblemRegistry) -> int:
    """Return number of special-needs students enrolled in `course_code`."""
    enrols = registry.enrolments_by_course.get(course_code, ())
    return sum(
        1
        for e in enrols
        if (stu := registry.students.get(e.register_number)) is not None and stu.special_needs
    )


def row1_odd_capacity(hall: Hall) -> int:
    """Return number of odd-column Row 1 seats in `hall` within hall capacity."""
    if hall.floor != 0:
        return 0
    odd_row1 = (hall.columns + 1) // 2
    return min(hall.odd_col_capacity, odd_row1)


def row1_even_capacity(hall: Hall) -> int:
    """Return number of even-column Row 1 seats in `hall` within hall capacity."""
    if hall.floor != 0:
        return 0
    even_row1 = hall.columns // 2
    return min(hall.even_col_capacity, even_row1)


def compute_hall_effective_window(
    session: ExamSession,
    duration_hours: int,
    hall_seats_or_flag: Sequence[SeatAssignment] | bool,
) -> tuple[bool, TimeInterval]:
    """Compute (has_special_needs, effective_window) for a hall (ALG-12, BR-06)."""
    if isinstance(hall_seats_or_flag, bool):
        has_sn = hall_seats_or_flag
    else:
        has_sn = any(s.is_special_needs for s in hall_seats_or_flag)

    start = session.base_window.start_minutes
    end = start + duration_hours * 60 + (SPECIAL_NEEDS_EXTENSION_MINUTES if has_sn else 0)
    return has_sn, TimeInterval(start_minutes=start, end_minutes=end)


def allocate_ground_floor_special_needs(
    sn_courses: Sequence[Course],
    ground_halls: Sequence[Hall],
    open_halls: dict[str, HallDraft],
    registry: ProblemRegistry,
    small_threshold: int = 10,
) -> bool:
    """Reserve ground-floor Row 1 seats for every course having special-needs students.

    Performs a two-phase pass:
    1. Reserve exact Row 1 seats for all SN students across courses so regular
       students of an earlier SN course cannot starve a later SN course of Row 1.
    2. Top up remaining regular students of those SN courses in their reserved
       ground-floor halls (small < 10 courses first so they remain intact).
    """
    if not sn_courses:
        return True
    if not ground_halls:
        return False

    total_enrols = {
        c.course_code: len(registry.enrolments_by_course.get(c.course_code, ()))
        for c in sn_courses
    }
    sn_counts = {
        c.course_code: course_sn_count(c.course_code, registry)
        for c in sn_courses
    }

    # Phase 1: Reserve exact Row 1 seats for every SN student of each SN course
    for course in sn_courses:
        sn_rem = sn_counts[course.course_code]
        if sn_rem <= 0:
            continue

        # Try compatible already-open ground halls' Slot B first if small or if needed
        is_small = total_enrols[course.course_code] < small_threshold
        if is_small:
            for h in ground_halls:
                if sn_rem == 0:
                    break
                draft = open_halls.get(h.hall_id)
                if (
                    draft is not None
                    and draft.slot_b is None
                    and draft.duration_hours == course.duration_hours
                    and draft.slot_a.department != course.department
                ):
                    avail_b = min(draft.remaining_capacity, row1_even_capacity(h))
                    if avail_b >= sn_rem and draft.remaining_capacity >= total_enrols[course.course_code] and h.even_col_capacity >= total_enrols[course.course_code]:
                        draft.set_slot_b(course, sn_rem, sn_count=sn_rem)
                        sn_rem = 0
                        break

        # Open unused ground halls in largest-first order
        for h in ground_halls:
            if sn_rem == 0:
                break
            if h.hall_id not in open_halls:
                cap_r1_odd = row1_odd_capacity(h)
                if cap_r1_odd <= 0:
                    continue
                if is_small and h.odd_col_capacity < total_enrols[course.course_code]:
                    continue
                take = min(sn_rem, cap_r1_odd)
                if take > 0:
                    open_halls[h.hall_id] = HallDraft(
                        hall=h,
                        duration_hours=course.duration_hours,
                        slot_a=course,
                        count_a=take,
                        sn_count_a=take,
                    )
                    sn_rem -= take

        # Fallback: compatible open ground hall Slot B (different dept)
        if sn_rem > 0:
            for h in ground_halls:
                if sn_rem == 0:
                    break
                draft = open_halls.get(h.hall_id)
                if (
                    draft is not None
                    and draft.slot_b is None
                    and draft.duration_hours == course.duration_hours
                    and draft.slot_a.department != course.department
                ):
                    avail_b = min(draft.remaining_capacity, row1_even_capacity(h))
                    take = min(sn_rem, avail_b)
                    if take > 0:
                        draft.set_slot_b(course, take, sn_count=take)
                        sn_rem -= take

        # Last-resort fallback for >= 10 courses: same-dept Slot B on ground floor
        if sn_rem > 0 and not is_small:
            for h in ground_halls:
                if sn_rem == 0:
                    break
                draft = open_halls.get(h.hall_id)
                if (
                    draft is not None
                    and draft.slot_b is None
                    and draft.duration_hours == course.duration_hours
                ):
                    avail_b = min(draft.remaining_capacity, row1_even_capacity(h))
                    take = min(sn_rem, avail_b)
                    if take > 0:
                        draft.set_slot_b(course, take, sn_count=take)
                        sn_rem -= take

        if sn_rem > 0:
            return False

    # Phase 2: Top up regular students for SN courses in their already-assigned ground halls
    # Process small (< 10) SN courses first so they remain unsplit
    ordered_for_topup = sorted(
        sn_courses,
        key=lambda c: (0 if total_enrols[c.course_code] < small_threshold else 1),
    )
    for course in ordered_for_topup:
        c_code = course.course_code
        placed = sum(
            (d.count_a if d.slot_a.course_code == c_code else 0)
            + (d.count_b if d.slot_b is not None and d.slot_b.course_code == c_code else 0)
            for d in open_halls.values()
        )
        reg_rem = total_enrols[c_code] - placed
        if reg_rem <= 0:
            continue
        for h in ground_halls:
            if reg_rem == 0:
                break
            draft = open_halls.get(h.hall_id)
            if draft is None:
                continue
            if draft.slot_a.course_code == c_code:
                room_a = min(draft.remaining_capacity, h.odd_col_capacity - draft.count_a)
                take = min(reg_rem, max(0, room_a))
                draft.count_a += take
                reg_rem -= take
            elif draft.slot_b is not None and draft.slot_b.course_code == c_code:
                room_b = min(draft.remaining_capacity, h.even_col_capacity - draft.count_b)
                take = min(reg_rem, max(0, room_b))
                draft.add_to_slot_b(take)
                reg_rem -= take

    return True
