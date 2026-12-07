"""M9 regression tests: PYTHONHASHSEED determinism, CSV permutation, and 120-course scale."""

from __future__ import annotations

import csv
import hashlib
import os
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from exam_engine.domain.entities import (
    ChangeCommand,
    Course,
    Enrolment,
    ExamWindow,
    Hall,
    Invigilator,
    Student,
)
from exam_engine.domain.enums import ChangeType
from exam_engine.domain.state import ProblemRegistry
from exam_engine.orchestrator import apply_commands, synthesize_initial_schedule
from exam_engine.scheduling.session_generator import generate_sessions
from exam_engine.validation.validator import IndependentScheduleValidator


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_tc108_cross_process_pythonhashseed_determinism(tmp_path: Path) -> None:
    """TC-108: Subprocess CLI runs with PYTHONHASHSEED=1 vs 8675309 yield identical digests."""
    repo_root = Path(__file__).resolve().parents[2]
    syn_dir = repo_root / "data" / "synthetic" / "syn_01_clean_minimal"
    out_1 = tmp_path / "seed_1"
    out_2 = tmp_path / "seed_8675309"

    for seed_val, out_dir in (("1", out_1), ("8675309", out_2)):
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = seed_val
        env["PYTHONPATH"] = str(repo_root / "src")
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "exam_engine.cli",
                "--input-dir",
                str(syn_dir),
                "--commands",
                str(syn_dir / "commands.json"),
                "--output-dir",
                str(out_dir),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        assert proc.returncode == 0

    for fname in (
        "timetable.csv",
        "hall_plan.csv",
        "seat_assignments.csv",
        "seat_maps.txt",
        "invigilation_roster.csv",
        "violations.json",
        "change_results.json",
        "schedule_state.json",
    ):
        assert _sha256_file(out_1 / fname) == _sha256_file(out_2 / fname), (
            f"Non-deterministic output detected for {fname}"
        )


def test_tc109_csv_row_permutation_invariance(tmp_path: Path) -> None:
    """TC-109: Reversing CSV rows across all input files produces identical outputs."""
    repo_root = Path(__file__).resolve().parents[2]
    syn_dir = repo_root / "data" / "synthetic" / "syn_01_clean_minimal"
    rev_dir = tmp_path / "reversed_input"
    rev_dir.mkdir()

    for csv_name in (
        "courses.csv",
        "students.csv",
        "enrolments.csv",
        "halls.csv",
        "invigilators.csv",
    ):
        with (syn_dir / csv_name).open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
        header, body = rows[0], list(reversed(rows[1:]))
        with (rev_dir / csv_name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(header)
            writer.writerows(body)

    (rev_dir / "exam_window.json").write_bytes((syn_dir / "exam_window.json").read_bytes())

    out_orig = tmp_path / "out_orig"
    out_rev = tmp_path / "out_rev"
    for in_d, out_d in ((syn_dir, out_orig), (rev_dir, out_rev)):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(repo_root / "src")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "exam_engine.cli",
                "--input-dir",
                str(in_d),
                "--commands",
                str(syn_dir / "commands.json"),
                "--output-dir",
                str(out_d),
            ],
            env=env,
            check=True,
        )

    for fname in (
        "timetable.csv",
        "hall_plan.csv",
        "seat_assignments.csv",
        "seat_maps.txt",
        "invigilation_roster.csv",
        "violations.json",
        "change_results.json",
        "schedule_state.json",
    ):
        assert _sha256_file(out_orig / fname) == _sha256_file(out_rev / fname)


