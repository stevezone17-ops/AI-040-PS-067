"""Shared two-pass session search helper reusing Week 2 scheduling primitives."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

from exam_engine.allocation.hall_allocator import check_and_pack_session
from exam_engine.changes.state_manager import CandidateState
from exam_engine.domain.entities import Course, ExamSession
from exam_engine.scheduling.conflict_graph import ConflictGraph, build_conflict_graph
from exam_engine.scheduling.gap_validator import build_cohorts_map, check_core_gap
from exam_engine.scheduling.scheduler import is_hard_feasible


def find_earliest_two_pass(
    course: Course,
    candidate_sessions: Sequence[ExamSession],
    cand: CandidateState,
    conflict_graph: ConflictGraph | None = None,
    cohorts_map: dict[str, frozenset[tuple[str, int]]] | None = None,
    *,
    allow_soft_fallback: bool = True,
) -> tuple[ExamSession | None, bool, tuple[str, ...]]:
    """Find earliest feasible session using BR-03 two-pass rules against `cand` state.

    Returns `(chosen_session, used_gap_soft_fallback, soft_violators)`.
    """
    if not candidate_sessions:
        return None, False, ()

    reg = cand.registry
    cg = conflict_graph or build_conflict_graph(reg)
    cohorts = cohorts_map or build_cohorts_map(reg)
    closed_frozen = frozenset(cand.closed_hall_sessions)
    sessions_by_date: Mapping[date, Sequence[ExamSession]] = reg.sessions_on_date

    # Pass 1: All hard constraints + strict BR-02 core gap
    for sess in candidate_sessions:
        if is_hard_feasible(
            course,
            sess,
            cand.session_courses,
            reg,
            cg,
            sessions_by_date,
            packability_checker=check_and_pack_session,
            closed_halls=closed_frozen,
        ):
            gap_ok, _ = check_core_gap(course, sess, cand.exam_assignments, cohorts, reg)
            if gap_ok:
                return sess, False, ()

    # Pass 2: All hard constraints with controlled core-gap relaxation (AS-027)
    if allow_soft_fallback:
        for sess in candidate_sessions:
            if is_hard_feasible(
                course,
                sess,
                cand.session_courses,
                reg,
                cg,
                sessions_by_date,
                packability_checker=check_and_pack_session,
                closed_halls=closed_frozen,
            ):
                _, violators = check_core_gap(
                    course, sess, cand.exam_assignments, cohorts, reg
                )
                return sess, True, violators

    return None, False, ()
