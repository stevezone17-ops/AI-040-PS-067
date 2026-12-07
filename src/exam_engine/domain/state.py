"""Top-level ProblemRegistry and versioned ScheduleState containers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType

from exam_engine.domain.entities import (
    Building,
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
    Violation,
)


def _derive_buildings(halls: Mapping[str, Hall]) -> Mapping[str, Building]:
    """Derive sorted Building entities deterministically from Hall records."""
    by_bldg: dict[str, list[str]] = {}
    for hall_id in sorted(halls):
        hall = halls[hall_id]
        by_bldg.setdefault(hall.building_code, []).append(hall_id)
    return MappingProxyType(
        {
            b_code: Building(building_code=b_code, hall_ids=tuple(sorted(h_ids)))
            for b_code, h_ids in sorted(by_bldg.items())
        }
    )


def _build_enrolment_indices(
    enrolments: tuple[Enrolment, ...],
) -> tuple[Mapping[str, tuple[Enrolment, ...]], Mapping[str, tuple[Enrolment, ...]]]:
    """Build canonical sorted enrolment views keyed by course and student."""
    by_course_raw: dict[str, list[Enrolment]] = {}
    by_student_raw: dict[str, list[Enrolment]] = {}
    for enrol in enrolments:
        by_course_raw.setdefault(enrol.course_code, []).append(enrol)
        by_student_raw.setdefault(enrol.register_number, []).append(enrol)

    by_course = MappingProxyType(
        {
            c_code: tuple(sorted(items, key=lambda e: e.register_number))
            for c_code, items in sorted(by_course_raw.items())
        }
    )
    by_student = MappingProxyType(
        {
            s_id: tuple(sorted(items, key=lambda e: e.course_code))
            for s_id, items in sorted(by_student_raw.items())
        }
    )
    return by_course, by_student


@dataclass(frozen=True, slots=True)
class ProblemRegistry:
    """Immutable master registry of validated input entities and canonical indices."""

    courses: Mapping[str, Course]
    students: Mapping[str, Student]
    enrolments: tuple[Enrolment, ...]
    buildings: Mapping[str, Building]
    halls: Mapping[str, Hall]
    invigilators: Mapping[str, Invigilator]
    exam_window: ExamWindow
    sessions: tuple[ExamSession, ...]
    sessions_by_id: Mapping[str, ExamSession]
    sessions_on_date: Mapping[date, tuple[ExamSession, ...]]
    enrolments_by_course: Mapping[str, tuple[Enrolment, ...]]
    enrolments_by_student: Mapping[str, tuple[Enrolment, ...]]

    @classmethod
    def build(
        cls,
        *,
        courses: Mapping[str, Course],
        students: Mapping[str, Student],
        enrolments: Iterable[Enrolment],
        halls: Mapping[str, Hall],
        invigilators: Mapping[str, Invigilator],
        exam_window: ExamWindow,
        sessions: Sequence[ExamSession],
        buildings: Mapping[str, Building] | None = None,
    ) -> ProblemRegistry:
        """Construct a canonical, deterministically indexed ProblemRegistry."""
        sorted_courses = MappingProxyType({k: courses[k] for k in sorted(courses)})
        sorted_students = MappingProxyType({k: students[k] for k in sorted(students)})
        sorted_halls = MappingProxyType({k: halls[k] for k in sorted(halls)})
        sorted_invigs = MappingProxyType(
            {k: invigilators[k] for k in sorted(invigilators)}
        )
        sorted_enrolments = tuple(
            sorted(enrolments, key=lambda e: (e.register_number, e.course_code))
        )
        sorted_sessions = tuple(
            sorted(sessions, key=lambda s: (s.session_index, s.exam_date, s.slot.order))
        )
        sess_by_id = MappingProxyType({s.session_id: s for s in sorted_sessions})
        by_date_raw: dict[date, list[ExamSession]] = {}
        for sess in sorted_sessions:
            by_date_raw.setdefault(sess.exam_date, []).append(sess)
        sess_on_date = MappingProxyType(
            {d: tuple(items) for d, items in sorted(by_date_raw.items())}
        )
        resolved_buildings = (
            MappingProxyType({k: buildings[k] for k in sorted(buildings)})
            if buildings is not None
            else _derive_buildings(sorted_halls)
        )
        by_course, by_student = _build_enrolment_indices(sorted_enrolments)

        return cls(
            courses=sorted_courses,
            students=sorted_students,
            enrolments=sorted_enrolments,
            buildings=resolved_buildings,
            halls=sorted_halls,
            invigilators=sorted_invigs,
            exam_window=exam_window,
            sessions=sorted_sessions,
            sessions_by_id=sess_by_id,
            sessions_on_date=sess_on_date,
            enrolments_by_course=by_course,
            enrolments_by_student=by_student,
        )

    def with_late_registrant(
        self,
        student: Student | None,
        new_enrolments: Sequence[Enrolment],
    ) -> ProblemRegistry:
        """Return a new ProblemRegistry including a late student/enrolments (BR-11)."""
        updated_students = dict(self.students)
        if student is not None:
            updated_students[student.register_number] = student

        merged_enrolments = list(self.enrolments)
        merged_enrolments.extend(new_enrolments)

        return ProblemRegistry.build(
            courses=self.courses,
            students=updated_students,
            enrolments=merged_enrolments,
            halls=self.halls,
            invigilators=self.invigilators,
            exam_window=self.exam_window,
            sessions=self.sessions,
            buildings=self.buildings,
        )


@dataclass(frozen=True, slots=True)
class ScheduleState:
    """Top-level versioned immutable aggregate of schedule decisions (docs/08_DOMAIN_MODEL.md)."""

    state_version: int
    registry: ProblemRegistry
    closed_hall_sessions: frozenset[tuple[str, str]] = field(default_factory=frozenset)
    exam_assignments: Mapping[str, ExamAssignment] = field(
        default_factory=lambda: MappingProxyType({})
    )
    session_courses: Mapping[str, tuple[str, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    hall_allocations: Mapping[str, tuple[HallAllocation, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    seat_assignments: Mapping[str, tuple[SeatAssignment, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    invigilation_assignments: Mapping[str, tuple[InvigilationAssignment, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    active_violations: tuple[Violation, ...] = ()
    change_history: tuple[ChangeResult, ...] = ()

    @classmethod
    def create(
        cls,
        *,
        state_version: int,
        registry: ProblemRegistry,
        closed_hall_sessions: frozenset[tuple[str, str]] = frozenset(),
        exam_assignments: Mapping[str, ExamAssignment] | None = None,
        session_courses: Mapping[str, Sequence[str]] | None = None,
        hall_allocations: Mapping[str, Sequence[HallAllocation]] | None = None,
        seat_assignments: Mapping[str, Sequence[SeatAssignment]] | None = None,
        invigilation_assignments: Mapping[str, Sequence[InvigilationAssignment]] | None = None,
        active_violations: Sequence[Violation] = (),
        change_history: Sequence[ChangeResult] = (),
    ) -> ScheduleState:
        """Construct a normalized, immutable ScheduleState snapshot."""
        ea_map = dict(exam_assignments or {})
        sorted_ea = MappingProxyType({k: ea_map[k] for k in sorted(ea_map)})

        # Synchronize session_courses across all registry sessions
        sc_raw: dict[str, list[str]] = {s.session_id: [] for s in registry.sessions}
        if session_courses is not None:
            for s_id, c_list in session_courses.items():
                sc_raw[s_id] = sorted(c_list)
        else:
            for assign in sorted_ea.values():
                sc_raw.setdefault(assign.session_id, []).append(assign.course_code)
            for s_id in sc_raw:
                sc_raw[s_id].sort()
        sorted_sc = MappingProxyType(
            {s_id: tuple(sorted(sc_raw[s_id])) for s_id in sorted(sc_raw)}
        )

        ha_raw: dict[str, tuple[HallAllocation, ...]] = {
            s.session_id: () for s in registry.sessions
        }
        if hall_allocations:
            for s_id, allocs in hall_allocations.items():
                ha_raw[s_id] = tuple(sorted(allocs, key=lambda a: a.hall_id))

        sa_raw: dict[str, tuple[SeatAssignment, ...]] = {
            s.session_id: () for s in registry.sessions
        }
        if seat_assignments:
            for s_id, seats in seat_assignments.items():
                sa_raw[s_id] = tuple(
                    sorted(seats, key=lambda st: (st.hall_id, st.row, st.column))
                )

        ia_raw: dict[str, tuple[InvigilationAssignment, ...]] = {
            s.session_id: () for s in registry.sessions
        }
        if invigilation_assignments:
            for s_id, invigs in invigilation_assignments.items():
                ia_raw[s_id] = tuple(
                    sorted(
                        invigs,
                        key=lambda iv: (
                            iv.building_code,
                            iv.role.report_order,
                            iv.hall_id or "",
                            iv.slot_index,
                        ),
                    )
                )

        return cls(
            state_version=state_version,
            registry=registry,
            closed_hall_sessions=frozenset(closed_hall_sessions),
            exam_assignments=sorted_ea,
            session_courses=sorted_sc,
            hall_allocations=MappingProxyType({k: ha_raw[k] for k in sorted(ha_raw)}),
            seat_assignments=MappingProxyType({k: sa_raw[k] for k in sorted(sa_raw)}),
            invigilation_assignments=MappingProxyType(
                {k: ia_raw[k] for k in sorted(ia_raw)}
            ),
            active_violations=tuple(active_violations),
            change_history=tuple(change_history),
        )
