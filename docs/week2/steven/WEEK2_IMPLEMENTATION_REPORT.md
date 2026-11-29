# Week 2 Implementation Report: Deterministic Examination Scheduling & Conflict Resolution

**Project:** University Exam Timetabling and Hall Allocation Engine (`AI-040-PS-067`)  
**Institution:** CHRIST University, Department of Computer Science & Engineering  
**Course / Section:** 6BTCSAIML A  
**Team ID:** AI-040  
**Milestone:** Week 2  
**Branch:** `feature/week2-implementation`  

---

## 1. Project Introduction

The University Exam Timetabling and Hall Allocation Engine (`AI-040-PS-067`) is a high-reliability, command-file driven backend engine designed to solve the multi-constraint university examination scheduling problem. The engine schedules end-semester courses into fixed morning (`FN: 09:30–12:30`) and afternoon (`AN: 14:00–17:00`) sessions, completely eliminating student examination clashes, enforcing pedagogical study gaps between core courses, managing backlog examinations in isolated supplementary windows, respecting session-level hall capacity ceilings, and supporting downstream hall packing and invigilation.

The engine operates strictly deterministically without nondeterministic metaheuristics, external database servers, graphical interfaces, or machine learning frameworks, ensuring 100% reproducible examination schedules.

---

## 2. Developer Identity and Assigned Responsibilities

- **Developer Name:** Steven Mathew Binu
- **Register Number:** `2462157`
- **Assigned Role:** Scheduling & Conflict Resolution Lead
- **Leadership Responsibility:** Week 2 Implementation Coordinator
- **Assigned Milestone:** Week 2 (Scheduling Subsystem, Algorithms ALG-02, ALG-03, ALG-04, ALG-05, ALG-06, ALG-07, and ALG-10 scheduling hook)
- **Primary Package:** `src/exam_engine/scheduling/`

### Team Governance & Ownership Boundaries
As documented in [`docs/12_MODULE_OWNERSHIP.md`](../../12_MODULE_OWNERSHIP.md), the capstone divides responsibility among three developers:
1. **Mishael Julian (`2462184`):** Architecture, Validation & Integration Lead (Week 1 Design Lead; Domain Kernel M1, Invigilation M4, Independent Validator, CLI Orchestrator).
2. **Steven Mathew Binu (`2462157`):** Scheduling & Conflict Resolution Lead (Week 2 Coordinator; Session Generator, Conflict Graph, Gap Validator, Course Ordering, Timetable Scheduler, Supplementary Scheduling, Small-Course Repair Scheduling Hook).
3. **Tanisha Chhetri (`2462160`):** Spatial Allocation & Change Management Lead (Week 3 Coordinator; Hall Allocation, Seating Arrangement, Accessibility Seating, Incremental Recomputation).

---

## 3. Week 2 Objectives

The primary objectives for the Week 2 milestone were:
1. Implement the deterministic examination session generation algorithm (`ALG-02`) with calendar, holiday, and closed-slot handling.
2. Build the student conflict graph construction engine (`ALG-03`) to detect same-session clashes and same-day fatigue conflicts, respecting backlog consent exceptions.
3. Formulate the core-course gap validator (`ALG-04`) to compute programme-semester cohort separations.
4. Establish the deterministic course ordering heuristic (`ALG-05`) with exact lexical tie-breaking.
5. Implement supplementary examination eligibility (`ALG-07`) with strict temporal window and slot constraints.
6. Develop the primary greedy timetable scheduler (`ALG-06`) incorporating a two-pass architecture (Pass 1 strict, Pass 2 controlled relaxation), 90% aggregate capacity ceilings, and external hall packability checking.
7. Integrate the small-course deferral and repair scheduling interface (`ALG-10`).
8. Establish a comprehensive unit and integration testing suite verifying all constraints, determinism, and performance across realistic examination datasets.

---

## 4. Implementation Scope

### In-Scope (Implemented & Verified)
- `src/exam_engine/scheduling/session_generator.py` (ALG-02)
- `src/exam_engine/scheduling/conflict_graph.py` (ALG-03)
- `src/exam_engine/scheduling/gap_validator.py` (ALG-04)
- `src/exam_engine/scheduling/ordering.py` (ALG-05)
- `src/exam_engine/scheduling/supplementary.py` (ALG-07)
- `src/exam_engine/scheduling/scheduler.py` (ALG-06)
- `src/exam_engine/scheduling/small_course_repair.py` (ALG-10 scheduling hook)
- `src/exam_engine/scheduling/__init__.py`
- Complete unit test suite (`tests/unit/test_*.py`, 143 passing tests)
- Complete integration test suite (`tests/integration/test_*.py`, 29 passing tests)

