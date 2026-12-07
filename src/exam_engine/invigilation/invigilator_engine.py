"""ALG-13 & ALG-14: Hall invigilator and building chief assignment."""

from __future__ import annotations

from collections.abc import Sequence

from exam_engine.domain.entities import (
    ExamSession,
    HallAllocation,
    InvigilationAssignment,
    Invigilator,
    TimeInterval,
    Violation,
)
from exam_engine.domain.enums import InvigilationRole, StaffingStatus, ViolationCategory
from exam_engine.domain.state import ProblemRegistry
from exam_engine.invigilation.eligibility import InvigilatorEligibilityPolicy
from exam_engine.invigilation.workload import WorkloadTracker


def _select_best_candidate(
    candidates: list[Invigilator],
    workload: WorkloadTracker,
) -> Invigilator:
    """Select candidate deterministically by (total_assigned, department, invigilator_id)."""
    candidates.sort(
        key=lambda v: (
            workload.total_assigned(v.invigilator_id),
            v.department,
            v.invigilator_id,
        )
    )
    return candidates[0]


def assign_hall_invigilators(
    session: ExamSession,
    hall_allocations: Sequence[HallAllocation],
    workload: WorkloadTracker,
    registry: ProblemRegistry,
    policy: InvigilatorEligibilityPolicy | None = None,
) -> tuple[list[InvigilationAssignment], list[Violation], set[str]]:
    """Assign required hall invigilators for every occupied hall in `session` (ALG-13)."""
    active_policy = policy or InvigilatorEligibilityPolicy()
    assignments: list[InvigilationAssignment] = []
    violations: list[Violation] = []
    used_in_session: set[str] = set()

    for alloc in sorted(hall_allocations, key=lambda a: a.hall_id):
        req = alloc.required_invigilators
        for slot_idx in range(1, req + 1):
            pool = [
                registry.invigilators[inv_id]
                for inv_id in sorted(registry.invigilators)
                if active_policy.is_eligible_for_hall(
                    registry.invigilators[inv_id],
                    session,
                    alloc,
                    used_in_session,
                    workload,
                    registry,
                )
            ]
            assign_id = f"{session.session_id}:HALL:{alloc.hall_id}:{slot_idx}"
            if pool:
                chosen = _select_best_candidate(pool, workload)
                used_in_session.add(chosen.invigilator_id)
                workload.record(chosen.invigilator_id, session)
                assignments.append(
                    InvigilationAssignment(
                        assignment_id=assign_id,
                        session_id=session.session_id,
                        role=InvigilationRole.HALL_INVIGILATOR,
                        building_code=alloc.building_code,
                        hall_id=alloc.hall_id,
                        slot_index=slot_idx,
                        status=StaffingStatus.ASSIGNED,
                        invigilator_id=chosen.invigilator_id,
                        duty_window=alloc.effective_window,
                    )
                )
            else:
                assignments.append(
                    InvigilationAssignment(
                        assignment_id=assign_id,
                        session_id=session.session_id,
                        role=InvigilationRole.HALL_INVIGILATOR,
                        building_code=alloc.building_code,
                        hall_id=alloc.hall_id,
                        slot_index=slot_idx,
                        status=StaffingStatus.UNSTAFFED,
                        invigilator_id=None,
                        duty_window=alloc.effective_window,
                    )
                )
                violations.append(
                    Violation(
                        category=ViolationCategory.RESOURCE_SHORTAGE,
                        code="HALL_UNSTAFFED",
                        rule_id="BR-08",
                        session_id=session.session_id,
                        entity_ids=(alloc.hall_id,),
                        message=(
                            f"Eligible invigilator pool exhausted for slot {slot_idx} "
                            f"of hall {alloc.hall_id} in {session.session_id}."
                        ),
                    )
                )

    return assignments, violations, used_in_session


def assign_building_chiefs(
    session: ExamSession,
    hall_allocations: Sequence[HallAllocation],
    used_in_session: set[str],
    workload: WorkloadTracker,
    registry: ProblemRegistry,
    policy: InvigilatorEligibilityPolicy | None = None,
) -> tuple[list[InvigilationAssignment], list[Violation]]:
    """Assign 1 Building Chief per active building in `session` (ALG-14)."""
    active_policy = policy or InvigilatorEligibilityPolicy()
    by_bldg: dict[str, list[HallAllocation]] = {}
    for alloc in hall_allocations:
        by_bldg.setdefault(alloc.building_code, []).append(alloc)

    chiefs: list[InvigilationAssignment] = []
    violations: list[Violation] = []

    for bldg_code in sorted(by_bldg):
        bldg_halls = by_bldg[bldg_code]
        win = TimeInterval(
            start_minutes=min(a.effective_window.start_minutes for a in bldg_halls),
            end_minutes=max(a.effective_window.end_minutes for a in bldg_halls),
        )
        pool = [
            registry.invigilators[inv_id]
            for inv_id in sorted(registry.invigilators)
            if active_policy.is_eligible_for_chief(
                registry.invigilators[inv_id],
                session,
                win,
                used_in_session,
                workload,
            )
        ]
        assign_id = f"{session.session_id}:CHIEF:{bldg_code}:1"
        if pool:
            chosen = _select_best_candidate(pool, workload)
            used_in_session.add(chosen.invigilator_id)
            workload.record(chosen.invigilator_id, session)
            chiefs.append(
                InvigilationAssignment(
                    assignment_id=assign_id,
                    session_id=session.session_id,
                    role=InvigilationRole.BUILDING_CHIEF,
                    building_code=bldg_code,
                    hall_id=None,
                    slot_index=1,
                    status=StaffingStatus.ASSIGNED,
                    invigilator_id=chosen.invigilator_id,
                    duty_window=win,
                )
            )
        else:
            chiefs.append(
                InvigilationAssignment(
                    assignment_id=assign_id,
                    session_id=session.session_id,
                    role=InvigilationRole.BUILDING_CHIEF,
                    building_code=bldg_code,
                    hall_id=None,
                    slot_index=1,
                    status=StaffingStatus.UNSTAFFED,
                    invigilator_id=None,
                    duty_window=win,
                )
            )
            violations.append(
                Violation(
                    category=ViolationCategory.RESOURCE_SHORTAGE,
                    code="BUILDING_CHIEF_UNSTAFFED",
                    rule_id="BR-08",
                    session_id=session.session_id,
                    entity_ids=(bldg_code,),
                    message=(
                        f"Eligible invigilator pool exhausted for BUILDING_CHIEF "
                        f"of building {bldg_code} in {session.session_id}."
                    ),
                )
            )

    return chiefs, violations


def assign_session_invigilators(
    session: ExamSession,
    hall_allocations: Sequence[HallAllocation],
    workload: WorkloadTracker,
    registry: ProblemRegistry,
    policy: InvigilatorEligibilityPolicy | None = None,
) -> tuple[tuple[InvigilationAssignment, ...], tuple[Violation, ...]]:
    """Assign hall invigilators and building chiefs for a single session."""
    if not hall_allocations:
        return (), ()

    hall_staff, hall_viols, used = assign_hall_invigilators(
        session, hall_allocations, workload, registry, policy
    )
    chiefs, chief_viols = assign_building_chiefs(
        session, hall_allocations, used, workload, registry, policy
    )

    combined = sorted(
        hall_staff + chiefs,
        key=lambda iv: (
            iv.building_code,
            iv.role.report_order,
            iv.hall_id or "",
            iv.slot_index,
        ),
    )
    return tuple(combined), tuple(hall_viols + chief_viols)
