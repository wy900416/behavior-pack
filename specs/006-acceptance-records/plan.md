---
feature: 006-acceptance-records
spec: spec.md
updated: 2026-12-16
---
# Plan: Content-addressed acceptance records

## Summary

Extend the aggregate acceptance evaluator with a deterministic record format
and verifier:

- `build_acceptance_record` converts an all-feature gate report into the
  compact record with candidate identity, per-feature decisions, issuer
  context, and a content-derived `record_id`;
- `verify_acceptance_record` recomputes the record ID, candidate identity, and
  fresh accepted-set gate, rejecting edits, staleness, and rejected decisions;
- `bp spec gate --all` gains `--record` and `--verify-record`;
- CI issues the record to `ledger/acceptance/acceptance.json`, verifies it, and
  uploads evidence plus the record as a matrix artifact.

This is a docs-only governance feature verified by unit/CLI tests.

## Technical context

- Record engine: `engine/acceptance.py` (`ACCEPTANCE_RECORD_SCHEMA`,
  `issuer_from_env`, `acceptance_record_id`, `build_acceptance_record`,
  `verify_acceptance_record`).
- CLI: `sdd/cli.py` (`bp spec gate --all --record PATH`,
  `--verify-record PATH`).
- CI: `.github/workflows/checks.yml` issues, verifies, and uploads the record.
- Trust boundary: `ledger/acceptance/**` remains excluded from candidate
  identity and rejected as a candidate write by `bp protect`; host review,
  required checks, and artifact provenance remain the authority.
- Tests: `tests/engine/test_continuous_acceptance.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Record identity is content-derived from versioned evidence and candidate inputs. |
| P2 | PASS | Host approval remains explicit; a record does not replace the boundary owner or reviewer. |
| P3 | PASS | Record verification binds full accepted-set decisions; filtered/preview runs are rejected. |
| P4 | PASS | Oracle/evidence protections remain unchanged and candidates cannot edit trusted acceptance storage. |
| P5 | PASS | Records distinguish accepted, accepted-with-exception, rejected, tampered, and stale states. |
| P6 | PASS | N/A: record issuance does not change ambiguity measurement. |
| P7 | PASS | Requirements map to tasks and tests in `validation.md`. |
| P8 | PASS | Acceptance records are protected data, explicitly separated from local status and candidate-writable files. |