### Out-of-Scope (Strictly Preserved for Teammates)
- Domain entities and enums (`exam_engine.domain`, owned by Mishael Julian).
- Physical hall allocation, seating matrices, and accessibility allocation (`exam_engine.allocation`, owned by Tanisha Chhetri).
- Invigilator and building-chief assignment (`exam_engine.invigilation`, owned by Mishael Julian).
- Incremental change recomputation commands (`exam_engine.changes`, owned by Tanisha Chhetri).
- Command-line interface and orchestrator (`cli.py`, owned by Mishael Julian).

---

## 5. Phase-by-Phase Development History

The Week 2 implementation proceeded across 8 strictly sequenced phases:

```mermaid
flowchart TD
    P1["Phase 1: Architecture Review & Planning"] --> P2["Phase 2: Session Generator (ALG-02)"]
    P2 --> P3["Phase 3: Conflict Graph (ALG-03)"]
    P3 --> P4["Phase 4: Gap Validation (ALG-04)"]
    P4 --> P5A["Phase 5A: Deterministic Ordering (ALG-05)"]
    P5A --> P5B["Phase 5B: Supplementary Rules (ALG-07)"]
    P5B --> P5C["Phase 5C: Timetable Scheduler (ALG-06)"]
    P5C --> P6["Phase 6: Small-Course Deferral & Repair (ALG-10)"]
    P6 --> P7["Phase 7: Integration & Scalability Benchmarks"]
    P7 --> P8["Phase 8: Documentation & Handover"]
```

1. **Phase 1 (Planning & Repository Audit):** Reviewed all 22 Week 1 architecture documents, confirmed module ownership, verified Python 3.12.3 environment, and prepared the implementation roadmap.
2. **Phase 2 (ALG-02 Session Generator):** Implemented chronological session expansion, holiday and closed-slot exclusions, supplementary date tagging, and empty-window error handling. Delivered 12 unit tests.
3. **Phase 3 (ALG-03 Conflict Graph):** Implemented same-session conflict detection, same-day conflict detection, and backlog consent overrides. Delivered 13 unit tests (25 cumulative).
4. **Phase 4 (ALG-04 Gap Validator):** Implemented programme-semester cohort mapping, core-course classification, and minimum 2-calendar-day separation. Delivered 30 unit tests (55 cumulative).
5. **Phase 5A (ALG-05 Course Ordering):** Implemented deterministic course ordering based on `(-enrolment_count, -credits, course_code)`. Delivered 17 unit tests (72 cumulative).
6. **Phase 5B (ALG-07 Supplementary Eligibility):** Implemented temporal supplementary window rules (final 3 active dates, AN-only for $\le 50$, FN/AN for $> 50$, final-day FN exclusion). Delivered 25 unit tests (97 cumulative).
7. **Phase 5C (ALG-06 Timetable Scheduler):** Implemented two-pass greedy earliest-feasible-session scheduler with 90% hall capacity enforcement, soft violation logging, and pluggable packability checking. Delivered 24 unit tests (121 cumulative).
8. **Phase 6 (ALG-10 Small-Course Deferral & Repair):** Implemented small-course ($1 \le N \le 9$) deferral after Pass 2 failure, deterministic repair pairing across distinct departments, and structured infeasibility diagnostics. Delivered 22 unit tests (143 cumulative).
9. **Phase 7 (Integration & Benchmarking):** Built 4 comprehensive test scenarios (A, B, C, D), dual-oracle validator, determinism tests, and scalability benchmarks. Delivered 29 integration tests (172 cumulative passing tests).
10. **Phase 8 (Documentation & Handover):** Final technical guides, traceability matrix, handover specifications, and demonstration deliverables.

---

## 6. Algorithms Implemented

