# Scheduling Subsystem Technical Guide: Architecture, Interfaces & Mechanics

**Project:** University Exam Timetabling and Hall Allocation Engine (`AI-040-PS-067`)  
**Package:** `src/exam_engine/scheduling/`  
**Author:** Steven Mathew Binu (`2462157`), Scheduling & Conflict Resolution Lead, Week 2 Coordinator  

---

## 1. Package Architecture Overview

The `exam_engine.scheduling` package provides the deterministic examination timetabling and conflict resolution engine for the University Timetabling System. It consumes problem registry data (courses, students, enrolments, examination windows, and halls) and produces an immutable, conflict-free, capacity-compliant examination timetable.

### Architectural Principles
1. **Purity and Determinism:** Identical input datasets produce strictly identical examination timetables across platforms and execution environments.
2. **Structural Typing (Protocol-Driven):** Components depend on Python structural protocols (`typing.Protocol`), permitting seamless integration with domain entities without tight compile-time coupling.
3. **Pluggable Separation of Concerns:** Hall packing (`ALG-08`) and invigilation assignment (`ALG-13`) are decoupled via dependency injection.
4. **Structured Error Diagnostics:** Constraint violations and infeasibilities are captured as diagnostic records rather than silent failures or runtime exceptions.

---

## 2. Technical Architecture Diagrams

### 2.1 Scheduling Component Architecture
```mermaid
graph TD
    subgraph Input ["Data Sources"]
        REG["ProblemRegistry"]
        WIN["ExamWindow"]
    end

    subgraph SchedulingSubsystem ["src/exam_engine/scheduling/"]
        SG["session_generator.py (ALG-02)"]
        CG["conflict_graph.py (ALG-03)"]
        GV["gap_validator.py (ALG-04)"]
        CO["ordering.py (ALG-05)"]
        SE["supplementary.py (ALG-07)"]
        SCHED["scheduler.py (ALG-06)"]
        SCR["small_course_repair.py (ALG-10)"]
    end

    subgraph ExternalInterfaces ["Injected Interfaces"]
        HPC["HallPackabilityChecker\n(allocation.py / ALG-08 stub)"]
    end

    subgraph Output ["Scheduling State & Results"]
        TR["TimetableResult"]
        EA["ExamAssignment Map"]
        VIO["Violation Log"]
    end

    WIN --> SG
    REG --> CG
    REG --> GV
    REG --> CO

    SG --> SCHED
    CG --> SCHED
    GV --> SCHED
    CO --> SCHED
    SE --> SCHED
    HPC -.-> SCHED

    SCHED -->|Pass 1 & Pass 2 Placements| EA
    SCHED -->|Relaxation Logs| VIO
    SCHED -->|Unplaced Small Courses| SCR
    SCR -->|Repaired Assignments| EA
    SCR -->|Unresolvable Infeasibility| VIO

    EA --> TR
    VIO --> TR
```

