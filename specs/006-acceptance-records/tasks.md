---
feature: 006-acceptance-records
updated: 2026-12-16
---
# Tasks: Content-addressed acceptance records

## Tasks

- [x] T001 Define the acceptance-record schema, record ID, issuer metadata, and host-authority disclaimer (`engine/acceptance.py`) (FR-001, FR-004)
- [x] T002 Build and write records from aggregate gate reports (`engine/acceptance.py`) (FR-001, FR-002)
- [x] T003 Verify record ID, candidate/evidence identity, per-feature decisions, and fresh gate agreement (`engine/acceptance.py`) (FR-002, FR-003)
- [x] T004 Add `--record` and `--verify-record` to `bp spec gate --all` (`sdd/cli.py`) (FR-002)
- [x] T005 Issue, verify, and upload the record in CI (`.github/workflows/checks.yml`) (FR-005)
- [x] T006 Add roundtrip, tampering, staleness, rejected-gate, issuer, and workflow tests (`tests/engine/test_continuous_acceptance.py`) (FR-001, FR-002, FR-003, FR-004, FR-005)
- [x] T007 Document acceptance records and mark the governance feature accepted (`docs/ACCEPTANCE.md`, `docs/WORKFLOW.md`, `README.md`, `specs/006-acceptance-records/validation.md`) (FR-001, FR-004)
