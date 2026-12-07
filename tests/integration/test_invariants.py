"""Seeded generative property suite verifying ALG-18 and SHA-256 blast-radius (TC-110)."""

from __future__ import annotations

import random
from datetime import date

import pytest
from tests.fixtures.builder import ScenarioBuilder

from exam_engine.changes.state_manager import compute_all_session_digests
from exam_engine.domain.entities import ChangeCommand, Enrolment, Student
from exam_engine.domain.enums import ChangeType
from exam_engine.orchestrator import apply_change_command
from exam_engine.validation.validator import IndependentScheduleValidator


@pytest.mark.parametrize("seed", list(range(1, 26)))
def test_tc110_seeded_generative_invariants_across_25_topologies(seed: int) -> None:
    """TC-110: 25 random topologies pass ALG-18 and preserve unaffected session SHA-256 digests."""
    rng = random.Random(seed)
    builder = ScenarioBuilder(start_date=date(2026, 12, 1), days=10)

    # Halls: 4 halls including 2 ground-floor
    builder.add_hall("H-G1", building_code="B1", floor=0, rows=10, columns=8, capacity=80)
    builder.add_hall("H-G2", building_code="B2", floor=0, rows=8, columns=6, capacity=48)
    builder.add_hall("H-U1", building_code="B1", floor=1, rows=10, columns=6, capacity=60)
    builder.add_hall("H-U2", building_code="B2", floor=1, rows=8, columns=6, capacity=48)
    builder.add_default_invigilators(16)

    depts = ("CSE", "ECE", "AIML", "MEC")
    num_courses = 12 + (seed % 5)
    course_codes: list[str] = []
    for idx in range(num_courses):
        dept = depts[idx % len(depts)]
        code = f"{dept}{100 + idx}"
        course_codes.append(code)
        enrol_n = rng.choice([5, 7, 12, 18, 25, 32])
        sn_idx = (0,) if (idx % 4 == 0 and enrol_n >= 10) else ()
        builder.add_course(
            code,
            department=dept,
            semester=(idx % 3) + 1,
            credits=rng.choice([3, 4]),
            duration_hours=rng.choice([2, 3]),
            num_students=enrol_n,
            special_needs_indices=sn_idx,
        )

    state = builder.build_initial_state()
    validator = IndependentScheduleValidator()
    assert validator.validate(state).is_hard_valid is True

    scheduled = sorted(state.exam_assignments.keys())
    if not scheduled:
        return

    # Execute 3 random incremental commands per seed
    target_course = rng.choice(scheduled)
    cmds = [
        ChangeCommand(
            command_id=f"S{seed}-C1",
            sequence_no=1,
            change_type=ChangeType.POSTPONE_COURSE,
            course_code=target_course,
        ),
        ChangeCommand(
            command_id=f"S{seed}-C2",
            sequence_no=2,
            change_type=ChangeType.MARK_HALL_UNAVAILABLE,
            hall_id=rng.choice(["H-U1", "H-U2"]),
            target_session_ids=(state.exam_assignments[scheduled[0]].session_id,),
        ),
        ChangeCommand(
            command_id=f"S{seed}-C3",
            sequence_no=3,
            change_type=ChangeType.ADD_LATE_REGISTRANT,
            student_payload=Student(f"LATE-{seed}", "BTech-CSE", 1, special_needs=False),
            late_enrolments=(Enrolment(f"LATE-{seed}", scheduled[-1]),),
        ),
    ]

    curr = state
    for cmd in cmds:
        pre = compute_all_session_digests(curr)
        nxt, res = apply_change_command(curr, cmd)
        post = compute_all_session_digests(nxt)
        assert res.unaffected_sessions_verified is True
        for s_id, h_val in pre.items():
            if s_id not in res.affected_sessions:
                assert post[s_id] == h_val
        assert validator.validate(nxt).is_hard_valid is True
        curr = nxt
