"""Reusable ScenarioBuilder DSL for Week 3 unit and integration tests."""

from __future__ import annotations

from datetime import date, timedelta

from exam_engine.domain.entities import (
    Course,
    Enrolment,
    ExamWindow,
    Hall,
    Invigilator,
    Student,
    TimeInterval,
)
from exam_engine.domain.enums import SessionSlot
from exam_engine.domain.state import ProblemRegistry, ScheduleState
from exam_engine.orchestrator import synthesize_initial_schedule
from exam_engine.scheduling.session_generator import generate_sessions


class ScenarioBuilder:
    """Concise fluent builder constructing ProblemRegistry and ScheduleState instances."""

    def __init__(
        self,
        start_date: date = date(2026, 12, 1),
        days: int = 6,
        *,
        holidays: frozenset[date] = frozenset(),
        closed_slots: frozenset[tuple[date, SessionSlot]] = frozenset(),
    ) -> None:
        self._start_date = start_date
        self._end_date = start_date + timedelta(days=days - 1)
        self._holidays = holidays
        self._closed_slots = closed_slots
        self._courses: dict[str, Course] = {}
        self._students: dict[str, Student] = {}
        self._enrolments: list[Enrolment] = []
        self._halls: dict[str, Hall] = {}
        self._invigilators: dict[str, Invigilator] = {}
        self._stu_counter = 1

    def add_hall(
        self,
        hall_id: str,
        *,
        building_code: str = "BLOCK-1",
        floor: int = 0,
        rows: int = 10,
        columns: int = 6,
        capacity: int | None = None,
    ) -> ScenarioBuilder:
        cap = capacity if capacity is not None else rows * columns
        self._halls[hall_id] = Hall(
            hall_id=hall_id,
            building_code=building_code,
            floor=floor,
            rows=rows,
            columns=columns,
            capacity=cap,
        )
        return self

    def add_invigilator(
        self,
        invigilator_id: str,
        *,
        department: str = "PHY",
        max_weekly_sessions: int = 6,
        unavailable_dates: frozenset[date] = frozenset(),
        external_duties: tuple[tuple[date, TimeInterval], ...] = (),
        name: str = "",
    ) -> ScenarioBuilder:
        self._invigilators[invigilator_id] = Invigilator(
            invigilator_id=invigilator_id,
            name=name or invigilator_id,
            department=department,
            max_weekly_sessions=max_weekly_sessions,
            unavailable_dates=unavailable_dates,
            external_duties=external_duties,
        )
        return self

    def add_default_invigilators(self, count: int = 10) -> ScenarioBuilder:
        depts = ("PHY", "MAT", "MEC", "BIO", "CIV")
        for i in range(1, count + 1):
            self.add_invigilator(
                f"INV-{i:03d}",
                department=depts[(i - 1) % len(depts)],
                max_weekly_sessions=8,
            )
        return self

    def add_student(
        self,
        register_number: str,
        *,
        programme: str = "BTech-CSE",
        semester: int = 6,
        special_needs: bool = False,
        backlog_consent: bool = False,
    ) -> ScenarioBuilder:
        self._students[register_number] = Student(
            register_number=register_number,
            programme=programme,
            semester=semester,
            special_needs=special_needs,
            backlog_consent=backlog_consent,
        )
        return self

    def add_course(
        self,
        course_code: str,
        *,
        department: str = "CSE",
        semester: int = 6,
        credits: int = 4,
        duration_hours: int = 3,
        is_supplementary: bool = False,
        num_students: int = 0,
        programme: str | None = None,
        special_needs_indices: tuple[int, ...] = (),
        backlog_consent: bool = False,
        is_backlog: bool = False,
    ) -> ScenarioBuilder:
        self._courses[course_code] = Course(
            course_code=course_code,
            title=course_code,
            department=department,
            semester=semester,
            credits=credits,
            duration_hours=duration_hours,
            is_supplementary=is_supplementary,
        )
        prog = programme or f"BTech-{department}"
        for idx in range(num_students):
            reg_no = f"STU-{self._stu_counter:05d}"
            self._stu_counter += 1
            self._students[reg_no] = Student(
                register_number=reg_no,
                programme=prog,
                semester=semester,
                special_needs=(idx in special_needs_indices),
                backlog_consent=backlog_consent,
            )
            self._enrolments.append(
                Enrolment(
                    register_number=reg_no,
                    course_code=course_code,
                    is_backlog=is_backlog or is_supplementary,
                )
            )
        return self

    def enrol(
        self,
        register_number: str,
        course_code: str,
        *,
        is_backlog: bool = False,
    ) -> ScenarioBuilder:
        self._enrolments.append(
            Enrolment(
                register_number=register_number,
                course_code=course_code,
                is_backlog=is_backlog,
            )
        )
        return self

    def build_registry(self) -> ProblemRegistry:
        window = ExamWindow(
            start_date=self._start_date,
            end_date=self._end_date,
            holidays=self._holidays,
            closed_slots=self._closed_slots,
        )
        sessions = generate_sessions(window)
        return ProblemRegistry.build(
            courses=self._courses,
            students=self._students,
            enrolments=self._enrolments,
            halls=self._halls,
            invigilators=self._invigilators,
            exam_window=window,
            sessions=sessions,
        )

    def build_initial_state(self, *, strict_audit: bool = True) -> ScheduleState:
        return synthesize_initial_schedule(
            self.build_registry(), strict_audit=strict_audit
        )
