"""ALG-18: Independent Schedule Validator (zero imports from constructive packages).

Independently audits BR-01..BR-12 directly from ScheduleState and raw ProblemRegistry
data without sharing helper code with scheduling/, allocation/, invigilation/, or changes/.
"""

from __future__ import annotations

from dataclasses import dataclass

from exam_engine.domain.entities import (
    HallAllocation,
    SeatAssignment,
    TimeInterval,
)
from exam_engine.domain.enums import (
    InvigilationRole,
    SessionSlot,
    StaffingStatus,
)
from exam_engine.domain.state import ScheduleState


class ScheduleIntegrityError(RuntimeError):
    """Raised when IndependentScheduleValidator detects a hard-invariant violation."""

    def __init__(self, errors: tuple[AuditError, ...]) -> None:
        self.errors = errors
        summary = "; ".join(f"[{e.code}] {e.message}" for e in errors[:5])
        super().__init__(f"Schedule integrity audit failed ({len(errors)} errors): {summary}")


@dataclass(frozen=True, slots=True)
class AuditError:
    """Single hard-constraint or audit-consistency failure detected by ALG-18."""

    code: str
    rule_id: str
    message: str
    session_id: str | None = None
    entity_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """Result returned by validate_schedule_independently."""

    is_hard_valid: bool
    errors: tuple[AuditError, ...] = ()

    def first_error(self) -> str:
        """Return diagnostic message of the first error, if any."""
        return self.errors[0].message if self.errors else ""


def _audit_state_structure(state: ScheduleState, errs: list[AuditError]) -> None:
    """Verify structural invariants between exam_assignments, session_courses, and closures."""
    reg = state.registry
    expected_sc: dict[str, list[str]] = {s.session_id: [] for s in reg.sessions}

    for c_code, assign in sorted(state.exam_assignments.items()):
        if c_code != assign.course_code:
            errs.append(
                AuditError(
                    code="AUDIT_ERR_ASSIGNMENT_KEY_MISMATCH",
                    rule_id="CN-10",
                    message=f"Key {c_code} != ExamAssignment.course_code {assign.course_code}.",
                    entity_ids=(c_code,),
                )
            )
        if c_code not in reg.courses:
            errs.append(
                AuditError(
                    code="AUDIT_ERR_UNKNOWN_COURSE",
                    rule_id="CN-01",
                    message=f"Assigned course {c_code} missing from ProblemRegistry.",
                    entity_ids=(c_code,),
                )
            )
        if assign.session_id not in reg.sessions_by_id:
            errs.append(
                AuditError(
                    code="AUDIT_ERR_UNKNOWN_SESSION",
                    rule_id="FR-02",
                    message=f"Course {c_code} assigned to unknown session {assign.session_id}.",
                    session_id=assign.session_id,
                    entity_ids=(c_code,),
                )
            )
        else:
            expected_sc[assign.session_id].append(c_code)

    for s_id, expected_courses in sorted(expected_sc.items()):
        actual_courses = sorted(state.session_courses.get(s_id, ()))
        if sorted(expected_courses) != actual_courses:
            errs.append(
                AuditError(
                    code="AUDIT_ERR_SESSION_COURSES_DESYNC",
                    rule_id="FR-05",
                    message=(
                        f"session_courses[{s_id}]={actual_courses} does not match "
                        f"exam_assignments projection {sorted(expected_courses)}."
                    ),
                    session_id=s_id,
                )
            )

    for s_id, allocs in sorted(state.hall_allocations.items()):
        for alloc in allocs:
            if (s_id, alloc.hall_id) in state.closed_hall_sessions:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR10_CLOSED_HALL_OCCUPIED",
                        rule_id="BR-10",
                        message=f"Closed hall {alloc.hall_id} is occupied in {s_id}.",
                        session_id=s_id,
                        entity_ids=(alloc.hall_id,),
                    )
                )


