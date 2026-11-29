# Scheduling Subsystem Integration & Handover Guide

**Project:** University Exam Timetabling and Hall Allocation Engine (`AI-040-PS-067`)  
**Package:** `src/exam_engine/scheduling/`  
**Target Audience:** Mishael Julian (`2462184`, Architecture & Integration Lead), Tanisha Chhetri (`2462160`, Spatial Allocation Lead)  
**Author:** Steven Mathew Binu (`2462157`), Scheduling & Conflict Resolution Lead, Week 2 Coordinator  

---

## 1. Executive Summary & Handover Status

The Week 2 examination scheduling and conflict resolution engine is **100% complete, verified with 172 passing tests, and ready for team integration**. All core scheduling algorithms (ALG-02, ALG-03, ALG-04, ALG-05, ALG-06, ALG-07, and the ALG-10 scheduling hook) operate as a deterministic, decoupled subsystem.

This document provides explicit technical handover instructions for:
1. **Mishael Julian:** Connecting the shared domain model (`exam_engine.domain`, M1), the independent validator (`exam_engine.validation`), and the top-level CLI orchestrator (`cli.py`).
2. **Tanisha Chhetri:** Injecting the physical hall allocation packability checker (`exam_engine.allocation`, M3, ALG-08) and connecting spatial constraints to the scheduling and small-course repair loops.

---

## 2. Completed Scheduling Subsystem Inventory

### Production Modules (`src/exam_engine/scheduling/`)
- `session_generator.py`: Generates chronological sessions, tagging supplementary window dates, skipping Sundays and holidays (ALG-02).
- `conflict_graph.py`: Builds student clash adjacency maps for sessions and days, respecting backlog consent (ALG-03).
- `gap_validator.py`: Pre-computes programme-semester cohorts and evaluates core-course study gaps (ALG-04).
- `ordering.py`: Deterministically orders courses by `(-enrolment_count, -credits, course_code)` (ALG-05).
- `supplementary.py`: Evaluates supplementary examination window and slot constraints (ALG-07).
- `scheduler.py`: Two-pass earliest-feasible-session greedy scheduler with 90% hall capacity enforcement (ALG-06).
- `small_course_repair.py`: Small-course ($1 \le N \le 9$) deferral and multi-department pairing repair (ALG-10).
- `__init__.py`: Package exports for clean public consumption.

---

## 3. Public Scheduling Interface Contract

The top-level orchestrator initiates examination timetabling via `generate_timetable()`:

```python
from exam_engine.scheduling import generate_timetable

result = generate_timetable(
    registry,                      # ProblemRegistry instance (M1)
    conflict_graph=None,           # Optional pre-computed ConflictGraph (ALG-03)
    cohorts_map=None,              # Optional pre-computed cohorts map (ALG-04)
    packability_checker=None,      # Optional HallPackabilityChecker (M3 / ALG-08)
    closed_halls=frozenset(),      # Set of hall_ids closed for maintenance (BR-10)
    repair_small_courses=True,     # Enable downstream ALG-10 repair for deferred courses
)
```

### Return Contract (`TimetableResult`)
```python
@dataclass(frozen=True, slots=True)
class TimetableResult:
    assignments: dict[str, ExamAssignment]  # Map: course_code -> ExamAssignment
    violations: list[Violation]             # Recorded soft violations and infeasibilities
    deferred_courses: list[str]             # Small courses unable to be placed in Pass 1 & 2
```

Each `ExamAssignment` records:
- `course_code: str`: Unique course identifier.
- `session_id: str`: Assigned session (e.g. `"2025-12-01_FN"`).
- `used_gap_soft_fallback: bool`: `True` if placed via Pass 2 with relaxed core gap.
- `displaced_by_change_id: str | None`: For downstream Week 3 incremental changes.

---

## 4. Required Domain Contracts (M1 Dependency Alignment)

The scheduling subsystem uses structural typing (`typing.Protocol`), meaning any objects conforming to the attributes below will integrate seamlessly without modification:

| Entity | Required Attributes |
| :--- | :--- |
| **Course** | `course_code: str`, `credits: int`, `department: str`, `duration_hours: int`, `is_supplementary: bool`, `semester: int` |
| **Student** | `register_number: str`, `programme: str`, `semester: int`, `backlog_consent: bool` |
| **Enrolment** | `register_number: str`, `course_code: str`, `is_backlog: bool` |
| **ExamSession** | `session_id: str`, `session_index: int`, `exam_date: date` (or `date: date`), `slot: SessionSlot`, `is_supplementary_window_date: bool` |
| **ExamWindow** | `start_date: date`, `end_date: date`, `holidays: frozenset[date]`, `closed_slots: frozenset[tuple[date, Any]]` |
| **Hall** | `hall_id: str`, `capacity: int`, `floor: int`, `rows: int`, `columns: int` |
| **ProblemRegistry** | `courses: Mapping[str, Course]`, `students: Mapping[str, Student]`, `sessions: Sequence[ExamSession]`, `halls: Mapping[str, Hall]`, `enrolments_by_course: Mapping[str, Sequence[Enrolment]]` |

