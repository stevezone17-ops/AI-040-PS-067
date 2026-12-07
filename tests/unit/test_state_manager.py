"""Unit tests for ALG-19: StateSnapshotManager, SHA-256 integrity, and rollback."""

from __future__ import annotations

from datetime import date

import pytest
from tests.fixtures.builder import ScenarioBuilder

from exam_engine.changes.state_manager import (
    StateSnapshotManager,
    compute_all_session_digests,
    compute_session_sha256,
    compute_state_sha256,
)
from exam_engine.domain.entities import ChangeCommand, ExamAssignment
from exam_engine.domain.enums import ChangeStatus, ChangeType
from exam_engine.domain.state import ScheduleState


def _sample_state() -> ScheduleState:
    return (
        ScenarioBuilder(start_date=date(2026, 12, 1), days=4)
        .add_hall("H1", floor=0, rows=10, columns=6, capacity=60)
        .add_hall("H2", floor=1, rows=10, columns=6, capacity=60)
        .add_default_invigilators(8)
        .add_course("CS101", department="CSE", credits=4, num_students=20)
        .add_course("EC101", department="ECE", credits=4, num_students=20)
        .build_initial_state()
    )


def test_sha256_digests_are_deterministic_and_reproducible() -> None:
    """Identical states yield identical session and state SHA-256 digests."""
    s1 = _sample_state()
    s2 = _sample_state()

    assert compute_state_sha256(s1) == compute_state_sha256(s2)
    assert compute_all_session_digests(s1) == compute_all_session_digests(s2)


def test_snapshot_creation_verification_and_restoration() -> None:
    """StateSnapshotManager creates, verifies, and restores intact snapshots."""
    state = _sample_state()
    mgr = StateSnapshotManager()
    snap = mgr.create_snapshot(state)

    assert mgr.verify_state_integrity(state, snap) is True
    restored = mgr.restore_snapshot(snap)
    assert restored is state
    assert compute_state_sha256(restored) == snap.state_digest


def test_snapshot_restoration_detects_tampered_digest() -> None:
    """Corrupting a snapshot's recorded digest triggers explicit corruption error."""
    state = _sample_state()
    mgr = StateSnapshotManager()
    snap = mgr.create_snapshot(state)
    tampered_snap = type(snap)(
        state=snap.state,
        session_digests=snap.session_digests,
        state_digest="0" * 64,
    )
    with pytest.raises(RuntimeError, match="Snapshot corruption"):
        mgr.restore_snapshot(tampered_snap)


def test_unaffected_session_digest_guard_aborts_on_unintended_mutation() -> None:
    """Mutating an unaffected session during candidate execution is caught by ALG-19."""
    state = _sample_state()
    mgr = StateSnapshotManager()
    cand, pre_digests = mgr.begin_candidate(state)

    # Mutate session 2026-12-01_FN while claiming only 2026-12-02_FN is affected
    cand.exam_assignments["CS101"] = ExamAssignment(
        course_code="CS101",
        session_id="2026-12-01_FN",
        used_gap_soft_fallback=True,
    )
    cmd = ChangeCommand(
        command_id="CMD-TAMPER",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="CS101",
    )
    with pytest.raises(RuntimeError, match="Blast-radius violation"):
        mgr.validate_and_commit(
            state,
            cand,
            cmd,
            affected_sessions={"2026-12-02_FN"},
            pre_digests=pre_digests,
        )


def test_rollback_preserves_original_state_and_version() -> None:
    """Rollback leaves all assignments, closures, and state_version intact."""
    state = _sample_state()
    mgr = StateSnapshotManager()
    pre_digests = compute_all_session_digests(state)
    cmd = ChangeCommand(
        command_id="CMD-FAIL",
        sequence_no=1,
        change_type=ChangeType.POSTPONE_COURSE,
        course_code="MISSING",
    )
    rolled_back, res = mgr.rollback(
        state, cmd, ChangeStatus.REJECTED_INVALID_COMMAND, "Course missing"
    )
    assert res.status is ChangeStatus.REJECTED_INVALID_COMMAND
    assert res.affected_sessions == ()
    assert res.unaffected_sessions_verified is True
    assert rolled_back.state_version == state.state_version
    assert rolled_back.exam_assignments == state.exam_assignments
    assert compute_all_session_digests(rolled_back) == pre_digests
    for sess in state.registry.sessions:
        assert compute_session_sha256(rolled_back, sess.session_id) == pre_digests[sess.session_id]