| Algorithm ID | Algorithm Name | Module | Primary Function |
| :--- | :--- | :--- | :--- |
| **ALG-02** | Examination Session Generation | `session_generator.py` | `generate_sessions(window, ...)` |
| **ALG-03** | Student Conflict Graph Construction | `conflict_graph.py` | `build_conflict_graph(registry)` |
| **ALG-04** | Core-Course Gap Validation | `gap_validator.py` | `build_cohorts_map(registry)`, `check_core_gap(...)` |
| **ALG-05** | Deterministic Course Ordering | `ordering.py` | `order_courses(registry)` |
| **ALG-06** | Earliest-Feasible-Session Scheduler | `scheduler.py` | `generate_timetable(registry, ...)` |
| **ALG-07** | Supplementary Examination Eligibility | `supplementary.py` | `is_supplementary_eligible(course, session, ...)` |
| **ALG-10** | Small-Course Deferral & Repair Hook | `small_course_repair.py`| `repair_deferred_courses(...)`, `is_small_course_eligible(...)` |

---

## 7. Business Rules Satisfied

- **BR-01 (Student Clash Prevention):** No student is assigned to two exams in the same session, nor two regular exams on the same date.
- **BR-02 (Core-Course Study Gaps):** Core courses sharing programme-semester cohorts require $\ge 2$ calendar days gap; relaxed in Pass 2 with an explicit soft violation log.
- **BR-03 (Deterministic Scheduling Heuristic):** Strict ordering by `(-enrolment_count, -credits, course_code)` processed into earliest feasible session.
- **BR-04 (Session Capacity Limits):** Total concurrent student enrollment cannot exceed $\lfloor \text{Aggregate Hall Capacity} \times 0.90 \rfloor$.
- **BR-05 (Small-Course Department Pairing):** Courses with $< 10$ students cannot occupy an exam hall in isolation; must be merged with another department.
- **BR-12 (Supplementary Examination Rules):** Supplementary exams restricted to the final 3 active dates, AN-only unless enrollment $> 50$.

---

## 8. Constraints Enforced

| Constraint ID | Description | Enforcing Component | Enforcement Type |
| :--- | :--- | :--- | :--- |
| **CN-06** | Non-empty examination window | `session_generator.py` | Hard Exception (`EmptyExamWindowError`) |
| **CN-07** | Same-session student clash | `conflict_graph.py`, `scheduler.py` | Hard Constraint |
| **CN-08** | Same-day student clash | `conflict_graph.py`, `scheduler.py` | Hard Constraint (overridden only by backlog consent) |
| **CN-09** | Minimum gap between core exams | `gap_validator.py`, `scheduler.py` | Soft Constraint (Pass 1 strict, Pass 2 logged fallback) |
| **CN-10** | Deterministic ordering policy | `ordering.py` | Invariant |
| **CN-11** | One exam per day per student | `scheduler.py` | Hard Constraint for regular examinations |
| **CN-12** | Aggregate 90% session capacity | `scheduler.py` | Hard Constraint |
| **CN-16** | Cross-department small course merge | `small_course_repair.py` | Hard Constraint |
| **CN-28** | Supplementary temporal eligibility | `supplementary.py`, `scheduler.py` | Hard Constraint |
| **EC-01** | Core-course gap soft violation | `scheduler.py` | Recorded as `CORE_GAP_SOFT_VIOLATION` |
| **EC-02** | Small-course boundary ($N=9$ vs $10$) | `small_course_repair.py` | Hard Boundary ($1 \le N \le 9$) |
| **EC-06** | Student enrolled in identical course twice | `conflict_graph.py` | Self-loop deduplicated |
| **EC-07** | Student with no courses / course with 0 students| `conflict_graph.py`, `ordering.py` | Zero-degree node handled |
| **EC-08** | Final-day FN-only session | `supplementary.py` | FN allowed only if $> 50$ students |

---

## 9. Technical Architecture

The scheduling subsystem is structured as a decoupled, layered pipeline communicating via Python protocols:

```mermaid
graph TD
    PR["ProblemRegistry (Input Data)"] --> SG["session_generator.py (ALG-02)"]
    PR --> CG["conflict_graph.py (ALG-03)"]
    PR --> GV["gap_validator.py (ALG-04)"]
    PR --> OC["ordering.py (ALG-05)"]
    
    SG --> SCHED["scheduler.py (ALG-06)"]
    CG --> SCHED
    GV --> SCHED
    OC --> SCHED
    
    SE["supplementary.py (ALG-07)"] --> SCHED
    HPC["HallPackabilityChecker (ALG-08 stub / injection)"] -.-> SCHED
    
    SCHED -->|Pass 1 & Pass 2 Failure| SCR["small_course_repair.py (ALG-10)"]
    SCR --> RES["TimetableResult (Assignments + Violations)"]
    SCHED --> RES
```

