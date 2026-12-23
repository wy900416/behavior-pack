---
feature: 012-stateful-seams
spec: spec.md
updated: 2026-12-23
---
# Tasks: Isolated mutable state and post-run state assertions

## Tasks

- [x] T001 Extend `validate_boundary` in `engine/validate.py` to support `mode: inside` with `kind: fs | sqlite` and relative non-escaping `target`. (FR-001)
- [x] T002 Update `engine/corpus/loader.py` (`Trace.state_stores`, mixed `_check_state`, `check_paths`) and `engine/reconcile.py` for mixed read-only `paths` and named `inside` stores. (FR-002)
- [x] T003 Create `engine/state.py` with `inside_stores`, `prepare_trace_workspace`, and `observe_state` for isolated `fs` and `sqlite` stores. (FR-003, FR-004)
- [x] T004 Update `engine/compare/registry.py` (`resolve`) to support dotted filename keys in observed state dicts. (FR-004)
- [x] T005 Wire `boundary`, workspace isolation, read-only fingerprinting, and post-run state observations into `engine/runner.py`, `engine/check.py`, `engine/frozen/runner.py`, and bundle `state_stores` fixtures in `engine/frozen/generator.py`. (FR-003, FR-004, FR-005)
- [x] T006 Add `tests/engine/test_stateful_runner.py` and `tests/engine/test_stateful_freeze.py` covering isolation, classification, read-only tamper detection, dotted keys, and self-contained frozen suites. (FR-001, FR-002, FR-003, FR-004, FR-005)
