---
feature: 005-continuous-acceptance-ci
updated: 2026-12-16
---
# Tasks: Continuous acceptance gating for every accepted feature

## Tasks

- [x] T001 Add accepted-feature discovery and aggregate evidence recording (`engine/evidence.py`) (FR-001)
- [x] T002 Make evidence-directory identity exclusion directory-aware so multi-feature recording is stable (`engine/evidence.py`) (FR-001, FR-003)
- [x] T003 Add aggregate acceptance evaluation and compact per-feature output (`engine/acceptance.py`) (FR-002, FR-003, FR-005)
- [x] T004 Expose `bp evidence record --all`/`--out-dir` and `bp spec gate --all`/`--evidence-dir` (`cli/bp.py`, `sdd/cli.py`) (FR-001, FR-002, FR-003)
- [x] T005 Replace hard-coded CI evidence/gate steps with aggregate commands (`.github/workflows/checks.yml`) (FR-004)
- [x] T006 Add mixed docs/executable aggregate, failure, filter-rejection, and workflow tests (`tests/engine/test_continuous_acceptance.py`) (FR-001, FR-002, FR-003, FR-004, FR-005)
- [x] T007 Document aggregate commands and record this accepted governance feature (`README.md`, `docs/ACCEPTANCE.md`, `docs/WORKFLOW.md`, `specs/005-continuous-acceptance-ci/validation.md`) (FR-001, FR-002)