### 2.2 Two-Pass Greedy Timetable Scheduling Flowchart
```mermaid
flowchart TD
    Start(["Input: ProblemRegistry, ConflictGraph, CohortsMap"]) --> Gen["ALG-02: Generate Examination Sessions"]
    Gen --> Sort["ALG-05: Sort Courses (-enrolment, -credits, course_code)"]
    Sort --> CourseLoop["Iterate Sorted Courses"]

    CourseLoop --> CheckSupp{"Course is Supplementary?\n(ALG-07)"}
    CheckSupp -->|Yes| FilterSupp["Candidate Sessions: Final 3 Active Dates\n(AN only unless Enrolment > 50)"]
    CheckSupp -->|No| FilterReg["Candidate Sessions: All Sessions\n(Exclude Supplementary-Only Dates)"]

    FilterSupp --> Pass1["Pass 1: Find Earliest Feasible Session\n• BR-01: No student clash\n• CN-11: Max 1 exam/day for student\n• BR-04: Enrolment <= 90% Hall Capacity\n• ALG-08: Hall packability satisfied\n• BR-02: Core gap >= 2 days (STRICT)"]
    FilterReg --> Pass1

    Pass1 -->|Found| RecordP1["Assign Course to Earliest Session\nUpdate Session Occupancy"]
    Pass1 -->|Not Found| Pass2["Pass 2: Find Earliest Feasible Session\n• Enforce ALL Hard Constraints\n• Relax BR-02 Core Gap Requirement"]

    Pass2 -->|Found| RecordP2["Assign Course to Earliest Session\nLog CORE_GAP_SOFT_VIOLATION"]
    Pass2 -->|Not Found| DeferCheck{"Is Small Course?\n1 <= Enrolment <= 9"}

    DeferCheck -->|Yes| Defer["Add to Deferred List for ALG-10 Repair"]
    DeferCheck -->|No| RecordUnsched["Record UNSCHEDULED_COURSE Violation"]

    RecordP1 --> Next{"More Courses?"}
    RecordP2 --> Next
    Defer --> Next
    RecordUnsched --> Next

    Next -->|Yes| CourseLoop
    Next -->|No| HasDeferred{"Any Deferred Small Courses?"}

    HasDeferred -->|No| ReturnResult(["Return TimetableResult"])
    HasDeferred -->|Yes| RunRepair["ALG-10 Repair Engine:\nSearch Sessions for Multi-Department Pairings"]
    RunRepair --> RepairedOK{"Repair Successful?"}
    RepairedOK -->|Yes| AddRepairAssign["Add Repaired Assignments"]
    RepairedOK -->|No| LogRepairFail["Record UNSCHEDULED_COURSE for Unpaired"]
    AddRepairAssign --> ReturnResult
    LogRepairFail --> ReturnResult
```

### 2.3 Integration Sequence Diagram
```mermaid
sequenceDiagram
    autonumber
    participant CLI as CLI / Orchestrator
    participant M1 as M1: ProblemRegistry
    participant SCHED as M2: scheduler.py (ALG-06)
    participant HPC as M3: HallPackabilityChecker (ALG-08)
    participant SCR as M2: small_course_repair.py (ALG-10)

    CLI->>M1: Load examination dataset
    CLI->>SCHED: generate_timetable(registry, packability_checker=HPC)
    activate SCHED

    SCHED->>SCHED: order_courses(registry)
    SCHED->>SCHED: build_conflict_graph(registry)
    SCHED->>SCHED: build_cohorts_map(registry)

    loop For each Course in sorted order
        SCHED->>SCHED: Evaluate Pass 1 (Hard Rules + Strict Core Gap)
        alt Candidate session found
            opt packability_checker provided
                SCHED->>HPC: checker(session, candidate_courses, registry, closed_halls)
                HPC-->>SCHED: packable (True / False)
            end
            SCHED->>SCHED: Assign course
        else Pass 1 failed
            SCHED->>SCHED: Evaluate Pass 2 (Hard Rules, Relax Core Gap)
            alt Hard-feasible session found
                SCHED->>SCHED: Assign course + record CORE_GAP_SOFT_VIOLATION
            else Pass 2 failed
                SCHED->>SCHED: Defer small course (1 <= N <= 9) or record UNSCHEDULED_COURSE
            end
        end
    end

    opt Deferred courses exist
        SCHED->>SCR: repair_deferred_courses(deferred, assignments, registry, packability_checker=HPC)
        activate SCR
        SCR->>SCR: Find multi-department pairing session
        opt packability_checker provided
            SCR->>HPC: checker(session, paired_courses, registry, closed_halls)
            HPC-->>SCR: packable (True / False)
        end
        SCR-->>SCHED: SmallCourseRepairResult(repaired, still_unplaced)
        deactivate SCR
    end

    SCHED-->>CLI: TimetableResult(assignments, violations, deferred)
    deactivate SCHED
```

