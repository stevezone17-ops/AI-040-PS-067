"""Hall allocation, merging, seating, and accessibility package (M3)."""

from __future__ import annotations

from exam_engine.allocation.accessibility import (
    HallDraft,
    allocate_ground_floor_special_needs,
    compute_hall_effective_window,
)
from exam_engine.allocation.hall_allocator import (
    PackingResult,
    allocate_halls,
    check_and_pack_session,
)
from exam_engine.allocation.merge_policy import merge_small_courses
from exam_engine.allocation.policies import (
    SESSION_CAPACITY_PERCENT,
    SMALL_COURSE_THRESHOLD,
    SPECIAL_NEEDS_EXTENSION_MINUTES,
    AllocationPolicy,
)
from exam_engine.allocation.seat_assigner import assign_seats, fill_column_set

__all__ = [
    "SESSION_CAPACITY_PERCENT",
    "SMALL_COURSE_THRESHOLD",
    "SPECIAL_NEEDS_EXTENSION_MINUTES",
    "AllocationPolicy",
    "HallDraft",
    "PackingResult",
    "allocate_ground_floor_special_needs",
    "allocate_halls",
    "assign_seats",
    "check_and_pack_session",
    "compute_hall_effective_window",
    "fill_column_set",
    "merge_small_courses",
]
