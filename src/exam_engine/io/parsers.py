"""ALG-01: CSV/JSON input parsers, command loader, and schedule_state.json reader."""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from typing import Any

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
    InvigilationRole,
    SessionSlot,
    StaffingStatus,
    ViolationCategory,
)
from exam_engine.domain.state import ProblemRegistry, ScheduleState
from exam_engine.io.validators import (
    InputValidationBundleError,
    InputValidationError,
    normalize_id,
    parse_bool,
    parse_external_duties,
    parse_iso_date,
)
from exam_engine.scheduling.session_generator import (
    EmptyExamWindowError,
    generate_sessions,
)


def _read_csv_rows(path: Path, errors: list[InputValidationError]) -> list[tuple[int, dict[str, str]]]:
    """Read UTF-8 CSV rows returning (1-based row number, row dict)."""
    if not path.exists():
        errors.append(
            InputValidationError(path.name, 0, "ERR_MISSING_FILE", f"Missing required file: {path.name}")
        )
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            errors.append(
                InputValidationError(path.name, 1, "ERR_MISSING_REQUIRED_FIELD", "Empty CSV header.")
            )
            return []
        return [(idx, dict(row)) for idx, row in enumerate(reader, start=2)]


def load_problem_instance(input_dir: Path) -> ProblemRegistry:
    """Parse and validate CSV/JSON files in `input_dir` into ProblemRegistry (ALG-01)."""
    errors: list[InputValidationError] = []

    # 1. courses.csv
    courses: dict[str, Course] = {}
    for row_no, row in _read_csv_rows(input_dir / "courses.csv", errors):
        code = normalize_id(row.get("course_code", ""))
        dept = normalize_id(row.get("department", ""))
        if not code or not dept:
            errors.append(
                InputValidationError("courses.csv", row_no, "ERR_MISSING_REQUIRED_FIELD", "Missing course_code or department.")
            )
            continue
        if code in courses:
            errors.append(
                InputValidationError("courses.csv", row_no, "ERR_DUPLICATE_KEY", f"Duplicate course_code {code}.")
            )
            continue
        try:
            sem = int(row.get("semester", "0").strip())
            credits = int(row.get("credits", "-1").strip())
            duration = int(row.get("duration_hours", "0").strip())
            is_supp = parse_bool(row.get("is_supplementary", "false"), default=False)
            courses[code] = Course(
                course_code=code,
                title=row.get("title", "").strip(),
                department=dept,
                semester=sem,
                credits=credits,
                duration_hours=duration,
                is_supplementary=is_supp,
            )
        except ValueError as exc:
            errors.append(
                InputValidationError("courses.csv", row_no, "ERR_INVALID_COURSE", str(exc))
            )

    # 2. students.csv
    students: dict[str, Student] = {}
    declared_backlogs: dict[str, set[str]] = {}
    for row_no, row in _read_csv_rows(input_dir / "students.csv", errors):
        reg_no = normalize_id(row.get("register_number", ""))
        prog = row.get("programme", "").strip()
        if not reg_no or not prog:
            errors.append(
                InputValidationError("students.csv", row_no, "ERR_MISSING_REQUIRED_FIELD", "Missing register_number or programme.")
            )
            continue
        if reg_no in students:
            errors.append(
                InputValidationError("students.csv", row_no, "ERR_DUPLICATE_KEY", f"Duplicate register_number {reg_no}.")
            )
            continue
        try:
            sem = int(row.get("semester", "0").strip())
            sn = parse_bool(row.get("special_needs", "false"), default=False)
            consent = parse_bool(row.get("backlog_consent", "false"), default=False)
            students[reg_no] = Student(
                register_number=reg_no,
                programme=prog,
                semester=sem,
                special_needs=sn,
                backlog_consent=consent,
                is_late_registrant=False,
            )
            raw_bl = row.get("backlog_courses", "").strip()
            if raw_bl:
                bl_codes = {normalize_id(tok) for tok in raw_bl.split("|") if tok.strip()}
                for c_code in sorted(bl_codes):
                    if c_code not in courses:
                        errors.append(
                            InputValidationError(
                                "students.csv",
                                row_no,
                                "ERR_UNKNOWN_REFERENCE",
                                f"Unknown backlog course {c_code} for student {reg_no}.",
                            )
                        )
                declared_backlogs[reg_no] = bl_codes
        except ValueError as exc:
            errors.append(
                InputValidationError("students.csv", row_no, "ERR_INVALID_STUDENT", str(exc))
            )

    # 3. halls.csv
    halls: dict[str, Hall] = {}
    for row_no, row in _read_csv_rows(input_dir / "halls.csv", errors):
        hall_id = normalize_id(row.get("hall_id", ""))
        bldg = normalize_id(row.get("building_code", ""))
        if not hall_id or not bldg:
            errors.append(
                InputValidationError("halls.csv", row_no, "ERR_MISSING_REQUIRED_FIELD", "Missing hall_id or building_code.")
            )
            continue
        if hall_id in halls:
            errors.append(
                InputValidationError("halls.csv", row_no, "ERR_DUPLICATE_KEY", f"Duplicate hall_id {hall_id}.")
            )
            continue
        try:
            floor = int(row.get("floor", "-1").strip())
            rows_n = int(row.get("rows", "0").strip())
            cols_n = int(row.get("columns", "0").strip())
            cap = int(row.get("capacity", "0").strip())
            halls[hall_id] = Hall(
                hall_id=hall_id,
                building_code=bldg,
                floor=floor,
                rows=rows_n,
                columns=cols_n,
                capacity=cap,
            )
        except ValueError as exc:
            errors.append(
                InputValidationError("halls.csv", row_no, "ERR_INVALID_HALL_DIMENSIONS", str(exc))
            )

    # 4. invigilators.csv
    invigilators: dict[str, Invigilator] = {}
    for row_no, row in _read_csv_rows(input_dir / "invigilators.csv", errors):
        inv_id = normalize_id(row.get("invigilator_id", ""))
        dept = normalize_id(row.get("department", ""))
        if not inv_id or not dept:
            errors.append(
                InputValidationError("invigilators.csv", row_no, "ERR_MISSING_REQUIRED_FIELD", "Missing invigilator_id or department.")
            )
            continue
        if inv_id in invigilators:
            errors.append(
                InputValidationError("invigilators.csv", row_no, "ERR_DUPLICATE_KEY", f"Duplicate invigilator_id {inv_id}.")
            )
            continue
        try:
            max_wk = int(row.get("max_weekly_sessions", "0").strip())
            raw_unavail = row.get("unavailable_dates", "").strip()
            unavail = frozenset(
                parse_iso_date(tok) for tok in raw_unavail.split("|") if tok.strip()
            )
            ext_duties = parse_external_duties(row.get("external_duties", ""))
            invigilators[inv_id] = Invigilator(
                invigilator_id=inv_id,
                name=row.get("name", "").strip(),
                department=dept,
                max_weekly_sessions=max_wk,
                unavailable_dates=unavail,
                external_duties=ext_duties,
            )
        except ValueError as exc:
            errors.append(
                InputValidationError("invigilators.csv", row_no, "ERR_INVALID_INVIGILATOR", str(exc))
            )

    # 5. enrolments.csv
    enrolments: list[Enrolment] = []
    seen_enrols: set[tuple[str, str]] = set()
    for row_no, row in _read_csv_rows(input_dir / "enrolments.csv", errors):
        reg_no = normalize_id(row.get("register_number", ""))
        c_code = normalize_id(row.get("course_code", ""))
        if not reg_no or not c_code:
            errors.append(
                InputValidationError("enrolments.csv", row_no, "ERR_MISSING_REQUIRED_FIELD", "Missing register_number or course_code.")
            )
            continue
        key = (reg_no, c_code)
        if reg_no not in students or c_code not in courses:
            errors.append(
                InputValidationError(
                    "enrolments.csv",
                    row_no,
                    "ERR_UNKNOWN_REFERENCE",
                    f"Unknown reference in enrolment {key}.",
                )
            )
            continue
        if key in seen_enrols:
            errors.append(
                InputValidationError(
                    "enrolments.csv",
                    row_no,
                    "ERR_DUPLICATE_ENROLMENT",
                    f"Duplicate enrolment {key}.",
                )
            )
            continue
        try:
            is_bl = (
                parse_bool(row.get("is_backlog", "false"), default=False)
                or (c_code in declared_backlogs.get(reg_no, set()))
                or courses[c_code].is_supplementary
            )
            seen_enrols.add(key)
            enrolments.append(
                Enrolment(register_number=reg_no, course_code=c_code, is_backlog=is_bl)
            )
        except ValueError as exc:
            errors.append(
                InputValidationError("enrolments.csv", row_no, "ERR_INVALID_ENROLMENT", str(exc))
            )

    # 6. exam_window.json
    win_path = input_dir / "exam_window.json"
    exam_window: ExamWindow | None = None
    sessions: tuple[ExamSession, ...] = ()
    if not win_path.exists():
        errors.append(
            InputValidationError("exam_window.json", 0, "ERR_MISSING_FILE", "Missing exam_window.json")
        )
    else:
        try:
            win_raw = json.loads(win_path.read_text(encoding="utf-8"))
            start_d = parse_iso_date(win_raw["start_date"])
            end_d = parse_iso_date(win_raw["end_date"])
            holidays = frozenset(parse_iso_date(d) for d in win_raw.get("holidays", []))
            closed_slots = frozenset(
                (parse_iso_date(item["date"]), SessionSlot(normalize_id(item["slot"])))
                for item in win_raw.get("closed_slots", [])
            )
            exam_window = ExamWindow(
                start_date=start_d,
                end_date=end_d,
                holidays=holidays,
                closed_slots=closed_slots,
                window_id=str(win_raw.get("window_id", "MAIN_WINDOW")),
            )
            if end_d < start_d:
                raise EmptyExamWindowError("ERR_EMPTY_EXAM_WINDOW: end_date < start_date.")
            sessions = generate_sessions(exam_window)
        except EmptyExamWindowError as exc:
            errors.append(
                InputValidationError("exam_window.json", 1, "ERR_EMPTY_EXAM_WINDOW", str(exc))
            )
        except (KeyError, ValueError, TypeError) as exc:
            errors.append(
                InputValidationError("exam_window.json", 1, "ERR_INVALID_EXAM_WINDOW", str(exc))
            )

    if errors or exam_window is None:
        raise InputValidationBundleError(tuple(errors))

    return ProblemRegistry.build(
        courses=courses,
        students=students,
        enrolments=enrolments,
        halls=halls,
        invigilators=invigilators,
        exam_window=exam_window,
        sessions=sessions,
    )