### 2.4 Module Dependency Diagram
```mermaid
graph TD
    subgraph Internal ["exam_engine.scheduling Internal Dependencies"]
        INIT["__init__.py"]
        SCHED["scheduler.py"]
        SCR["small_course_repair.py"]
        SG["session_generator.py"]
        CG["conflict_graph.py"]
        GV["gap_validator.py"]
        ORD["ordering.py"]
        SUP["supplementary.py"]

        INIT --> SCHED
        INIT --> SCR
        INIT --> SG
        INIT --> CG
        INIT --> GV
        INIT --> ORD
        INIT --> SUP

        SCHED --> SG
        SCHED --> CG
        SCHED --> GV
        SCHED --> ORD
        SCHED --> SUP

        SCR --> SCHED
        SCR --> CG
        SCR --> GV
        SCR --> SG
        SCR --> SUP
    end

    subgraph External ["Injected External Dependencies"]
        EXT_REG["ProblemRegistry (M1)"]
        EXT_HPC["HallPackabilityChecker (M3)"]
    end

    EXT_REG -.->|Supplied at runtime| SCHED
    EXT_HPC -.->|Optional callable| SCHED
```

---

## 3. Module Specifications & Interfaces

### 3.1 `session_generator.py` (ALG-02)
- **Responsibility:** Expands an `ExamWindow` into chronologically ordered `ExamSession` entities, tagging the final 3 active days for supplementary exams, and skipping Sundays and holidays.
- **Function Signature:**
  ```python
  def generate_sessions(
      window: ExamWindowProtocol,
      *,
      session_factory: Callable[..., Any] | None = None,
      time_interval_factory: Callable[[int, int], Any] | None = None,
      slot_enum: Any | None = None,
  ) -> tuple[Any, ...]:
  ```
- **Exceptions:** `EmptyExamWindowError` raised if zero active sessions remain after holiday and closed-slot exclusions.
- **Complexity:** Time $O(D)$ where $D$ is calendar days; Space $O(M)$ where $M$ is generated sessions.

### 3.2 `conflict_graph.py` (ALG-03)
- **Responsibility:** Analyzes student enrollments to build immutable adjacency mappings for same-session clashes (weight $\ge 1$) and same-day fatigue conflicts, respecting backlog consent overrides.
- **Function Signature:**
  ```python
  def build_conflict_graph(registry: ProblemRegistryProtocol) -> ConflictGraph:
  ```
- **Return Type:**
  ```python
  @dataclass(frozen=True, slots=True)
  class ConflictGraph:
      same_session_forbidden: dict[str, frozenset[str]]
      same_day_forbidden: dict[str, frozenset[str]]
  ```
- **Complexity:** Time $O(S \cdot K^2)$ where $S$ = students, $K$ = max courses per student; Space $O(C^2)$.

### 3.3 `gap_validator.py` (ALG-04)
- **Responsibility:** Evaluates the minimum 2-calendar-day separation between core courses sharing programme-semester cohorts.
- **Function Signatures:**
  ```python
  def build_cohorts_map(registry: ProblemRegistryProtocol) -> dict[str, frozenset[tuple[str, int]]]:
  def check_core_gap(
      course: CourseProtocol,
      cand_session: ExamSessionProtocol,
      exam_assignments: Mapping[str, ExamSessionProtocol],
      cohorts_map: Mapping[str, frozenset[tuple[str, int]]],
      registry: ProblemRegistryProtocol,
  ) -> tuple[bool, tuple[str, ...]]:
  ```
- **Complexity:** `build_cohorts_map`: $O(E)$ time; `check_core_gap`: $O(A \cdot H)$ where $A$ = assigned courses, $H$ = shared cohorts.

### 3.4 `ordering.py` (ALG-05)
- **Responsibility:** Deterministically orders courses using the strict 3-tuple key: `(-enrolment_count, -credits, course_code)`.
- **Function Signature:**
  ```python
  def order_courses(registry: ProblemRegistryProtocol) -> tuple[CourseProtocol, ...]:
  ```