def _audit_student_clashes_br01(state: ScheduleState, errs: list[AuditError]) -> None:
    """Independently check BR-01 same-session and same-day clashes from raw enrolments."""
    reg = state.registry
    for stu_id in sorted(reg.enrolments_by_student):
        stu = reg.students.get(stu_id)
        enrols = [
            e
            for e in reg.enrolments_by_student[stu_id]
            if e.course_code in state.exam_assignments
        ]
        n = len(enrols)
        for i in range(n):
            e1 = enrols[i]
            s1 = reg.sessions_by_id[state.exam_assignments[e1.course_code].session_id]
            for j in range(i + 1, n):
                e2 = enrols[j]
                s2 = reg.sessions_by_id[state.exam_assignments[e2.course_code].session_id]
                if s1.session_id == s2.session_id:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR01_SAME_SESSION_CLASH",
                            rule_id="BR-01",
                            message=(
                                f"Student {stu_id} has same-session clash in {s1.session_id}: "
                                f"{e1.course_code} & {e2.course_code}."
                            ),
                            session_id=s1.session_id,
                            entity_ids=(stu_id, e1.course_code, e2.course_code),
                        )
                    )
                elif s1.exam_date == s2.exam_date:
                    consent_ok = (
                        stu is not None
                        and stu.backlog_consent
                        and (e1.is_backlog or e2.is_backlog)
                    )
                    if not consent_ok:
                        errs.append(
                            AuditError(
                                code="AUDIT_ERR_BR01_SAME_DAY_CLASH",
                                rule_id="BR-01",
                                message=(
                                    f"Student {stu_id} has unconsented same-day clash on "
                                    f"{s1.exam_date}: {e1.course_code} & {e2.course_code}."
                                ),
                                session_id=s1.session_id,
                                entity_ids=(stu_id, e1.course_code, e2.course_code),
                            )
                        )


def _audit_core_gaps_br02_br03(state: ScheduleState, errs: list[AuditError]) -> None:
    """Verify BR-02 core gaps match used_gap_soft_fallback and CORE_GAP_SOFT_VIOLATION."""
    reg = state.registry
    cohorts: dict[str, set[tuple[str, int]]] = {c: set() for c in reg.courses}
    for enrol in reg.enrolments:
        if not enrol.is_backlog:
            stu = reg.students.get(enrol.register_number)
            if stu is not None:
                cohorts.setdefault(enrol.course_code, set()).add(
                    (stu.programme, stu.semester)
                )
    for c_code, course in reg.courses.items():
        if not cohorts.get(c_code):
            cohorts[c_code] = {(course.department, course.semester)}

    scheduled_core = sorted(
        c
        for c in state.exam_assignments
        if c in reg.courses and reg.courses[c].credits >= 4
    )
    for i, c1 in enumerate(scheduled_core):
        a1 = state.exam_assignments[c1]
        d1 = reg.sessions_by_id[a1.session_id].exam_date
        for c2 in scheduled_core[i + 1 :]:
            if not (cohorts[c1] & cohorts[c2]):
                continue
            a2 = state.exam_assignments[c2]
            d2 = reg.sessions_by_id[a2.session_id].exam_date
            if abs((d1 - d2).days) < 2 and not (
                a1.used_gap_soft_fallback or a2.used_gap_soft_fallback
            ):
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR02_UNFLAGGED_CORE_GAP",
                        rule_id="BR-02",
                        message=(
                            f"Core courses {c1} ({d1}) and {c2} ({d2}) share cohort "
                            "with <2 day gap without soft-fallback flag."
                        ),
                        entity_ids=(c1, c2),
                    )
                )

    soft_viol_keys = {
        (v.session_id, v.entity_ids[0])
        for v in state.active_violations
        if v.code == "CORE_GAP_SOFT_VIOLATION" and v.entity_ids
    }
    for c_code, assign in sorted(state.exam_assignments.items()):
        if assign.used_gap_soft_fallback and (assign.session_id, c_code) not in soft_viol_keys:
            errs.append(
                AuditError(
                    code="AUDIT_ERR_BR02_MISSING_SOFT_VIOLATION",
                    rule_id="BR-02",
                    message=(
                        f"Course {c_code} has used_gap_soft_fallback=True in "
                        f"{assign.session_id} without matching CORE_GAP_SOFT_VIOLATION."
                    ),
                    session_id=assign.session_id,
                    entity_ids=(c_code,),
                )
            )


