"""Pure domain kernel package for exam_engine."""

from __future__ import annotations

from exam_engine.domain.entities import (
    Building,
    ChangeCommand,
    ChangeResult,
    Course,
    Enrolment,
    ExamAssignment,
    ExamSession,
    ExamWindow,
    Hall,
    HallAllocation,
    InvigilationAssignment,
    Invigilator,
    SeatAssignment,
    Student,
    TimeInterval,
    Violation,
)
from exam_engine.domain.enums import (
    ChangeStatus,
    ChangeType,
    ColumnSlot,
    InvigilationRole,
    SessionSlot,
    StaffingStatus,
    ViolationCategory,
)
from exam_engine.domain.protocols import (
    HallPackabilityChecker,
    InputReaderProtocol,
    PackingResultProtocol,
    ReportWriterProtocol,
)
from exam_engine.domain.state import ProblemRegistry, ScheduleState

__all__ = [
    "Building",
    "ChangeCommand",
    "ChangeResult",
    "ChangeStatus",
    "ChangeType",
    "ColumnSlot",
    "Course",
    "Enrolment",
    "ExamAssignment",
    "ExamSession",
    "ExamWindow",
    "Hall",
    "HallAllocation",
    "HallPackabilityChecker",
    "InputReaderProtocol",
    "InvigilationAssignment",
    "InvigilationRole",
    "Invigilator",
    "PackingResultProtocol",
    "ProblemRegistry",
    "ReportWriterProtocol",
    "ScheduleState",
    "SeatAssignment",
    "SessionSlot",
    "StaffingStatus",
    "Student",
    "TimeInterval",
    "Violation",
    "ViolationCategory",
]
