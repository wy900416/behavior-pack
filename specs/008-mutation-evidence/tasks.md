---
feature: 008-mutation-evidence
updated: 2026-12-16
---
# Tasks: Bind mutation evidence to verification and acceptance

## Tasks

- [x] T001 Parse and validate optional `runner.yaml` mutants path (`sdd/workspace.py`) (FR-001)
- [x] T002 Add interpreter-aware mutation execution while preserving per-mutant results (`engine/mutation.py`) (FR-002)
- [x] T003 Hash mutation inputs and record advisory `mutation-check` evidence (`engine/evidence.py`) (FR-001, FR-002, FR-003)
- [x] T004 Verify mutation counts/score/status/survivors and invalidate on input changes (`engine/evidence.py`) (FR-004)
- [x] T005 Surface review warnings and include mutation evidence in acceptance records (`cli/bp.py`, `engine/acceptance.py`) (FR-003, FR-005)
- [x] T006 Enable mutation evidence on the worked example and protect runner metadata for review (`specs/002-specd-seam/runner.yaml`, `.github/CODEOWNERS`, `engine/protection.py`, `engine/hostprotection.py`) (FR-005)
- [x] T007 Add killed, survivor, missing-file, staleness, tampering, and acceptance-record tests (`tests/engine/test_mutation_evidence.py`) (FR-002, FR-003, FR-004, FR-005)
