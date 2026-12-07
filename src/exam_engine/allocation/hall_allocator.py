"""ALG-08 & ALG-09: Hall feasibility, 90% session cap, and largest-first hall packing."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from exam_engine.allocation.accessibility import (
    HallDraft,
    allocate_ground_floor_special_needs,
    compute_hall_effective_window,
    course_sn_count,
)
from exam_engine.allocation.merge_policy import allocated_count_for_course, merge_small_courses
from exam_engine.allocation.policies import AllocationPolicy
from exam_engine.domain.entities import Course, ExamSession, Hall, HallAllocation
from exam_engine.domain.state import ProblemRegistry


@dataclass(frozen=True, slots=True)
class PackingResult:
    """Outcome of ALG-08 check_and_pack_session."""

    is_feasible: bool
    allocations: tuple[HallAllocation, ...] = ()
    failure_code: str | None = None


def _fill_open_slot_b(
    course: Course,
    remaining: int,
    open_halls: dict[str, HallDraft],
    all_halls: Sequence[Hall],
    *,
    same_dept_ok: bool,
) -> int:
    """Fill compatible open halls' even columns (Slot B) for `course`."""
    if remaining <= 0:
        return 0
    for hall in all_halls:
        if remaining == 0:
            break
        draft = open_halls.get(hall.hall_id)
        if draft is None or draft.slot_b is not None:
            continue
        if draft.slot_a.course_code == course.course_code:
            continue
        if draft.duration_hours != course.duration_hours:
            continue
        if not same_dept_ok and draft.slot_a.department == course.department:
            continue
        avail = min(draft.remaining_capacity, hall.even_col_capacity)
        if avail > 0:
            take = min(remaining, avail)
            draft.set_slot_b(course, take)
            remaining -= take
    return remaining


def _build_hall_allocations(
    session: ExamSession,
    open_halls: dict[str, HallDraft],
) -> tuple[HallAllocation, ...]:
    """Convert mutable HallDrafts into sorted immutable HallAllocation entities."""
    allocations: list[HallAllocation] = []
    for hall_id in sorted(open_halls):
        draft = open_halls[hall_id]
        counts: dict[str, int] = {draft.slot_a.course_code: draft.count_a}
        if draft.slot_b is not None and draft.count_b > 0:
            counts[draft.slot_b.course_code] = draft.count_b
        has_sn = (draft.sn_count_a + draft.sn_count_b) > 0
        _, eff_win = compute_hall_effective_window(session, draft.duration_hours, has_sn)
        allocations.append(
            HallAllocation(
                session_id=session.session_id,
                hall_id=hall_id,
                building_code=draft.hall.building_code,
                duration_hours=draft.duration_hours,
                slot_a_course=draft.slot_a.course_code,
                slot_b_course=draft.slot_b.course_code if draft.slot_b else None,
                course_student_counts=counts,
                has_special_needs=has_sn,
                effective_window=eff_win,
            )
        )
    return tuple(allocations)