def _audit_session_cap_and_durations_br04(
    state: ScheduleState, errs: list[AuditError]
) -> None:
    """Verify BR-04 90% aggregate session cap, hall capacities, and duration purity."""
    reg = state.registry
    for sess in reg.sessions:
        s_id = sess.session_id
        c_codes = state.session_courses.get(s_id, ())
        total_stu = sum(len(reg.enrolments_by_course.get(c, ())) for c in c_codes)
        if total_stu > 0:
            avail_halls = [
                h
                for h in reg.halls.values()
                if (s_id, h.hall_id) not in state.closed_hall_sessions
            ]
            cap_90 = (90 * sum(h.capacity for h in avail_halls)) // 100
            if total_stu > cap_90:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR04_SESSION_90_CAP",
                        rule_id="BR-04",
                        message=(
                            f"Session {s_id} has {total_stu} students exceeding 90% cap {cap_90}."
                        ),
                        session_id=s_id,
                    )
                )

        for alloc in state.hall_allocations.get(s_id, ()):
            hall = reg.halls.get(alloc.hall_id)
            if hall is None:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_UNKNOWN_HALL",
                        rule_id="CN-04",
                        message=f"Unknown hall {alloc.hall_id} in session {s_id}.",
                        session_id=s_id,
                        entity_ids=(alloc.hall_id,),
                    )
                )
                continue
            if alloc.total_students > hall.capacity:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR04_HALL_CAPACITY",
                        rule_id="BR-04",
                        message=(
                            f"Hall {alloc.hall_id} in {s_id} holds {alloc.total_students} "
                            f"> capacity {hall.capacity}."
                        ),
                        session_id=s_id,
                        entity_ids=(alloc.hall_id,),
                    )
                )
            for c_code in alloc.course_student_counts:
                course = reg.courses.get(c_code)
                if course is not None and course.duration_hours != alloc.duration_hours:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR04_DURATION_MISMATCH",
                            rule_id="BR-04",
                            message=(
                                f"Course {c_code} ({course.duration_hours}h) placed in "
                                f"hall {alloc.hall_id} with duration {alloc.duration_hours}h."
                            ),
                            session_id=s_id,
                            entity_ids=(alloc.hall_id, c_code),
                        )
                    )