def load_commands(cmd_path: Path) -> tuple[ChangeCommand, ...]:
    """Load and validate ChangeCommand sequence from `commands.json`."""
    errors: list[InputValidationError] = []
    if not cmd_path.exists():
        raise InputValidationBundleError(
            (InputValidationError(cmd_path.name, 0, "ERR_MISSING_FILE", f"Missing commands file: {cmd_path}"),)
        )
    raw = json.loads(cmd_path.read_text(encoding="utf-8"))
    items = raw.get("commands", []) if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise InputValidationBundleError(
            (InputValidationError(cmd_path.name, 1, "ERR_INVALID_COMMANDS", "commands must be a JSON array."),)
        )

    commands: list[ChangeCommand] = []
    seen_ids: set[str] = set()
    for idx, entry in enumerate(items, start=1):
        if not isinstance(entry, dict):
            errors.append(
                InputValidationError(cmd_path.name, idx, "ERR_INVALID_COMMANDS", "Command entry must be object.")
            )
            continue
        cmd_id = str(entry.get("command_id", "")).strip()
        if not cmd_id:
            errors.append(
                InputValidationError(cmd_path.name, idx, "ERR_MISSING_REQUIRED_FIELD", "Missing command_id.")
            )
            continue
        if cmd_id in seen_ids:
            errors.append(
                InputValidationError(cmd_path.name, idx, "ERR_DUPLICATE_KEY", f"Duplicate command_id {cmd_id}.")
            )
            continue
        seen_ids.add(cmd_id)

        try:
            c_type = ChangeType(str(entry["type"]).strip().upper())
        except (KeyError, ValueError) as exc:
            errors.append(
                InputValidationError(cmd_path.name, idx, "ERR_INVALID_COMMAND_TYPE", str(exc))
            )
            continue

        reason = str(entry.get("reason", "") or "")
        if c_type is ChangeType.POSTPONE_COURSE:
            raw_code = entry.get("course_code")
            c_code = normalize_id(str(raw_code)) if raw_code else None
            raw_min_d = entry.get("min_target_date")
            min_d = parse_iso_date(str(raw_min_d)) if raw_min_d else None
            commands.append(
                ChangeCommand(
                    command_id=cmd_id,
                    sequence_no=idx,
                    change_type=c_type,
                    course_code=c_code,
                    min_target_date=min_d,
                    reason=reason,
                )
            )
        elif c_type is ChangeType.MARK_HALL_UNAVAILABLE:
            raw_hall = entry.get("hall_id")
            h_id = normalize_id(str(raw_hall)) if raw_hall else None
            raw_targets = entry.get("target_sessions", entry.get("target_session_ids", []))
            targets = tuple(str(s).strip() for s in raw_targets)
            commands.append(
                ChangeCommand(
                    command_id=cmd_id,
                    sequence_no=idx,
                    change_type=c_type,
                    hall_id=h_id,
                    target_session_ids=targets,
                    reason=reason,
                )
            )
        else:  # ADD_LATE_REGISTRANT
            stu_raw = entry.get("student")
            stu_obj: Student | None = None
            reg_no: str | None = None
            if isinstance(stu_raw, dict):
                reg_no = normalize_id(str(stu_raw.get("register_number", "")))
                try:
                    stu_obj = Student(
                        register_number=reg_no,
                        programme=str(stu_raw.get("programme", "")).strip(),
                        semester=int(stu_raw.get("semester", 1)),
                        special_needs=parse_bool(stu_raw.get("special_needs", False)),
                        backlog_consent=parse_bool(stu_raw.get("backlog_consent", False)),
                        is_late_registrant=True,
                    )
                except ValueError as exc:
                    errors.append(
                        InputValidationError(cmd_path.name, idx, "ERR_INVALID_STUDENT", str(exc))
                    )
                    continue
            elif entry.get("register_number"):
                reg_no = normalize_id(str(entry["register_number"]))

            raw_enrols = entry.get("enrolments", entry.get("late_enrolments", []))
            late_enrols: list[Enrolment] = []
            for item in raw_enrols:
                if isinstance(item, str):
                    e_course = normalize_id(item)
                    e_bl = False
                    e_reg = reg_no or ""
                else:
                    e_course = normalize_id(str(item.get("course_code", "")))
                    e_bl = parse_bool(item.get("is_backlog", False))
                    e_reg = normalize_id(str(item.get("register_number", reg_no or "")))
                late_enrols.append(
                    Enrolment(
                        register_number=e_reg,
                        course_code=e_course,
                        is_backlog=e_bl,
                    )
                )

            commands.append(
                ChangeCommand(
                    command_id=cmd_id,
                    sequence_no=idx,
                    change_type=c_type,
                    student_payload=stu_obj,
                    late_enrolments=tuple(late_enrols),
                    reason=reason,
                )
            )

    if errors:
        raise InputValidationBundleError(tuple(errors))
    return tuple(commands)


