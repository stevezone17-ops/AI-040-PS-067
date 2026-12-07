"""Policy isolation for incremental change management (AS-025..AS-031)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ChangePolicy:
    """Encapsulates incremental recomputation policies for BR-09..BR-11."""

    allow_soft_gap_fallback: bool = True
    atomic_late_registration: bool = True
    strict_hash_verification: bool = True
    preserve_existing_valid_staff: bool = True
