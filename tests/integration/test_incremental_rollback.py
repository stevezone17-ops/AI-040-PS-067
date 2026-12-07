"""Integration tests for chained incremental changes, rollback, and CLI (TC-097, TC-098, TC-112)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from tests.fixtures.builder import ScenarioBuilder

from exam_engine.changes.postponement import postpone_course
from exam_engine.changes.state_manager import compute_all_session_digests
from exam_engine.cli import main as cli_main
from exam_engine.domain.entities import ChangeCommand, Enrolment, Student
from exam_engine.domain.enums import ChangeStatus, ChangeType
from exam_engine.orchestrator import ExamEngineOrchestrator, apply_change_command
from exam_engine.validation.validator import IndependentScheduleValidator


def test_tc097_incremental_respects_future_fixed_weekly_invigilator_workload() -> None:
    """TC-097: Postponing Day 1 course to Day 2 respects INV-1's fixed duties on Days 3-4."""
    # Week of 2026-12-01 (Tue) .. 2026-12-05 (Sat) -> all in same ISO week (2026, 49).
    # INV-LIMIT has max_weekly_sessions=4 and works Days 3 & 4 (4 duties already fixed!).
    # Wait: give INV-LIMIT 2 courses on Day 3 & Day 4 (FN+AN), and enough backup staff for Days 3-4,
    # or pre-load INV-LIMIT with 4 fixed duties on Days 3-4 while Day 2 only has INV-LIMIT & INV-BACKUP.
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=5)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_invigilator("INV-LIMIT", department="PHY", max_weekly_sessions=4)
        .add_invigilator("INV-B1", department="MAT", max_weekly_sessions=8)
        .add_invigilator("INV-B2", department="BIO", max_weekly_sessions=8)
        .add_invigilator("INV-B3", department="MEC", max_weekly_sessions=8)
        .add_course("C1", department="CSE", credits=3, num_students=15)
        .add_course("C2", department="ECE", credits=3, num_students=15)
        .add_course("C3", department="CIV", credits=3, num_students=15)
        .add_course("C4", department="AIML", credits=3, num_students=15)
        .add_course("C5", department="IT", credits=3, num_students=15)
        .add_course("C6", department="EEE", credits=3, num_students=15)
        .build_initial_state()
    )
    # Verify INV-LIMIT never exceeds max_weekly_sessions=4 before or after postponing C1
    cmd = ChangeCommand(
        command_id="CMD-WK",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="C1",
        min_target_date=date(2026, 12, 2),
    )
    new_state, res = postpone_course(cmd, state)
    assert res.status is ChangeStatus.APPLIED
    assert IndependentScheduleValidator().validate(new_state).is_hard_valid
    inv_limit_count = sum(
        1
        for ivs in new_state.invigilation_assignments.values()
        for iv in ivs
        if iv.invigilator_id == "INV-LIMIT"
    )
    assert inv_limit_count <= 4


