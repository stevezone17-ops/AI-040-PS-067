"""Unit tests for ALG-18: IndependentScheduleValidator tamper detection (TC-103..105)."""

from __future__ import annotations

import ast
from datetime import date
from pathlib import Path

import pytest
from tests.fixtures.builder import ScenarioBuilder

from exam_engine.domain.entities import (
    ExamAssignment,
    InvigilationAssignment,
    SeatAssignment,
)
from exam_engine.domain.enums import InvigilationRole, StaffingStatus
from exam_engine.domain.state import ScheduleState
from exam_engine.validation.validator import (
    IndependentScheduleValidator,
    ScheduleIntegrityError,
)


def test_validator_has_zero_imports_from_constructive_packages() -> None:
    """Architecture check: validation/validator.py imports ONLY domain/ and stdlib."""
    validator_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "exam_engine"
        / "validation"
        / "validator.py"
    )
    tree = ast.parse(validator_path.read_text(encoding="utf-8"))
    forbidden_prefixes = (
        "exam_engine.scheduling",
        "exam_engine.allocation",
        "exam_engine.invigilation",
        "exam_engine.changes",
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden_prefixes)
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(forbidden_prefixes)


def test_tc103_tamper_adjacent_columns_caught() -> None:
    """TC-103: Mutating SeatAssignment to place same course in adjacent columns triggers error."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=2)
        .add_hall("H1", floor=0, rows=6, columns=6, capacity=36)
        .add_default_invigilators(6)
        .add_course("CS101", department="CSE", credits=4, num_students=12)
        .build_initial_state()
    )
    s_id = "2026-12-01_FN"
    orig_seats = list(state.seat_assignments[s_id])
    # Force second student from (1, 3) into adjacent (1, 2)
    tampered_seat = SeatAssignment(
        session_id=orig_seats[1].session_id,
        hall_id=orig_seats[1].hall_id,
        row=1,
        column=2,
        seat_number=2,
        seat_label="R01C02",
        course_code="CS101",
        register_number=orig_seats[1].register_number,
        is_special_needs=False,
    )
    orig_seats[1] = tampered_seat
    tampered = ScheduleState.create(
        state_version=state.state_version,
        registry=state.registry,
        exam_assignments=state.exam_assignments,
        session_courses=state.session_courses,
        hall_allocations=state.hall_allocations,
        seat_assignments={s_id: orig_seats},
        invigilation_assignments=state.invigilation_assignments,
        active_violations=state.active_violations,
    )
    with pytest.raises(ScheduleIntegrityError, match="AUDIT_ERR_"):
        IndependentScheduleValidator().validate_or_raise(tampered)


def test_tc104_tamper_sn_row2_and_own_dept_invigilator_caught() -> None:
    """TC-104: SN student in Row 2 and own-department hall invigilator are caught."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=2)
        .add_hall("H1", floor=0, rows=6, columns=6, capacity=36)
        .add_invigilator("INV-CSE", department="CSE", max_weekly_sessions=8)
        .add_invigilator("INV-PHY", department="PHY", max_weekly_sessions=8)
        .add_invigilator("INV-MAT", department="MAT", max_weekly_sessions=8)
        .add_course(
            "CS101",
            department="CSE",
            credits=4,
            num_students=12,
            special_needs_indices=(0,),
        )
        .build_initial_state()
    )
    s_id = "2026-12-01_FN"
    seats = list(state.seat_assignments[s_id])
    sn_idx = next(i for i, s in enumerate(seats) if s.is_special_needs)
    seats[sn_idx] = SeatAssignment(
        session_id=s_id,
        hall_id=seats[sn_idx].hall_id,
        row=2,
        column=1,
        seat_number=7,
        seat_label="R02C01",
        course_code="CS101",
        register_number=seats[sn_idx].register_number,
        is_special_needs=True,
    )
    invigs = list(state.invigilation_assignments[s_id])
    hall_idx = next(
        i for i, iv in enumerate(invigs) if iv.role is InvigilationRole.HALL_INVIGILATOR
    )
    invigs[hall_idx] = InvigilationAssignment(
        assignment_id=invigs[hall_idx].assignment_id,
        session_id=s_id,
        role=InvigilationRole.HALL_INVIGILATOR,
        building_code=invigs[hall_idx].building_code,
        hall_id=invigs[hall_idx].hall_id,
        slot_index=invigs[hall_idx].slot_index,
        status=StaffingStatus.ASSIGNED,
        invigilator_id="INV-CSE",
        duty_window=invigs[hall_idx].duty_window,
    )
    tampered = ScheduleState.create(
        state_version=state.state_version,
        registry=state.registry,
        exam_assignments=state.exam_assignments,
        session_courses=state.session_courses,
        hall_allocations=state.hall_allocations,
        seat_assignments={s_id: seats},
        invigilation_assignments={s_id: invigs},
        active_violations=state.active_violations,
    )
    report = IndependentScheduleValidator().validate(tampered)
    codes = {e.code for e in report.errors}
    assert "AUDIT_ERR_BR06_SN_NOT_ROW1" in codes
    assert "AUDIT_ERR_BR07_OWN_DEPT_INVIGILATOR" in codes


def test_tc105_tamper_missing_soft_violation_entry_caught() -> None:
    """TC-105: Stripping CORE_GAP_SOFT_VIOLATION while fallback flag exists is caught."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=2)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(6)
        .add_course("C1", department="AIML", semester=6, credits=4, num_students=12)
        .add_course("C2", department="AIML", semester=6, credits=4, num_students=12)
        .build_initial_state()
    )
    assert any(v.code == "CORE_GAP_SOFT_VIOLATION" for v in state.active_violations)
    tampered = ScheduleState.create(
        state_version=state.state_version,
        registry=state.registry,
        exam_assignments={
            k: ExamAssignment(
                course_code=v.course_code,
                session_id=v.session_id,
                used_gap_soft_fallback=v.used_gap_soft_fallback,
            )
            for k, v in state.exam_assignments.items()
        },
        session_courses=state.session_courses,
        hall_allocations=state.hall_allocations,
        seat_assignments=state.seat_assignments,
        invigilation_assignments=state.invigilation_assignments,
        active_violations=(),
    )
    with pytest.raises(ScheduleIntegrityError, match="AUDIT_ERR_BR02_MISSING_SOFT_VIOLATION"):
        IndependentScheduleValidator().validate_or_raise(tampered)
