"""Transactional state management and incremental change engines (M6)."""

from __future__ import annotations

from exam_engine.changes.hall_unavailability import recover_hall_unavailability
from exam_engine.changes.late_registration import register_late_student
from exam_engine.changes.policies import ChangePolicy
from exam_engine.changes.postponement import postpone_course
from exam_engine.changes.state_manager import (
    CandidateState,
    StateSnapshot,
    StateSnapshotManager,
    compute_all_session_digests,
    compute_hall_sha256,
    compute_session_sha256,
    compute_state_sha256,
)

__all__ = [
    "CandidateState",
    "ChangePolicy",
    "StateSnapshot",
    "StateSnapshotManager",
    "compute_all_session_digests",
    "compute_hall_sha256",
    "compute_session_sha256",
    "compute_state_sha256",
    "postpone_course",
    "recover_hall_unavailability",
    "register_late_student",
]
