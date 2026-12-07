"""Invigilator eligibility rules and external-duty buffer policy (BR-07, BR-08, EC-04, EC-05)."""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from exam_engine.domain.entities import (
    ExamSession,
    HallAllocation,
    Invigilator,
    TimeInterval,
)
from exam_engine.domain.state import ProblemRegistry
from exam_engine.invigilation.workload import WorkloadTracker

MIN_TRANSITION_BUFFER_MINUTES: int = 0
MAX_DAILY_INVIGILATION_SESSIONS: int = 2


@dataclass(frozen=True, slots=True)
class InvigilatorEligibilityPolicy:
    """Encapsulates invigilator eligibility and transition-buffer policy (AS-018..AS-022)."""

    buffer_minutes: int = MIN_TRANSITION_BUFFER_MINUTES
    max_daily_sessions: int = MAX_DAILY_INVIGILATION_SESSIONS

    def _common_checks(
        self,
        invigilator: Invigilator,
        session: ExamSession,
        duty_window: TimeInterval,
        used_in_session: AbstractSet[str],
        workload: WorkloadTracker,
    ) -> bool:
        inv_id = invigilator.invigilator_id
        if inv_id in used_in_session:
            return False
        if session.exam_date in invigilator.unavailable_dates:
            return False
        for duty_date, ext_window in invigilator.external_duties:
            if duty_date == session.exam_date and duty_window.overlaps(
                ext_window, buffer_minutes=self.buffer_minutes
            ):
                return False
        if workload.daily_count(inv_id, session.exam_date) >= self.max_daily_sessions:
            return False
        return (
            workload.weekly_count(inv_id, session.iso_week_key)
            < invigilator.max_weekly_sessions
        )

    def is_eligible_for_hall(
        self,
        invigilator: Invigilator,
        session: ExamSession,
        allocation: HallAllocation,
        used_in_session: AbstractSet[str],
        workload: WorkloadTracker,
        registry: ProblemRegistry,
    ) -> bool:
        """Return True iff `invigilator` may staff a hall slot for `allocation`."""
        banned_depts = {
            registry.courses[c_code].department
            for c_code in allocation.course_student_counts
        }
        if invigilator.department in banned_depts:
            return False
        return self._common_checks(
            invigilator,
            session,
            allocation.effective_window,
            used_in_session,
            workload,
        )

    def is_eligible_for_chief(
        self,
        invigilator: Invigilator,
        session: ExamSession,
        building_window: TimeInterval,
        used_in_session: AbstractSet[str],
        workload: WorkloadTracker,
    ) -> bool:
        """Return True iff `invigilator` may serve as BUILDING_CHIEF (AS-019)."""
        return self._common_checks(
            invigilator,
            session,
            building_window,
            used_in_session,
            workload,
        )
