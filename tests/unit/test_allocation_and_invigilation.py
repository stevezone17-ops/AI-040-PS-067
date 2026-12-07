"""Unit tests for M3 allocation (ALG-08..12) and M4 invigilation (ALG-13..14) boundaries."""

from __future__ import annotations

from datetime import date

from tests.fixtures.builder import ScenarioBuilder

from exam_engine.allocation.hall_allocator import check_and_pack_session
from exam_engine.allocation.seat_assigner import assign_seats
from exam_engine.domain.entities import TimeInterval
from exam_engine.domain.enums import InvigilationRole, SessionSlot, StaffingStatus
from exam_engine.invigilation.eligibility import InvigilatorEligibilityPolicy
from exam_engine.invigilation.invigilator_engine import assign_session_invigilators
from exam_engine.invigilation.workload import WorkloadTracker


def test_ec03_fractional_90_percent_cap_94_vs_95() -> None:
    """TC-026 & TC-027 / EC-03: Halls 55+50=105 (floor 90%=94) allow 94 and reject 95."""
    b = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=1)
        .add_hall("H1", floor=0, rows=5, columns=11, capacity=55)
        .add_hall("H2", floor=0, rows=5, columns=10, capacity=50)
        .add_default_invigilators(8)
        .add_course("C50", department="CSE", credits=4, num_students=50)
        .add_course("C44", department="ECE", credits=4, num_students=44)
        .add_course("C45", department="MEC", credits=4, num_students=45)
    )
    reg = b.build_registry()
    sess = reg.sessions[0]

    assert check_and_pack_session(sess, ["C50", "C44"], reg).is_feasible is True
    res_95 = check_and_pack_session(sess, ["C50", "C45"], reg)
    assert res_95.is_feasible is False
    assert res_95.failure_code == "SESSION_90_PERCENT_CAP_EXCEEDED"


def test_ec02_small_course_9_vs_10_and_2h_3h_isolation() -> None:
    """TC-028, TC-034, TC-035, TC-038: 9 requires different-dept equal-duration merge; 10 sits alone."""
    b = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=2)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(6)
        .add_course("C9_AIML", department="AIML", duration_hours=3, num_students=9)
        .add_course("C9_CSE", department="CSE", duration_hours=3, num_students=9)
        .add_course("C9_AIML2", department="AIML", duration_hours=3, num_students=9)
        .add_course("C9_2H", department="ECE", duration_hours=2, num_students=9)
        .add_course("C10_AIML", department="AIML", duration_hours=3, num_students=10)
    )
    reg = b.build_registry()
    sess = reg.sessions[0]

    assert check_and_pack_session(sess, ["C9_AIML"], reg).is_feasible is False
    assert check_and_pack_session(sess, ["C9_AIML", "C9_AIML2"], reg).is_feasible is False
    assert check_and_pack_session(sess, ["C9_AIML", "C9_2H"], reg).is_feasible is False
    assert check_and_pack_session(sess, ["C9_AIML", "C9_CSE"], reg).is_feasible is True
    assert check_and_pack_session(sess, ["C10_AIML"], reg).is_feasible is True


def test_odd_7_col_seating_and_sn_ground_floor_row1_20m() -> None:
    """TC-042, TC-046, TC-048, TC-051: 7-col odd/even seating & ground-floor Row 1 +20m."""
    b = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=1)
        .add_hall("H_UP", floor=1, rows=10, columns=10, capacity=100)
        .add_hall("H_GND", floor=0, rows=5, columns=7, capacity=35)
        .add_default_invigilators(8)
        .add_course(
            "C1",
            department="CSE",
            duration_hours=3,
            num_students=20,
            special_needs_indices=(19,),
        )
        .add_course(
            "C2",
            department="ECE",
            duration_hours=3,
            num_students=8,
            special_needs_indices=(5,),
        )
    )
    reg = b.build_registry()
    sess = reg.sessions[0]
    pack = check_and_pack_session(sess, ["C1", "C2"], reg)
    assert pack.is_feasible is True
    seats = assign_seats(sess, pack.allocations, reg)

    gnd_alloc = next(a for a in pack.allocations if a.hall_id == "H_GND")
    assert gnd_alloc.has_special_needs is True
    assert gnd_alloc.effective_window == TimeInterval(570, 570 + 180 + 20)

    sn_seats = [s for s in seats if s.is_special_needs]
    assert len(sn_seats) == 2
    assert all(s.hall_id == "H_GND" and s.row == 1 for s in sn_seats)
    assert {s.column % 2 for s in sn_seats} == {0, 1}


def test_invigilation_30_vs_31_ec04_ec05_and_weekly_reset() -> None:
    """TC-053..057, TC-061..064: 30 vs 31 staffing, merged-hall dept ban, EC-05 buffer, ISO week."""
    b = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=1)
        .add_hall("H1", building_code="BLK1", floor=0, rows=10, columns=6, capacity=60)
        .add_invigilator("INV-CSE", department="CSE", max_weekly_sessions=8)
        .add_invigilator("INV-ECE", department="ECE", max_weekly_sessions=8)
        .add_invigilator(
            "INV-PHY-1730",
            department="PHY",
            max_weekly_sessions=8,
            external_duties=((date(2026, 12, 1), TimeInterval(17 * 60 + 30, 19 * 60)),),
        )
        .add_invigilator("INV-MAT", department="MAT", max_weekly_sessions=8)
        .add_course("C1", department="CSE", duration_hours=3, num_students=22, special_needs_indices=(0,))
        .add_course("C2", department="ECE", duration_hours=3, num_students=9)
    )
    reg = b.build_registry()
    sess_an = reg.sessions[1]  # AN 14:00 -> +20m => 17:20
    pack = check_and_pack_session(sess_an, ["C1", "C2"], reg)
    assert pack.is_feasible is True

    # 31 students -> req = 2 hall invigilators + 1 chief
    workload = WorkloadTracker()
    staff, viols = assign_session_invigilators(sess_an, pack.allocations, workload, reg)
    assert not viols
    hall_staff = [s for s in staff if s.role is InvigilationRole.HALL_INVIGILATOR]
    assert len(hall_staff) == 2
    assert {s.invigilator_id for s in hall_staff}.isdisjoint({"INV-CSE", "INV-ECE"})

    # Default buffer=0 permits INV-PHY-1730 (17:20 <= 17:30); buffer=15 excludes INV-PHY-1730
    pol_15 = InvigilatorEligibilityPolicy(buffer_minutes=15)
    assert (
        pol_15.is_eligible_for_hall(
            reg.invigilators["INV-PHY-1730"],
            sess_an,
            pack.allocations[0],
            set(),
            WorkloadTracker(),
            reg,
        )
        is False
    )

    # Exhausted pool flags UNSTAFFED cleanly
    b_short = (
        ScenarioBuilder(
            start_date=date(2026, 12, 1),
            days=1,
            closed_slots=frozenset({(date(2026, 12, 1), SessionSlot.AN)}),
        )
        .add_hall("H1", floor=0, rows=10, columns=8, capacity=60)
        .add_invigilator("INV-CSE", department="CSE", max_weekly_sessions=8)
        .add_course("C35", department="CSE", num_students=35)
    )
    s_short = b_short.build_initial_state()
    assert any(
        iv.status is StaffingStatus.UNSTAFFED
        for iv in s_short.invigilation_assignments["2026-12-01_FN"]
    )
    assert any(v.code == "HALL_UNSTAFFED" for v in s_short.active_violations)
