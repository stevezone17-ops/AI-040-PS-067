"""Core enumerations for the examination timetabling domain (docs/08_DOMAIN_MODEL.md)."""

from __future__ import annotations

from enum import Enum


class SessionSlot(str, Enum):
    """Fixed daily examination slots (FR-02)."""

    FN = "FN"
    AN = "AN"

    @property
    def order(self) -> int:
        """Return chronological sort index within a day (FN=0, AN=1)."""
        return 0 if self is SessionSlot.FN else 1


class ColumnSlot(str, Enum):
    """Alternate-column partition for hall seating (BR-05, AS-005)."""

    SET_A_ODD = "ODD"
    SET_B_EVEN = "EVEN"

    @property
    def order(self) -> int:
        """Return deterministic sort index (ODD=0, EVEN=1)."""
        return 0 if self is ColumnSlot.SET_A_ODD else 1


class InvigilationRole(str, Enum):
    """Distinguishes hall invigilator and building chief roles (BR-07)."""

    HALL_INVIGILATOR = "HALL_INVIGILATOR"
    BUILDING_CHIEF = "BUILDING_CHIEF"

    @property
    def report_order(self) -> int:
        """Sort order for invigilation_roster.csv (BUILDING_CHIEF=0, HALL_INVIGILATOR=1)."""
        return 0 if self is InvigilationRole.BUILDING_CHIEF else 1


class StaffingStatus(str, Enum):
    """Resource staffing outcome for an invigilation slot (BR-08)."""

    ASSIGNED = "ASSIGNED"
    UNSTAFFED = "UNSTAFFED"


class ViolationCategory(str, Enum):
    """Taxonomy of schedule violations (docs/06_CONSTRAINT_CATALOGUE.md)."""

    SOFT_VIOLATION = "SOFT_VIOLATION"
    RESOURCE_SHORTAGE = "RESOURCE_SHORTAGE"
    UNSCHEDULED_COURSE = "UNSCHEDULED_COURSE"
    DISPLACEMENT_NOTICE = "DISPLACEMENT_NOTICE"
    REJECTED_CHANGE = "REJECTED_CHANGE"

    @property
    def sort_order(self) -> int:
        """Deterministic category rank for violations.json."""
        order_map = {
            ViolationCategory.SOFT_VIOLATION: 0,
            ViolationCategory.RESOURCE_SHORTAGE: 1,
            ViolationCategory.UNSCHEDULED_COURSE: 2,
            ViolationCategory.DISPLACEMENT_NOTICE: 3,
            ViolationCategory.REJECTED_CHANGE: 4,
        }
        return order_map[self]


class ChangeType(str, Enum):
    """Supported FR-05 incremental change commands."""

    POSTPONE_COURSE = "POSTPONE_COURSE"
    MARK_HALL_UNAVAILABLE = "MARK_HALL_UNAVAILABLE"
    ADD_LATE_REGISTRANT = "ADD_LATE_REGISTRANT"


class ChangeStatus(str, Enum):
    """Deterministic outcome codes for ChangeResult (FR-05)."""

    APPLIED = "APPLIED"
    REJECTED_CLASH = "REJECTED_CLASH"
    REJECTED_NO_FEASIBLE_SESSION = "REJECTED_NO_FEASIBLE_SESSION"
    REJECTED_SESSION_CAPACITY = "REJECTED_SESSION_CAPACITY"
    REJECTED_HALL_CAPACITY = "REJECTED_HALL_CAPACITY"
    REJECTED_ACCESSIBILITY_CAPACITY = "REJECTED_ACCESSIBILITY_CAPACITY"
    REJECTED_HALL_CLOSURE_INFEASIBLE = "REJECTED_HALL_CLOSURE_INFEASIBLE"
    REJECTED_INVALID_COMMAND = "REJECTED_INVALID_COMMAND"
