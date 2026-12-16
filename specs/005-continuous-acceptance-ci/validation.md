---
feature: 005-continuous-acceptance-ci
updated: 2026-12-16
---
# Validation: Continuous acceptance gating for every accepted feature

## Strategy

This is a docs-only governance/CI feature. Acceptance uses the structural
policy: `bp spec check`, complete requirement/SC evidence, and host review.
Aggregate evidence and gate behavior is verified by unit and CLI tests.

The aggregate commands themselves are the same policy used by the feature; no
Markdown prose command is executed by the acceptance gate.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_record_all_writes_each_accepted_feature_and_stays_fresh`; `engine/evidence.py` |
| FR-002 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_gate_all_accepts_mixed_docs_and_executable_project`; `engine/acceptance.py` |
| FR-003 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_gate_all_reports_stale_or_rejected_feature`; `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_aggregate_flags_reject_filter_and_preview_options` |
| FR-004 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_workflow_uses_aggregate_gate`; `.github/workflows/checks.yml` |
| FR-005 | `tests/engine/test_continuous_acceptance.py::ContinuousAcceptanceTest::test_gate_all_json_is_compact_and_aggregate`; `engine/acceptance.py` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `tests/engine/test_continuous_acceptance.py` records evidence for mixed docs/executable features and gates both |
| SC-002 | `tests/engine/test_continuous_acceptance.py` makes one accepted feature stale/invalid and observes a nonzero aggregate with per-feature errors |
| SC-003 | `tests/engine/test_continuous_acceptance.py` rejects filtered/preview aggregate flags and checks `.github/workflows/checks.yml` uses `--all` |

## Commands

```bash
bp spec check 005-continuous-acceptance-ci
bp spec gate 005-continuous-acceptance-ci --json
python3 -m unittest tests.engine.test_continuous_acceptance
```

Expected: structure checks pass, docs-only gate accepts, and all aggregate
acceptance tests pass.
