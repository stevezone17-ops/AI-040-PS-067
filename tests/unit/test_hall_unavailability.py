"""Unit tests for ALG-16: Hall Unavailability Recovery (BR-10, TC-078..TC-082)."""

from __future__ import annotations

from datetime import date

from tests.fixtures.builder import ScenarioBuilder

from exam_engine.changes.hall_unavailability import recover_hall_unavailability
from exam_engine.changes.state_manager import compute_all_session_digests
from exam_engine.domain.entities import ChangeCommand
from exam_engine.domain.enums import ChangeStatus, ChangeType, SessionSlot


def test_tc078_unoccupied_hall_closure_has_zero_affected_sessions() -> None:
    """TC-078: Closing an unoccupied hall records closure with empty affected_sessions."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=3)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_hall("H5", floor=1, rows=6, columns=6, capacity=36)
        .add_default_invigilators(8)
        .add_course("CS101", department="CSE", credits=4, num_students=20)
        .build_initial_state()
    )
    pre_digests = compute_all_session_digests(state)
    cmd = ChangeCommand(
        command_id="CMD-CLOSE-EMPTY",
        sequence_no=1,
        change_type=ChangeType.MARK_HALL_UNAVAILABLE,
        hall_id="H5",
        target_session_ids=("2026-12-01_FN",),
    )
    new_state, res = recover_hall_unavailability(cmd, state)

    assert res.status is ChangeStatus.APPLIED
    assert res.affected_sessions == ()
    assert ("2026-12-01_FN", "H5") in new_state.closed_hall_sessions
    assert compute_all_session_digests(new_state) == pre_digests


def test_tc079_hall_closure_absorbed_within_same_session() -> None:
    """TC-079: Occupied hall closed; students move to spare hall in same session."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=3)
        .add_hall("H1", floor=1, rows=10, columns=6, capacity=60)
        .add_hall("H3", floor=1, rows=10, columns=5, capacity=50)
        .add_default_invigilators(8)
        .add_course("CS101", department="CSE", credits=4, num_students=20)
        .build_initial_state()
    )
    assert any(
        a.hall_id == "H1" for a in state.hall_allocations["2026-12-01_FN"]
    )

    cmd = ChangeCommand(
        command_id="CMD-ABSORB",
        sequence_no=1,
        change_type=ChangeType.MARK_HALL_UNAVAILABLE,
        hall_id="H1",
        target_session_ids=("2026-12-01_FN",),
    )
    new_state, res = recover_hall_unavailability(cmd, state)

    assert res.status is ChangeStatus.APPLIED
    assert res.affected_sessions == ("2026-12-01_FN",)
    assert res.displaced_courses == ()
    assert [a.hall_id for a in new_state.hall_allocations["2026-12-01_FN"]] == ["H3"]
    assert len(new_state.seat_assignments["2026-12-01_FN"]) == 20


def test_tc080_and_tc081_smallest_course_displacement_and_tie_breakers() -> None:
    """TC-080 & TC-081: Insufficient session cap displaces smallest courses deterministically."""
    # Total capacity H1(120) + H2(60) = 180 -> 90% = 162.
    # Closing H1 leaves H2(60) -> 90% = 54, odd=30, even=30.
    # Courses in Dec 01 FN: C_BIG(30, 4cr), C_B(15, 4cr), C_A(15, 3cr) -> total 60.
    #Wait: 60 <= 162 with H1+H2, but closing H1 leaves only 54!
    # Wait: if C_BIG(30) + C_B(15) + C_A(15) = 60 > 54, displacing C_A(15, 3cr) leaves 45 <= 54!
    # For 2-course displacement (TC-081): C_BIG(40, 4cr) in H1+H2, C_B(15, 4cr), C_A(15, 3cr) ->
    # Closing H1(80) leaves H2(60 -> 54 cap, odd=30, even=30). C_BIG(40) needs odd+even=40,
    # or displacing C_A(15, 3cr) first leaves 55 > 54, then displacing C_B(15, 4cr) leaves 40 <= 54!
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=4)
        .add_hall("H1", floor=0, rows=10, columns=8, capacity=80)
        .add_hall("H2", floor=0, rows=10, columns=8, capacity=60)
        .add_default_invigilators(10)
        .add_course("C_BIG", department="CSE", credits=4, num_students=40)
        .add_course("C_B", department="ECE", credits=4, num_students=15)
        .add_course("C_A", department="MEC", credits=3, num_students=15)
        .build_initial_state()
    )
    assert set(state.session_courses["2026-12-01_FN"]) == {"C_BIG", "C_B", "C_A"}

    cmd = ChangeCommand(
        command_id="CMD-DISP",
        sequence_no=1,
        change_type=ChangeType.MARK_HALL_UNAVAILABLE,
        hall_id="H1",
        target_session_ids=("2026-12-01_FN",),
    )
    new_state, res = recover_hall_unavailability(cmd, state)

    assert res.status is ChangeStatus.APPLIED
    # C_A (15 stu, 3 cr) must be displaced before C_B (15 stu, 4 cr)
    assert [d[0] for d in res.displaced_courses] == ["C_A", "C_B"]
    assert new_state.exam_assignments["C_BIG"].session_id == "2026-12-01_FN"
    assert new_state.exam_assignments["C_A"].session_id != "2026-12-01_FN"
    assert new_state.exam_assignments["C_B"].session_id != "2026-12-01_FN"
    disp_viols = [
        v
        for v in new_state.active_violations
        if v.code == "COURSE_DISPLACED_BY_HALL_CLOSURE"
    ]
    assert len(disp_viols) == 2


def test_tc082_infeasible_hall_closure_and_invalid_ids_rollback() -> None:
    """TC-082: Closing the only hall in the final session rolls back transactionally."""
    state = (
        ScenarioBuilder(
            start_date=date(2026, 12, 1),
            days=1,
            closed_slots=frozenset({(date(2026, 12, 1), SessionSlot.AN)}),
        )
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(6)
        .add_course("CS101", department="CSE", credits=4, num_students=20)
        .build_initial_state()
    )
    cmd_infeasible = ChangeCommand(
        command_id="CMD-INF",
        sequence_no=1,
        change_type=ChangeType.MARK_HALL_UNAVAILABLE,
        hall_id="H1",
        target_session_ids=("2026-12-01_FN",),
    )
    s_after, res_inf = recover_hall_unavailability(cmd_infeasible, state)
    assert res_inf.status is ChangeStatus.REJECTED_HALL_CLOSURE_INFEASIBLE
    assert s_after.state_version == state.state_version
    assert s_after.closed_hall_sessions == frozenset()
    assert s_after.hall_allocations == state.hall_allocations

    # Invalid hall_id and invalid session_id
    cmd_bad_hall = ChangeCommand(
        command_id="CMD-BADH",
        sequence_no=2,
        change_type=ChangeType.MARK_HALL_UNAVAILABLE,
        hall_id="NO_HALL",
        target_session_ids=("2026-12-01_FN",),
    )
    _, res_bh = recover_hall_unavailability(cmd_bad_hall, state)
    assert res_bh.status is ChangeStatus.REJECTED_INVALID_COMMAND

    cmd_bad_sess = ChangeCommand(
        command_id="CMD-BADS",
        sequence_no=3,
        change_type=ChangeType.MARK_HALL_UNAVAILABLE,
        hall_id="H1",
        target_session_ids=("2099-01-01_FN",),
    )
    _, res_bs = recover_hall_unavailability(cmd_bad_sess, state)
    assert res_bs.status is ChangeStatus.REJECTED_INVALID_COMMAND