def test_tc111_full_scale_120_courses_2500_students_8_commands_under_5s() -> None:
    """TC-111: 120 courses, 2,500 students, 18 halls, 90 invigilators, 12 days, 8 commands < 5.0 s."""
    start = date(2026, 12, 1)
    window = ExamWindow(
        start_date=start,
        end_date=start + timedelta(days=11),
        holidays=frozenset({start + timedelta(days=5), start + timedelta(days=9)}),
    )
    sessions = generate_sessions(window)

    depts = ("CSE", "ECE", "AIML", "MEC", "CIV", "BIO")
    courses: dict[str, Course] = {}
    for i in range(120):
        dept = depts[i % len(depts)]
        code = f"{dept}{100 + i}"
        courses[code] = Course(
            course_code=code,
            title=code,
            department=dept,
            semester=(i % 4) + 1,
            credits=4 if i % 2 == 0 else 3,
            duration_hours=3 if i % 3 != 0 else 2,
            is_supplementary=(i >= 114),
        )

    students: dict[str, Student] = {}
    enrolments: list[Enrolment] = []
    course_list = list(courses.values())
    for s_idx in range(2500):
        reg_no = f"246{s_idx:04d}"
        dept = depts[s_idx % len(depts)]
        sem = (s_idx % 4) + 1
        students[reg_no] = Student(
            register_number=reg_no,
            programme=f"BTech-{dept}",
            semester=sem,
            special_needs=(s_idx % 125 == 0),
            backlog_consent=(s_idx % 5 == 0),
        )
        # 5 courses per student from coherent cohort slice to keep clashes realistic
        cohort_courses = [
            c for c in course_list if c.department == dept and not c.is_supplementary
        ]
        for offset in range(5):
            c = cohort_courses[(s_idx // 50 + offset) % len(cohort_courses)]
            if all(e.course_code != c.course_code for e in enrolments[-offset:]):
                enrolments.append(
                    Enrolment(register_number=reg_no, course_code=c.course_code)
                )

    # Ensure supplementary courses also have students
    for sup_c in [c for c in course_list if c.is_supplementary]:
        for k in range(15):
            reg_no = f"246{k:04d}"
            enrolments.append(
                Enrolment(register_number=reg_no, course_code=sup_c.course_code, is_backlog=True)
            )

    halls: dict[str, Hall] = {}
    for h_idx in range(18):
        bldg = f"BLOCK-{(h_idx // 6) + 1}"
        halls[f"H-{h_idx + 1:02d}"] = Hall(
            hall_id=f"H-{h_idx + 1:02d}",
            building_code=bldg,
            floor=0 if h_idx < 6 else 1,
            rows=10,
            columns=8,
            capacity=80,
        )

    invigilators: dict[str, Invigilator] = {}
    inv_depts = ("PHY", "MAT", "CHM", "ENG", "HUM", "ECO")
    for v_idx in range(90):
        invigilators[f"INV-{v_idx + 1:03d}"] = Invigilator(
            invigilator_id=f"INV-{v_idx + 1:03d}",
            name=f"Prof {v_idx + 1}",
            department=inv_depts[v_idx % len(inv_depts)],
            max_weekly_sessions=8,
        )

    registry = ProblemRegistry.build(
        courses=courses,
        students=students,
        enrolments=enrolments,
        halls=halls,
        invigilators=invigilators,
        exam_window=window,
        sessions=sessions,
    )

    t0 = time.perf_counter()
    init_state = synthesize_initial_schedule(registry, strict_audit=True)

    scheduled = sorted(init_state.exam_assignments.keys())
    cmds = [
        ChangeCommand(
            command_id="SCALE-1",
            sequence_no=1,
            change_type=ChangeType.POSTPONE_COURSE,
            course_code=scheduled[0],
        ),
        ChangeCommand(
            command_id="SCALE-2",
            sequence_no=2,
            change_type=ChangeType.MARK_HALL_UNAVAILABLE,
            hall_id="H-18",
            target_session_ids=(init_state.exam_assignments[scheduled[1]].session_id,),
        ),
        ChangeCommand(
            command_id="SCALE-3",
            sequence_no=3,
            change_type=ChangeType.ADD_LATE_REGISTRANT,
            student_payload=Student("2469991", "BTech-CSE", 1),
            late_enrolments=(Enrolment("2469991", scheduled[2]),),
        ),
        ChangeCommand(
            command_id="SCALE-4",
            sequence_no=4,
            change_type=ChangeType.ADD_LATE_REGISTRANT,
            student_payload=Student("2469992", "BTech-ECE", 1, special_needs=True),
            late_enrolments=(Enrolment("2469992", scheduled[3]),),
        ),
        ChangeCommand(
            command_id="SCALE-5",
            sequence_no=5,
            change_type=ChangeType.POSTPONE_COURSE,
            course_code=scheduled[4],
        ),
        ChangeCommand(
            command_id="SCALE-6",
            sequence_no=6,
            change_type=ChangeType.MARK_HALL_UNAVAILABLE,
            hall_id="H-17",
            target_session_ids=(sessions[-1].session_id,),
        ),
        ChangeCommand(
            command_id="SCALE-7",
            sequence_no=7,
            change_type=ChangeType.ADD_LATE_REGISTRANT,
            student_payload=Student("2469993", "BTech-AIML", 1),
            late_enrolments=(Enrolment("2469993", scheduled[5]),),
        ),
        ChangeCommand(
            command_id="SCALE-8",
            sequence_no=8,
            change_type=ChangeType.POSTPONE_COURSE,
            course_code="NON_EXISTENT",
        ),
    ]
    final_state = apply_commands(init_state, cmds)
    elapsed = time.perf_counter() - t0

    assert elapsed < 5.0, f"Full-scale run took {elapsed:.3f}s (>= 5.0s limit)"
    assert IndependentScheduleValidator().validate(final_state).is_hard_valid is True
    assert len(final_state.change_history) == 8
