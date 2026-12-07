"""ALG-17: Atomic late student registration, minimal hall seating, and delta invigilation (BR-11)."""

from __future__ import annotations

from collections import deque

from exam_engine.allocation.accessibility import compute_hall_effective_window
from exam_engine.allocation.seat_assigner import fill_column_set
from exam_engine.changes.policies import ChangePolicy
from exam_engine.changes.state_manager import CandidateState, StateSnapshotManager
from exam_engine.domain.entities import (
    ChangeCommand,
    ChangeResult,
    Enrolment,
    ExamSession,
    Hall,
    HallAllocation,
    InvigilationAssignment,
    Student,
    TimeInterval,
    Violation,
)
from exam_engine.domain.enums import (
    ChangeStatus,
    ChangeType,
    InvigilationRole,
    StaffingStatus,
    ViolationCategory,
)
from exam_engine.domain.state import ScheduleState
from exam_engine.invigilation.eligibility import InvigilatorEligibilityPolicy
from exam_engine.invigilation.workload import WorkloadTracker


def _free_legal_seats_in_existing_hall(
    cand: CandidateState,
    sess: ExamSession,
    alloc: HallAllocation,
    hall: Hall,
    course_code: str,
    is_special_needs: bool,
) -> int:
    """Return number of legal free seats available for `course_code` in existing `alloc`."""
    if course_code == alloc.slot_a_course:
        cols = [c for c in range(1, hall.columns + 1) if c % 2 == 1]
    elif course_code == alloc.slot_b_course:
        cols = [c for c in range(1, hall.columns + 1) if c % 2 == 0]
    else:
        return 0

    free_hall_cap = hall.capacity - alloc.total_students
    current_course_cnt = alloc.course_student_counts.get(course_code, 0)
    free_col_cap = hall.rows * len(cols) - current_course_cnt
    free_total = min(free_hall_cap, free_col_cap)
    if free_total <= 0:
        return 0

    if not is_special_needs:
        return free_total

    if hall.floor != 0:
        return 0

    existing_sn_in_slot = sum(
        1
        for st in cand.seat_assignments.get(sess.session_id, ())
        if st.hall_id == hall.hall_id
        and st.course_code == course_code
        and st.is_special_needs
    )
    row1_cap = min(hall.capacity, len(cols))
    free_row1 = row1_cap - existing_sn_in_slot
    if free_row1 <= 0:
        return 0
    return min(free_total, free_row1)


