"""Top-level batch and incremental execution orchestrator (Component 14)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from exam_engine.allocation.hall_allocator import check_and_pack_session
from exam_engine.allocation.seat_assigner import (
    assign_seats,
    sync_allocations_with_seats,
)
from exam_engine.changes.hall_unavailability import recover_hall_unavailability
from exam_engine.changes.late_registration import register_late_student
from exam_engine.changes.policies import ChangePolicy
from exam_engine.changes.postponement import postpone_course
from exam_engine.changes.state_manager import StateSnapshotManager
from exam_engine.domain.entities import (
    ChangeCommand,
    ChangeResult,
    ExamAssignment,
    HallAllocation,
    InvigilationAssignment,
    SeatAssignment,
    Violation,
)
from exam_engine.domain.enums import ChangeStatus, ChangeType, ViolationCategory
from exam_engine.domain.state import ProblemRegistry, ScheduleState
from exam_engine.invigilation.invigilator_engine import assign_session_invigilators
from exam_engine.invigilation.workload import WorkloadTracker
from exam_engine.io.parsers import (
    load_commands,
    load_problem_instance,
    load_schedule_state,
)
from exam_engine.reporting import generate_all_reports
from exam_engine.scheduling.scheduler import generate_timetable
from exam_engine.validation.validator import IndependentScheduleValidator


@dataclass(frozen=True, slots=True)
class OrchestratorResult:
    """Summary returned by ExamEngineOrchestrator.run."""

    initial_state: ScheduleState
    final_state: ScheduleState
    output_files: dict[str, Path]


def _to_domain_violation(raw: object) -> Violation:
    """Convert scheduler Violation into domain.Violation cleanly."""
    raw_cat = raw.category  # type: ignore[attr-defined]
    cat_val = getattr(raw_cat, "value", raw_cat)
    return Violation(
        category=ViolationCategory(str(cat_val)),
        code=raw.code,  # type: ignore[attr-defined]
        rule_id=raw.rule_id,  # type: ignore[attr-defined]
        entity_ids=tuple(raw.entity_ids),  # type: ignore[attr-defined]
        message=raw.message,  # type: ignore[attr-defined]
        session_id=getattr(raw, "session_id", None),
        source_command_id=getattr(raw, "source_command_id", None),
        violation_id=getattr(raw, "violation_id", ""),
    )


def synthesize_initial_schedule(
    registry: ProblemRegistry,
    *,
    closed_halls: frozenset[tuple[str, str]] = frozenset(),
    strict_audit: bool = True,
) -> ScheduleState:
    """Run initial synthesis (ALG-03..ALG-14) and audit via ALG-18."""
    tt_result = generate_timetable(
        registry,
        packability_checker=check_and_pack_session,
        closed_halls=closed_halls,
        repair_small_courses=True,
    )

    exam_assignments: dict[str, ExamAssignment] = {
        c_code: ExamAssignment(
            course_code=assign.course_code,
            session_id=assign.session_id,
            used_gap_soft_fallback=assign.used_gap_soft_fallback,
            displaced_by_change_id=assign.displaced_by_change_id,
        )
        for c_code, assign in tt_result.assignments.items()
    }
    session_courses: dict[str, list[str]] = {
        s_id: sorted(courses) for s_id, courses in tt_result.session_courses.items()
    }
    violations: list[Violation] = [_to_domain_violation(v) for v in tt_result.violations]

    hall_allocations: dict[str, tuple[HallAllocation, ...]] = {}
    seat_assignments: dict[str, tuple[SeatAssignment, ...]] = {}
    invigilation_assignments: dict[str, tuple[InvigilationAssignment, ...]] = {}

    workload = WorkloadTracker()
    for sess in registry.sessions:
        s_id = sess.session_id
        c_codes = session_courses.get(s_id, [])
        pack = check_and_pack_session(sess, c_codes, registry, closed_halls)
        if not pack.is_feasible:
            raise RuntimeError(
                f"Initial synthesis hall packing unexpectedly failed for {s_id}: "
                f"{pack.failure_code}"
            )
        seats = assign_seats(sess, pack.allocations, registry)
        synced_allocs = sync_allocations_with_seats(sess, pack.allocations, seats)
        hall_allocations[s_id] = synced_allocs
        seat_assignments[s_id] = seats
        invigs, inv_viols = assign_session_invigilators(
            sess, synced_allocs, workload, registry
        )
        invigilation_assignments[s_id] = invigs
        violations.extend(inv_viols)

    state = ScheduleState.create(
        state_version=0,
        registry=registry,
        closed_hall_sessions=closed_halls,
        exam_assignments=exam_assignments,
        session_courses=session_courses,
        hall_allocations=hall_allocations,
        seat_assignments=seat_assignments,
        invigilation_assignments=invigilation_assignments,
        active_violations=violations,
        change_history=(),
    )

    if strict_audit:
        IndependentScheduleValidator().validate_or_raise(state)

    return state


def apply_change_command(
    state: ScheduleState,
    command: ChangeCommand,
    *,
    state_manager: StateSnapshotManager | None = None,
    policy: ChangePolicy | None = None,
) -> tuple[ScheduleState, ChangeResult]:
    """Execute one incremental ChangeCommand through the shared StateSnapshotManager."""
    mgr = state_manager or StateSnapshotManager()
    if command.change_type is ChangeType.POSTPONE_COURSE:
        return postpone_course(command, state, state_manager=mgr, policy=policy)
    if command.change_type is ChangeType.MARK_HALL_UNAVAILABLE:
        return recover_hall_unavailability(command, state, state_manager=mgr, policy=policy)
    if command.change_type is ChangeType.ADD_LATE_REGISTRANT:
        return register_late_student(command, state, state_manager=mgr, policy=policy)
    return mgr.rollback(
        state,
        command,
        ChangeStatus.REJECTED_INVALID_COMMAND,
        f"Unsupported change_type: {command.change_type}",
    )


def apply_commands(
    initial_state: ScheduleState,
    commands: Sequence[ChangeCommand],
    *,
    state_manager: StateSnapshotManager | None = None,
    policy: ChangePolicy | None = None,
) -> ScheduleState:
    """Sequentially execute `commands` against `initial_state` using transactional snapshots."""
    mgr = state_manager or StateSnapshotManager()
    current = initial_state
    for cmd in commands:
        current, _ = apply_change_command(
            current, cmd, state_manager=mgr, policy=policy
        )
    return current


class ExamEngineOrchestrator:
    """Coordinates end-to-end initial synthesis, incremental commands, and reporting."""

    def __init__(
        self,
        *,
        validator: IndependentScheduleValidator | None = None,
        policy: ChangePolicy | None = None,
    ) -> None:
        self._validator = validator or IndependentScheduleValidator()
        self._state_manager = StateSnapshotManager(validator=self._validator)
        self._policy = policy or ChangePolicy()

    def run(
        self,
        *,
        input_dir: Path | None = None,
        output_dir: Path,
        commands_path: Path | None = None,
        resume_state_path: Path | None = None,
        strict_audit: bool = True,
    ) -> OrchestratorResult:
        """Execute batch synthesis and/or incremental change commands and write reports."""
        if resume_state_path is not None:
            initial_state = load_schedule_state(resume_state_path)
            if strict_audit:
                self._validator.validate_or_raise(initial_state)
        elif input_dir is not None:
            registry = load_problem_instance(input_dir)
            initial_state = synthesize_initial_schedule(
                registry, strict_audit=strict_audit
            )
        else:
            raise ValueError("Either input_dir or resume_state_path must be provided.")

        final_state = initial_state
        if commands_path is not None:
            commands = load_commands(commands_path)
            final_state = apply_commands(
                initial_state,
                commands,
                state_manager=self._state_manager,
                policy=self._policy,
            )
            if strict_audit:
                self._validator.validate_or_raise(final_state)

        output_files = generate_all_reports(final_state, output_dir)
        return OrchestratorResult(
            initial_state=initial_state,
            final_state=final_state,
            output_files=output_files,
        )
