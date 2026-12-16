---
feature: 006-acceptance-records
updated: 2026-12-16
---
# Validation: Content-addressed acceptance records

## Strategy

This is a docs-only governance feature. Acceptance uses the structural policy:
`bp spec check`, complete requirement/SC evidence, and host review. Record
emission and verification behavior is verified by unit and CLI tests.

No Markdown prose command is executed by the acceptance gate.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_acceptance_record_roundtrip_and_verification`; `engine/acceptance.py` |
| FR-002 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_acceptance_record_roundtrip_and_verification`; `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_failed_gate_record_is_explicitly_rejected` |
| FR-003 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_acceptance_record_detects_tampering_and_staleness`; `engine/acceptance.py` |
| FR-004 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_ci_issuer_metadata_is_recorded_without_claiming_trust`; `tests/engine/test_protection.py::ProtectionTest::test_candidate_cannot_edit_its_own_acceptance_record` |
| FR-005 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_workflow_uses_aggregate_gate`; `.github/workflows/checks.yml` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `test_acceptance_record_roundtrip_and_verification` emits a record with matching ID and verifies it against a fresh accepted-set gate |
| SC-002 | `test_acceptance_record_detects_tampering_and_staleness` and `test_failed_gate_record_is_explicitly_rejected` reject edited, stale, and failed records |
| SC-003 | `test_workflow_uses_aggregate_gate` and `test_ci_issuer_metadata_is_recorded_without_claiming_trust` cover CI issue/verify/upload and explicit non-authoritative issuer metadata |

## Commands

```bash
bp spec check 006-acceptance-records
bp spec gate 006-acceptance-records --json
python3 -m unittest tests.engine.test_continuous_acceptance
```

Expected: structure checks pass, docs-only gate accepts, and all acceptance
record tests pass.
