# Scheduling Requirements Traceability Matrix (RTM)

**Project:** University Exam Timetabling and Hall Allocation Engine (`AI-040-PS-067`)  
**Milestone:** Week 2 — Scheduling & Conflict Resolution  
**Author:** Steven Mathew Binu (`2462157`), Scheduling & Conflict Resolution Lead, Week 2 Coordinator  

---

## 1. Classification Taxonomy

Each requirement in this matrix is classified into one of the following five standardized verification states:
1. **Implemented and Verified:** Fully coded in `src/exam_engine/scheduling/`, tested against unit tests and multi-scenario integration tests with independent oracle verification.
2. **Implemented but Awaiting Production Integration:** Subsystem logic fully coded and verified against structural protocols/fixtures; awaiting production domain kernel (`exam_engine.domain`, M1) or production hall allocator (`exam_engine.allocation`, M3).
3. **Partially Implemented:** Scheduler-side interface/hook implemented; downstream physical logic owned by a teammate.
4. **Blocked by External Dependency:** Implementation depends on upstream/downstream artifacts not yet published.
5. **Outside Assigned Scope:** Explicitly allocated to Mishael Julian (Architecture, Invigilation, Validation, CLI) or Tanisha Chhetri (Hall Packing, Seating Matrices, Accessibility, Changes).

---

## 2. Requirements Traceability Matrix

