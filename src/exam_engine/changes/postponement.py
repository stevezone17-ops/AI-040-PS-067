"""ALG-15: Transactional examination postponement (BR-09, EC-06)."""

from __future__ import annotations

from exam_engine.allocation.hall_allocator import check_and_pack_session
from exam_engine.changes._search import find_earliest_two_pass
from exam_engine.changes.policies import ChangePolicy
from exam_engine.changes.state_manager import StateSnapshotManager
from exam_engine.domain.entities import ChangeCommand, ChangeResult
from exam_engine.domain.enums import ChangeStatus, ChangeType
from exam_engine.domain.state import ScheduleState
from exam_engine.scheduling.conflict_graph import ConflictGraph, build_conflict_graph
from exam_engine.scheduling.gap_validator import build_cohorts_map


def postpone_course(
    cmd: ChangeCommand,
    state: ScheduleState,
    state_manager: StateSnapshotManager | None = None,
    conflict_graph: ConflictGraph | None = None,
    cohorts_map: dict[str, frozenset[tuple[str, int]]] | None = None,
    policy: ChangePolicy | None = None,
) -> tuple[ScheduleState, ChangeResult]:
    """Postpone a scheduled course strictly to a later feasible session (ALG-15, BR-09)."""
    mgr = state_manager or StateSnapshotManager()
    active_policy = policy or ChangePolicy()

    if cmd.change_type is not ChangeType.POSTPONE_COURSE or not cmd.course_code:
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_INVALID_COMMAND,
            "Invalid POSTPONE_COURSE command payload.",
        )

    c_code = cmd.course_code
    if c_code not in state.registry.courses:
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_INVALID_COMMAND,
            f"Unknown course_code '{c_code}'.",
        )
    if c_code not in state.exam_assignments:
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_INVALID_COMMAND,
            f"Course '{c_code}' is not currently scheduled.",
        )

    cand, pre_digests = mgr.begin_candidate(state)
    s_orig_id = cand.exam_assignments[c_code].session_id
    s_orig = cand.registry.sessions_by_id[s_orig_id]
    course = cand.registry.courses[c_code]

    # 1. Remove from S_orig and verify remaining courses in S_orig still pack legally
    cand.remove_course(c_code, s_orig_id)
    orig_pack = check_and_pack_session(
        s_orig,
        cand.session_courses.get(s_orig_id, ()),
        cand.registry,
        frozenset(cand.closed_hall_sessions),
    )
    if not orig_pack.is_feasible:
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_NO_FEASIBLE_SESSION,
            f"Removing {c_code} from {s_orig_id} violates remaining session packing "
            f"({orig_pack.failure_code}).",
        )

    # 2. Search strictly later sessions respecting optional min_target_date (AS-026)
    later_sessions = [
        s
        for s in cand.registry.sessions
        if s.session_index > s_orig.session_index
        and (cmd.min_target_date is None or s.exam_date >= cmd.min_target_date)
    ]
    if not later_sessions:
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_NO_FEASIBLE_SESSION,
            f"No strictly later session available after {s_orig_id} for {c_code}.",
        )

    cg = conflict_graph or build_conflict_graph(cand.registry)
    cohorts = cohorts_map or build_cohorts_map(cand.registry)
    s_dest, used_fallback, _ = find_earliest_two_pass(
        course,
        later_sessions,
        cand,
        cg,
        cohorts,
        allow_soft_fallback=active_policy.allow_soft_gap_fallback,
    )
    if s_dest is None:
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_NO_FEASIBLE_SESSION,
            f"No feasible later session satisfies BR-01/BR-04/BR-05/BR-06/BR-12 for {c_code}.",
        )

    # 3. Place course in S_dest and recompute ONLY {S_orig, S_dest}
    cand.place_course(
        c_code,
        s_dest.session_id,
        used_gap_soft_fallback=used_fallback,
        displaced_by_change_id=cmd.command_id,
    )
    affected = {s_orig_id, s_dest.session_id}
    ok, fail_msg = mgr.recompute_affected_sessions(
        cand, affected, source_command_id=cmd.command_id
    )
    if not ok:
        return mgr.rollback(
            state,
            cmd,
            ChangeStatus.REJECTED_NO_FEASIBLE_SESSION,
            f"Recomputation failed for {affected}: {fail_msg}.",
        )

    return mgr.validate_and_commit(
        state,
        cand,
        cmd,
        affected,
        pre_digests,
        displaced_courses=((c_code, s_orig_id, s_dest.session_id),),
        failure_status=ChangeStatus.REJECTED_NO_FEASIBLE_SESSION,
        reason=f"Postponed {c_code} from {s_orig_id} to {s_dest.session_id}.",
        enforce_strict_digests=active_policy.strict_hash_verification,
    )