def load_schedule_state(state_path: Path) -> ScheduleState:
    """Reconstruct an immutable ScheduleState from canonical `schedule_state.json` (TC-112)."""
    data: dict[str, Any] = json.loads(state_path.read_text(encoding="utf-8"))
    reg_raw = data["registry"]

    courses = {
        k: Course(
            course_code=v["course_code"],
            title=v.get("title", ""),
            department=v["department"],
            semester=int(v["semester"]),
            credits=int(v["credits"]),
            duration_hours=int(v["duration_hours"]),
            is_supplementary=bool(v.get("is_supplementary", False)),
        )
        for k, v in reg_raw["courses"].items()
    }
    students = {
        k: Student(
            register_number=v["register_number"],
            programme=v["programme"],
            semester=int(v["semester"]),
            special_needs=bool(v.get("special_needs", False)),
            backlog_consent=bool(v.get("backlog_consent", False)),
            is_late_registrant=bool(v.get("is_late_registrant", False)),
        )
        for k, v in reg_raw["students"].items()
    }
    enrolments = tuple(
        Enrolment(
            register_number=e["register_number"],
            course_code=e["course_code"],
            is_backlog=bool(e.get("is_backlog", False)),
        )
        for e in reg_raw["enrolments"]
    )
    halls = {
        k: Hall(
            hall_id=v["hall_id"],
            building_code=v["building_code"],
            floor=int(v["floor"]),
            rows=int(v["rows"]),
            columns=int(v["columns"]),
            capacity=int(v["capacity"]),
        )
        for k, v in reg_raw["halls"].items()
    }
    buildings = {
        k: Building(building_code=v["building_code"], hall_ids=tuple(v["hall_ids"]))
        for k, v in reg_raw.get("buildings", {}).items()
    } or None
    invigilators = {
        k: Invigilator(
            invigilator_id=v["invigilator_id"],
            name=v.get("name", ""),
            department=v["department"],
            max_weekly_sessions=int(v["max_weekly_sessions"]),
            unavailable_dates=frozenset(
                date.fromisoformat(d) for d in v.get("unavailable_dates", [])
            ),
            external_duties=tuple(
                (
                    date.fromisoformat(ed["date"]),
                    TimeInterval(int(ed["start_minutes"]), int(ed["end_minutes"])),
                )
                for ed in v.get("external_duties", [])
            ),
        )
        for k, v in reg_raw["invigilators"].items()
    }
    win_raw = reg_raw["exam_window"]
    exam_window = ExamWindow(
        start_date=date.fromisoformat(win_raw["start_date"]),
        end_date=date.fromisoformat(win_raw["end_date"]),
        holidays=frozenset(date.fromisoformat(d) for d in win_raw.get("holidays", [])),
        closed_slots=frozenset(
            (date.fromisoformat(cs["date"]), SessionSlot(cs["slot"]))
            for cs in win_raw.get("closed_slots", [])
        ),
        window_id=win_raw.get("window_id", "MAIN_WINDOW"),
    )
    sessions = tuple(
        ExamSession(
            session_id=s["session_id"],
            session_index=int(s["session_index"]),
            exam_date=date.fromisoformat(s["exam_date"]),
            slot=SessionSlot(s["slot"]),
            base_window=TimeInterval(
                int(s["base_window"]["start_minutes"]),
                int(s["base_window"]["end_minutes"]),
            ),
            is_supplementary_window_date=bool(s["is_supplementary_window_date"]),
            iso_week_key=(int(s["iso_week_key"][0]), int(s["iso_week_key"][1])),
        )
        for s in reg_raw["sessions"]
    )
    registry = ProblemRegistry.build(
        courses=courses,
        students=students,
        enrolments=enrolments,
        halls=halls,
        invigilators=invigilators,
        exam_window=exam_window,
        sessions=sessions,
        buildings=buildings,
    )

    closed_hall_sessions = frozenset(
        (pair[0], pair[1]) for pair in data.get("closed_hall_sessions", [])
    )
    exam_assignments = {
        k: ExamAssignment(
            course_code=v["course_code"],
            session_id=v["session_id"],
            used_gap_soft_fallback=bool(v.get("used_gap_soft_fallback", False)),
            displaced_by_change_id=v.get("displaced_by_change_id"),
        )
        for k, v in data.get("exam_assignments", {}).items()
    }
    session_courses = {
        k: tuple(v) for k, v in data.get("session_courses", {}).items()
    }
    hall_allocations = {
        s_id: tuple(
            HallAllocation(
                session_id=a["session_id"],
                hall_id=a["hall_id"],
                building_code=a["building_code"],
                duration_hours=int(a["duration_hours"]),
                slot_a_course=a["slot_a_course"],
                slot_b_course=a.get("slot_b_course"),
                course_student_counts=a["course_student_counts"],
                has_special_needs=bool(a["has_special_needs"]),
                effective_window=TimeInterval(
                    int(a["effective_window"]["start_minutes"]),
                    int(a["effective_window"]["end_minutes"]),
                ),
            )
            for a in allocs
        )
        for s_id, allocs in data.get("hall_allocations", {}).items()
    }
    seat_assignments = {
        s_id: tuple(
            SeatAssignment(
                session_id=st["session_id"],
                hall_id=st["hall_id"],
                row=int(st["row"]),
                column=int(st["column"]),
                seat_number=int(st["seat_number"]),
                seat_label=st["seat_label"],
                course_code=st["course_code"],
                register_number=st["register_number"],
                is_special_needs=bool(st["is_special_needs"]),
            )
            for st in seats
        )
        for s_id, seats in data.get("seat_assignments", {}).items()
    }
    invigilation_assignments = {
        s_id: tuple(
            InvigilationAssignment(
                assignment_id=iv["assignment_id"],
                session_id=iv["session_id"],
                role=InvigilationRole(iv["role"]),
                building_code=iv["building_code"],
                hall_id=iv.get("hall_id"),
                slot_index=int(iv["slot_index"]),
                status=StaffingStatus(iv["status"]),
                invigilator_id=iv.get("invigilator_id"),
                duty_window=TimeInterval(
                    int(iv["duty_window"]["start_minutes"]),
                    int(iv["duty_window"]["end_minutes"]),
                ),
            )
            for iv in invigs
        )
        for s_id, invigs in data.get("invigilation_assignments", {}).items()
    }
    active_violations = tuple(
        Violation(
            category=ViolationCategory(v["category"]),
            code=v["code"],
            rule_id=v["rule_id"],
            entity_ids=tuple(v.get("entity_ids", [])),
            message=v["message"],
            session_id=v.get("session_id"),
            source_command_id=v.get("source_command_id"),
            violation_id=v.get("violation_id", ""),
        )
        for v in data.get("active_violations", [])
    )
    change_history = tuple(
        ChangeResult(
            command_id=cr["command_id"],
            change_type=ChangeType(cr["change_type"]),
            status=ChangeStatus(cr["status"]),
            affected_sessions=tuple(cr.get("affected_sessions", [])),
            conflicting_courses=tuple(cr.get("conflicting_courses", [])),
            displaced_courses=tuple(tuple(x) for x in cr.get("displaced_courses", [])),
            unaffected_sessions_verified=bool(cr.get("unaffected_sessions_verified", True)),
            reason=cr.get("reason", ""),
        )
        for cr in data.get("change_history", [])
    )

    return ScheduleState.create(
        state_version=int(data["state_version"]),
        registry=registry,
        closed_hall_sessions=closed_hall_sessions,
        exam_assignments=exam_assignments,
        session_courses=session_courses,
        hall_allocations=hall_allocations,
        seat_assignments=seat_assignments,
        invigilation_assignments=invigilation_assignments,
        active_violations=active_violations,
        change_history=change_history,
    )
