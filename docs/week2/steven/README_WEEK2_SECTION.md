# Proposed README Section: Week 2 Scheduling Subsystem

> **Note for Team Integration:**  
> This section is prepared by Steven Mathew Binu (`2462157`, Week 2 Coordinator) for inclusion into the root [`README.md`](../../../README.md) during Week 2 final review and handover.

---

## Week 2: Deterministic Examination Scheduling Subsystem

The Week 2 milestone implements the core scheduling, conflict detection, core-course gap validation, and supplementary examination rules in `src/exam_engine/scheduling/`.

### Key Capabilities
- **Deterministic Greedy Scheduler (`ALG-06`):** Two-pass earliest-feasible-session greedy scheduler with 90% hall capacity enforcement (`BR-04`, `CN-11`).
- **Student Conflict Graph (`ALG-03`):** Graph construction detecting same-session clashes (`BR-01`, `CN-07`) and same-day fatigue conflicts (`CN-08`), respecting backlog consent exceptions.
- **Core-Course Gap Validation (`ALG-04`):** Enforces $\ge 2$ calendar days gap between core exams sharing cohorts (`BR-02`), with Pass 2 controlled relaxation and diagnostic logging (`EC-01`).
- **Deterministic Heuristic Ordering (`ALG-05`):** Sorts courses by `(-enrolment_count, -credits, course_code)` (`BR-03`, `CN-10`).
- **Supplementary Eligibility (`ALG-07`):** Restricts supplementary exams to the final 3 active dates, AN-only unless enrolment $> 50$ (`BR-12`, `CN-28`).
- **Small-Course Repair Hook (`ALG-10`):** Deferral and multi-department co-scheduling repair for small courses ($1 \le N \le 9$) (`BR-05`, `EC-02`).

### Verified Testing Instructions
```bash
# Execute isolated scheduling unit tests (143 tests)
python -m pytest tests/unit/ -v

# Execute realistic examination integration tests (29 tests)
python -m pytest tests/integration/ -v

# Execute complete test suite (172 tests, sub-second execution)
python -m pytest -v

# Run code style and lint check (0 errors)
python -m ruff check src/ tests/

# Execute interactive timetable demonstration
python -m pytest tests/integration/test_timetable_demonstration.py -s -v
```

### Documentation Index
All Week 2 deliverables and technical handover guides reside under `docs/week2/steven/`:
1. [Week 2 Implementation Report](docs/week2/steven/WEEK2_IMPLEMENTATION_REPORT.md) — Comprehensive development report covering all 8 phases, decisions, and outcomes.
2. [Scheduling Technical Guide](docs/week2/steven/SCHEDULING_TECHNICAL_GUIDE.md) — Architecture diagrams, public function signatures, parameters, return types, and algorithms.
3. [Requirements Traceability Matrix](docs/week2/steven/REQUIREMENTS_TRACEABILITY_MATRIX.md) — Bidirectional mapping connecting algorithms, rules, constraints, code, and tests.
4. [Testing & Verification Report](docs/week2/steven/TESTING_AND_VERIFICATION_REPORT.md) — Multi-tier test results, synthetic datasets (A, B, C, D), benchmarks, and determinism proofs.
5. [Integration & Handover Guide](docs/week2/steven/INTEGRATION_AND_HANDOVER_GUIDE.md) — Integration specifications for Mishael Julian (M1/M4) and Tanisha Chhetri (M3).
6. [Examination Timetable Demonstration](docs/week2/steven/WEEK2_DEMONSTRATION.md) — Reproducible timetable run, ASCII output table, and constraint compliance audit.
