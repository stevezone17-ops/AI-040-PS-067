"""Shared cross-module protocol contracts (docs/07_SYSTEM_ARCHITECTURE.md)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from exam_engine.domain.entities import ChangeCommand, ExamSession, HallAllocation
from exam_engine.domain.state import ProblemRegistry, ScheduleState


@runtime_checkable
class PackingResultProtocol(Protocol):
    """Result contract returned by ALG-08 hall packability checker."""

    is_feasible: bool
    allocations: tuple[HallAllocation, ...]
    failure_code: str | None


@runtime_checkable
class HallPackabilityChecker(Protocol):
    """Protocol implemented by allocation engine and injected into ALG-06 scheduler."""

    def __call__(
        self,
        session: ExamSession,
        course_codes: Sequence[str],
        registry: ProblemRegistry,
        closed_halls: frozenset[tuple[str, str]] = frozenset(),
    ) -> PackingResultProtocol | bool:
        ...


@runtime_checkable
class InputReaderProtocol(Protocol):
    """Boundary adapter contract for loading ProblemRegistry and ChangeCommands."""

    def load_problem_instance(self, input_dir: Path) -> ProblemRegistry:
        ...

    def load_commands(self, cmd_path: Path) -> tuple[ChangeCommand, ...]:
        ...


@runtime_checkable
class ReportWriterProtocol(Protocol):
    """Boundary adapter contract for deterministic output report generation."""

    def write_reports(self, state: ScheduleState, output_dir: Path) -> Any:
        ...