*Note on Enrolments:* While `enrolments_by_course` provides $O(1)$ lookups, the scheduler defensively supports registries exposing `enrolments_by_student` by performing an automatic fallback scan.

---

## 5. HallPackabilityChecker Integration (Week 3 Handover to Tanisha Chhetri)

To enforce physical hall packing (`BR-04`, `BR-05`, `ALG-08`) during scheduling:

### Signature
```python
HallPackabilityChecker = Callable[
    [Any, Sequence[str], Any, frozenset[str]],
    bool
]
```

### Parameter Contract
1. `session`: The candidate `ExamSession` object.
2. `candidate_courses`: Sequence of course code strings (currently assigned courses in that session plus the candidate course).
3. `registry`: The `ProblemRegistry` instance containing course enrollments and hall definitions.
4. `closed_halls`: Frozenset of `hall_id` strings unavailable during this session.

### Behavior
- Return `True` if the courses can be legally packed into the available halls respecting alternate-column seating (`BR-05`) and room capacity.
- Return `False` if physical hall packing fails, prompting the scheduler to try the next chronological session.
- If `packability_checker=None`, the scheduler defaults to checking total session enrolment against $\lfloor \text{Aggregate Capacity} \times 0.90 \rfloor$.

---

## 6. Small-Course Repair Integration (ALG-10 Handover)

In accordance with module ownership:
- **Scheduler-side Responsibility (Steven Mathew Binu):** `scheduler.py` detects unplaced courses with $1 \le \text{enrolment} \le 9$, defers them, and invokes `repair_deferred_courses()` in `small_course_repair.py`.
- **Allocation-side Responsibility (Tanisha Chhetri):** In Week 3, the hall allocator takes these paired courses and merges them into shared physical halls with distinct department rows.
- If no compatible partner or hall exists, the course receives `UNSCHEDULED_COURSE`.

---

## 7. Handover Integration Sequence

```mermaid
sequenceDiagram
    participant M1 as Mishael Julian (M1)
    participant M2 as Steven Mathew Binu (M2)
    participant M3 as Tanisha Chhetri (M3)
    participant CLI as CLI Orchestrator

    Note over M1: Step 1: Publish exam_engine.domain
    M1->>M2: Publish domain entities (Course, Session, Registry)
    Note over M2: Step 2: Validate scheduling against domain
    M2->>M2: Run pytest tests/ (confirm 172 tests pass)
    
    Note over M3: Step 3: Implement exam_engine.allocation (ALG-08)
    M3->>M2: Pass allocation packability checker to scheduler
    
    Note over CLI: Step 4: Wire CLI pipeline
    CLI->>M1: Load ProblemRegistry from CSV/JSON
    CLI->>M2: generate_timetable(registry, packability_checker=M3.checker)
    CLI->>M3: allocate_halls(timetable_result, registry)
```

---

## 8. Known Integration Risks & Mitigations

1. **Date Attribute Naming in M1 Domain:**
   - *Risk:* Some draft designs used `session.date` while others used `session.exam_date`.
   - *Mitigation:* All scheduling modules access session dates using `getattr(sess, "exam_date", getattr(sess, "date", None))` to seamlessly handle both conventions.
2. **Aggregate Capacity vs Exact Packability:**
   - *Risk:* A session might pass the aggregate 90% capacity check but fail exact physical hall bin-packing.
   - *Mitigation:* Injecting Tanisha's `HallPackabilityChecker` into `generate_timetable()` guarantees that courses are placed only if exact physical allocation succeeds.
3. **Session Recomputation Blast-Radius:**
   - *Risk:* Changing an assignment during Week 3 post-publication changes could ripple across unaffected sessions.
   - *Mitigation:* `ExamAssignment` includes `displaced_by_change_id` for snapshot rollback and transactional isolation (`docs/11_INCREMENTAL_RECOMPUTATION.md`).

---

## 9. Verification & Regression Testing Instructions

Teammates can verify the scheduling subsystem using:
```bash
# 1. Run unit tests
python -m pytest tests/unit/

# 2. Run integration tests
python -m pytest tests/integration/

# 3. Run full test suite
python -m pytest

# 4. Run Ruff linter
python -m ruff check src/ tests/
```
All commands must execute with 0 failures and 0 warnings.