def _pick_hall_for_late_student(
    cand: CandidateState,
    sess: ExamSession,
    course_code: str,
    is_special_needs: bool,
) -> tuple[HallAllocation | None, Hall | None, str | None]:
    """Select eligible hall hosting `course_code` (or compatible new hall) with most free seats.

    Returns `(existing_alloc_or_None, hall, slot_mode)` where `slot_mode` is
    `'EXISTING_A'`, `'EXISTING_B'`, `'OPEN_SLOT_B'`, or `'NEW_HALL_A'`.
    """
    reg = cand.registry
    s_id = sess.session_id
    allocs = cand.hall_allocations.get(s_id, ())

    # 1. Existing halls already hosting `course_code` sorted by (-free_legal_seats, hall_id)
    existing_candidates: list[tuple[int, str, HallAllocation, Hall, str]] = []
    for alloc in allocs:
        if course_code not in alloc.course_student_counts:
            continue
        hall = reg.halls[alloc.hall_id]
        free_seats = _free_legal_seats_in_existing_hall(
            cand, sess, alloc, hall, course_code, is_special_needs
        )
        if free_seats > 0:
            mode = "EXISTING_A" if alloc.slot_a_course == course_code else "EXISTING_B"
            existing_candidates.append((-free_seats, hall.hall_id, alloc, hall, mode))

    if existing_candidates:
        existing_candidates.sort(key=lambda item: (item[0], item[1]))
        _, _, alloc, hall, mode = existing_candidates[0]
        return alloc, hall, mode

    # 2. Compatible open hall Slot B (if course has >= 10 students or different dept)
    course = reg.courses[course_code]
    open_slot_b_candidates: list[tuple[int, str, HallAllocation, Hall]] = []
    occupied_ids = {a.hall_id for a in allocs}
    for alloc in allocs:
        if alloc.slot_b_course is not None:
            continue
        if alloc.duration_hours != course.duration_hours:
            continue
        hall = reg.halls[alloc.hall_id]
        if is_special_needs and hall.floor != 0:
            continue
        slot_a_dept = reg.courses[alloc.slot_a_course].department
        total_enrol = len(reg.enrolments_by_course.get(course_code, ()))
        if total_enrol < 10 and slot_a_dept == course.department:
            continue
        even_cols = [c for c in range(1, hall.columns + 1) if c % 2 == 0]
        free_b = min(hall.capacity - alloc.total_students, hall.rows * len(even_cols))
        if is_special_needs:
            free_b = min(free_b, min(hall.capacity, len(even_cols)))
        if free_b > 0:
            open_slot_b_candidates.append((-free_b, hall.hall_id, alloc, hall))

    if open_slot_b_candidates:
        open_slot_b_candidates.sort(key=lambda item: (item[0], item[1]))
        _, _, alloc, hall = open_slot_b_candidates[0]
        return alloc, hall, "OPEN_SLOT_B"

    # 3. Unused available hall (only for courses with >= 10 total students)
    total_enrol = len(reg.enrolments_by_course.get(course_code, ()))
    if total_enrol >= 10:
        unused_candidates: list[tuple[int, str, Hall]] = []
        for h_id, hall in reg.halls.items():
            if h_id in occupied_ids or (s_id, h_id) in cand.closed_hall_sessions:
                continue
            if is_special_needs and hall.floor != 0:
                continue
            free_a = hall.odd_col_capacity
            if is_special_needs:
                free_a = min(free_a, (hall.columns + 1) // 2)
            if free_a > 0:
                unused_candidates.append((-free_a, h_id, hall))
        if unused_candidates:
            unused_candidates.sort(key=lambda item: (item[0], item[1]))
            _, _, hall = unused_candidates[0]
            return None, hall, "NEW_HALL_A"

    return None, None, None


def _reseat_single_course_in_hall(
    cand: CandidateState,
    sess: ExamSession,
    existing_alloc: HallAllocation | None,
    hall: Hall,
    slot_mode: str,
    course_code: str,
    new_student: Student,
) -> HallAllocation:
    """Re-seat ONLY `course_code`'s column set in `hall` without disturbing other halls/slots."""
    reg = cand.registry
    s_id = sess.session_id
    current_seats = list(cand.seat_assignments.get(s_id, ()))

    # Collect existing students for (hall, course_code) + new_student
    other_seats = [
        st
        for st in current_seats
        if not (st.hall_id == hall.hall_id and st.course_code == course_code)
    ]
    hall_course_student_ids = [
        st.register_number
        for st in current_seats
        if st.hall_id == hall.hall_id and st.course_code == course_code
    ]
    hall_course_student_ids.append(new_student.register_number)
    students_in_slot = sorted(
        (reg.students[rid] for rid in hall_course_student_ids),
        key=lambda s: s.register_number,
    )

    sn_q = {course_code: deque(s for s in students_in_slot if s.special_needs)}
    reg_q = {course_code: deque(s for s in students_in_slot if not s.special_needs)}

    if slot_mode in {"EXISTING_A", "NEW_HALL_A"}:
        cols = [c for c in range(1, hall.columns + 1) if c % 2 == 1]
    else:
        cols = [c for c in range(1, hall.columns + 1) if c % 2 == 0]

    new_course_seats = fill_column_set(
        sess,
        hall,
        course_code,
        len(students_in_slot),
        cols,
        sn_q,
        reg_q,
    )
    updated_session_seats = sorted(
        other_seats + new_course_seats,
        key=lambda st: (st.hall_id, st.row, st.column),
    )
    cand.seat_assignments[s_id] = tuple(updated_session_seats)

    # Update HallAllocation record for `hall`
    hall_seats_all = [st for st in updated_session_seats if st.hall_id == hall.hall_id]
    duration = (
        existing_alloc.duration_hours
        if existing_alloc is not None
        else reg.courses[course_code].duration_hours
    )
    has_sn, eff_win = compute_hall_effective_window(sess, duration, hall_seats_all)

    if existing_alloc is None:
        updated_alloc = HallAllocation(
            session_id=s_id,
            hall_id=hall.hall_id,
            building_code=hall.building_code,
            duration_hours=duration,
            slot_a_course=course_code,
            slot_b_course=None,
            course_student_counts={course_code: len(students_in_slot)},
            has_special_needs=has_sn,
            effective_window=eff_win,
        )
    else:
        counts = dict(existing_alloc.course_student_counts)
        counts[course_code] = len(students_in_slot)
        slot_b = (
            course_code
            if slot_mode == "OPEN_SLOT_B"
            else existing_alloc.slot_b_course
        )
        updated_alloc = HallAllocation(
            session_id=s_id,
            hall_id=hall.hall_id,
            building_code=hall.building_code,
            duration_hours=duration,
            slot_a_course=existing_alloc.slot_a_course,
            slot_b_course=slot_b,
            course_student_counts=counts,
            has_special_needs=has_sn,
            effective_window=eff_win,
        )

    other_allocs = [
        a for a in cand.hall_allocations.get(s_id, ()) if a.hall_id != hall.hall_id
    ]
    cand.hall_allocations[s_id] = tuple(
        sorted(other_allocs + [updated_alloc], key=lambda a: a.hall_id)
    )
    return updated_alloc


def _update_delta_invigilation(
    cand: CandidateState,
    sess: ExamSession,
    updated_alloc: HallAllocation,
    *,
    source_command_id: str,
    preserve_existing_staff: bool = True,
) -> None:
    """Apply minimal delta invigilation for `updated_alloc` (AS-029, TC-094, TC-095)."""
    reg = cand.registry
    s_id = sess.session_id
    bldg = updated_alloc.building_code
    hall_id = updated_alloc.hall_id
    elig_policy = InvigilatorEligibilityPolicy()

    existing_session_invigs = list(cand.invigilation_assignments.get(s_id, ()))

    # Keep all assignments NOT belonging to `hall_id` or `bldg`'s chief
    preserved_other: list[InvigilationAssignment] = []
    old_hall_slots: dict[int, InvigilationAssignment] = {}
    old_chief: InvigilationAssignment | None = None

    for iv in existing_session_invigs:
        if iv.role is InvigilationRole.HALL_INVIGILATOR and iv.hall_id == hall_id:
            old_hall_slots[iv.slot_index] = iv
        elif iv.role is InvigilationRole.BUILDING_CHIEF and iv.building_code == bldg:
            old_chief = iv
        else:
            preserved_other.append(iv)

    # Clear old shortage violations for this hall / building chief in `s_id`
    cand.active_violations = [
        v
        for v in cand.active_violations
        if not (
            v.session_id == s_id
            and v.category is ViolationCategory.RESOURCE_SHORTAGE
            and v.entity_ids in {(hall_id,), (bldg,)}
        )
    ]

    # Build workload tracker from all OTHER sessions + all unaffected slots in `s_id`
    temp_cand_dict = dict(cand.invigilation_assignments)
    temp_cand_dict[s_id] = tuple(preserved_other)
    temp_state = ScheduleState.create(
        state_version=0,
        registry=reg,
        closed_hall_sessions=frozenset(cand.closed_hall_sessions),
        exam_assignments=cand.exam_assignments,
        session_courses=cand.session_courses,
        hall_allocations=cand.hall_allocations,
        seat_assignments=cand.seat_assignments,
        invigilation_assignments=temp_cand_dict,
    )
    workload = WorkloadTracker.from_fixed_sessions(temp_state, exclude=frozenset())
    used_in_session: set[str] = {
        iv.invigilator_id
        for iv in preserved_other
        if iv.status is StaffingStatus.ASSIGNED and iv.invigilator_id is not None
    }

    # 1. Hall invigilators for updated_alloc: preserve valid existing slots first (TC-094),
    #    swap if +20m caused external overlap (TC-095), and add if ceil(n/30) grew.
    new_hall_assignments: list[InvigilationAssignment] = []
    req = updated_alloc.required_invigilators

    # First keep any existing valid hall invigilators so they remain in `used_in_session`
    kept_slots: dict[int, InvigilationAssignment] = {}
    if preserve_existing_staff:
        for slot_idx in range(1, req + 1):
            prev_iv = old_hall_slots.get(slot_idx)
            if (
                prev_iv is not None
                and prev_iv.status is StaffingStatus.ASSIGNED
                and prev_iv.invigilator_id is not None
            ):
                inv = reg.invigilators[prev_iv.invigilator_id]
                if elig_policy.is_eligible_for_hall(
                    inv, sess, updated_alloc, used_in_session, workload, reg
                ):
                    used_in_session.add(inv.invigilator_id)
                    workload.record(inv.invigilator_id, sess)
                    kept_slots[slot_idx] = InvigilationAssignment(
                        assignment_id=f"{s_id}:HALL:{hall_id}:{slot_idx}",
                        session_id=s_id,
                        role=InvigilationRole.HALL_INVIGILATOR,
                        building_code=bldg,
                        hall_id=hall_id,
                        slot_index=slot_idx,
                        status=StaffingStatus.ASSIGNED,
                        invigilator_id=inv.invigilator_id,
                        duty_window=updated_alloc.effective_window,
                    )

    for slot_idx in range(1, req + 1):
        if slot_idx in kept_slots:
            new_hall_assignments.append(kept_slots[slot_idx])
            continue

        assign_id = f"{s_id}:HALL:{hall_id}:{slot_idx}"
        pool = [
            reg.invigilators[inv_id]
            for inv_id in sorted(reg.invigilators)
            if elig_policy.is_eligible_for_hall(
                reg.invigilators[inv_id],
                sess,
                updated_alloc,
                used_in_session,
                workload,
                reg,
            )
        ]
        if pool:
            pool.sort(
                key=lambda v: (
                    workload.total_assigned(v.invigilator_id),
                    v.department,
                    v.invigilator_id,
                )
            )
            chosen = pool[0]
            used_in_session.add(chosen.invigilator_id)
            workload.record(chosen.invigilator_id, sess)
            new_hall_assignments.append(
                InvigilationAssignment(
                    assignment_id=assign_id,
                    session_id=s_id,
                    role=InvigilationRole.HALL_INVIGILATOR,
                    building_code=bldg,
                    hall_id=hall_id,
                    slot_index=slot_idx,
                    status=StaffingStatus.ASSIGNED,
                    invigilator_id=chosen.invigilator_id,
                    duty_window=updated_alloc.effective_window,
                )
            )
        else:
            new_hall_assignments.append(
                InvigilationAssignment(
                    assignment_id=assign_id,
                    session_id=s_id,
                    role=InvigilationRole.HALL_INVIGILATOR,
                    building_code=bldg,
                    hall_id=hall_id,
                    slot_index=slot_idx,
                    status=StaffingStatus.UNSTAFFED,
                    invigilator_id=None,
                    duty_window=updated_alloc.effective_window,
                )
            )
            cand.active_violations.append(
                Violation(
                    category=ViolationCategory.RESOURCE_SHORTAGE,
                    code="HALL_UNSTAFFED",
                    rule_id="BR-08",
                    session_id=s_id,
                    entity_ids=(hall_id,),
                    message=(
                        f"Eligible invigilator pool exhausted for slot {slot_idx} "
                        f"of hall {hall_id} in {s_id}."
                    ),
                    source_command_id=source_command_id,
                )
            )

    # 2. Building Chief for `bldg` in `s_id`
    bldg_halls = [
        a for a in cand.hall_allocations.get(s_id, ()) if a.building_code == bldg
    ]
    bldg_win = TimeInterval(
        start_minutes=min(a.effective_window.start_minutes for a in bldg_halls),
        end_minutes=max(a.effective_window.end_minutes for a in bldg_halls),
    )
    chief_assign_id = f"{s_id}:CHIEF:{bldg}:1"
    chief_assignment: InvigilationAssignment | None = None

    if (
        preserve_existing_staff
        and old_chief is not None
        and old_chief.status is StaffingStatus.ASSIGNED
        and old_chief.invigilator_id is not None
    ):
        prev_chief_inv = reg.invigilators[old_chief.invigilator_id]
        if elig_policy.is_eligible_for_chief(
            prev_chief_inv, sess, bldg_win, used_in_session, workload
        ):
            used_in_session.add(prev_chief_inv.invigilator_id)
            workload.record(prev_chief_inv.invigilator_id, sess)
            chief_assignment = InvigilationAssignment(
                assignment_id=chief_assign_id,
                session_id=s_id,
                role=InvigilationRole.BUILDING_CHIEF,
                building_code=bldg,
                hall_id=None,
                slot_index=1,
                status=StaffingStatus.ASSIGNED,
                invigilator_id=prev_chief_inv.invigilator_id,
                duty_window=bldg_win,
            )

    if chief_assignment is None:
        chief_pool = [
            reg.invigilators[inv_id]
            for inv_id in sorted(reg.invigilators)
            if elig_policy.is_eligible_for_chief(
                reg.invigilators[inv_id], sess, bldg_win, used_in_session, workload
            )
        ]
        if chief_pool:
            chief_pool.sort(
                key=lambda v: (
                    workload.total_assigned(v.invigilator_id),
                    v.department,
                    v.invigilator_id,
                )
            )
            chosen_chief = chief_pool[0]
            used_in_session.add(chosen_chief.invigilator_id)
            workload.record(chosen_chief.invigilator_id, sess)
            chief_assignment = InvigilationAssignment(
                assignment_id=chief_assign_id,
                session_id=s_id,
                role=InvigilationRole.BUILDING_CHIEF,
                building_code=bldg,
                hall_id=None,
                slot_index=1,
                status=StaffingStatus.ASSIGNED,
                invigilator_id=chosen_chief.invigilator_id,
                duty_window=bldg_win,
            )
        else:
            chief_assignment = InvigilationAssignment(
                assignment_id=chief_assign_id,
                session_id=s_id,
                role=InvigilationRole.BUILDING_CHIEF,
                building_code=bldg,
                hall_id=None,
                slot_index=1,
                status=StaffingStatus.UNSTAFFED,
                invigilator_id=None,
                duty_window=bldg_win,
            )
            cand.active_violations.append(
                Violation(
                    category=ViolationCategory.RESOURCE_SHORTAGE,
                    code="BUILDING_CHIEF_UNSTAFFED",
                    rule_id="BR-08",
                    session_id=s_id,
                    entity_ids=(bldg,),
                    message=(
                        f"Eligible invigilator pool exhausted for BUILDING_CHIEF "
                        f"of building {bldg} in {s_id}."
                    ),
                    source_command_id=source_command_id,
                )
            )

    combined = sorted(
        preserved_other + new_hall_assignments + [chief_assignment],
        key=lambda iv: (
            iv.building_code,
            iv.role.report_order,
            iv.hall_id or "",
            iv.slot_index,
        ),
    )
    cand.invigilation_assignments[s_id] = tuple(combined)


def register_late_student(
    cmd: ChangeCommand,
    state: ScheduleState,
    state_manager: StateSnapshotManager | None = None,
    policy: ChangePolicy | None = None,
) -> tuple[ScheduleState, ChangeResult]:
    """Atomically add a late student/enrolments, seat minimally, and delta-staff (ALG-17, BR-11)."""
    mgr = state_manager or StateSnapshotManager()
    active_policy = policy or ChangePolicy()

    if cmd.change_type is not ChangeType.ADD_LATE_REGISTRANT or not cmd.late_enrolments:
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_INVALID_COMMAND,
            "Invalid ADD_LATE_REGISTRANT command payload.",
        )

    reg = state.registry
    # Resolve target student & register_number
    stu_payload = cmd.student_payload
    enrol_reg_nos = {e.register_number for e in cmd.late_enrolments if e.register_number}
    if stu_payload is not None:
        reg_no = stu_payload.register_number
        if enrol_reg_nos and enrol_reg_nos != {reg_no}:
            return mgr.rollback(
                state,
                cmd,
                ChangeStatus.REJECTED_INVALID_COMMAND,
                "Mismatched register_number across late_enrolments.",
            )
        target_student = Student(
            register_number=stu_payload.register_number,
            programme=stu_payload.programme,
            semester=stu_payload.semester,
            special_needs=stu_payload.special_needs,
            backlog_consent=stu_payload.backlog_consent,
            is_late_registrant=True,
        )
    else:
        if len(enrol_reg_nos) != 1:
            return mgr.rollback(
                state,
                cmd,
                ChangeStatus.REJECTED_INVALID_COMMAND,
                "Missing student_payload and unique register_number.",
            )
        reg_no = next(iter(enrol_reg_nos))
        if reg_no not in reg.students:
            return mgr.rollback(
                state,
                cmd,
                ChangeStatus.REJECTED_INVALID_COMMAND,
                f"Unknown student '{reg_no}' with no student_payload provided.",
            )
        target_student = reg.students[reg_no]

    # Validate courses exist, are scheduled, and no duplicate enrolments exist
    existing_courses_for_stu = {
        e.course_code for e in reg.enrolments_by_student.get(reg_no, ())
    }
    seen_new_courses: set[str] = set()
    normalized_enrols: list[Enrolment] = []
    for raw_e in cmd.late_enrolments:
        c_code = raw_e.course_code
        if c_code not in reg.courses:
            return mgr.rollback(
                state,
                cmd,
                ChangeStatus.REJECTED_INVALID_COMMAND,
                f"Unknown course_code '{c_code}' in late registration.",
            )
        if c_code not in state.exam_assignments:
            return mgr.rollback(
                state,
                cmd,
                ChangeStatus.REJECTED_INVALID_COMMAND,
                f"Course '{c_code}' is not scheduled; cannot accept late registration.",
            )
        if c_code in seen_new_courses or c_code in existing_courses_for_stu:
            return mgr.rollback(
                state,
                cmd,
                ChangeStatus.REJECTED_INVALID_COMMAND,
                f"Duplicate registration: student '{reg_no}' already enrolled in '{c_code}'.",
            )
        seen_new_courses.add(c_code)
        normalized_enrols.append(
            Enrolment(
                register_number=reg_no,
                course_code=c_code,
                is_backlog=raw_e.is_backlog or reg.courses[c_code].is_supplementary,
            )
        )

    cand, pre_digests = mgr.begin_candidate(state)
    cand.registry = cand.registry.with_late_registrant(
        target_student, tuple(normalized_enrols)
    )
    updated_reg = cand.registry

    # 1. Atomic BR-01 clash check across ALL student enrolments (existing U new)
    all_stu_enrols = [
        e
        for e in updated_reg.enrolments_by_student.get(reg_no, ())
        if e.course_code in cand.exam_assignments
    ]
    n_enrols = len(all_stu_enrols)
    for i in range(n_enrols):
        e1 = all_stu_enrols[i]
        s1 = updated_reg.sessions_by_id[cand.exam_assignments[e1.course_code].session_id]
        for j in range(i + 1, n_enrols):
            e2 = all_stu_enrols[j]
            s2 = updated_reg.sessions_by_id[cand.exam_assignments[e2.course_code].session_id]
            same_day_clash = (s1.exam_date == s2.exam_date) and not (
                target_student.backlog_consent and (e1.is_backlog or e2.is_backlog)
            )
            if s1.session_id == s2.session_id or same_day_clash:
                pair = tuple(sorted((e1.course_code, e2.course_code)))
                return mgr.rollback(
                    state,
                    cmd,
                    ChangeStatus.REJECTED_CLASH,
                    f"Late registration for {reg_no} causes clash between {pair[0]} and {pair[1]}.",
                    conflicting_courses=pair,
                )

    # 2. Check 90% session capacity, pick hall with most free legal seats, re-seat & delta-staff
    affected: set[str] = set()
    for enrol in sorted(normalized_enrols, key=lambda e: e.course_code):
        c_code = enrol.course_code
        s_id = cand.exam_assignments[c_code].session_id
        sess = updated_reg.sessions_by_id[s_id]

        avail_halls = [
            h
            for h in updated_reg.halls.values()
            if (s_id, h.hall_id) not in cand.closed_hall_sessions
        ]
        cap_90 = (90 * sum(h.capacity for h in avail_halls)) // 100
        total_stu_in_sess = sum(
            len(updated_reg.enrolments_by_course.get(c, ()))
            for c in cand.session_courses.get(s_id, ())
        )
        if total_stu_in_sess > cap_90:
            return mgr.rollback(
                state,
                cmd,
                ChangeStatus.REJECTED_SESSION_CAPACITY,
                f"Session {s_id} 90% capacity ceiling ({cap_90}) exceeded by late registration.",
            )

        existing_alloc, chosen_hall, slot_mode = _pick_hall_for_late_student(
            cand, sess, c_code, target_student.special_needs
        )
        if chosen_hall is None or slot_mode is None:
            fail_status = (
                ChangeStatus.REJECTED_ACCESSIBILITY_CAPACITY
                if target_student.special_needs
                else ChangeStatus.REJECTED_HALL_CAPACITY
            )
            return mgr.rollback(
                state,
                cmd,
                fail_status,
                f"No eligible hall seat available for {c_code} in {s_id}.",
            )

        affected.add(s_id)
        updated_alloc = _reseat_single_course_in_hall(
            cand,
            sess,
            existing_alloc,
            chosen_hall,
            slot_mode,
            c_code,
            target_student,
        )
        _update_delta_invigilation(
            cand,
            sess,
            updated_alloc,
            source_command_id=cmd.command_id,
            preserve_existing_staff=active_policy.preserve_existing_valid_staff,
        )

    return mgr.validate_and_commit(
        state,
        cand,
        cmd,
        affected,
        pre_digests,
        failure_status=ChangeStatus.REJECTED_HALL_CAPACITY,
        reason=f"Registered late student {reg_no} for {sorted(seen_new_courses)}.",
        enforce_strict_digests=active_policy.strict_hash_verification,
    )
