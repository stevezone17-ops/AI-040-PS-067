"""Unit tests for ALG-17: Late Student Registration (BR-11, TC-083..084, TC-091..096)."""

from __future__ import annotations

from datetime import date

from tests.fixtures.builder import ScenarioBuilder

from exam_engine.changes.late_registration import register_late_student
from exam_engine.changes.state_manager import compute_hall_sha256
from exam_engine.domain.entities import ChangeCommand, Enrolment, Student, TimeInterval
from exam_engine.domain.enums import ChangeStatus, ChangeType


def test_tc083_and_tc084_late_registration_clashes_emit_sorted_pair() -> None:
    """TC-083 & TC-084: Same-session and unconsented same-day clashes emit REJECTED_CLASH."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=3)
        .add_hall("H1", floor=0, rows=10, columns=10, capacity=100)
        .add_hall("H2", floor=0, rows=10, columns=10, capacity=100)
        .add_default_invigilators(10)
        .add_course("CS101", department="CSE", credits=3, num_students=20)
        .add_course("EC101", department="ECE", credits=3, num_students=20)
        .build_initial_state()
    )
    # Disjoint courses both land in 2026-12-01_FN -> same-session clash
    cmd_same_sess = ChangeCommand(
        command_id="CMD-CLASH-1",
        sequence_no=1,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        student_payload=Student("LATE-1", "BTech-CSE", 6),
        late_enrolments=(
            Enrolment("LATE-1", "EC101"),
            Enrolment("LATE-1", "CS101"),
        ),
    )
    s1, r1 = register_late_student(cmd_same_sess, state)
    assert r1.status is ChangeStatus.REJECTED_CLASH
    assert r1.conflicting_courses == ("CS101", "EC101")
    assert s1.state_version == state.state_version
    assert "LATE-1" not in s1.registry.students

    # Now test same-day clash across FN and AN (CS101 2h in FN, ME101 3h in FN? Both 2h & 3h fit in H1 & H2!
    # Force ME101 to AN by sharing a student with CS101? Wait: if they share a non-consent student,
    # ME101 goes to Day 2 FN! Instead use only 1 hall so 2h & 3h split into FN & AN!)
    state_1day = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=2)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_default_invigilators(8)
        .add_course("C2H", department="CSE", credits=3, duration_hours=2, num_students=15)
        .add_course("C3H", department="ECE", credits=3, duration_hours=3, num_students=15)
        .build_initial_state()
    )
    assert state_1day.exam_assignments["C2H"].session_id == "2026-12-01_FN"
    assert state_1day.exam_assignments["C3H"].session_id == "2026-12-01_AN"

    cmd_same_day = ChangeCommand(
        command_id="CMD-CLASH-2",
        sequence_no=1,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        student_payload=Student("LATE-2", "BTech-CSE", 6, backlog_consent=False),
        late_enrolments=(
            Enrolment("LATE-2", "C3H"),
            Enrolment("LATE-2", "C2H"),
        ),
    )
    s2, r2 = register_late_student(cmd_same_day, state_1day)
    assert r2.status is ChangeStatus.REJECTED_CLASH
    assert r2.conflicting_courses == ("C2H", "C3H")
    assert s2.state_version == state_1day.state_version


def test_tc091_selects_hall_with_most_free_seats_and_leaves_other_halls_untouched() -> None:
    """TC-091: Late student enters hall with most free odd seats; other halls untouched."""
    # H1 capacity 40 (odd=20, even=20), H2 capacity 36 (odd=18, even=18).
    # Course C1 has 34 students -> H1 takes 20 odd (0 free odd), H2 takes 14 odd (4 free odd).
    # Better: H1 cap=30 (odd=15, 3 free odd after 12? No, largest-first fills H1 first!).
    # Wait: if H1(cap=30, 10x3 -> odd=20? 10*2=20, cap=30) takes 18? No, C1 has 30:
    # H1(cap=40, 10x4 -> odd=20): takes 20? Then H1 has 0 free odd.
    # How do H1 and H2 BOTH have free odd seats for C1?
    # C1 has 1 SN student in H_gnd(cap=24, 4x6 -> odd=12) and 15 regular -> H_gnd takes 12 (0 free), H_upper takes 4!
    # Or C1 has 22 students, H1(cap=24, 6x4 -> odd=12) takes 12, Wait: H1 has 0 free odd.
    # What if H1(rows=5, cols=4, cap=18) -> odd=10 (takes 10); H2(rows=10, cols=4, cap=18? No, cap=20, 10x4->odd=20)!
    # Wait: if H1(cap=20, 4x5 -> odd=12) takes 12, H2(cap=18, 6x3 -> odd=12) takes 6 -> H2 has 6 free odd!
    # Even better: H1(rows=4, cols=6, cap=15 -> odd=12) takes 12 (0 free), H2(rows=6, cols=4, cap=14 -> odd=12) takes 5 (7 free)!
    # Or C_BIG(32) on H1(rows=6, cols=6, cap=30 -> odd=18, takes 18), H2(rows=10, cols=6, cap=25 -> odd=30, cap=25, takes 14 -> 11 free)!
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=3)
        .add_hall("H1", floor=0, rows=6, columns=6, capacity=30)
        .add_hall("H2", floor=0, rows=10, columns=6, capacity=25)
        .add_default_invigilators(8)
        .add_course("C1", department="CSE", credits=4, num_students=32)
        .build_initial_state()
    )
    h1_digest_before = compute_hall_sha256(state, "2026-12-01_FN", "H1")
    cmd = ChangeCommand(
        command_id="CMD-LATE-91",
        sequence_no=1,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        student_payload=Student("2462990", "BTech-CSE", 6),
        late_enrolments=(Enrolment("2462990", "C1"),),
    )
    new_state, res = register_late_student(cmd, state)
    assert res.status is ChangeStatus.APPLIED
    assert compute_hall_sha256(new_state, "2026-12-01_FN", "H1") == h1_digest_before
    late_seat = next(
        s for s in new_state.seat_assignments["2026-12-01_FN"] if s.register_number == "2462990"
    )
    assert late_seat.hall_id == "H2"


def test_tc092_late_special_needs_selects_ground_floor_row1_and_extends_20m() -> None:
    """TC-092: Late SN student skips upper-floor hall and seats on floor=0, row=1 (+20m)."""
    # H_upper(floor=1, cap=40 -> odd=20, takes 20? Wait: 25 students -> H_upper takes 20, H_gnd(floor=0, cap=30) takes 5).
    # Wait: if H_upper(floor=1, 10x4, cap=20 -> odd=20, takes 20), H_gnd(floor=0, 6x4, cap=18 -> odd=12) takes 5 ->
    # Wait: if H_upper has 15 free seats? Give C1 1 SN student + 24 regular? No, if C1 already had SN in H_gnd, H_gnd already has +20m.
    # Give H_gnd floor=0 cap=24 (4x6 -> odd=12), H_upper floor=1 cap=40 (8x5 -> odd=24).
    # C1 has 29 regular students -> H_upper takes 24 (actually cap=40, odd=24 -> 0 free odd! Wait: H_upper 10x6, cap=40 -> odd=30, takes 29? Then H_gnd unused!).
    # If C1 has 35 regular students: H_upper(10x6, cap=40 -> odd=30) takes 30, wait: 10 free hall cap, 0 free odd.
    # If H_upper(10x8, cap=35 -> odd=40) takes 35 -> 0 free.
    # If C1 has 30 students, H_upper(10x6, cap=50 -> odd=30) takes 30, H_gnd unused!
    # Wait: _pick_hall_for_late_student checks existing halls first AND compatible unused halls!
    # Even simpler: C1 has 22 students, H_upper(6x6, cap=20 -> odd=18) takes 18, H_gnd(6x6, cap=20 -> odd=18) takes 4 ->
    # H_gnd has 14 free odd seats (Row 1 completely free)! Late SN student goes to H_gnd Row 1 & extends H_gnd +20m!
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=3)
        .add_hall("H_UP", floor=1, rows=6, columns=6, capacity=20)
        .add_hall("H_GND", floor=0, rows=6, columns=6, capacity=20)
        .add_default_invigilators(8)
        .add_course("C1", department="CSE", credits=4, num_students=22)
        .build_initial_state()
    )
    # Wait: H_UP and H_GND tie at cap=20, so H_GND ("H_GND" < "H_UP") opens first!
    # Give H_UP cap=22 (6x6 -> odd=18) and H_GND cap=20 (6x6 -> odd=18) and C1=22 students ->
    # H_UP takes 18, H_GND takes 4 (14 free seats, Row 1 free)!
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=3)
        .add_hall("H_UP", floor=1, rows=6, columns=6, capacity=22)
        .add_hall("H_GND", floor=0, rows=6, columns=6, capacity=20)
        .add_default_invigilators(8)
        .add_course("C1", department="CSE", credits=4, num_students=22)
        .build_initial_state()
    )
    gnd_alloc_before = next(
        a for a in state.hall_allocations["2026-12-01_FN"] if a.hall_id == "H_GND"
    )
    assert gnd_alloc_before.has_special_needs is False
    assert gnd_alloc_before.effective_window == TimeInterval(570, 750)

    cmd = ChangeCommand(
        command_id="CMD-SN-92",
        sequence_no=1,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        student_payload=Student("SN-LATE", "BTech-CSE", 6, special_needs=True),
        late_enrolments=(Enrolment("SN-LATE", "C1"),),
    )
    new_state, res = register_late_student(cmd, state)
    assert res.status is ChangeStatus.APPLIED
    sn_seat = next(
        s for s in new_state.seat_assignments["2026-12-01_FN"] if s.register_number == "SN-LATE"
    )
    assert sn_seat.hall_id == "H_GND"
    assert sn_seat.row == 1
    assert sn_seat.is_special_needs is True
    gnd_alloc_after = next(
        a for a in new_state.hall_allocations["2026-12-01_FN"] if a.hall_id == "H_GND"
    )
    assert gnd_alloc_after.has_special_needs is True
    assert gnd_alloc_after.effective_window == TimeInterval(570, 770)


def test_tc093_atomic_multi_course_late_registration_rollback() -> None:
    """TC-093: Failure on course #2 rolls back course #1 cleanly."""
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=3)
        .add_hall("H1", floor=0, rows=10, columns=10, capacity=100)
        .add_default_invigilators(8)
        .add_course("C1", department="CSE", credits=3, num_students=12)
        .add_course("C2", department="ECE", credits=3, num_students=12)
        .add_course("C3", department="MEC", credits=3, num_students=12)
        .build_initial_state()
    )
    # C1, C2, C3 all in 2026-12-01_FN
    cmd = ChangeCommand(
        command_id="CMD-ATOMIC",
        sequence_no=1,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        student_payload=Student("LATE-ATOM", "BTech-CSE", 6),
        late_enrolments=(
            Enrolment("LATE-ATOM", "C1"),
            Enrolment("LATE-ATOM", "C2"),
        ),
    )
    new_state, res = register_late_student(cmd, state)
    assert res.status is ChangeStatus.REJECTED_CLASH
    assert new_state.state_version == state.state_version
    assert new_state.seat_assignments == state.seat_assignments