def allocate_halls(
    session: ExamSession,
    course_codes: Sequence[str],
    avail_halls: Sequence[Hall],
    registry: ProblemRegistry,
    policy: AllocationPolicy | None = None,
) -> PackingResult:
    """Pack `course_codes` into `avail_halls` largest-first (ALG-09 + ALG-10 + ALG-12)."""
    active_policy = policy or AllocationPolicy()
    active_courses = [
        registry.courses[c]
        for c in course_codes
        if len(registry.enrolments_by_course.get(c, ())) > 0
    ]
    if not active_courses:
        return PackingResult(is_feasible=True, allocations=(), failure_code=None)

    def _br03_key(course: Course) -> tuple[int, int, str]:
        return (
            -len(registry.enrolments_by_course.get(course.course_code, ())),
            -course.credits,
            course.course_code,
        )

    large = sorted(
        [
            c
            for c in active_courses
            if len(registry.enrolments_by_course.get(c.course_code, ()))
            >= active_policy.small_course_threshold
        ],
        key=_br03_key,
    )
    small = sorted(
        [
            c
            for c in active_courses
            if 1
            <= len(registry.enrolments_by_course.get(c.course_code, ()))
            < active_policy.small_course_threshold
        ],
        key=_br03_key,
    )

    all_halls = sorted(avail_halls, key=lambda h: (-h.capacity, h.hall_id))
    ground_halls = [h for h in all_halls if h.is_ground_floor]
    open_halls: dict[str, HallDraft] = {}

    # 1. Ground-floor Row 1 accessibility reservation (BR-06, ALG-12)
    sn_courses = [c for c in (large + small) if course_sn_count(c.course_code, registry) > 0]
    if not allocate_ground_floor_special_needs(
        sn_courses,
        ground_halls,
        open_halls,
        registry,
        small_threshold=active_policy.small_course_threshold,
    ):
        return PackingResult(
            is_feasible=False,
            allocations=(),
            failure_code="INSUFFICIENT_ACCESSIBLE_SEATS",
        )

    # 2. Pack remaining students of >= 10 courses largest-first (ALG-09)
    for course in large:
        total = len(registry.enrolments_by_course.get(course.course_code, ()))
        rem = total - allocated_count_for_course(course.course_code, open_halls)
        if rem <= 0:
            continue

        rem = _fill_open_slot_b(course, rem, open_halls, all_halls, same_dept_ok=False)

        for hall in all_halls:
            if rem == 0:
                break
            if hall.hall_id not in open_halls:
                take = min(rem, hall.odd_col_capacity)
                if take > 0:
                    open_halls[hall.hall_id] = HallDraft(
                        hall=hall,
                        duration_hours=course.duration_hours,
                        slot_a=course,
                        count_a=take,
                    )
                    rem -= take

        if rem > 0:
            rem = _fill_open_slot_b(course, rem, open_halls, all_halls, same_dept_ok=True)

        if rem > 0:
            return PackingResult(
                is_feasible=False,
                allocations=(),
                failure_code="HALL_CAPACITY_EXHAUSTED",
            )

    # 3. Merge < 10 small courses across distinct departments (ALG-10)
    if not merge_small_courses(
        small,
        open_halls,
        all_halls,
        registry,
        small_threshold=active_policy.small_course_threshold,
    ):
        return PackingResult(
            is_feasible=False,
            allocations=(),
            failure_code="SMALL_COURSE_NO_MERGE_PARTNER",
        )

    return PackingResult(
        is_feasible=True,
        allocations=_build_hall_allocations(session, open_halls),
        failure_code=None,
    )


def check_and_pack_session(
    session: ExamSession,
    course_codes: Sequence[str],
    registry: ProblemRegistry,
    closed_halls: frozenset[tuple[str, str]] = frozenset(),
    policy: AllocationPolicy | None = None,
) -> PackingResult:
    """Verify aggregate 90% session capacity and concrete 2D hall packing (ALG-08)."""
    active_policy = policy or AllocationPolicy()
    if not course_codes:
        return PackingResult(is_feasible=True, allocations=(), failure_code=None)

    total_students = sum(
        len(registry.enrolments_by_course.get(c, ())) for c in course_codes
    )
    if total_students == 0:
        return PackingResult(is_feasible=True, allocations=(), failure_code=None)

    avail_halls = [
        h
        for h in registry.halls.values()
        if (session.session_id, h.hall_id) not in closed_halls
    ]
    if not avail_halls:
        return PackingResult(
            is_feasible=False,
            allocations=(),
            failure_code="NO_AVAILABLE_HALLS",
        )

    total_cap = sum(h.capacity for h in avail_halls)
    if total_students > active_policy.max_session_students(total_cap):
        return PackingResult(
            is_feasible=False,
            allocations=(),
            failure_code="SESSION_90_PERCENT_CAP_EXCEEDED",
        )

    return allocate_halls(session, course_codes, avail_halls, registry, active_policy)
