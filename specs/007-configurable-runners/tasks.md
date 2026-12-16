---
feature: 007-configurable-runners
updated: 2026-12-16
---
# Tasks: Configurable runners for non-Python executable features

## Tasks

- [x] T001 Parse and validate optional `interpreter` and `commands` metadata (`sdd/workspace.py`) (FR-001)
- [x] T002 Execute configured interpreter prefixes with existing runner hardening (`engine/runner.py`) (FR-002)
- [x] T003 Pass configured interpreters through check, frozen suite, evidence, and acceptance (`engine/check.py`, `engine/frozen/runner.py`, `engine/evidence.py`, `cli/bp.py`) (FR-002, FR-004)
- [x] T004 Reconcile explicit non-Python commands and reject non-Python runners without them (`engine/reconcile.py`, `cli/bp.py`, `engine/evidence.py`) (FR-003)
- [x] T005 Record interpreter/commands in evidence and invalidate on runner metadata changes (`engine/evidence.py`) (FR-004)
- [x] T006 Document configured runners in README/WORKFLOW/discovery prompts (`README.md`, `docs/WORKFLOW.md`, `sdd/discover.py`) (FR-005)
- [x] T007 Add runner prefix, non-Python end-to-end, missing-command, validation, and staleness tests (`tests/engine/test_runner.py`, `tests/engine/test_nonpython_runner.py`) (FR-001, FR-002, FR-003, FR-004)
