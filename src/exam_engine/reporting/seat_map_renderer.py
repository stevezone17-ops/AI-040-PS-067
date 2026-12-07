"""Deterministic 2D ASCII seat map renderer (`seat_maps.txt`, ALG-20)."""

from __future__ import annotations

from pathlib import Path

from exam_engine.domain.entities import SeatAssignment
from exam_engine.domain.state import ScheduleState


def render_seat_maps(state: ScheduleState) -> str:
    """Render deterministic fixed-width 2D ASCII hall grids for every occupied hall."""
    reg = state.registry
    blocks: list[str] = []

    ordered_sessions = sorted(
        reg.sessions,
        key=lambda s: (s.exam_date, s.slot.order),
    )
    for sess in ordered_sessions:
        allocs = sorted(
            state.hall_allocations.get(sess.session_id, ()),
            key=lambda a: a.hall_id,
        )
        if not allocs:
            continue

        seats_by_hall_coord: dict[tuple[str, int, int], SeatAssignment] = {}
        for seat in state.seat_assignments.get(sess.session_id, ()):
            seats_by_hall_coord[(seat.hall_id, seat.row, seat.column)] = seat

        for alloc in allocs:
            hall = reg.halls[alloc.hall_id]
            eff_start, eff_end = alloc.effective_window.format_hhmm()
            cnt_a = alloc.course_student_counts.get(alloc.slot_a_course, 0)
            courses_str = f"ODD={alloc.slot_a_course} ({cnt_a})"
            if alloc.slot_b_course is not None:
                cnt_b = alloc.course_student_counts.get(alloc.slot_b_course, 0)
                courses_str += f" | EVEN={alloc.slot_b_course} ({cnt_b})"

            lines = [
                "=" * 80,
                f"SESSION: {sess.session_id} | HALL: {hall.hall_id} ({hall.building_code}, Floor {hall.floor}) | TIME: {eff_start}-{eff_end}",
                f"COURSES: {courses_str} | OCCUPIED: {alloc.total_students}/{hall.capacity} | STAFF REQ: {alloc.required_invigilators}",
                "-" * 80,
            ]
            for r in range(1, hall.rows + 1):
                cells: list[str] = []
                for c in range(1, hall.columns + 1):
                    label = f"R{r:02d}C{c:02d}"
                    seat = seats_by_hall_coord.get((hall.hall_id, r, c))
                    if seat is None:
                        cells.append(f"[{label} EMPTY]")
                    else:
                        marker = "*" if seat.is_special_needs else " "
                        cells.append(f"[{label} {seat.course_code}:{seat.register_number}{marker}]")
                lines.append(f"Row {r:02d}: " + " ".join(cells))
            lines.append("=" * 80)
            blocks.append("\n".join(lines))

    return ("\n".join(blocks) + "\n") if blocks else ""


def write_seat_maps_txt(state: ScheduleState, output_dir: Path) -> Path:
    """Write deterministic `seat_maps.txt` with LF line endings."""
    out_path = output_dir / "seat_maps.txt"
    out_path.write_text(render_seat_maps(state), encoding="utf-8", newline="\n")
    return out_path