def _audit_hall_packing_and_seating_br05_br06(
    state: ScheduleState, errs: list[AuditError]
) -> None:
    """Verify BR-05 alternate columns / <10 cross-dept merges and BR-06 accessibility."""
    reg = state.registry
    for sess in reg.sessions:
        s_id = sess.session_id
        allocs: tuple[HallAllocation, ...] = state.hall_allocations.get(s_id, ())
        seats: tuple[SeatAssignment, ...] = state.seat_assignments.get(s_id, ())

        alloc_by_hall = {a.hall_id: a for a in allocs}
        seats_by_hall: dict[str, list[SeatAssignment]] = {}
        seen_students: set[str] = set()
        seen_coords: set[tuple[str, int, int]] = set()
        seated_counts_by_course: dict[str, int] = {}

        # Audit merges and hall allocation integrity
        alloc_counts_by_course: dict[str, int] = {}
        for alloc in allocs:
            if not (1 <= len(alloc.course_student_counts) <= 2):
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR05_MAX_TWO_COURSES",
                        rule_id="BR-05",
                        message=f"Hall {alloc.hall_id} in {s_id} has {len(alloc.course_student_counts)} courses.",
                        session_id=s_id,
                        entity_ids=(alloc.hall_id,),
                    )
                )
            if alloc.slot_b_course is not None and alloc.slot_a_course == alloc.slot_b_course:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR05_DUPLICATE_SLOT_COURSE",
                        rule_id="BR-05",
                        message=f"Hall {alloc.hall_id} in {s_id} has same course in Slot A & B.",
                        session_id=s_id,
                        entity_ids=(alloc.hall_id, alloc.slot_a_course),
                    )
                )
            for c_code, cnt in alloc.course_student_counts.items():
                alloc_counts_by_course[c_code] = alloc_counts_by_course.get(c_code, 0) + cnt
                total_enrol = len(reg.enrolments_by_course.get(c_code, ()))
                if 1 <= total_enrol < 10:
                    if alloc.slot_b_course is None:
                        errs.append(
                            AuditError(
                                code="AUDIT_ERR_BR05_UNMERGED_SMALL_COURSE",
                                rule_id="BR-05",
                                message=(
                                    f"Small course {c_code} ({total_enrol} stu) placed alone "
                                    f"in hall {alloc.hall_id} ({s_id})."
                                ),
                                session_id=s_id,
                                entity_ids=(alloc.hall_id, c_code),
                            )
                        )
                    else:
                        dept_a = reg.courses[alloc.slot_a_course].department
                        dept_b = reg.courses[alloc.slot_b_course].department
                        if dept_a == dept_b:
                            errs.append(
                                AuditError(
                                    code="AUDIT_ERR_BR05_SAME_DEPT_SMALL_MERGE",
                                    rule_id="BR-05",
                                    message=(
                                        f"Small course {c_code} merged with same department "
                                        f"{dept_a} in {alloc.hall_id} ({s_id})."
                                    ),
                                    session_id=s_id,
                                    entity_ids=(alloc.hall_id, c_code),
                                )
                            )

        # Audit individual SeatAssignments
        for seat in seats:
            if seat.register_number in seen_students:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_DUPLICATE_SEAT_STUDENT",
                        rule_id="BR-05",
                        message=f"Student {seat.register_number} seated multiple times in {s_id}.",
                        session_id=s_id,
                        entity_ids=(seat.register_number,),
                    )
                )
            seen_students.add(seat.register_number)

            coord = (seat.hall_id, seat.row, seat.column)
            if coord in seen_coords:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_DUPLICATE_SEAT_COORD",
                        rule_id="BR-05",
                        message=f"Duplicate seat {coord} in {s_id}.",
                        session_id=s_id,
                        entity_ids=(seat.hall_id,),
                    )
                )
            seen_coords.add(coord)
            seats_by_hall.setdefault(seat.hall_id, []).append(seat)
            seated_counts_by_course[seat.course_code] = (
                seated_counts_by_course.get(seat.course_code, 0) + 1
            )

            hall = reg.halls.get(seat.hall_id)
            alloc = alloc_by_hall.get(seat.hall_id)
            if hall is None or alloc is None:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_SEAT_WITHOUT_ALLOC",
                        rule_id="BR-05",
                        message=f"Seat in {seat.hall_id} ({s_id}) lacks HallAllocation.",
                        session_id=s_id,
                        entity_ids=(seat.hall_id,),
                    )
                )
                continue

            if not (1 <= seat.row <= hall.rows and 1 <= seat.column <= hall.columns):
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_SEAT_OUT_OF_BOUNDS",
                        rule_id="BR-06",
                        message=f"Seat {seat.seat_label} out of bounds for {hall.hall_id}.",
                        session_id=s_id,
                        entity_ids=(hall.hall_id, seat.register_number),
                    )
                )

            if seat.course_code == alloc.slot_a_course and seat.column % 2 != 1:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR05_COLUMN_PARITY",
                        rule_id="BR-05",
                        message=f"Slot A course {seat.course_code} placed in even col {seat.column}.",
                        session_id=s_id,
                        entity_ids=(hall.hall_id, seat.course_code),
                    )
                )
            elif seat.course_code == alloc.slot_b_course and seat.column % 2 != 0:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR05_COLUMN_PARITY",
                        rule_id="BR-05",
                        message=f"Slot B course {seat.course_code} placed in odd col {seat.column}.",
                        session_id=s_id,
                        entity_ids=(hall.hall_id, seat.course_code),
                    )
                )

            stu = reg.students.get(seat.register_number)
            stu_is_sn = seat.is_special_needs or (stu is not None and stu.special_needs)
            if stu_is_sn:
                if hall.floor != 0:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR06_SN_NOT_GROUND_FLOOR",
                            rule_id="BR-06",
                            message=(
                                f"Special-needs student {seat.register_number} seated on "
                                f"floor {hall.floor} in {hall.hall_id}."
                            ),
                            session_id=s_id,
                            entity_ids=(hall.hall_id, seat.register_number),
                        )
                    )
                if seat.row != 1:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR06_SN_NOT_ROW1",
                            rule_id="BR-06",
                            message=(
                                f"Special-needs student {seat.register_number} seated in "
                                f"row {seat.row} instead of row 1 in {hall.hall_id}."
                            ),
                            session_id=s_id,
                            entity_ids=(hall.hall_id, seat.register_number),
                        )
                    )

        # Adjacent column check per hall/row for same course (TC-103)
        for hall_id, h_seats in sorted(seats_by_hall.items()):
            coord_course = {(s.row, s.column): s.course_code for s in h_seats}
            for (r, c), course_code in sorted(coord_course.items()):
                if coord_course.get((r, c + 1)) == course_code:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_ADJACENT_COLUMN",
                            rule_id="BR-05",
                            message=(
                                f"Same course {course_code} seated in adjacent columns "
                                f"({r},{c}) and ({r},{c + 1}) in {hall_id} ({s_id})."
                            ),
                            session_id=s_id,
                            entity_ids=(hall_id, course_code),
                        )
                    )

            alloc = alloc_by_hall.get(hall_id)
            if alloc is not None:
                expected_sn = any(s.is_special_needs for s in h_seats)
                expected_end = (
                    sess.base_window.start_minutes
                    + alloc.duration_hours * 60
                    + (20 if expected_sn else 0)
                )
                expected_win = TimeInterval(sess.base_window.start_minutes, expected_end)
                if alloc.has_special_needs != expected_sn or alloc.effective_window != expected_win:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR06_EFFECTIVE_WINDOW",
                            rule_id="BR-06",
                            message=(
                                f"Hall {hall_id} in {s_id} effective_window/has_special_needs "
                                "inconsistent with seated students."
                            ),
                            session_id=s_id,
                            entity_ids=(hall_id,),
                        )
                    )

        # Verify every enrolled student of every course in session is seated exactly once
        for c_code in state.session_courses.get(s_id, ()):
            expected_n = len(reg.enrolments_by_course.get(c_code, ()))
            if alloc_counts_by_course.get(c_code, 0) != expected_n:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_ALLOC_COUNT_MISMATCH",
                        rule_id="BR-05",
                        message=(
                            f"Allocated count {alloc_counts_by_course.get(c_code, 0)} != "
                            f"enrolled {expected_n} for {c_code} in {s_id}."
                        ),
                        session_id=s_id,
                        entity_ids=(c_code,),
                    )
                )
            if seated_counts_by_course.get(c_code, 0) != expected_n:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_SEAT_COUNT_MISMATCH",
                        rule_id="BR-06",
                        message=(
                            f"Seated count {seated_counts_by_course.get(c_code, 0)} != "
                            f"enrolled {expected_n} for {c_code} in {s_id}."
                        ),
                        session_id=s_id,
                        entity_ids=(c_code,),
                    )
                )


