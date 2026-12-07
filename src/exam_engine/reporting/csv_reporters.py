"""Deterministic CSV report writers (ALG-20, docs/10_INPUT_OUTPUT_CONTRACTS.md)."""

from __future__ import annotations

import csv
from pathlib import Path

from exam_engine.domain.enums import ColumnSlot, StaffingStatus
from exam_engine.domain.state import ScheduleState


def _bool_str(val: bool) -> str:
    return "true" if val else "false"


def _write_csv(path: Path, header: list[str], rows: list[list[object]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    return path


def write_timetable_csv(state: ScheduleState, output_dir: Path) -> Path:
    """Write deterministically sorted `timetable.csv`."""
    reg = state.registry
    records: list[tuple[tuple[object, ...], list[object]]] = []
    for c_code, assign in state.exam_assignments.items():
        sess = reg.sessions_by_id[assign.session_id]
        course = reg.courses[c_code]
        s_start, s_end = sess.base_window.format_hhmm()
        enrol_cnt = len(reg.enrolments_by_course.get(c_code, ()))
        sort_key = (sess.exam_date, sess.slot.order, c_code)
        row = [
            sess.session_id,
            sess.exam_date.isoformat(),
            sess.slot.value,
            s_start,
            s_end,
            c_code,
            course.department,
            course.semester,
            course.credits,
            _bool_str(course.is_core),
            course.duration_hours,
            _bool_str(course.is_supplementary),
            enrol_cnt,
            _bool_str(assign.used_gap_soft_fallback),
        ]
        records.append((sort_key, row))

    records.sort(key=lambda item: item[0])
    header = [
        "session_id",
        "exam_date",
        "slot",
        "start_time",
        "base_end_time",
        "course_code",
        "department",
        "semester",
        "credits",
        "is_core",
        "duration_hours",
        "is_supplementary",
        "enrolment_count",
        "used_gap_soft_fallback",
    ]
    return _write_csv(output_dir / "timetable.csv", header, [r for _, r in records])


def write_hall_plan_csv(state: ScheduleState, output_dir: Path) -> Path:
    """Write deterministically sorted `hall_plan.csv`."""
    reg = state.registry
    records: list[tuple[tuple[object, ...], list[object]]] = []
    for sess in reg.sessions:
        for alloc in state.hall_allocations.get(sess.session_id, ()):
            hall = reg.halls[alloc.hall_id]
            eff_start, eff_end = alloc.effective_window.format_hhmm()
            slot_entries = [(ColumnSlot.SET_A_ODD, alloc.slot_a_course)]
            if alloc.slot_b_course is not None:
                slot_entries.append((ColumnSlot.SET_B_EVEN, alloc.slot_b_course))
            for col_slot, c_code in slot_entries:
                course = reg.courses[c_code]
                sort_key = (sess.exam_date, sess.slot.order, alloc.hall_id, col_slot.order)
                row = [
                    sess.session_id,
                    sess.exam_date.isoformat(),
                    sess.slot.value,
                    alloc.building_code,
                    alloc.hall_id,
                    hall.floor,
                    hall.capacity,
                    alloc.duration_hours,
                    eff_start,
                    eff_end,
                    _bool_str(alloc.has_special_needs),
                    col_slot.value,
                    c_code,
                    course.department,
                    alloc.course_student_counts.get(c_code, 0),
                    alloc.required_invigilators,
                ]
                records.append((sort_key, row))

    records.sort(key=lambda item: item[0])
    header = [
        "session_id",
        "exam_date",
        "slot",
        "building_code",
        "hall_id",
        "floor",
        "hall_capacity",
        "duration_hours",
        "effective_start_time",
        "effective_end_time",
        "has_special_needs",
        "column_slot",
        "course_code",
        "department",
        "allocated_students",
        "required_hall_invigilators",
    ]
    return _write_csv(output_dir / "hall_plan.csv", header, [r for _, r in records])


def write_seat_assignments_csv(state: ScheduleState, output_dir: Path) -> Path:
    """Write deterministically sorted `seat_assignments.csv`."""
    reg = state.registry
    records: list[tuple[tuple[object, ...], list[object]]] = []
    for sess in reg.sessions:
        for seat in state.seat_assignments.get(sess.session_id, ()):
            hall = reg.halls[seat.hall_id]
            sort_key = (sess.exam_date, sess.slot.order, seat.hall_id, seat.row, seat.column)
            row = [
                sess.session_id,
                sess.exam_date.isoformat(),
                sess.slot.value,
                hall.building_code,
                seat.hall_id,
                hall.floor,
                seat.seat_number,
                seat.seat_label,
                seat.row,
                seat.column,
                seat.course_code,
                seat.register_number,
                _bool_str(seat.is_special_needs),
            ]
            records.append((sort_key, row))

    records.sort(key=lambda item: item[0])
    header = [
        "session_id",
        "exam_date",
        "slot",
        "building_code",
        "hall_id",
        "floor",
        "seat_number",
        "seat_label",
        "row",
        "column",
        "course_code",
        "register_number",
        "is_special_needs",
    ]
    return _write_csv(output_dir / "seat_assignments.csv", header, [r for _, r in records])


def write_invigilation_roster_csv(state: ScheduleState, output_dir: Path) -> Path:
    """Write deterministically sorted `invigilation_roster.csv`."""
    reg = state.registry
    records: list[tuple[tuple[object, ...], list[object]]] = []
    for sess in reg.sessions:
        for iv in state.invigilation_assignments.get(sess.session_id, ()):
            d_start, d_end = iv.duty_window.format_hhmm()
            inv_dept = ""
            if iv.status is StaffingStatus.ASSIGNED and iv.invigilator_id is not None:
                inv_dept = reg.invigilators[iv.invigilator_id].department
            sort_key = (
                sess.exam_date,
                sess.slot.order,
                iv.building_code,
                iv.role.report_order,
                iv.hall_id or "",
                iv.slot_index,
            )
            row = [
                iv.assignment_id,
                sess.session_id,
                sess.exam_date.isoformat(),
                sess.slot.value,
                iv.building_code,
                iv.hall_id or "",
                iv.role.value,
                iv.slot_index,
                iv.status.value,
                iv.invigilator_id or "",
                inv_dept,
                d_start,
                d_end,
            ]
            records.append((sort_key, row))

    records.sort(key=lambda item: item[0])
    header = [
        "assignment_id",
        "session_id",
        "exam_date",
        "slot",
        "building_code",
        "hall_id",
        "role",
        "slot_index",
        "status",
        "invigilator_id",
        "invigilator_department",
        "duty_start_time",
        "duty_end_time",
    ]
    return _write_csv(output_dir / "invigilation_roster.csv", header, [r for _, r in records])
