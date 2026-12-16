---
feature: 003-acceptance-policy
updated: 2026-12-16
---
# Tasks: Acceptance policy and trust boundary

## Tasks

- [x] T001 Write the acceptance policy and trust-boundary document (`docs/ACCEPTANCE.md`) (FR-001, FR-002, FR-011)
- [x] T002 Define agent-writable versus trusted records and approval actors (`docs/ACCEPTANCE.md`, `specs/003-acceptance-policy/spec.md`) (FR-002)
- [x] T003 Expose structured check outcomes and frozen observations (`engine/check.py`, `engine/frozen/runner.py`) (FR-003, FR-006)
- [x] T004 Record candidate, contract, corpus, suite, runner, environment, selection, observation, and check evidence (`engine/evidence.py`) (FR-003, FR-004, FR-005)
- [x] T005 Recompute evidence identity, reject stale/filtered/edited evidence, and verify observations (`engine/evidence.py`) (FR-004, FR-005, FR-007)
- [x] T006 Reconcile requirement coverage with the frozen behavior oracle and enforce the executable/docs-only policies (`engine/acceptance.py`, `engine/evidence.py`) (FR-006, FR-007)
- [x] T007 Model scoped, attributable, expiring exceptions and non-ordinary overrides (`engine/exceptions.py`, `docs/ACCEPTANCE.md`) (FR-008, FR-009)
- [x] T008 Gate `bp spec status ... accepted` on fresh full evidence while preserving explicit `--force` behavior as untrusted (`sdd/scaffold.py`, `sdd/cli.py`) (FR-006, FR-007, FR-008)
- [x] T009 Add `bp evidence record|verify`, `bp spec gate`, and `bp protect` entry points (`cli/bp.py`, `engine/protection.py`) (FR-003, FR-006, FR-010)
- [x] T010 Protect contract/comparator/corpus/suite/change/approval/gate paths and document host controls (`CODEOWNERS`, `.github/workflows/checks.yml`, `docs/ACCEPTANCE.md`) (FR-010, FR-011)
- [x] T011 Add regression tests for evidence, acceptance, exceptions, docs-only policy, and CI protection (`tests/engine/test_evidence.py`, `tests/engine/test_acceptance.py`, `tests/engine/test_protection.py`) (FR-003, FR-004, FR-005, FR-006, FR-007, FR-008, FR-009, FR-010)
- [x] T012 Record validation evidence and mark this governance feature accepted (`specs/003-acceptance-policy/validation.md`, `specs/003-acceptance-policy/spec.md`) (FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, FR-008, FR-009, FR-010, FR-011)
