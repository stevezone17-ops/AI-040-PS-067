"""Command-line entrypoint for the University Exam Timetabling Engine (Component 13)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from exam_engine.io.validators import InputValidationBundleError
from exam_engine.orchestrator import ExamEngineOrchestrator
from exam_engine.scheduling.session_generator import EmptyExamWindowError
from exam_engine.validation.validator import ScheduleIntegrityError


def build_arg_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="exam-engine",
        description="University Examination Timetabling and Hall Allocation Engine (AI-040-PS-067)",
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=None,
        help="Directory containing input CSV/JSON files (courses.csv, students.csv, etc.).",
    )
    parser.add_argument(
        "--resume-state",
        type=Path,
        default=None,
        help="Path to an existing schedule_state.json to resume incremental execution.",
    )
    parser.add_argument(
        "--commands",
        type=Path,
        default=None,
        help="Optional path to commands.json for FR-05 incremental changes.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Target output directory for generated CSV/JSON/TXT reports.",
    )
    parser.add_argument(
        "--strict-audit",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Run ALG-18 IndependentScheduleValidator audit (default: enabled).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning process exit code (0=ok, 2=input error, 3=integrity error)."""
    parser = build_arg_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    if args.input_dir is None and args.resume_state is None:
        print(
            "Error: either --input-dir or --resume-state must be specified.",
            file=sys.stderr,
        )
        return 2

    orchestrator = ExamEngineOrchestrator()
    try:
        result = orchestrator.run(
            input_dir=args.input_dir,
            output_dir=args.output_dir,
            commands_path=args.commands,
            resume_state_path=args.resume_state,
            strict_audit=args.strict_audit,
        )
    except (
        InputValidationBundleError,
        EmptyExamWindowError,
        FileNotFoundError,
        json.JSONDecodeError,
        ValueError,
    ) as exc:
        print(f"Input/Command Error: {exc}", file=sys.stderr)
        return 2
    except ScheduleIntegrityError as exc:
        print(f"Schedule Integrity Error: {exc}", file=sys.stderr)
        return 3

    final_state = result.final_state
    print(
        f"OK | version={final_state.state_version} "
        f"| scheduled_courses={len(final_state.exam_assignments)} "
        f"| commands_executed={len(final_state.change_history)} "
        f"| active_violations={len(final_state.active_violations)} "
        f"| output_dir={args.output_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
