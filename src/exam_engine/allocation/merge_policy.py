"""ALG-10: Mandatory cross-department small-course (<10) merging policy (BR-05, EC-02)."""

from __future__ import annotations

from collections.abc import Sequence

from exam_engine.allocation.accessibility import HallDraft
from exam_engine.allocation.policies import SMALL_COURSE_THRESHOLD
from exam_engine.domain.entities import Course, Hall
from exam_engine.domain.state import ProblemRegistry


def allocated_count_for_course(course_code: str, open_halls: dict[str, HallDraft]) -> int:
    """Return total students of `course_code` currently placed in `open_halls`."""
    total = 0
    for draft in open_halls.values():
        if draft.slot_a.course_code == course_code:
            total += draft.count_a
        if draft.slot_b is not None and draft.slot_b.course_code == course_code:
            total += draft.count_b
    return total


def merge_small_courses(
    small_courses: Sequence[Course],
    open_halls: dict[str, HallDraft],
    all_halls: Sequence[Hall],
    registry: ProblemRegistry,
    small_threshold: int = SMALL_COURSE_THRESHOLD,
) -> bool:
    """Merge all courses with 1 <= enrolment < 10 into compatible cross-department halls."""
    enrol_counts = {
        c.course_code: len(registry.enrolments_by_course.get(c.course_code, ()))
        for c in small_courses
    }

    waiting: list[Course] = []
    for course in small_courses:
        total = enrol_counts[course.course_code]
        placed = allocated_count_for_course(course.course_code, open_halls)
        rem = total - placed
        if rem == 0:
            continue

        merged = False
        for hall in all_halls:
            draft = open_halls.get(hall.hall_id)
            if draft is None:
                continue
            if (
                draft.slot_b is None
                and draft.duration_hours == course.duration_hours
                and draft.slot_a.department != course.department
                and min(draft.remaining_capacity, hall.even_col_capacity) >= rem
            ):
                draft.set_slot_b(course, rem)
                merged = True
                break
        if not merged:
            waiting.append(course)

    # Pair remaining small courses with each other across distinct departments (AS-007)
    paired_indices: set[int] = set()
    for i, c1 in enumerate(waiting):
        if i in paired_indices:
            continue
        cnt1 = enrol_counts[c1.course_code] - allocated_count_for_course(
            c1.course_code, open_halls
        )
        if cnt1 == 0:
            continue

        j_match: int | None = None
        for j in range(i + 1, len(waiting)):
            if j in paired_indices:
                continue
            c2 = waiting[j]
            if (
                c2.duration_hours == c1.duration_hours
                and c2.department != c1.department
            ):
                cnt2 = enrol_counts[c2.course_code] - allocated_count_for_course(
                    c2.course_code, open_halls
                )
                if any(
                    h.hall_id not in open_halls
                    and h.capacity >= cnt1 + cnt2
                    and h.odd_col_capacity >= cnt1
                    and h.even_col_capacity >= cnt2
                    for h in all_halls
                ):
                    j_match = j
                    break

        if j_match is None:
            return False

        c2 = waiting[j_match]
        cnt2 = enrol_counts[c2.course_code] - allocated_count_for_course(
            c2.course_code, open_halls
        )
        chosen_hall = next(
            (
                h
                for h in all_halls
                if h.hall_id not in open_halls
                and h.capacity >= cnt1 + cnt2
                and h.odd_col_capacity >= cnt1
                and h.even_col_capacity >= cnt2
            ),
            None,
        )
        if chosen_hall is None:
            return False

        open_halls[chosen_hall.hall_id] = HallDraft(
            hall=chosen_hall,
            duration_hours=c1.duration_hours,
            slot_a=c1,
            count_a=cnt1,
            slot_b=c2,
            count_b=cnt2,
        )
        paired_indices.add(i)
        paired_indices.add(j_match)

    # Validate that every small course in any open hall has a valid cross-dept partner
    for draft in open_halls.values():
        cnt_a = len(registry.enrolments_by_course.get(draft.slot_a.course_code, ()))
        if cnt_a < small_threshold and (
            draft.slot_b is None or draft.slot_b.department == draft.slot_a.department
        ):
            return False
        if draft.slot_b is not None:
            cnt_b = len(registry.enrolments_by_course.get(draft.slot_b.course_code, ()))
            if cnt_b < small_threshold and draft.slot_b.department == draft.slot_a.department:
                return False

    return True