def _audit_invigilation_br07_br08(state: ScheduleState, errs: list[AuditError]) -> None:
    """Verify BR-07 staffing formulas, dept ban, daily/weekly caps, and BR-08 audit logs."""
    reg = state.registry
    daily_load: dict[tuple[str, object], int] = {}
    weekly_load: dict[tuple[str, tuple[int, int]], int] = {}

    unstaffed_hall_viol_keys = {
        (v.session_id, v.entity_ids[0])
        for v in state.active_violations
        if v.code == "HALL_UNSTAFFED" and v.entity_ids
    }
    unstaffed_chief_viol_keys = {
        (v.session_id, v.entity_ids[0])
        for v in state.active_violations
        if v.code == "BUILDING_CHIEF_UNSTAFFED" and v.entity_ids
    }

    for sess in reg.sessions:
        s_id = sess.session_id
        allocs = state.hall_allocations.get(s_id, ())
        invigs = state.invigilation_assignments.get(s_id, ())
        alloc_by_hall = {a.hall_id: a for a in allocs}

        used_in_session: set[str] = set()
        hall_slots_count: dict[str, int] = {}
        chief_bldgs_count: dict[str, int] = {}

        for iv in invigs:
            if iv.role is InvigilationRole.HALL_INVIGILATOR:
                if iv.hall_id is not None:
                    hall_slots_count[iv.hall_id] = hall_slots_count.get(iv.hall_id, 0) + 1
            else:
                chief_bldgs_count[iv.building_code] = (
                    chief_bldgs_count.get(iv.building_code, 0) + 1
                )

            if iv.status is StaffingStatus.UNSTAFFED:
                if iv.invigilator_id is not None:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR08_UNSTAFFED_HAS_ID",
                            rule_id="BR-08",
                            message=f"UNSTAFFED slot {iv.assignment_id} still has invigilator_id.",
                            session_id=s_id,
                            entity_ids=(iv.assignment_id,),
                        )
                    )
                if iv.role is InvigilationRole.HALL_INVIGILATOR and (
                    s_id,
                    iv.hall_id or "",
                ) not in unstaffed_hall_viol_keys:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR08_MISSING_UNSTAFFED_VIOLATION",
                            rule_id="BR-08",
                            message=f"UNSTAFFED hall slot {iv.assignment_id} missing HALL_UNSTAFFED violation.",
                            session_id=s_id,
                            entity_ids=(iv.hall_id or "",),
                        )
                    )
                if iv.role is InvigilationRole.BUILDING_CHIEF and (
                    s_id,
                    iv.building_code,
                ) not in unstaffed_chief_viol_keys:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR08_MISSING_CHIEF_VIOLATION",
                            rule_id="BR-08",
                            message=(
                                f"UNSTAFFED chief slot {iv.assignment_id} missing "
                                "BUILDING_CHIEF_UNSTAFFED violation."
                            ),
                            session_id=s_id,
                            entity_ids=(iv.building_code,),
                        )
                    )
                continue

            if iv.invigilator_id is None:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR07_ASSIGNED_NO_ID",
                        rule_id="BR-07",
                        message=f"ASSIGNED slot {iv.assignment_id} has no invigilator_id.",
                        session_id=s_id,
                    )
                )
                continue

            if iv.invigilator_id in used_in_session:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR07_DUPLICATE_IN_SESSION",
                        rule_id="BR-07",
                        message=(
                            f"Invigilator {iv.invigilator_id} assigned multiple times in {s_id}."
                        ),
                        session_id=s_id,
                        entity_ids=(iv.invigilator_id,),
                    )
                )
            used_in_session.add(iv.invigilator_id)

            inv = reg.invigilators.get(iv.invigilator_id)
            if inv is None:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_UNKNOWN_INVIGILATOR",
                        rule_id="CN-05",
                        message=f"Unknown invigilator {iv.invigilator_id}.",
                        session_id=s_id,
                        entity_ids=(iv.invigilator_id,),
                    )
                )
                continue

            if sess.exam_date in inv.unavailable_dates:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR08_UNAVAILABLE_DATE",
                        rule_id="BR-08",
                        message=f"{inv.invigilator_id} assigned on unavailable date {sess.exam_date}.",
                        session_id=s_id,
                        entity_ids=(inv.invigilator_id,),
                    )
                )

            for duty_date, ext_win in inv.external_duties:
                if duty_date == sess.exam_date and iv.duty_window.overlaps(ext_win):
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR08_EXTERNAL_OVERLAP",
                            rule_id="BR-08",
                            message=(
                                f"{inv.invigilator_id} duty in {s_id} overlaps external duty."
                            ),
                            session_id=s_id,
                            entity_ids=(inv.invigilator_id,),
                        )
                    )

            if iv.role is InvigilationRole.HALL_INVIGILATOR and iv.hall_id in alloc_by_hall:
                alloc = alloc_by_hall[iv.hall_id]
                banned = {
                    reg.courses[c].department
                    for c in alloc.course_student_counts
                    if c in reg.courses
                }
                if inv.department in banned:
                    errs.append(
                        AuditError(
                            code="AUDIT_ERR_BR07_OWN_DEPT_INVIGILATOR",
                            rule_id="BR-07",
                            message=(
                                f"Invigilator {inv.invigilator_id} ({inv.department}) assigned "
                                f"to hall {iv.hall_id} hosting {sorted(banned)}."
                            ),
                            session_id=s_id,
                            entity_ids=(inv.invigilator_id, iv.hall_id),
                        )
                    )

            d_key = (inv.invigilator_id, sess.exam_date)
            daily_load[d_key] = daily_load.get(d_key, 0) + 1
            if daily_load[d_key] > 2:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR07_DAILY_CAP",
                        rule_id="BR-07",
                        message=f"{inv.invigilator_id} exceeds 2 duties on {sess.exam_date}.",
                        session_id=s_id,
                        entity_ids=(inv.invigilator_id,),
                    )
                )

            w_key = (inv.invigilator_id, sess.iso_week_key)
            weekly_load[w_key] = weekly_load.get(w_key, 0) + 1
            if weekly_load[w_key] > inv.max_weekly_sessions:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR07_WEEKLY_CAP",
                        rule_id="BR-07",
                        message=(
                            f"{inv.invigilator_id} exceeds max_weekly_sessions "
                            f"{inv.max_weekly_sessions} in week {sess.iso_week_key}."
                        ),
                        session_id=s_id,
                        entity_ids=(inv.invigilator_id,),
                    )
                )

        # Verify expected staffing counts match occupied halls and active buildings
        active_buildings = sorted({a.building_code for a in allocs})
        for alloc in allocs:
            expected_req = max(1, (alloc.total_students + 29) // 30)
            if hall_slots_count.get(alloc.hall_id, 0) != expected_req:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR07_HALL_SLOT_COUNT",
                        rule_id="BR-07",
                        message=(
                            f"Hall {alloc.hall_id} in {s_id} has "
                            f"{hall_slots_count.get(alloc.hall_id, 0)} slots, expected {expected_req}."
                        ),
                        session_id=s_id,
                        entity_ids=(alloc.hall_id,),
                    )
                )
        for bldg in active_buildings:
            if chief_bldgs_count.get(bldg, 0) != 1:
                errs.append(
                    AuditError(
                        code="AUDIT_ERR_BR07_CHIEF_COUNT",
                        rule_id="BR-07",
                        message=f"Building {bldg} in {s_id} has {chief_bldgs_count.get(bldg, 0)} chiefs.",
                        session_id=s_id,
                        entity_ids=(bldg,),
                    )
                )


