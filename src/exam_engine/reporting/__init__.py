"""Deterministic report generation package (ALG-20)."""

from __future__ import annotations

from pathlib import Path

from exam_engine.domain.state import ScheduleState
from exam_engine.reporting.csv_reporters import (
    write_hall_plan_csv,
    write_invigilation_roster_csv,
    write_seat_assignments_csv,
    write_timetable_csv,
)
from exam_engine.reporting.json_reporters import (
    build_change_results_doc,
    build_violations_doc,
    serialize_schedule_state,
    write_change_results_json,
    write_schedule_state_json,
    write_violations_json,
)
from exam_engine.reporting.seat_map_renderer import render_seat_maps, write_seat_maps_txt


def generate_all_reports(state: ScheduleState, output_dir: Path) -> dict[str, Path]:
    """Write all 8 deterministic report files to `output_dir` (ALG-20)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    return {
        "timetable.csv": write_timetable_csv(state, output_dir),
        "hall_plan.csv": write_hall_plan_csv(state, output_dir),
        "seat_assignments.csv": write_seat_assignments_csv(state, output_dir),
        "seat_maps.txt": write_seat_maps_txt(state, output_dir),
        "invigilation_roster.csv": write_invigilation_roster_csv(state, output_dir),
        "violations.json": write_violations_json(state, output_dir),
        "change_results.json": write_change_results_json(state, output_dir),
        "schedule_state.json": write_schedule_state_json(state, output_dir),
    }


class ReportWriter:
    """ReportWriterProtocol adapter calling generate_all_reports."""

    def write_reports(self, state: ScheduleState, output_dir: Path) -> dict[str, Path]:
        return generate_all_reports(state, output_dir)


__all__ = [
    "ReportWriter",
    "build_change_results_doc",
    "build_violations_doc",
    "generate_all_reports",
    "render_seat_maps",
    "serialize_schedule_state",
    "write_change_results_json",
    "write_hall_plan_csv",
    "write_invigilation_roster_csv",
    "write_schedule_state_json",
    "write_seat_assignments_csv",
    "write_seat_maps_txt",
    "write_timetable_csv",
    "write_violations_json",
]
