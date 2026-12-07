"""ALG-19: Transactional StateSnapshotManager with SHA-256 session integrity verification."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field

from exam_engine.allocation.hall_allocator import check_and_pack_session
from exam_engine.allocation.seat_assigner import (
    assign_seats,
    sync_allocations_with_seats,
)
from exam_engine.domain.entities import (
    ChangeCommand,
    ChangeResult,
    ExamAssignment,
    HallAllocation,
    InvigilationAssignment,
    SeatAssignment,
    Violation,
)
from exam_engine.domain.enums import ChangeStatus, InvigilationRole, ViolationCategory
from exam_engine.domain.state import ProblemRegistry, ScheduleState
from exam_engine.invigilation.invigilator_engine import assign_session_invigilators
from exam_engine.invigilation.workload import WorkloadTracker
from exam_engine.scheduling.gap_validator import build_cohorts_map, check_core_gap
from exam_engine.validation.validator import IndependentScheduleValidator


def _canonical_session_payload(state: ScheduleState, session_id: str) -> dict[str, object]:
    """Build deterministic JSON-serializable payload for a single session's assignments."""
    courses = list(state.session_courses.get(session_id, ()))
    assignments = [
        {
            "course_code": c_code,
            "session_id": state.exam_assignments[c_code].session_id,
            "used_gap_soft_fallback": state.exam_assignments[c_code].used_gap_soft_fallback,
            "displaced_by_change_id": state.exam_assignments[c_code].displaced_by_change_id,
        }
        for c_code in sorted(courses)
        if c_code in state.exam_assignments
    ]
    allocations = [
        {
            "hall_id": a.hall_id,
            "building_code": a.building_code,
            "duration_hours": a.duration_hours,
            "slot_a_course": a.slot_a_course,
            "slot_b_course": a.slot_b_course,
            "course_student_counts": dict(a.course_student_counts),
            "has_special_needs": a.has_special_needs,
            "effective_window": [
                a.effective_window.start_minutes,
                a.effective_window.end_minutes,
            ],
        }
        for a in sorted(state.hall_allocations.get(session_id, ()), key=lambda x: x.hall_id)
    ]
    seats = [
        {
            "hall_id": s.hall_id,
            "row": s.row,
            "column": s.column,
            "seat_number": s.seat_number,
            "seat_label": s.seat_label,
            "course_code": s.course_code,
            "register_number": s.register_number,
            "is_special_needs": s.is_special_needs,
        }
        for s in sorted(
            state.seat_assignments.get(session_id, ()),
            key=lambda x: (x.hall_id, x.row, x.column),
        )
    ]
    invigs = [
        {
            "assignment_id": iv.assignment_id,
            "role": iv.role.value,
            "building_code": iv.building_code,
            "hall_id": iv.hall_id,
            "slot_index": iv.slot_index,
            "status": iv.status.value,
            "invigilator_id": iv.invigilator_id,
            "duty_window": [iv.duty_window.start_minutes, iv.duty_window.end_minutes],
        }
        for iv in sorted(
            state.invigilation_assignments.get(session_id, ()),
            key=lambda x: (x.building_code, x.role.report_order, x.hall_id or "", x.slot_index),
        )
    ]
    return {
        "session_id": session_id,
        "courses": courses,
        "exam_assignments": assignments,
        "hall_allocations": allocations,
        "seat_assignments": seats,
        "invigilation_assignments": invigs,
    }


def compute_session_sha256(state: ScheduleState, session_id: str) -> str:
    """Compute canonical SHA-256 fingerprint for a single session in `state`."""
    payload = _canonical_session_payload(state, session_id)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_all_session_digests(state: ScheduleState) -> dict[str, str]:
    """Compute SHA-256 digests for every session in `state`."""
    return {
        sess.session_id: compute_session_sha256(state, sess.session_id)
        for sess in state.registry.sessions
    }