def _audit_supplementary_br12(state: ScheduleState, errs: list[AuditError]) -> None:
    """Verify BR-12 supplementary window and AN-only (<=50) rules."""
    reg = state.registry
    for c_code, assign in sorted(state.exam_assignments.items()):
        course = reg.courses.get(c_code)
        if course is None or not course.is_supplementary:
            continue
        sess = reg.sessions_by_id.get(assign.session_id)
        if sess is None:
            continue
        cnt = len(reg.enrolments_by_course.get(c_code, ()))
        if not sess.is_supplementary_window_date:
            errs.append(
                AuditError(
                    code="AUDIT_ERR_BR12_OUTSIDE_WINDOW",
                    rule_id="BR-12",
                    message=f"Supplementary course {c_code} placed outside final 3 active dates ({sess.session_id}).",
                    session_id=sess.session_id,
                    entity_ids=(c_code,),
                )
            )
        elif cnt <= 50 and sess.slot is not SessionSlot.AN:
            errs.append(
                AuditError(
                    code="AUDIT_ERR_BR12_FN_DISALLOWED",
                    rule_id="BR-12",
                    message=(
                        f"Supplementary course {c_code} ({cnt} <= 50) placed in FN "
                        f"session {sess.session_id}."
                    ),
                    session_id=sess.session_id,
                    entity_ids=(c_code,),
                )
            )


class IndependentScheduleValidator:
    """Stateless independent auditor verifying BR-01..BR-12 (ALG-18)."""

    def validate(self, state: ScheduleState) -> ValidationReport:
        """Audit `state` across all hard constraints and audit-log consistency."""
        return validate_schedule_independently(state)

    def validate_or_raise(self, state: ScheduleState) -> ValidationReport:
        """Audit `state` and raise ScheduleIntegrityError if any error exists."""
        report = self.validate(state)
        if not report.is_hard_valid:
            raise ScheduleIntegrityError(report.errors)
        return report


def validate_schedule_independently(state: ScheduleState) -> ValidationReport:
    """Run all independent BR-01..BR-12 audits against `state` (ALG-18)."""
    errs: list[AuditError] = []
    _audit_state_structure(state, errs)
    _audit_student_clashes_br01(state, errs)
    _audit_core_gaps_br02_br03(state, errs)
    _audit_session_cap_and_durations_br04(state, errs)
    _audit_hall_packing_and_seating_br05_br06(state, errs)
    _audit_invigilation_br07_br08(state, errs)
    _audit_supplementary_br12(state, errs)
    return ValidationReport(is_hard_valid=(len(errs) == 0), errors=tuple(errs))