| Alg ID | Req ID | Rule ID | Constraint ID | Edge Case / Assumption | Implementation File | Function / Class | Relevant Test Cases | Verification Status | Outstanding Limitations / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **ALG-02** | FR-02 | BR-12 | CN-06, CN-07, CN-08 | EC-08, AS-015, AS-016 | `session_generator.py` | `generate_sessions()` | `test_session_generator.py` (TC-009..TC-020), `test_scheduling_pipeline.py` | **Implemented and Verified** | Tested with structural protocol stubs; connects seamlessly when M1 publishes domain entities. |
| **ALG-02** | FR-02 | — | CN-06 | — | `session_generator.py` | `EmptyExamWindowError` | `test_session_generator.py::test_empty_window_raises_error` | **Implemented and Verified** | Raises structured `EmptyExamWindowError` when holidays/closures consume all dates. |
| **ALG-03** | FR-01, FR-02 | BR-01 | CN-07 | EC-06, EC-07, AS-013 | `conflict_graph.py` | `build_conflict_graph()` | `test_conflict_graph.py` (TC-021..TC-033), `test_constraint_verification.py` | **Implemented and Verified** | Zero student same-session clashes guaranteed across all 4 benchmark datasets. |
| **ALG-03** | FR-01, FR-02 | BR-01 | CN-08, CN-11 | AS-014 | `conflict_graph.py` | `build_conflict_graph()` | `test_conflict_graph.py`, `test_constraint_verification.py` | **Implemented and Verified** | Same-day conflicts tracked; backlog consent flag exempts same-day pairs. |
| **ALG-04** | FR-02 | BR-02 | CN-09 | EC-01, AS-011 | `gap_validator.py` | `build_cohorts_map()`, `check_core_gap()` | `test_gap_validator.py` (TC-034..TC-063), `test_constraint_verification.py` | **Implemented and Verified** | $\ge 2$ calendar days gap enforced in Pass 1; relaxed in Pass 2 with diagnostic logging. |
| **ALG-05** | FR-02 | BR-03 | CN-10 | — | `ordering.py` | `order_courses()` | `test_ordering.py` (TC-064..TC-080), `test_determinism_reproducibility.py` | **Implemented and Verified** | Strict ordering by `(-enrolment, -credits, course_code)`; proven permutation-invariant. |
| **ALG-06** | FR-02 | BR-01..04, BR-12 | CN-07..12, CN-28 | AS-001, AS-002, AS-032 | `scheduler.py` | `generate_timetable()`, `_evaluate_hard_feasibility()` | `test_scheduler.py` (TC-081..TC-104), `test_constraint_verification.py` | **Implemented and Verified** | Two-pass greedy scheduler; enforces all hard constraints and logs soft violations. |
| **ALG-06** | FR-03 | BR-04 | CN-11, CN-12 | AS-001, AS-002 | `scheduler.py` | `is_hard_feasible()` | `test_scheduler.py`, `test_constraint_verification.py` | **Implemented and Verified** | Total session enrolment $\le \lfloor \text{Capacity} \times 0.90 \rfloor$ strictly enforced. |
| **ALG-06** | FR-03 | BR-04, BR-05 | CN-12, CN-16 | AS-006 | `scheduler.py` | `HallPackabilityChecker` protocol | `test_scheduler.py`, `test_deferred_repair_integration.py` | **Implemented but Awaiting Production Integration** | Pluggable interface tested with test stubs; awaits Tanisha Chhetri's Week 3 physical hall packer. |
| **ALG-07** | FR-02 | BR-12 | CN-28 | EC-08, AS-015 | `supplementary.py` | `is_supplementary_eligible()` | `test_supplementary.py` (TC-105..TC-112), `test_constraint_verification.py` | **Implemented and Verified** | Restricted to final 3 active dates; AN-only for $\le 50$, FN/AN for $> 50$, final-day FN exclusion. |
| **ALG-10** | FR-02, FR-03 | BR-05 | CN-16 | EC-02, AS-006, AS-007, AS-032 | `small_course_repair.py`| `repair_deferred_courses()`, `is_small_course_eligible()` | `test_small_course_repair.py`, `test_deferred_repair_integration.py` | **Implemented and Verified** | Scheduler-side deferral ($1 \le N \le 9$) and cross-department pairing verified. |
| **ALG-08** | FR-03 | BR-04, BR-05 | CN-12..16 | — | `allocation/` | Hall Allocation Engine | — | **Outside Assigned Scope** | Assigned to Tanisha Chhetri (`2462160`). Connected to scheduler via `packability_checker`. |
| **ALG-09** | FR-03 | BR-05 | CN-17 | — | `allocation/` | Alternate-Column Seating Matrix | — | **Outside Assigned Scope** | Assigned to Tanisha Chhetri (`2462160`). |
| **ALG-11** | FR-03 | BR-06 | CN-18..20 | — | `allocation/` | Accessibility Seating & Timing | — | **Outside Assigned Scope** | Assigned to Tanisha Chhetri (`2462160`). |
| **ALG-12** | FR-04 | BR-07, BR-08 | CN-21..24 | — | `invigilation/` | Invigilation Quotas & Balancing | — | **Outside Assigned Scope** | Assigned to Mishael Julian (`2462184`). |
| **ALG-13** | FR-04 | BR-07, BR-08 | CN-21..24 | — | `invigilation/` | Chief & Hall Invigilator Allocator | — | **Outside Assigned Scope** | Assigned to Mishael Julian (`2462184`). |
| **ALG-14** | FR-05 | BR-01..12 | CN-01..28 | — | `validation/` | Independent Schedule Validator | — | **Outside Assigned Scope** | Assigned to Mishael Julian (`2462184`). (Dual-oracle validator implemented in test suite). |
| **ALG-15** | FR-06 | BR-09 | CN-25 | — | `changes/` | Postponement Recomputation | — | **Outside Assigned Scope** | Assigned to Tanisha Chhetri (`2462160`). |
| **ALG-16** | FR-06 | BR-10 | CN-26 | — | `changes/` | Hall Closure Recomputation | — | **Outside Assigned Scope** | Assigned to Tanisha Chhetri (`2462160`). |
| **ALG-17** | FR-06 | BR-11 | CN-27 | — | `changes/` | Late Student Registration | — | **Outside Assigned Scope** | Assigned to Tanisha Chhetri (`2462160`). |

---

## 3. Coverage Summary
- **Total Week 2 Scheduling Algorithms Owned:** 7 (ALG-02, ALG-03, ALG-04, ALG-05, ALG-06, ALG-07, ALG-10 scheduling hook).
- **Fully Implemented and Verified:** 6 algorithms.
- **Implemented Awaiting Production Injection:** 1 interface (`HallPackabilityChecker` in ALG-06 / ALG-10, ready to receive Tanisha Chhetri's Week 3 implementation).
- **Out-of-Scope Teammate Modules:** 10 algorithms (ALG-08, ALG-09, ALG-11, ALG-12, ALG-13, ALG-14, ALG-15, ALG-16, ALG-17, ALG-18).