def test_tc094_and_tc095_delta_invigilation_threshold_and_overlap_swap() -> None:
    """TC-094 (30->31 invigilator add) & TC-095 (+20m overlap swaps existing staff)."""
    # TC-094: 30 students -> 1 invigilator; 31st adds 1 more while keeping slot 1
    state_30 = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=2)
        .add_hall("H1", floor=0, rows=10, columns=8, capacity=80)
        .add_default_invigilators(6)
        .add_course("C30", department="CSE", credits=4, num_students=30)
        .build_initial_state()
    )
    hall_staff_before = [
        iv
        for iv in state_30.invigilation_assignments["2026-12-01_FN"]
        if iv.hall_id == "H1"
    ]
    assert len(hall_staff_before) == 1
    kept_inv_id = hall_staff_before[0].invigilator_id

    cmd_31 = ChangeCommand(
        command_id="CMD-31",
        sequence_no=1,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        student_payload=Student("STU-31", "BTech-CSE", 6),
        late_enrolments=(Enrolment("STU-31", "C30"),),
    )
    state_31, res_31 = register_late_student(cmd_31, state_30)
    assert res_31.status is ChangeStatus.APPLIED
    hall_staff_after = [
        iv
        for iv in state_31.invigilation_assignments["2026-12-01_FN"]
        if iv.hall_id == "H1"
    ]
    assert len(hall_staff_after) == 2
    assert hall_staff_after[0].invigilator_id == kept_inv_id

    # TC-095: Hall in AN (14:00-17:00) staffed by INV-OVERLAP (busy 17:15-18:00),
    # backup INV-SAFE available. Late SN student extends hall to 17:20 -> swaps INV-OVERLAP!
    from exam_engine.domain.enums import SessionSlot

    state_an_only = (
        ScenarioBuilder(
            start_date=date(2026, 12, 1),
            days=1,
            closed_slots=frozenset({(date(2026, 12, 1), SessionSlot.FN)}),
        )
        .add_hall("H_GND", floor=0, rows=10, columns=6, capacity=60)
        .add_invigilator(
            "INV-1",
            department="BIO",
            external_duties=((date(2026, 12, 1), TimeInterval(17 * 60 + 15, 18 * 60)),),
        )
        .add_invigilator("INV-2", department="MAT")
        .add_invigilator("INV-3", department="PHY")
        .add_course("C3H", department="CSE", credits=3, duration_hours=3, num_students=15)
        .build_initial_state()
    )
    an_hall_staff_before = [
        iv
        for iv in state_an_only.invigilation_assignments["2026-12-01_AN"]
        if iv.hall_id == "H_GND"
    ]
    assert an_hall_staff_before[0].invigilator_id == "INV-1"

    cmd_sn = ChangeCommand(
        command_id="CMD-SN-SWAP",
        sequence_no=1,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        student_payload=Student("SN-AN", "BTech-CSE", 6, special_needs=True),
        late_enrolments=(Enrolment("SN-AN", "C3H"),),
    )
    state_swapped, res_swapped = register_late_student(cmd_sn, state_an_only)
    assert res_swapped.status is ChangeStatus.APPLIED
    an_hall_staff_after = [
        iv
        for iv in state_swapped.invigilation_assignments["2026-12-01_AN"]
        if iv.hall_id == "H_GND"
    ]
    assert an_hall_staff_after[0].invigilator_id != "INV-1"
    assert an_hall_staff_after[0].duty_window == TimeInterval(14 * 60, 17 * 60 + 20)