def compute_hall_sha256(state: ScheduleState, session_id: str, hall_id: str) -> str:
    """Compute canonical SHA-256 digest for one hall's seats & hall invigilators."""
    seats = [
        [s.row, s.column, s.course_code, s.register_number, s.is_special_needs]
        for s in state.seat_assignments.get(session_id, ())
        if s.hall_id == hall_id
    ]
    staff = [
        [
            iv.slot_index,
            iv.status.value,
            iv.invigilator_id,
            iv.duty_window.start_minutes,
            iv.duty_window.end_minutes,
        ]
        for iv in state.invigilation_assignments.get(session_id, ())
        if iv.role is InvigilationRole.HALL_INVIGILATOR and iv.hall_id == hall_id
    ]
    encoded = json.dumps(
        {"session_id": session_id, "hall_id": hall_id, "seats": seats, "staff": staff},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_state_sha256(state: ScheduleState) -> str:
    """Compute full-state SHA-256 integrity digest across all sessions and closures."""
    payload = {
        "state_version": state.state_version,
        "closed_hall_sessions": sorted(list(pair) for pair in state.closed_hall_sessions),
        "sessions": {
            s.session_id: _canonical_session_payload(state, s.session_id)
            for s in state.registry.sessions
        },
        "active_violations": [
            [
                v.category.value,
                v.code,
                v.rule_id,
                v.session_id,
                list(v.entity_ids),
                v.source_command_id,
            ]
            for v in sorted(
                state.active_violations,
                key=lambda x: (
                    x.category.sort_order,
                    x.session_id or "",
                    x.entity_ids,
                    x.code,
                ),
            )
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class StateSnapshot:
    """Immutable snapshot pairing a ScheduleState with its SHA-256 verification digests."""

    state: ScheduleState
    session_digests: dict[str, str]
    state_digest: str


@dataclass
class CandidateState:
    """Copy-on-write mutable working candidate cloned from an immutable ScheduleState."""

    registry: ProblemRegistry
    closed_hall_sessions: set[tuple[str, str]]
    exam_assignments: dict[str, ExamAssignment]
    session_courses: dict[str, list[str]]
    hall_allocations: dict[str, tuple[HallAllocation, ...]]
    seat_assignments: dict[str, tuple[SeatAssignment, ...]]
    invigilation_assignments: dict[str, tuple[InvigilationAssignment, ...]]
    active_violations: list[Violation]
    change_history: list[ChangeResult] = field(default_factory=list)

    def remove_course(self, course_code: str, session_id: str) -> None:
        """Remove `course_code` from `session_id` in candidate working maps."""
        self.exam_assignments.pop(course_code, None)
        courses = self.session_courses.get(session_id, [])
        self.session_courses[session_id] = [c for c in courses if c != course_code]

    def place_course(
        self,
        course_code: str,
        session_id: str,
        *,
        used_gap_soft_fallback: bool = False,
        displaced_by_change_id: str | None = None,
    ) -> None:
        """Place `course_code` into `session_id` in candidate working maps."""
        self.exam_assignments[course_code] = ExamAssignment(
            course_code=course_code,
            session_id=session_id,
            used_gap_soft_fallback=used_gap_soft_fallback,
            displaced_by_change_id=displaced_by_change_id,
        )
        courses = self.session_courses.setdefault(session_id, [])
        if course_code not in courses:
            courses.append(course_code)
            courses.sort()

    def to_schedule_state(
        self,
        *,
        state_version: int,
        change_history: Sequence[ChangeResult] | None = None,
    ) -> ScheduleState:
        """Materialize an immutable ScheduleState from the candidate working maps."""
        return ScheduleState.create(
            state_version=state_version,
            registry=self.registry,
            closed_hall_sessions=frozenset(self.closed_hall_sessions),
            exam_assignments=self.exam_assignments,
            session_courses=self.session_courses,
            hall_allocations=self.hall_allocations,
            seat_assignments=self.seat_assignments,
            invigilation_assignments=self.invigilation_assignments,
            active_violations=self.active_violations,
            change_history=change_history if change_history is not None else self.change_history,
        )


class StateSnapshotManager:
    """Manages copy-on-write candidate snapshots, SHA-256 verification, and rollback (ALG-19)."""

    def __init__(self, validator: IndependentScheduleValidator | None = None) -> None:
        self._validator = validator or IndependentScheduleValidator()

    def create_snapshot(self, state: ScheduleState) -> StateSnapshot:
        """Capture an immutable snapshot with per-session and whole-state SHA-256 digests."""
        return StateSnapshot(
            state=state,
            session_digests=compute_all_session_digests(state),
            state_digest=compute_state_sha256(state),
        )

    def restore_snapshot(self, snapshot: StateSnapshot) -> ScheduleState:
        """Verify snapshot digest integrity and return the preserved ScheduleState."""
        actual_digest = compute_state_sha256(snapshot.state)
        if actual_digest != snapshot.state_digest:
            raise RuntimeError(
                f"Snapshot corruption detected: expected {snapshot.state_digest}, got {actual_digest}."
            )
        return snapshot.state

    def verify_state_integrity(
        self,
        state: ScheduleState,
        expected_snapshot: StateSnapshot | None = None,
    ) -> bool:
        """Verify ALG-18 hard validity and optional SHA-256 snapshot digest equality."""
        if (
            expected_snapshot is not None
            and compute_state_sha256(state) != expected_snapshot.state_digest
        ):
            return False
        return self._validator.validate(state).is_hard_valid

    def begin_candidate(self, state: ScheduleState) -> tuple[CandidateState, dict[str, str]]:
        """Clone `state` using copy-on-write dict copies and compute pre-command digests."""
        pre_digests = compute_all_session_digests(state)
        cand = CandidateState(
            registry=state.registry,
            closed_hall_sessions=set(state.closed_hall_sessions),
            exam_assignments=dict(state.exam_assignments),
            session_courses={k: list(v) for k, v in state.session_courses.items()},
            hall_allocations=dict(state.hall_allocations),
            seat_assignments=dict(state.seat_assignments),
            invigilation_assignments=dict(state.invigilation_assignments),
            active_violations=list(state.active_violations),
            change_history=list(state.change_history),
        )
        return cand, pre_digests

    def recompute_affected_sessions(
        self,
        cand: CandidateState,
        affected_sessions: AbstractSet[str],
        *,
        source_command_id: str | None = None,
    ) -> tuple[bool, str]:
        """Recompute halls, seats, soft-gap logs, and invigilators ONLY for `affected_sessions`."""
        if not affected_sessions:
            return True, ""

        reg = cand.registry
        ordered_affected = sorted(
            affected_sessions,
            key=lambda s_id: reg.sessions_by_id[s_id].session_index,
        )

        # Remove stale soft-gap and staffing violations belonging to affected sessions
        cand.active_violations = [
            v
            for v in cand.active_violations
            if not (
                v.session_id in affected_sessions
                and v.category
                in {ViolationCategory.SOFT_VIOLATION, ViolationCategory.RESOURCE_SHORTAGE}
            )
        ]

        # Ensure CORE_GAP_SOFT_VIOLATION is accurately recorded for affected sessions
        cohorts_map = build_cohorts_map(reg)
        reg_with_idx = reg
        for s_id in ordered_affected:
            sess = reg.sessions_by_id[s_id]
            for c_code in cand.session_courses.get(s_id, ()):
                assign = cand.exam_assignments.get(c_code)
                if assign is not None and assign.used_gap_soft_fallback:
                    _, violators = check_core_gap(
                        reg.courses[c_code],
                        sess,
                        cand.exam_assignments,
                        cohorts_map,
                        reg_with_idx,
                    )
                    cand.active_violations.append(
                        Violation(
                            category=ViolationCategory.SOFT_VIOLATION,
                            code="CORE_GAP_SOFT_VIOLATION",
                            rule_id="BR-02",
                            session_id=s_id,
                            entity_ids=(c_code, *violators),
                            message=(
                                f"Core course {c_code} placed in {s_id} on {sess.exam_date} "
                                f"with < 2 calendar day gap against: {', '.join(violators)}."
                            ),
                            source_command_id=source_command_id,
                        )
                    )

        # Recompute hall allocations and individual seats only for affected sessions
        closed_frozen = frozenset(cand.closed_hall_sessions)
        for s_id in ordered_affected:
            sess = reg.sessions_by_id[s_id]
            courses = cand.session_courses.get(s_id, ())
            pack = check_and_pack_session(sess, courses, reg, closed_frozen)
            if not pack.is_feasible:
                return False, pack.failure_code or "PACKING_INFEASIBLE"
            seats = assign_seats(sess, pack.allocations, reg)
            cand.hall_allocations[s_id] = sync_allocations_with_seats(
                sess, pack.allocations, seats
            )
            cand.seat_assignments[s_id] = seats

        # Rebuild WorkloadTracker from ALL unaffected sessions (including future ISO-week days)
        temp_state = cand.to_schedule_state(state_version=0)
        workload = WorkloadTracker.from_fixed_sessions(temp_state, exclude=affected_sessions)

        # Re-staff affected sessions in strict chronological order
        for s_id in ordered_affected:
            sess = reg.sessions_by_id[s_id]
            allocs = cand.hall_allocations.get(s_id, ())
            invigs, inv_viols = assign_session_invigilators(sess, allocs, workload, reg)
            cand.invigilation_assignments[s_id] = invigs
            for v in inv_viols:
                cand.active_violations.append(
                    Violation(
                        category=v.category,
                        code=v.code,
                        rule_id=v.rule_id,
                        entity_ids=v.entity_ids,
                        message=v.message,
                        session_id=v.session_id,
                        source_command_id=source_command_id,
                    )
                )

        return True, ""

    def rollback(
        self,
        prev_state: ScheduleState,
        cmd: ChangeCommand,
        status: ChangeStatus,
        reason: str,
        *,
        conflicting_courses: tuple[str, ...] = (),
    ) -> tuple[ScheduleState, ChangeResult]:
        """Discard candidate mutations completely and record rejected ChangeResult."""
        result = ChangeResult(
            command_id=cmd.command_id,
            change_type=cmd.change_type,
            status=status,
            affected_sessions=(),
            conflicting_courses=conflicting_courses,
            displaced_courses=(),
            unaffected_sessions_verified=True,
            reason=reason,
        )
        preserved_state = ScheduleState.create(
            state_version=prev_state.state_version,
            registry=prev_state.registry,
            closed_hall_sessions=prev_state.closed_hall_sessions,
            exam_assignments=prev_state.exam_assignments,
            session_courses=prev_state.session_courses,
            hall_allocations=prev_state.hall_allocations,
            seat_assignments=prev_state.seat_assignments,
            invigilation_assignments=prev_state.invigilation_assignments,
            active_violations=prev_state.active_violations,
            change_history=(*prev_state.change_history, result),
        )
        return preserved_state, result

    def validate_and_commit(
        self,
        prev_state: ScheduleState,
        cand: CandidateState,
        cmd: ChangeCommand,
        affected_sessions: AbstractSet[str],
        pre_digests: dict[str, str],
        *,
        displaced_courses: tuple[tuple[str, str, str], ...] = (),
        failure_status: ChangeStatus = ChangeStatus.REJECTED_NO_FEASIBLE_SESSION,
        reason: str = "Applied",
        enforce_strict_digests: bool = True,
    ) -> tuple[ScheduleState, ChangeResult]:
        """Verify SHA-256 unaffected-session digests & ALG-18 before atomic commit."""
        cand_state = cand.to_schedule_state(state_version=prev_state.state_version + 1)

        # 1. Cryptographic blast-radius verification (NFR-03, ALG-19)
        post_digests = compute_all_session_digests(cand_state)
        for sess in prev_state.registry.sessions:
            s_id = sess.session_id
            if s_id not in affected_sessions and pre_digests.get(s_id) != post_digests.get(s_id):
                if enforce_strict_digests:
                    raise RuntimeError(
                        f"Blast-radius violation: unaffected session {s_id} changed during {cmd.command_id}."
                    )
                return self.rollback(
                    prev_state,
                    cmd,
                    failure_status,
                    f"Unaffected session {s_id} digest mismatch.",
                )

        # 2. Full independent constraint audit across entire candidate state (ALG-18)
        report = self._validator.validate(cand_state)
        if not report.is_hard_valid:
            return self.rollback(
                prev_state,
                cmd,
                failure_status,
                f"Validation failed: {report.first_error()}",
            )

        # 3. Atomic commit
        result = ChangeResult(
            command_id=cmd.command_id,
            change_type=cmd.change_type,
            status=ChangeStatus.APPLIED,
            affected_sessions=tuple(sorted(affected_sessions)),
            conflicting_courses=(),
            displaced_courses=displaced_courses,
            unaffected_sessions_verified=True,
            reason=reason,
        )
        committed_state = cand.to_schedule_state(
            state_version=prev_state.state_version + 1,
            change_history=(*prev_state.change_history, result),
        )
        return committed_state, result
