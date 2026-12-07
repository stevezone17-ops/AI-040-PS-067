"""Policy constants and encapsulation for physical hall allocation (AS-001..AS-010)."""

from __future__ import annotations

from dataclasses import dataclass

SESSION_CAPACITY_PERCENT: int = 90
SMALL_COURSE_THRESHOLD: int = 10
SPECIAL_NEEDS_EXTENSION_MINUTES: int = 20


@dataclass(frozen=True, slots=True)
class AllocationPolicy:
    """Encapsulates hall packing, merging, and accessibility policy parameters."""

    session_capacity_percent: int = SESSION_CAPACITY_PERCENT
    small_course_threshold: int = SMALL_COURSE_THRESHOLD
    special_needs_extension_minutes: int = SPECIAL_NEEDS_EXTENSION_MINUTES

    def max_session_students(self, total_available_capacity: int) -> int:
        """Compute exact integer 90% session capacity ceiling (BR-04, EC-03)."""
        return (self.session_capacity_percent * total_available_capacity) // 100
