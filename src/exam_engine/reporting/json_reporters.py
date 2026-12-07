"""Deterministic JSON report writers (violations.json, change_results.json, schedule_state.json)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from exam_engine.domain.enums import ChangeStatus, ViolationCategory
from exam_engine.domain.state import ScheduleState


def _write_json(path: Path, payload: object) -> Path:
    text = json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def build_violations_doc(state: ScheduleState) -> dict[str, Any]:
    """Build deterministic `violations.json` payload."""
    sorted_active = sorted(
        state.active_violations,
        key=lambda v: (
            v.category.sort_order,
            v.session_id or "",
            v.entity_ids,
            v.code,
            v.source_command_id or "",
        ),
    )

    active_list = [
        {
            "violation_id": f"VIOL-{idx:04d}",
            "category": v.category.value,
            "code": v.code,
            "rule_id": v.rule_id,
            "session_id": v.session_id,
            "entity_ids": list(v.entity_ids),
            "message": v.message,
            "source_command_id": v.source_command_id,
        }
        for idx, v in enumerate(sorted_active, start=1)
    ]

    rejected_changes = [
        {
            "command_id": cr.command_id,
            "change_type": cr.change_type.value,
            "code": cr.status.value,
            "rule_id": {
                "POSTPONE_COURSE": "BR-09",
                "MARK_HALL_UNAVAILABLE": "BR-10",
                "ADD_LATE_REGISTRANT": "BR-11",
            }.get(cr.change_type.value, "FR-05"),
            "conflicting_courses": list(cr.conflicting_courses),
            "message": cr.reason,
        }
        for cr in state.change_history
        if cr.status is not ChangeStatus.APPLIED
    ]

    return {
        "state_version": state.state_version,
        "summary": {
            "soft_violations": sum(
                1 for v in sorted_active if v.category is ViolationCategory.SOFT_VIOLATION
            ),
            "resource_shortages": sum(
                1 for v in sorted_active if v.category is ViolationCategory.RESOURCE_SHORTAGE
            ),
            "unscheduled_courses": sum(
                1 for v in sorted_active if v.category is ViolationCategory.UNSCHEDULED_COURSE
            ),
            "displacement_notices": sum(
                1 for v in sorted_active if v.category is ViolationCategory.DISPLACEMENT_NOTICE
            ),
            "rejected_changes": len(rejected_changes),
        },
        "active_violations": active_list,
        "rejected_changes": rejected_changes,
    }


def build_change_results_doc(state: ScheduleState) -> dict[str, Any]:
    """Build deterministic `change_results.json` payload."""
    results = [
        {
            "command_id": cr.command_id,
            "change_type": cr.change_type.value,
            "status": cr.status.value,
            "affected_sessions": list(cr.affected_sessions),
            "conflicting_courses": list(cr.conflicting_courses),
            "displaced_courses": [list(item) for item in cr.displaced_courses],
            "unaffected_sessions_verified": cr.unaffected_sessions_verified,
            "reason": cr.reason,
        }
        for cr in state.change_history
    ]
    return {
        "state_version": state.state_version,
        "total_commands": len(results),
        "applied_count": sum(1 for r in results if r["status"] == ChangeStatus.APPLIED.value),
        "rejected_count": sum(1 for r in results if r["status"] != ChangeStatus.APPLIED.value),
        "results": results,
    }


def serialize_schedule_state(state: ScheduleState) -> dict[str, Any]:
    """Canonical JSON-serializable snapshot of full ScheduleState for --resume-state (TC-112)."""
    reg = state.registry
    return {
        "state_version": state.state_version,
        "registry": {
            "courses": {
                k: {
                    "course_code": c.course_code,
                    "title": c.title,
                    "department": c.department,
                    "semester": c.semester,
                    "credits": c.credits,
                    "duration_hours": c.duration_hours,
                    "is_supplementary": c.is_supplementary,
                }
                for k, c in sorted(reg.courses.items())
            },
            "students": {
                k: {
                    "register_number": s.register_number,
                    "programme": s.programme,
                    "semester": s.semester,
                    "special_needs": s.special_needs,
                    "backlog_consent": s.backlog_consent,
                    "is_late_registrant": s.is_late_registrant,
                }
                for k, s in sorted(reg.students.items())
            },
            "enrolments": [
                {
                    "register_number": e.register_number,
                    "course_code": e.course_code,
                    "is_backlog": e.is_backlog,
                }
                for e in sorted(reg.enrolments, key=lambda x: (x.register_number, x.course_code))
            ],
            "buildings": {
                k: {"building_code": b.building_code, "hall_ids": list(b.hall_ids)}
                for k, b in sorted(reg.buildings.items())
            },
            "halls": {
                k: {
                    "hall_id": h.hall_id,
                    "building_code": h.building_code,
                    "floor": h.floor,
                    "rows": h.rows,
                    "columns": h.columns,
                    "capacity": h.capacity,
                }
                for k, h in sorted(reg.halls.items())
            },
            "invigilators": {
                k: {
                    "invigilator_id": iv.invigilator_id,
                    "name": iv.name,
                    "department": iv.department,
                    "max_weekly_sessions": iv.max_weekly_sessions,
                    "unavailable_dates": sorted(d.isoformat() for d in iv.unavailable_dates),
                    "external_duties": [
                        {
                            "date": d.isoformat(),
                            "start_minutes": win.start_minutes,
                            "end_minutes": win.end_minutes,
                        }
                        for d, win in iv.external_duties
                    ],
                }
                for k, iv in sorted(reg.invigilators.items())
            },
            "exam_window": {
                "window_id": reg.exam_window.window_id,
                "start_date": reg.exam_window.start_date.isoformat(),
                "end_date": reg.exam_window.end_date.isoformat(),
                "holidays": sorted(d.isoformat() for d in reg.exam_window.holidays),
                "closed_slots": [
                    {"date": d.isoformat(), "slot": sl.value}
                    for d, sl in sorted(
                        reg.exam_window.closed_slots,
                        key=lambda x: (x[0], x[1].order),
                    )
                ],
            },
            "sessions": [
                {
                    "session_id": s.session_id,
                    "session_index": s.session_index,
                    "exam_date": s.exam_date.isoformat(),
                    "slot": s.slot.value,
                    "base_window": {
                        "start_minutes": s.base_window.start_minutes,
                        "end_minutes": s.base_window.end_minutes,
                    },
                    "is_supplementary_window_date": s.is_supplementary_window_date,
                    "iso_week_key": [s.iso_week_key[0], s.iso_week_key[1]],
                }
                for s in reg.sessions
            ],
        },
        "closed_hall_sessions": [
            [s_id, h_id] for s_id, h_id in sorted(state.closed_hall_sessions)
        ],
        "exam_assignments": {
            k: {
                "course_code": a.course_code,
                "session_id": a.session_id,
                "used_gap_soft_fallback": a.used_gap_soft_fallback,
                "displaced_by_change_id": a.displaced_by_change_id,
            }
            for k, a in sorted(state.exam_assignments.items())
        },
        "session_courses": {
            k: list(v) for k, v in sorted(state.session_courses.items())
        },
        "hall_allocations": {
            s_id: [
                {
                    "session_id": a.session_id,
                    "hall_id": a.hall_id,
                    "building_code": a.building_code,
                    "duration_hours": a.duration_hours,
                    "slot_a_course": a.slot_a_course,
                    "slot_b_course": a.slot_b_course,
                    "course_student_counts": dict(a.course_student_counts),
                    "has_special_needs": a.has_special_needs,
                    "effective_window": {
                        "start_minutes": a.effective_window.start_minutes,
                        "end_minutes": a.effective_window.end_minutes,
                    },
                }
                for a in allocs
            ]
            for s_id, allocs in sorted(state.hall_allocations.items())
        },
        "seat_assignments": {
            s_id: [
                {
                    "session_id": st.session_id,
                    "hall_id": st.hall_id,
                    "row": st.row,
                    "column": st.column,
                    "seat_number": st.seat_number,
                    "seat_label": st.seat_label,
                    "course_code": st.course_code,
                    "register_number": st.register_number,
                    "is_special_needs": st.is_special_needs,
                }
                for st in seats
            ]
            for s_id, seats in sorted(state.seat_assignments.items())
        },
        "invigilation_assignments": {
            s_id: [
                {
                    "assignment_id": iv.assignment_id,
                    "session_id": iv.session_id,
                    "role": iv.role.value,
                    "building_code": iv.building_code,
                    "hall_id": iv.hall_id,
                    "slot_index": iv.slot_index,
                    "status": iv.status.value,
                    "invigilator_id": iv.invigilator_id,
                    "duty_window": {
                        "start_minutes": iv.duty_window.start_minutes,
                        "end_minutes": iv.duty_window.end_minutes,
                    },
                }
                for iv in invigs
            ]
            for s_id, invigs in sorted(state.invigilation_assignments.items())
        },
        "active_violations": [
            {
                "violation_id": v.violation_id,
                "category": v.category.value,
                "code": v.code,
                "rule_id": v.rule_id,
                "session_id": v.session_id,
                "entity_ids": list(v.entity_ids),
                "message": v.message,
                "source_command_id": v.source_command_id,
            }
            for v in state.active_violations
        ],
        "change_history": [
            {
                "command_id": cr.command_id,
                "change_type": cr.change_type.value,
                "status": cr.status.value,
                "affected_sessions": list(cr.affected_sessions),
                "conflicting_courses": list(cr.conflicting_courses),
                "displaced_courses": [list(x) for x in cr.displaced_courses],
                "unaffected_sessions_verified": cr.unaffected_sessions_verified,
                "reason": cr.reason,
            }
            for cr in state.change_history
        ],
    }


def write_violations_json(state: ScheduleState, output_dir: Path) -> Path:
    """Write deterministic `violations.json`."""
    return _write_json(output_dir / "violations.json", build_violations_doc(state))


def write_change_results_json(state: ScheduleState, output_dir: Path) -> Path:
    """Write deterministic `change_results.json`."""
    return _write_json(output_dir / "change_results.json", build_change_results_doc(state))


def write_schedule_state_json(state: ScheduleState, output_dir: Path) -> Path:
    """Write canonical `schedule_state.json`."""
    return _write_json(output_dir / "schedule_state.json", serialize_schedule_state(state))