---

## 10. Scheduling Workflow

The scheduling engine implements a structured two-pass greedy search followed by small-course repair:

```mermaid
flowchart TD
    Start(["Start Schedule Generation"]) --> Order["Order Courses (ALG-05): (-enrolment, -credits, code)"]
    Order --> Loop["Iterate Courses in Order"]
    
    Loop --> Pass1["Pass 1: Find Earliest Feasible Session\n(All Hard Rules + Strict Core Gap)"]
    Pass1 -->|Found| Assign["Assign Course to Session"]
    
    Pass1 -->|Not Found| Pass2["Pass 2: Find Earliest Feasible Session\n(All Hard Rules, Relax Core Gap)"]
    Pass2 -->|Found| LogSoft["Assign Course + Log CORE_GAP_SOFT_VIOLATION"]
    
    Pass2 -->|Not Found| CheckSmall{"Is Small Course?\n(1 <= Enrolment <= 9)"}
    CheckSmall -->|Yes| Defer["Add to Deferred List for Repair"]
    CheckSmall -->|No| LogUnsched["Record UNSCHEDULED_COURSE Violation"]
    
    Assign --> NextCourse{"More Courses?"}
    LogSoft --> NextCourse
    Defer --> NextCourse
    LogUnsched --> NextCourse
    
    NextCourse -->|Yes| Loop
    NextCourse -->|No| Repair{"Deferred Courses Present?"}
    
    Repair -->|Yes| RunRepair["Run ALG-10 Repair:\nPair Across Distinct Departments"]
    RunRepair --> Done(["Return TimetableResult"])
    Repair -->|No| Done
```

---

## 11. Files Created and Modified

### Production Code (`src/exam_engine/scheduling/`)
- `__init__.py`: Package public API exports.
- `session_generator.py`: ALG-02 examination session generator.
- `conflict_graph.py`: ALG-03 student conflict graph builder.
- `gap_validator.py`: ALG-04 core-course gap validator.
- `ordering.py`: ALG-05 deterministic course ordering.
- `supplementary.py`: ALG-07 supplementary examination eligibility.
- `scheduler.py`: ALG-06 two-pass earliest-feasible-session scheduler.
- `small_course_repair.py`: ALG-10 small-course deferral and repair hook.

### Unit Test Suite (`tests/unit/`)
- `test_session_generator.py`: 12 tests for ALG-02.
- `test_conflict_graph.py`: 13 tests for ALG-03.
- `test_gap_validator.py`: 30 tests for ALG-04.
- `test_ordering.py`: 17 tests for ALG-05.
- `test_supplementary.py`: 25 tests for ALG-07.
- `test_scheduler.py`: 24 tests for ALG-06.
- `test_small_course_repair.py`: 22 tests for ALG-10.

### Integration Test Suite (`tests/integration/`)
- `fixtures.py`: Self-contained protocol stubs, registries, dual-oracle validator, and realistic scenario generators.
- `test_scheduling_pipeline.py`: 3 end-to-end pipeline execution tests.
- `test_constraint_verification.py`: 11 dual-oracle hard and soft constraint tests.
- `test_deferred_repair_integration.py`: 5 repair and boundary integration tests.
- `test_determinism_reproducibility.py`: 5 permutation invariance and reproducibility tests.
- `test_scalability_performance.py`: 4 benchmark and diagnostic tests.
- `test_timetable_demonstration.py`: 1 timetable demonstration test.

---

## 12. Implementation Decisions

1. **Protocol-Driven Decoupling:** Implemented structural typing (`typing.Protocol`) across all scheduling modules. This allowed full implementation and rigorous unit/integration testing of Week 2 scheduling without waiting for Mishael Julian's M1 shared domain kernel.
2. **Defensive Enrolment Access:** Support both `registry.enrolments_by_course` ($O(1)$) and fallback aggregation over `registry.enrolments_by_student` ($O(E)$), ensuring compatibility with all test fixture variants.
3. **Pluggable Hall Packability Interface:** Designed `HallPackabilityChecker` as a dependency-injected callable `(session, courses, registry, closed_halls) -> bool`. When absent, `scheduler.py` enforces the aggregate 90% capacity ceiling; when provided by Tanisha Chhetri's Week 3 allocation engine, exact physical packing is audited.
4. **Independent Dual-Oracle Validation:** Integration tests evaluate generated timetables using a completely separate constraint auditor (`assert_hard_constraints_satisfied`) rather than trusting the scheduler's internal state.

