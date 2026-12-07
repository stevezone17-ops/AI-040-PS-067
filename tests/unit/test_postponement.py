"""Unit tests for ALG-15: Course Postponement (BR-09, EC-06, TC-071..TC-077)."""

from __future__ import annotations

from datetime import date

from tests.fixtures.builder import ScenarioBuilder

from exam_engine.changes.postponement import postpone_course
from exam_engine.changes.state_manager import compute_all_session_digests
from exam_engine.domain.entities import ChangeCommand
from exam_engine.domain.enums import ChangeStatus, ChangeType, SessionSlot


def test_tc071_basic_postponement_and_blast_radius_isolation() -> None:
    """TC-071: Postponing course recomputes only {S_orig, S_dest}; other sessions untouched."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=5)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(8)
        .add_course("AIML601", department="AIML", credits=4, num_students=15)
        .add_course("CSE601", department="CSE", credits=4, num_students=15)
        .build_initial_state()
    )
    pre_digests = compute_all_session_digests(state)
    orig_sess = state.exam_assignments["AIML601"].session_id

    cmd = ChangeCommand(
        command_id="CMD-001",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="AIML601",
        min_target_date=date(2026, 12, 2),
    )
    new_state, res = postpone_course(cmd, state)

    assert res.status is ChangeStatus.APPLIED
    assert res.unaffected_sessions_verified is True
    dest_sess = new_state.exam_assignments["AIML601"].session_id
    assert dest_sess != orig_sess
    assert new_state.registry.sessions_by_id[dest_sess].exam_date >= date(2026, 12, 2)
    assert set(res.affected_sessions) == {orig_sess, dest_sess}
    assert new_state.exam_assignments["AIML601"].displaced_by_change_id == "CMD-001"
    assert new_state.state_version == state.state_version + 1

    post_digests = compute_all_session_digests(new_state)
    for s_id, digest in pre_digests.items():
        if s_id not in res.affected_sessions:
            assert post_digests[s_id] == digest


def test_tc072_postponement_respects_daily_student_limit_against_fixed_exams() -> None:
    """TC-072: Postponing skips dates where students already have a fixed non-consent exam."""
    builder = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=4)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(8)
        .add_course("C1", department="CSE", credits=3, num_students=0)
        .add_course("C2", department="ECE", credits=3, num_students=0)
    )
    # 12 shared students across C1 and C2
    for i in range(1, 13):
        reg_no = f"S-{i:03d}"
        builder.add_student(reg_no, backlog_consent=False)
        builder.enrol(reg_no, "C1")
        builder.enrol(reg_no, "C2")
    state = builder.build_initial_state()
    # Initially C1 -> Dec 01 FN, C2 -> Dec 02 FN
    assert state.exam_assignments["C1"].session_id == "2026-12-01_FN"
    assert state.exam_assignments["C2"].session_id == "2026-12-02_FN"

    # Postpone C1: must skip Dec 01 AN (shared non-consent students on Dec 01? Wait: C1 moved off Dec 01 FN,
    # so Dec 01 AN is free! Set min_target_date=Dec 02 so it must skip Dec 02 FN and Dec 02 AN -> lands Dec 03 FN)
    cmd = ChangeCommand(
        command_id="CMD-002",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="C1",
        min_target_date=date(2026, 12, 2),
    )
    new_state, res = postpone_course(cmd, state)
    assert res.status is ChangeStatus.APPLIED
    assert new_state.exam_assignments["C1"].session_id == "2026-12-03_FN"


def test_tc073_postponement_uses_soft_gap_fallback_and_records_violation() -> None:
    """TC-073: Postponing core course into consecutive day triggers Pass 2 soft-gap log."""
    builder = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=3)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(8)
        .add_course("CORE1", department="AIML", semester=6, credits=4, num_students=12)
        .add_course("CORE2", department="AIML", semester=6, credits=4, num_students=12)
    )
    state = builder.build_initial_state()
    # CORE1 on Dec 01 FN, CORE2 on Dec 03 FN. Postpone CORE1 with min_target_date=Dec 02:
    # Only Dec 02 (gap=1 to Dec 03) is available -> Pass 2 fallback
    cmd = ChangeCommand(
        command_id="CMD-003",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="CORE1",
        min_target_date=date(2026, 12, 2),
    )
    new_state, res = postpone_course(cmd, state)
    assert res.status is ChangeStatus.APPLIED
    assert new_state.exam_assignments["CORE1"].session_id == "2026-12-02_FN"
    assert new_state.exam_assignments["CORE1"].used_gap_soft_fallback is True
    assert any(v.code == "CORE_GAP_SOFT_VIOLATION" for v in new_state.active_violations)


def test_tc074_postponing_supplementary_course_enforces_br12_an_only() -> None:
    """TC-074: Postponing supplementary course (<=50 stu) skips FN and picks next AN."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=4)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(8)
        .add_course(
            "SUP40",
            department="MAT",
            credits=4,
            is_supplementary=True,
            num_students=20,
        )
        .build_initial_state()
    )
    # Final 3 dates: Dec 02, Dec 03, Dec 04 -> SUP40 initially at Dec 02 AN
    assert state.exam_assignments["SUP40"].session_id == "2026-12-02_AN"
    cmd = ChangeCommand(
        command_id="CMD-004",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="SUP40",
    )
    new_state, res = postpone_course(cmd, state)
    assert res.status is ChangeStatus.APPLIED
    assert new_state.exam_assignments["SUP40"].session_id == "2026-12-03_AN"


