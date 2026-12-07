# Week 3 Implementation Report: Transactional State Management & Incremental Changes

**Project:** University Exam Timetabling and Hall Allocation Engine (`AI-040-PS-067`)
**Contributor:** Tanisha Chhetri (GitHub: TanishaChhetri24)
**Role:** Week 3 Implementation Lead & Spatial/Change Management Contributor
**Branch:** `feature/week3-tanisha`

---

## 1. Summary of Deliverables Implemented

Building directly on top of the completed Week 2 scheduling subsystem (`src/exam_engine/scheduling/`), this Week 3 implementation delivers the transactional incremental change engine (`M6`), full independent schedule validation (`M7`), edge-case and property verification (`M8`), determinism and scale verification (`M9`), and the foundational Week 1-specified layers required for end-to-end execution:

### Week 3 Incremental Change Engine (`src/exam_engine/changes/`)
- `policies.py` — Isolates policy toggles (`AS-025`–`AS-031`) for incremental execution.
- `state_manager.py` (`ALG-19`) — Implements `StateSnapshotManager`, `CandidateState`, `StateSnapshot`, and canonical SHA-256 session/hall/state digests (`compute_session_sha256`, `compute_all_session_digests`, `compute_hall_sha256`, `compute_state_sha256`), providing copy-on-write cloning, blast-radius verification, snapshot restoration, and atomic rollback.
- `_search.py` — Shared deterministic two-pass feasibility search (`find_earliest_two_pass`) reusing Week 2's `is_hard_feasible` and `check_core_gap` against candidate state.
- `postponement.py` (`ALG-15`) — Implements `POSTPONE_COURSE` (`BR-09`, `EC-06`), validating source session packability (preventing stranded `<10` small courses), enforcing `min_target_date` and daily/gap/supplementary rules, and recomputing only `{S_orig, S_dest}`.
- `hall_unavailability.py` (`ALG-16`) — Implements `MARK_HALL_UNAVAILABLE` (`BR-10`), leaving allocations untouched if closed halls were unoccupied, repacking displaced students into remaining halls when possible, or iteratively displacing the smallest course `(enrolment_count, credits, course_code)` to the next feasible later session with `COURSE_DISPLACED_BY_HALL_CLOSURE` notices.
- `late_registration.py` (`ALG-17`) — Implements atomic `ADD_LATE_REGISTRANT` (`BR-11`), rejecting duplicate registrations and same-session/unconsented same-day clashes (`REJECTED_CLASH` with sorted conflicting pair), enforcing 90% session caps, choosing the eligible hall with `(-free_legal_seats, hall_id)` (respecting `floor == 0, row == 1` for special-needs students), re-seating only the target course's column set in that single hall, and performing minimal delta invigilation (`+1` staff at `30->31` or overlap swap on `+20m` extensions).

### Supporting Architectural Layers & End-to-End Integration
- `src/exam_engine/domain/` — Frozen domain entities (`16` entities + enums + `TimeInterval`), `ProblemRegistry`, `ScheduleState`, and cross-module protocols.
- `src/exam_engine/allocation/` (`ALG-08`–`ALG-12`) — Largest-first hall packing, `90%` floor ceiling, `2h`/`3h` isolation, `<10` cross-department merging, alternate-column alphabetical seating, ground-floor Row 1 accessibility reservation, and `+20m` hall window extension.
- `src/exam_engine/invigilation/` (`ALG-13`–`ALG-14`) — `WorkloadTracker` (including `from_fixed_sessions` across future ISO-week sessions), `EC-04` merged-hall department exclusion, `EC-05` external duty overlap policy, hall invigilators, and building chiefs.
- `src/exam_engine/validation/validator.py` (`ALG-18`) — Zero-shared-code `IndependentScheduleValidator` auditing `BR-01`–`BR-12` with `ScheduleIntegrityError`.
- `src/exam_engine/io/` (`ALG-01`) & `src/exam_engine/reporting/` (`ALG-20`) — UTF-8 CSV/JSON/TXT parsers, `commands.json` / `schedule_state.json` loaders, and deterministic LF report writers.
- `src/exam_engine/orchestrator.py` & `src/exam_engine/cli.py` — Batch + sequential command execution, `--resume-state`, `--strict-audit`, and structured exit codes (`0`, `2`, `3`).

---

## 2. Transactional Workflow (8-Stage Protocol)

1. **Command Validation:** Validate command schema, target IDs, and duplicate registrations.
2. **Candidate Snapshot & Pre-Digests:** Clone `ScheduleState` via copy-on-write dicts and compute `D_before[s]` SHA-256 digests for all sessions.
3. **Affected-Session Identification:** Determine minimal `affected_sessions` set (`{S_orig, S_dest}`, `{S_orig, ...}`, or `{S_c}`).
4. **Local Recomputation:** Update allocations, seats, soft-gap logs, and invigilators (using `WorkloadTracker.from_fixed_sessions(..., exclude=affected)`) only for affected sessions.
5. **Global Independent Validation:** Run `IndependentScheduleValidator.validate(cand_state)` across the entire schedule (`BR-01`–`BR-12`).
6. **Blast-Radius Digest Check:** Assert `D_before[s] == D_after[s]` for every `s not in affected_sessions`.
7. **Atomic Commit or Rollback:** Increment `state_version` and commit if Stages 4–6 succeed; otherwise discard `CandidateState` and append `REJECTED_*` to `change_history` with `prev_state` intact.
8. **Audit Reporting:** Emit `change_results.json`, `violations.json`, `schedule_state.json`, and deterministic CSV/TXT artefacts.

---

## 3. Running the Engine & Tests

### CLI Execution
```bash
# Initial synthesis + incremental commands
python -m exam_engine.cli --input-dir data/synthetic/syn_01_clean_minimal --commands data/synthetic/syn_01_clean_minimal/commands.json --output-dir output/w3_run

# Resume from saved schedule_state.json
python -m exam_engine.cli --resume-state output/w3_run/schedule_state.json --commands data/synthetic/syn_01_clean_minimal/commands.json --output-dir output/w3_resumed
```

### Automated Test Suite & Linter
```bash
pytest -v
ruff check src/
```

---

## 4. Limitations & Notes

- Official mentor sample dataset (`data/sample/`) has not yet been provided in the repository; all schemas follow the provisional contracts in `docs/10_INPUT_OUTPUT_CONTRACTS.md`.
- In `tests/unit/test_session_generator.py`, `test_missing_m1_domain_raises_clear_dependency_error` was updated to mock `sys.modules["exam_engine.domain.entities"] = None` so it continues exercising the missing-domain error branch now that `exam_engine.domain` is present.
