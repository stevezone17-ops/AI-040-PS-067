"""ALG-11: Alternate-column row-major alphabetical seat assignment."""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence

from exam_engine.allocation.accessibility import compute_hall_effective_window
from exam_engine.domain.entities import (
    ExamSession,
    Hall,
    HallAllocation,
    SeatAssignment,
    Student,
)
from exam_engine.domain.state import ProblemRegistry


def _sorted_course_queues(
    course_codes: Sequence[str],
    registry: ProblemRegistry,
) -> tuple[dict[str, deque[Student]], dict[str, deque[Student]]]:
    """Build deterministic alphabetical queues split into SN and regular students."""
    sn_queues: dict[str, deque[Student]] = {}
    reg_queues: dict[str, deque[Student]] = {}
    for code in sorted(set(course_codes)):
        enrols = registry.enrolments_by_course.get(code, ())
        students = sorted(
            (registry.students[e.register_number] for e in enrols),
            key=lambda s: s.register_number,
        )
        sn_queues[code] = deque(s for s in students if s.special_needs)
        reg_queues[code] = deque(s for s in students if not s.special_needs)
    return sn_queues, reg_queues


def fill_column_set(
    session: ExamSession,
    hall: Hall,
    course_code: str,
    count: int,
    cols: Sequence[int],
    sn_queues: dict[str, deque[Student]],
    reg_queues: dict[str, deque[Student]],
) -> list[SeatAssignment]:
    """Seat `count` students of `course_code` into row-major `cols` coordinates."""
    coords = [(r, c) for r in range(1, hall.rows + 1) for c in cols]
    if count > len(coords):
        raise ValueError(
            f"Cannot seat {count} students of {course_code} into {len(coords)} "
            f"column coordinates in hall {hall.hall_id}."
        )

    seats: list[SeatAssignment] = []
    idx = 0
    sn_q = sn_queues[course_code]
    reg_q = reg_queues[course_code]

    # Place special-needs students strictly on ground-floor Row 1 (BR-06)
    while (
        sn_q
        and idx < count
        and hall.floor == 0
        and coords[idx][0] == 1
    ):
        stu = sn_q.popleft()
        row, col = coords[idx]
        idx += 1
        seats.append(
            SeatAssignment(
                session_id=session.session_id,
                hall_id=hall.hall_id,
                row=row,
                column=col,
                seat_number=(row - 1) * hall.columns + col,
                seat_label=f"R{row:02d}C{col:02d}",
                course_code=course_code,
                register_number=stu.register_number,
                is_special_needs=True,
            )
        )

    while len(seats) < count:
        if not reg_q:
            raise ValueError(
                f"Unable to seat remaining SN/regular students for {course_code} in "
                f"hall {hall.hall_id} (floor={hall.floor}, remaining_sn={len(sn_q)})."
            )
        stu = reg_q.popleft()
        row, col = coords[idx]
        idx += 1
        seats.append(
            SeatAssignment(
                session_id=session.session_id,
                hall_id=hall.hall_id,
                row=row,
                column=col,
                seat_number=(row - 1) * hall.columns + col,
                seat_label=f"R{row:02d}C{col:02d}",
                course_code=course_code,
                register_number=stu.register_number,
                is_special_needs=False,
            )
        )

    return seats


def assign_seats(
    session: ExamSession,
    hall_allocations: Sequence[HallAllocation],
    registry: ProblemRegistry,
) -> tuple[SeatAssignment, ...]:
    """Generate sorted SeatAssignment records for a session's HallAllocations (ALG-11)."""
    if not hall_allocations:
        return ()

    course_codes: list[str] = []
    for alloc in hall_allocations:
        course_codes.append(alloc.slot_a_course)
        if alloc.slot_b_course is not None:
            course_codes.append(alloc.slot_b_course)

    sn_queues, reg_queues = _sorted_course_queues(course_codes, registry)
    seats: list[SeatAssignment] = []

    for alloc in sorted(hall_allocations, key=lambda a: a.hall_id):
        hall = registry.halls[alloc.hall_id]
        odd_cols = [k for k in range(1, hall.columns + 1) if k % 2 == 1]
        even_cols = [k for k in range(1, hall.columns + 1) if k % 2 == 0]

        count_a = alloc.course_student_counts[alloc.slot_a_course]
        seats.extend(
            fill_column_set(
                session,
                hall,
                alloc.slot_a_course,
                count_a,
                odd_cols,
                sn_queues,
                reg_queues,
            )
        )

        if alloc.slot_b_course is not None:
            count_b = alloc.course_student_counts.get(alloc.slot_b_course, 0)
            if count_b > 0:
                seats.extend(
                    fill_column_set(
                        session,
                        hall,
                        alloc.slot_b_course,
                        count_b,
                        even_cols,
                        sn_queues,
                        reg_queues,
                    )
                )

    return tuple(sorted(seats, key=lambda s: (s.hall_id, s.row, s.column)))


def sync_allocations_with_seats(
    session: ExamSession,
    hall_allocations: Sequence[HallAllocation],
    seat_assignments: Sequence[SeatAssignment],
) -> tuple[HallAllocation, ...]:
    """Synchronize HallAllocation.has_special_needs & effective_window with actual seats."""
    seats_by_hall: dict[str, list[SeatAssignment]] = {}
    for seat in seat_assignments:
        seats_by_hall.setdefault(seat.hall_id, []).append(seat)

    synced: list[HallAllocation] = []
    for alloc in sorted(hall_allocations, key=lambda a: a.hall_id):
        h_seats = seats_by_hall.get(alloc.hall_id, [])
        has_sn, eff_win = compute_hall_effective_window(
            session, alloc.duration_hours, h_seats
        )
        synced.append(
            HallAllocation(
                session_id=alloc.session_id,
                hall_id=alloc.hall_id,
                building_code=alloc.building_code,
                duration_hours=alloc.duration_hours,
                slot_a_course=alloc.slot_a_course,
                slot_b_course=alloc.slot_b_course,
                course_student_counts=alloc.course_student_counts,
                has_special_needs=has_sn,
                effective_window=eff_win,
            )
        )
    return tuple(synced)