---

## 13. Technical Challenges Encountered

1. **Delayed M1 Domain Infrastructure:** The shared domain kernel was not published prior to Week 2.  
   *Resolution:* Built structural protocols in each scheduling module and self-contained test entities in `tests/integration/fixtures.py`.
2. **Ambiguity in Supplementary Window Definition (AS-015):** Whether holidays or non-session days count towards the "final three days".  
   *Resolution:* Grounded in `ALG-02`: tagged the final 3 *active session dates* chronologically.
3. **Permutation Invariance Across Python Dictionaries:** Standard dictionary iterations can cause order discrepancies across runs.  
   *Resolution:* Strict 6-tuple sort in `ALG-05` with `course_code` lexical tie-breaking guarantees absolute run-to-run determinism.
4. **Repair Reversibility:** An invalid repair candidate could corrupt session capacity.  
   *Resolution:* Implemented rollback snapshots during repair trials; rejecting unfeasible pairings restores original state cleanly.

---

## 14. Testing Results

### Unit Test Execution
- **Command:** `python -m pytest tests/unit/`
- **Results:** 143 passed in 0.30 seconds.
- **Failures / Regressions:** 0.

### Integration Test Execution
- **Command:** `python -m pytest tests/integration/`
- **Results:** 29 passed in 0.38 seconds.
- **Failures / Regressions:** 0.

### Combined Test Suite
- **Command:** `python -m pytest`
- **Total Tests:** 172 passed in 0.54 seconds.
- **Code Linter:** `python -m ruff check src/ tests/` $\to$ 0 errors.

---

## 15. Performance Evaluation

Measured using `time.perf_counter()` and `tracemalloc` on Python 3.12.3:

| Dataset | Courses | Students | Sessions | Runtime (ms) | Peak RAM (MB) | Scheduled % | Violations |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Scenario A (Small)** | 10 | 50 | 10 | **3.48 ms** | **0.02 MB** | 100% | 0 |
| **Scenario B (Medium)** | 30 | 300 | 20 | **22.04 ms** | **0.20 MB** | 40% | 0 soft, 18 unsched |
| **Scenario C (Large)** | 100 | 1,000 | 30 | **136.66 ms** | **2.15 MB** | 38% | 8 soft, 62 unsched |
| **Scenario D (Infeasible)**| 2 | 120 | 1 | **0.20 ms** | **<0.01 MB** | 0% | 2 unscheduled |

All runs complete well under the 5.0-second architectural ceiling. Memory footprint is negligible ($\le 2.15\text{ MB}$).

---

## 16. GitHub Contribution Summary

- **Total Commits:** 32 commits dedicated to Week 2 scheduling implementation.
- **Branch:** `feature/week2-implementation` (synchronized with `origin`).
- **Files Modified / Added:** 8 production modules, 14 test modules, 6 documentation deliverables.
- **Net Lines of Code:** $\sim 2,500$ lines of tested production code; $\sim 3,200$ lines of test code.

---

## 17. Module Ownership Compliance

- **Steven Mathew Binu (`2462157`):** Authored 100% of the scheduling code in `src/exam_engine/scheduling/`.
- **Mishael Julian (`2462184`):** Respected ownership of domain, invigilation, validation, and CLI.
- **Tanisha Chhetri (`2462160`):** Respected ownership of physical hall allocation and change management.

---

## 18. Remaining Dependencies & Handover

1. **M1 Shared Domain Entities:** When Mishael Julian publishes `exam_engine.domain`, the scheduling subsystem connects seamlessly via structural protocol compatibility without requiring internal rewrites.
2. **M3 Hall Packability Checker:** When Tanisha Chhetri publishes `exam_engine.allocation`, `scheduler.py` and `small_course_repair.py` accept the allocation function directly via dependency injection.

---

## 19. Final Week 2 Readiness Assessment

The Week 2 examination scheduling and conflict resolution engine is **100% complete, fully verified, and integration-ready**. All acceptance criteria have been met with zero regressions and clean quality gates.