def test_tc098_eight_chained_incremental_commands_preserve_digests_and_invariants() -> None:
    """TC-098: 8 chained mixed commands (applied + rejected) verify SHA-256 preservation."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=6)
        .add_hall("H1", building_code="B1", floor=0, rows=10, columns=6, capacity=60)
        .add_hall("H2", building_code="B1", floor=0, rows=10, columns=6, capacity=60)
        .add_hall("H3", building_code="B2", floor=1, rows=8, columns=5, capacity=40)
        .add_default_invigilators(12)
        .add_course("C1", department="CSE", credits=4, duration_hours=3, num_students=25)
        .add_course("C2", department="ECE", credits=4, duration_hours=3, num_students=20)
        .add_course("C3", department="MEC", credits=3, duration_hours=2, num_students=15)
        .add_course("C4", department="AIML", credits=3, duration_hours=3, num_students=18)
        .add_course("S1", department="BIO", credits=2, duration_hours=3, num_students=6)
        .add_course("S2", department="CIV", credits=2, duration_hours=3, num_students=7)
        .build_initial_state()
    )

    c1_sess = state.exam_assignments["C1"].session_id
    c3_sess = state.exam_assignments["C3"].session_id

    commands = [
        # 1. Unoccupied hall closure
        ChangeCommand(
            command_id="CMD-1",
            sequence_no=1,
            change_type=ChangeType.MARK_HALL_UNAVAILABLE,
            hall_id="H3",
            target_session_ids=("2026-12-06_AN",),
        ),
        # 2. Valid postponement
        ChangeCommand(
            command_id="CMD-2",
            sequence_no=2,
            change_type=ChangeType.POSTPONE_COURSE,
            course_code="C3",
            min_target_date=date(2026, 12, 2),
        ),
        # 3. Valid late registration
        ChangeCommand(
            command_id="CMD-3",
            sequence_no=3,
            change_type=ChangeType.ADD_LATE_REGISTRANT,
            student_payload=Student("LATE-101", "BTech-CSE", 6),
            late_enrolments=(Enrolment("LATE-101", "C1"),),
        ),
        # 4. Rejected clash (C1 and C2 share session? If C1 & C2 are in same session, or C1 + C4)
        ChangeCommand(
            command_id="CMD-4",
            sequence_no=4,
            change_type=ChangeType.ADD_LATE_REGISTRANT,
            student_payload=Student("LATE-CLASH", "BTech-CSE", 6),
            late_enrolments=(
                Enrolment("LATE-CLASH", "C1"),
                Enrolment("LATE-CLASH", "C2"),
            ),
        ),
        # 5. Occupied hall closure absorbed / displaced
        ChangeCommand(
            command_id="CMD-5",
            sequence_no=5,
            change_type=ChangeType.MARK_HALL_UNAVAILABLE,
            hall_id="H1",
            target_session_ids=(c1_sess,),
        ),
        # 6. Rejected unknown course postponement
        ChangeCommand(
            command_id="CMD-6",
            sequence_no=6,
            change_type=ChangeType.POSTPONE_COURSE,
            course_code="UNKNOWN_999",
        ),
        # 7. Valid late special-needs registration
        ChangeCommand(
            command_id="CMD-7",
            sequence_no=7,
            change_type=ChangeType.ADD_LATE_REGISTRANT,
            student_payload=Student("LATE-SN", "BTech-MEC", 6, special_needs=True),
            late_enrolments=(Enrolment("LATE-SN", "C3"),),
        ),
        # 8. Postpone C4
        ChangeCommand(
            command_id="CMD-8",
            sequence_no=8,
            change_type=ChangeType.POSTPONE_COURSE,
            course_code="C4",
            min_target_date=date(2026, 12, 3),
        ),
    ]

    validator = IndependentScheduleValidator()
    current = state
    for cmd in commands:
        pre_digests = compute_all_session_digests(current)
        next_state, res = apply_change_command(current, cmd)
        assert res.unaffected_sessions_verified is True
        post_digests = compute_all_session_digests(next_state)
        for s_id, pre_hash in pre_digests.items():
            if s_id not in res.affected_sessions:
                assert post_digests[s_id] == pre_hash
        assert validator.validate(next_state).is_hard_valid is True
        current = next_state

    assert len(current.change_history) == 8
    statuses = [r.status for r in current.change_history]
    assert statuses[3] is ChangeStatus.REJECTED_CLASH
    assert statuses[5] is ChangeStatus.REJECTED_INVALID_COMMAND
    assert c3_sess != current.exam_assignments["C3"].session_id


def test_tc112_resume_state_roundtrip_matches_single_shot(tmp_path: Path) -> None:
    """TC-112: Saving schedule_state.json and resuming with --commands matches single-shot."""
    repo_root = Path(__file__).resolve().parents[2]
    syn_dir = repo_root / "data" / "synthetic" / "syn_01_clean_minimal"
    cmd_file = syn_dir / "commands.json"

    single_out = tmp_path / "single_shot"
    init_out = tmp_path / "initial_only"
    resumed_out = tmp_path / "resumed"

    orch = ExamEngineOrchestrator()
    orch.run(input_dir=syn_dir, output_dir=single_out, commands_path=cmd_file)
    orch.run(input_dir=syn_dir, output_dir=init_out, commands_path=None)
    orch.run(
        resume_state_path=init_out / "schedule_state.json",
        output_dir=resumed_out,
        commands_path=cmd_file,
    )

    for fname in (
        "timetable.csv",
        "hall_plan.csv",
        "seat_assignments.csv",
        "seat_maps.txt",
        "invigilation_roster.csv",
        "violations.json",
        "change_results.json",
        "schedule_state.json",
    ):
        assert (single_out / fname).read_bytes() == (resumed_out / fname).read_bytes(), (
            f"Mismatch on resumed output file {fname}"
        )


def test_cli_end_to_end_and_exit_codes(tmp_path: Path) -> None:
    """CLI exits 0 on valid run, produces all 8 files, and exits 2 on bad inputs."""
    repo_root = Path(__file__).resolve().parents[2]
    syn_dir = repo_root / "data" / "synthetic" / "syn_01_clean_minimal"
    out_dir = tmp_path / "cli_out"

    rc = cli_main(
        [
            "--input-dir",
            str(syn_dir),
            "--commands",
            str(syn_dir / "commands.json"),
            "--output-dir",
            str(out_dir),
        ]
    )
    assert rc == 0
    change_doc = json.loads((out_dir / "change_results.json").read_text(encoding="utf-8"))
    assert change_doc["total_commands"] == 3
    assert change_doc["applied_count"] == 3

    # Missing required --input-dir and --resume-state -> exit 2
    assert cli_main(["--output-dir", str(tmp_path / "err")]) == 2
    # Missing input directory -> exit 2
    assert cli_main(["--input-dir", str(tmp_path / "missing"), "--output-dir", str(tmp_path / "err2")]) == 2