- **Complexity:** Time $O(C \log C + E)$; Space $O(C)$.

### 3.5 `supplementary.py` (ALG-07)
- **Responsibility:** Enforces supplementary examination window and slot constraints.
- **Function Signature:**
  ```python
  def is_supplementary_eligible(
      course: CourseProtocol,
      session: ExamSessionProtocol,
      registry: ProblemRegistryProtocol | None = None,
      *,
      enrolment_count: int | None = None,
  ) -> bool:
  ```
- **Complexity:** Time $O(1)$; Space $O(1)$.

### 3.6 `scheduler.py` (ALG-06)
- **Responsibility:** Primary greedy two-pass timetable generation engine.
- **Function Signature:**
  ```python
  def generate_timetable(
      registry: ProblemRegistryProtocol,
      conflict_graph: ConflictGraph | None = None,
      cohorts_map: Mapping[str, frozenset[tuple[str, int]]] | None = None,
      *,
      packability_checker: HallPackabilityChecker | None = None,
      closed_halls: frozenset[str] = frozenset(),
      repair_small_courses: bool = True,
  ) -> TimetableResult:
  ```
- **Complexity:** Time $O(C \cdot M \cdot (C_{\text{sess}} + P) + E)$; Space $O(C + M \cdot H)$.

### 3.7 `small_course_repair.py` (ALG-10)
- **Responsibility:** Deferral and multi-department pairing repair for small courses ($1 \le N \le 9$).
- **Function Signatures:**
  ```python
  def is_small_course_eligible(course_or_enrolment: Any, registry: Any = None) -> bool:
  def repair_deferred_courses(
      deferred_courses: Sequence[Any],
      current_assignments: Mapping[str, ExamAssignment],
      registry: ProblemRegistryProtocol,
      *,
      packability_checker: HallPackabilityChecker | None = None,
      closed_halls: frozenset[str] = frozenset(),
      conflict_graph: ConflictGraph | None = None,
      cohorts_map: Mapping[str, frozenset[tuple[str, int]]] | None = None,
  ) -> SmallCourseRepairResult:
  ```
- **Complexity:** Time $O(D \cdot M \cdot (C_{\text{sess}} + P))$; Space $O(D + M)$.

---

## 4. Scheduling State & Violation Data Models

```python
class ViolationCategory(str, Enum):
    HARD_CONSTRAINT = "HARD_CONSTRAINT"
    SOFT_VIOLATION = "SOFT_VIOLATION"
    UNSCHEDULED_COURSE = "UNSCHEDULED_COURSE"

@dataclass(frozen=True, slots=True)
class Violation:
    rule_id: str
    category: ViolationCategory
    message: str
    entity_ids: tuple[str, ...] = ()
    session_id: str | None = None

@dataclass(frozen=True, slots=True)
class ExamAssignment:
    course_code: str
    session_id: str
    used_gap_soft_fallback: bool = False
    displaced_by_change_id: str | None = None

@dataclass(frozen=True, slots=True)
class TimetableResult:
    assignments: dict[str, ExamAssignment]
    violations: list[Violation]
    deferred_courses: list[str]
```

---

## 5. Usage Example

```python
from exam_engine.scheduling import (
    generate_timetable,
    build_conflict_graph,
    build_cohorts_map,
)

# 1. Provide or inject problem registry
registry = load_problem_registry()

# 2. Run timetable engine
result = generate_timetable(
    registry,
    repair_small_courses=True,
)

# 3. Inspect results
print(f"Scheduled courses: {len(result.assignments)}")
print(f"Soft violations: {sum(1 for v in result.violations if v.category == 'SOFT_VIOLATION')}")
print(f"Unscheduled courses: {sum(1 for v in result.violations if v.category == 'UNSCHEDULED_COURSE')}")

for course_code, assignment in result.assignments.items():
    print(f"Course {course_code} -> Session {assignment.session_id}")
```
