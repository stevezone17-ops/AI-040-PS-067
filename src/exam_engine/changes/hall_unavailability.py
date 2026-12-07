"""ALG-16: Transactional hall unavailability recovery and smallest-course displacement (BR-10)."""

from __future__ import annotations

from exam_engine.allocation.hall_allocator import check_and_pack_session
from exam_engine.changes._search import find_earliest_two_pass
from exam_engine.changes.policies import ChangePolicy
from exam_engine.changes.state_manager import StateSnapshotManager
from exam_engine.domain.entities import ChangeCommand, ChangeResult, Violation
from exam_engine.domain.enums import ChangeStatus, ChangeType, ViolationCategory
from exam_engine.domain.state import ScheduleState
from exam_engine.scheduling.conflict_graph import ConflictGraph, build_conflict_graph
from exam_engine.scheduling.gap_validator import build_cohorts_map


def recover_hall_unavailability(
    cmd: ChangeCommand,
    state: ScheduleState,
    state_manager: StateSnapshotManager | None = None,
    conflict_graph: ConflictGraph | None = None,
    cohorts_map: dict[str, frozenset[tuple[str, int]]] | None = None,
    policy: ChangePolicy | None = None,
) -> tuple[ScheduleState, ChangeResult]:
    """Mark a hall unavailable for target sessions and recover affected courses (ALG-16, BR-10)."""
    mgr = state_manager or StateSnapshotManager()
    active_policy = policy or ChangePolicy()

    if (
        cmd.change_type is not ChangeType.MARK_HALL_UNAVAILABLE
        or not cmd.hall_id
        or not cmd.target_session_ids
    ):
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_INVALID_COMMAND,
            "Invalid MARK_HALL_UNAVAILABLE command payload.",
        )

    hall_id = cmd.hall_id
    if hall_id not in state.registry.halls:
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_INVALID_COMMAND,
            f"Unknown hall_id '{hall_id}'.",
        )

    for s_id in cmd.target_session_ids:
        if s_id not in state.registry.sessions_by_id:
            return mgr.rollback(
                state,
                cmd,
                ChangeStatus.REJECTED_INVALID_COMMAND,
                f"Unknown target session_id '{s_id}'.",
            )

    cand, pre_digests = mgr.begin_candidate(state)
    ordered_targets = sorted(
        dict.fromkeys(cmd.target_session_ids),
        key=lambda sid: cand.registry.sessions_by_id[sid].session_index,
    )

    cg = conflict_graph or build_conflict_graph(cand.registry)
    cohorts = cohorts_map or build_cohorts_map(cand.registry)

    affected: set[str] = set()
    displaced: list[tuple[str, str, str]] = []

    for s_id in ordered_targets:
        cand.closed_hall_sessions.add((s_id, hall_id))
        was_occupied = any(
            alloc.hall_id == hall_id for alloc in cand.hall_allocations.get(s_id, ())
        )
        if not was_occupied:
            continue

        affected.add(s_id)
        s_orig = cand.registry.sessions_by_id[s_id]

        while not check_and_pack_session(
            s_orig,
            cand.session_courses.get(s_id, ()),
            cand.registry,
            frozenset(cand.closed_hall_sessions),
        ).is_feasible:
            current_courses = cand.session_courses.get(s_id, ())
            if not current_courses:
                return mgr.rollback(
                    state,
                    cmd,
                    ChangeStatus.REJECTED_HALL_CLOSURE_INFEASIBLE,
                    f"No courses left to displace in {s_id} after closing {hall_id}.",
                )

            # AS-025: smallest course by (enrolment_count ASC, credits ASC, course_code ASC)
            smallest = min(
                current_courses,
                key=lambda c: (
                    len(cand.registry.enrolments_by_course.get(c, ())),
                    cand.registry.courses[c].credits,
                    c,
                ),
            )
            cand.remove_course(smallest, s_id)

            later = [
                s
                for s in cand.registry.sessions
                if s.session_index > s_orig.session_index
            ]
            s_dest, used_fallback, _ = find_earliest_two_pass(
                cand.registry.courses[smallest],
                later,
                cand,
                cg,
                cohorts,
                allow_soft_fallback=active_policy.allow_soft_gap_fallback,
            )
            if s_dest is None:
                return mgr.rollback(
                    state,
                    cmd,
                    ChangeStatus.REJECTED_HALL_CLOSURE_INFEASIBLE,
                    f"No feasible later session for displaced course {smallest} from {s_id}.",
                )

            cand.place_course(
                smallest,
                s_dest.session_id,
                used_gap_soft_fallback=used_fallback,
                displaced_by_change_id=cmd.command_id,
            )
            affected.add(s_dest.session_id)
            displaced.append((smallest, s_id, s_dest.session_id))
            cand.active_violations.append(
                Violation(
                    category=ViolationCategory.DISPLACEMENT_NOTICE,
                    code="COURSE_DISPLACED_BY_HALL_CLOSURE",
                    rule_id="BR-10",
                    session_id=s_dest.session_id,
                    entity_ids=(smallest, hall_id, s_id, s_dest.session_id),
                    message=(
                        f"Course {smallest} displaced from {s_id} to {s_dest.session_id} "
                        f"due to unavailability of hall {hall_id}."
                    ),
                    source_command_id=cmd.command_id,
                )
            )

    if affected:
        ok, fail_msg = mgr.recompute_affected_sessions(
            cand, affected, source_command_id=cmd.command_id
        )
        if not ok:
            return mgr.rollback(
                state,
                cmd,
                ChangeStatus.REJECTED_HALL_CLOSURE_INFEASIBLE,
                f"Failed to recompute sessions {sorted(affected)}: {fail_msg}.",
            )

    reason = (
        f"Marked hall {hall_id} unavailable for {len(ordered_targets)} session(s); "
        f"affected={sorted(affected)}, displaced={len(displaced)}."
    )
    return mgr.validate_and_commit(
        state,
        cand,
        cmd,
        affected,
        pre_digests,
        displaced_courses=tuple(displaced),
        failure_status=ChangeStatus.REJECTED_HALL_CLOSURE_INFEASIBLE,
        reason=reason,
        enforce_strict_digests=active_policy.strict_hash_verification,
    )