def test_tc075_and_tc076_postponement_backlog_consent_vs_no_consent() -> None:
    """TC-075 & TC-076: Backlog consent permits FN+AN same day; without consent blocks it."""
    def _build(consent: bool):
        b = (
            ScenarioBuilder(start_date=date(2026, 12, 1), days=4)
            .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
            .add_default_invigilators(8)
            .add_course("REG1", department="CSE", credits=3, num_students=10)
            .add_course("REG2", department="ECE", credits=3, num_students=10)
            .add_course("BACK1", department="MAT", credits=3, is_supplementary=True, num_students=10)
        )
        b.add_student("CONS-1", backlog_consent=consent)
        b.enrol("CONS-1", "REG1", is_backlog=False)
        b.enrol("CONS-1", "BACK1", is_backlog=True)
        return b.build_initial_state()

    # With consent: BACK1 starts at Dec 02 AN (final 3 days: 02, 03, 04). Postpone REG1 to Dec 02 FN?
    # Better: postpone BACK1 when REG2 or REG1 occupies Dec 03 FN
    state_ok = _build(consent=True)
    # Place REG1 on Dec 01 FN; postpone REG1 to Dec 02 (only Dec 02 FN allowed if consent=True because BACK1 is on Dec 02 AN)
    cmd_ok = ChangeCommand(
        command_id="CMD-CONSENT",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="REG1",
        min_target_date=date(2026, 12, 2),
    )
    res_state_ok, res_ok = postpone_course(cmd_ok, state_ok)
    assert res_ok.status is ChangeStatus.APPLIED
    assert res_state_ok.exam_assignments["REG1"].session_id == "2026-12-02_FN"

    state_no = _build(consent=False)
    res_state_no, res_no = postpone_course(cmd_ok, state_no)
    assert res_no.status is ChangeStatus.APPLIED
    # Without consent, REG1 cannot land on Dec 02 FN (BACK1 is on Dec 02 AN) -> moves to Dec 03 FN!
    assert res_state_no.exam_assignments["REG1"].session_id == "2026-12-03_FN"


def test_tc077_failed_postponement_final_session_and_invalid_ids() -> None:
    """TC-077: Final session postponement & unknown/unscheduled IDs roll back cleanly."""
    state = (
        ScenarioBuilder(
            start_date=date(2026, 12, 1),
            days=1,
            closed_slots=frozenset({(date(2026, 12, 1), SessionSlot.AN)}),
        )
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(6)
        .add_course("FINAL1", department="CSE", credits=4, num_students=15)
        .build_initial_state()
    )
    # FINAL1 is in the only (and final) session 2026-12-01_FN
    cmd_final = ChangeCommand(
        command_id="CMD-FINAL",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="FINAL1",
    )
    s_after, res_final = postpone_course(cmd_final, state)
    assert res_final.status is ChangeStatus.REJECTED_NO_FEASIBLE_SESSION
    assert s_after.state_version == state.state_version
    assert s_after.exam_assignments == state.exam_assignments

    cmd_unknown = ChangeCommand(
        command_id="CMD-UNK",
        sequence_no=2,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="NO_SUCH_COURSE",
    )
    s_unk, res_unk = postpone_course(cmd_unknown, state)
    assert res_unk.status is ChangeStatus.REJECTED_INVALID_COMMAND
    assert s_unk.state_version == state.state_version


def test_postponement_rejects_if_removing_course_strands_small_partner() -> None:
    """Postponing a large partner out of S_orig is rejected if a <10 course is stranded."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=3)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(6)
        .add_course("BIG_CSE", department="CSE", credits=4, num_students=20)
        .add_course("TINY_ECE", department="ECE", credits=3, num_students=6)
        .build_initial_state()
    )
    assert state.exam_assignments["BIG_CSE"].session_id == "2026-12-01_FN"
    assert state.exam_assignments["TINY_ECE"].session_id == "2026-12-01_FN"

    cmd = ChangeCommand(
        command_id="CMD-ORPHAN",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="BIG_CSE",
    )
    new_state, res = postpone_course(cmd, state)
    assert res.status is ChangeStatus.REJECTED_NO_FEASIBLE_SESSION
    assert new_state.exam_assignments["BIG_CSE"].session_id == "2026-12-01_FN"
    assert new_state.state_version == state.state_version
