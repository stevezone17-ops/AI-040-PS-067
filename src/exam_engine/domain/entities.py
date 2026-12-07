"""Immutable domain entities and value objects (docs/08_DOMAIN_MODEL.md)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType

from exam_engine.domain.enums import (
    ChangeStatus,
    ChangeType,
    InvigilationRole,
    SessionSlot,
    StaffingStatus,
    ViolationCategory,
)


@dataclass(frozen=True, slots=True)
class TimeInterval:
    """Exact minute-from-midnight interval [start_minutes, end_minutes) (EC-05)."""

    start_minutes: int
    end_minutes: int

    def __post_init__(self) -> None:
        if not (0 <= self.start_minutes < self.end_minutes <= 1440):
            raise ValueError(
                f"Invalid TimeInterval [{self.start_minutes}, {self.end_minutes}); "
                "must satisfy 0 <= start < end <= 1440."
            )

    def overlaps(self, other: TimeInterval, buffer_minutes: int = 0) -> bool:
        """Return True iff [start, end) overlaps `other` considering transition buffer."""
        if buffer_minutes < 0:
            raise ValueError("buffer_minutes must be >= 0")
        return (
            self.start_minutes < other.end_minutes + buffer_minutes
            and other.start_minutes < self.end_minutes + buffer_minutes
        )

    def format_hhmm(self) -> tuple[str, str]:
        """Format interval bounds as ('HH:MM', 'HH:MM')."""
        s_h, s_m = divmod(self.start_minutes, 60)
        e_h, e_m = divmod(self.end_minutes, 60)
        return f"{s_h:02d}:{s_m:02d}", f"{e_h:02d}:{e_m:02d}"


@dataclass(frozen=True, slots=True)
class Student:
    """Registered university examinee."""

    register_number: str
    programme: str
    semester: int
    special_needs: bool = False
    backlog_consent: bool = False
    is_late_registrant: bool = False

    def __post_init__(self) -> None:
        if not self.register_number:
            raise ValueError("Student.register_number must be non-empty.")
        if not self.programme:
            raise ValueError("Student.programme must be non-empty.")
        if self.semester < 1:
            raise ValueError("Student.semester must be >= 1.")


@dataclass(frozen=True, slots=True)
class Course:
    """Academic course requiring a single examination session."""

    course_code: str
    title: str = ""
    department: str = ""
    semester: int = 1
    credits: int = 4
    duration_hours: int = 3
    is_supplementary: bool = False

    def __post_init__(self) -> None:
        if not self.course_code:
            raise ValueError("Course.course_code must be non-empty.")
        if not self.department:
            raise ValueError("Course.department must be non-empty.")
        if self.semester < 1:
            raise ValueError("Course.semester must be >= 1.")
        if self.credits < 0:
            raise ValueError("Course.credits must be >= 0.")
        if self.duration_hours not in (2, 3):
            raise ValueError("Course.duration_hours must be 2 or 3.")

    @property
    def is_core(self) -> bool:
        """A course is core iff credits >= 4 (BR-02)."""
        return self.credits >= 4


@dataclass(frozen=True, slots=True)
class Enrolment:
    """Canonical association linking one Student to one Course."""

    register_number: str
    course_code: str
    is_backlog: bool = False


@dataclass(frozen=True, slots=True)
class Building:
    """Groups physical examination halls located in the same building (BR-07)."""

    building_code: str
    hall_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.building_code:
            raise ValueError("Building.building_code must be non-empty.")
        if not self.hall_ids:
            raise ValueError("Building.hall_ids must contain at least one hall_id.")


@dataclass(frozen=True, slots=True)
class Hall:
    """Physical examination room with 2D grid geometry and floor accessibility."""

    hall_id: str
    building_code: str
    floor: int
    rows: int
    columns: int
    capacity: int

    def __post_init__(self) -> None:
        if not self.hall_id:
            raise ValueError("Hall.hall_id must be non-empty.")
        if not self.building_code:
            raise ValueError("Hall.building_code must be non-empty.")
        if self.floor < 0:
            raise ValueError("Hall.floor must be >= 0.")
        if self.rows < 1 or self.columns < 1:
            raise ValueError("Hall rows and columns must be >= 1.")
        if not (1 <= self.capacity <= self.rows * self.columns):
            raise ValueError(
                f"Hall {self.hall_id} capacity {self.capacity} must satisfy "
                f"1 <= capacity <= rows * columns ({self.rows * self.columns})."
            )

    @property
    def is_ground_floor(self) -> bool:
        """Return True iff hall is on ground floor (floor == 0, BR-06)."""
        return self.floor == 0

    @property
    def odd_col_capacity(self) -> int:
        """Maximum seats available in odd column set A (1, 3, 5, ...)."""
        return min(self.capacity, self.rows * ((self.columns + 1) // 2))

    @property
    def even_col_capacity(self) -> int:
        """Maximum seats available in even column set B (2, 4, 6, ...)."""
        return min(self.capacity, self.rows * (self.columns // 2))


@dataclass(frozen=True, slots=True)
class Invigilator:
    """Faculty/staff member eligible for hall or building chief duties."""

    invigilator_id: str
    name: str = ""
    department: str = ""
    max_weekly_sessions: int = 6
    unavailable_dates: frozenset[date] = field(default_factory=frozenset)
    external_duties: tuple[tuple[date, TimeInterval], ...] = ()

    def __post_init__(self) -> None:
        if not self.invigilator_id:
            raise ValueError("Invigilator.invigilator_id must be non-empty.")
        if not self.department:
            raise ValueError("Invigilator.department must be non-empty.")
        if not (4 <= self.max_weekly_sessions <= 8):
            raise ValueError(
                f"Invigilator {self.invigilator_id} max_weekly_sessions "
                f"({self.max_weekly_sessions}) must be in 4..8."
            )


@dataclass(frozen=True, slots=True)
class ExamWindow:
    """Master calendar boundaries, holidays, and closed slots."""

    start_date: date
    end_date: date
    holidays: frozenset[date] = field(default_factory=frozenset)
    closed_slots: frozenset[tuple[date, SessionSlot]] = field(default_factory=frozenset)
    window_id: str = "MAIN_WINDOW"


@dataclass(frozen=True, slots=True)
class ExamSession:
    """Concrete chronological (date, slot) examination session."""

    session_id: str
    session_index: int
    exam_date: date
    slot: SessionSlot
    base_window: TimeInterval
    is_supplementary_window_date: bool
    iso_week_key: tuple[int, int]


@dataclass(frozen=True, slots=True)
class ExamAssignment:
    """Assignment of one Course to one ExamSession."""

    course_code: str
    session_id: str
    used_gap_soft_fallback: bool = False
    displaced_by_change_id: str | None = None


@dataclass(frozen=True, slots=True)
class HallAllocation:
    """Occupancy of one Hall during one ExamSession (up to 2 matching-duration courses)."""

    session_id: str
    hall_id: str
    building_code: str
    duration_hours: int
    slot_a_course: str
    slot_b_course: str | None
    course_student_counts: Mapping[str, int]
    has_special_needs: bool
    effective_window: TimeInterval

    def __post_init__(self) -> None:
        sorted_counts = {k: int(self.course_student_counts[k]) for k in sorted(self.course_student_counts)}
        object.__setattr__(self, "course_student_counts", MappingProxyType(sorted_counts))

    @property
    def total_students(self) -> int:
        """Total occupied seats across courses in this hall."""
        return sum(self.course_student_counts.values())

    @property
    def required_invigilators(self) -> int:
        """BR-07 required hall invigilators: max(1, ceil(total_students / 30))."""
        return max(1, (self.total_students + 29) // 30)


@dataclass(frozen=True, slots=True)
class SeatAssignment:
    """Individual student placement at exact (row, column) coordinates."""

    session_id: str
    hall_id: str
    row: int
    column: int
    seat_number: int
    seat_label: str
    course_code: str
    register_number: str
    is_special_needs: bool


@dataclass(frozen=True, slots=True)
class InvigilationAssignment:
    """Single staffing slot (Hall Invigilator or Building Chief) in a session."""

    assignment_id: str
    session_id: str
    role: InvigilationRole
    building_code: str
    hall_id: str | None
    slot_index: int
    status: StaffingStatus
    invigilator_id: str | None
    duty_window: TimeInterval


@dataclass(frozen=True, slots=True)
class Violation:
    """Structured audit record for soft violations, shortages, displacements, or rejections."""

    category: ViolationCategory
    code: str
    rule_id: str
    entity_ids: tuple[str, ...]
    message: str
    session_id: str | None = None
    source_command_id: str | None = None
    violation_id: str = ""


@dataclass(frozen=True, slots=True)
class ChangeCommand:
    """Typed representation of an FR-05 incremental change request."""

    command_id: str
    sequence_no: int
    change_type: ChangeType
    course_code: str | None = None
    min_target_date: date | None = None
    hall_id: str | None = None
    target_session_ids: tuple[str, ...] = ()
    student_payload: Student | None = None
    late_enrolments: tuple[Enrolment, ...] = ()
    reason: str = ""


@dataclass(frozen=True, slots=True)
class ChangeResult:
    """Immutable audit record of executing one ChangeCommand."""

    command_id: str
    change_type: ChangeType
    status: ChangeStatus
    affected_sessions: tuple[str, ...] = ()
    conflicting_courses: tuple[str, ...] = ()
    displaced_courses: tuple[tuple[str, str, str], ...] = ()
    unaffected_sessions_verified: bool = True
    reason: str = ""
