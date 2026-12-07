"""Daily, ISO-weekly, and cumulative invigilator workload tracking (BR-07, BR-08)."""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from datetime import date

from exam_engine.domain.entities import ExamSession
from exam_engine.domain.enums import StaffingStatus
from exam_engine.domain.state import ScheduleState


@dataclass
class WorkloadTracker:
    """Tracks assigned invigilation duties per invigilator across days and ISO weeks."""

    _total: dict[str, int] = field(default_factory=dict)
    _daily: dict[tuple[str, date], int] = field(default_factory=dict)
    _weekly: dict[tuple[str, tuple[int, int]], int] = field(default_factory=dict)

    def total_assigned(self, invigilator_id: str) -> int:
        """Return total assigned duties (hall + chief) for `invigilator_id`."""
        return self._total.get(invigilator_id, 0)

    def daily_count(self, invigilator_id: str, exam_date: date) -> int:
        """Return number of duties assigned to `invigilator_id` on `exam_date`."""
        return self._daily.get((invigilator_id, exam_date), 0)

    def weekly_count(
        self, invigilator_id: str, iso_week_key: tuple[int, int]
    ) -> int:
        """Return number of duties assigned to `invigilator_id` in `iso_week_key`."""
        return self._weekly.get((invigilator_id, iso_week_key), 0)

    def record(self, invigilator_id: str, session: ExamSession) -> None:
        """Record one assigned duty in `session` for `invigilator_id`."""
        self._total[invigilator_id] = self._total.get(invigilator_id, 0) + 1
        d_key = (invigilator_id, session.exam_date)
        self._daily[d_key] = self._daily.get(d_key, 0) + 1
        w_key = (invigilator_id, session.iso_week_key)
        self._weekly[w_key] = self._weekly.get(w_key, 0) + 1

    @classmethod
    def from_fixed_sessions(
        cls,
        state: ScheduleState,
        exclude: AbstractSet[str] = frozenset(),
    ) -> WorkloadTracker:
        """Build WorkloadTracker from all unaffected sessions in `state` (BR-09..11)."""
        tracker = cls()
        for session_id in sorted(state.invigilation_assignments):
            if session_id in exclude:
                continue
            session = state.registry.sessions_by_id[session_id]
            for assign in state.invigilation_assignments[session_id]:
                if (
                    assign.status is StaffingStatus.ASSIGNED
                    and assign.invigilator_id is not None
                ):
                    tracker.record(assign.invigilator_id, session)
        return tracker