def test_tc096_duplicate_and_insufficient_capacity_rejections() -> None:
    """TC-096 + duplicate student registration + accessibility/hall capacity exhaustion."""
    # 90% session cap: hall cap=20 -> cap_90 = 18. 18 students initially; 19th rejected!
    state = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=2)
        .add_hall("H1", floor=0, rows=6, columns=6, capacity=20)
        .add_default_invigilators(6)
        .add_course("C18", department="CSE", credits=4, num_students=18)
        .build_initial_state()
    )
    cmd_cap = ChangeCommand(
        command_id="CMD-CAP",
        sequence_no=1,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        student_payload=Student("LATE-19", "BTech-CSE", 6),
        late_enrolments=(Enrolment("LATE-19", "C18"),),
    )
    s_cap, r_cap = register_late_student(cmd_cap, state)
    assert r_cap.status is ChangeStatus.REJECTED_SESSION_CAPACITY
    assert s_cap.state_version == state.state_version

    # Duplicate registration of existing student STU-00001 into C18
    cmd_dup = ChangeCommand(
        command_id="CMD-DUP",
        sequence_no=2,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        late_enrolments=(Enrolment("STU-00001", "C18"),),
    )
    s_dup, r_dup = register_late_student(cmd_dup, state)
    assert r_dup.status is ChangeStatus.REJECTED_INVALID_COMMAND
    assert "Duplicate" in r_dup.reason
    assert s_dup.state_version == state.state_version

    # Accessibility capacity exhausted: floor=1 hall only, SN late registrant rejected
    state_upper = (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=2)
        .add_hall("H_UP", floor=1, rows=10, columns=6, capacity=60)
        .add_default_invigilators(6)
        .add_course("C20", department="CSE", credits=4, num_students=20)
        .build_initial_state()
    )
    cmd_acc = ChangeCommand(
        command_id="CMD-ACC",
        sequence_no=1,
        change_type=ChangeType.ADD_LATE_REGISTRANT,
        student_payload=Student("SN-FAIL", "BTech-CSE", 6, special_needs=True),
        late_enrolments=(Enrolment("SN-FAIL", "C20"),),
    )
    _, r_acc = register_late_student(cmd_acc, state_upper)
    assert r_acc.status is ChangeStatus.REJECTED_ACCESSIBILITY_CAPACITY
