---
feature: 015-factory-gate-and-seam2
updated: 2026-12-23
---
# Validation: Unified factory gate and stateful HTTP worked example

## Strategy

Executable HTTP + SQLite + outbound-webhook feature verified by `bp gate`,
`bp check --feature 015-factory-gate-and-seam2`,
`bp reconcile --feature 015-factory-gate-and-seam2`, frozen suite
`tests/frozen/taskhub.http@1`, `bp metrics --mutants mutations/taskhub.yaml`
(`mutation_score == 1.0`, 7/7 killed), `tests/cli/test_gate.py`, and the full
unittest suite.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | unverified: CLI gate orchestration outside taskhub HTTP seam; `tests/cli/test_gate.py::FactoryGateTest::test_gate_discovers_multiple_accepted_features_and_passes`; `tests/cli/test_gate.py::FactoryGateTest::test_gate_fails_on_frozen_suite_regression`; `tests/cli/test_gate.py::FactoryGateTest::test_gate_fails_when_protect_detects_tampering`; `tests/cli/test_gate.py::FactoryGateTest::test_repository_gate_verifies_both_specd_and_taskhub` |
| FR-002 | `bp check --feature 015-factory-gate-and-seam2` (11 clean); `tests/cli/test_gate.py::FactoryGateTest::test_repository_gate_verifies_both_specd_and_taskhub` |
| FR-003 | `bp check --feature 015-factory-gate-and-seam2` (11 clean, covering 200/404/idempotent/502 rollback); `tests/cli/test_gate.py::FactoryGateTest::test_repository_gate_verifies_both_specd_and_taskhub` |
| FR-004 | unverified: CI workflow and default_feature compatibility outside taskhub HTTP seam; `tests/cli/test_gate.py::FactoryGateTest::test_default_feature_falls_back_to_002_specd_seam_only_when_present`; `.github/workflows/checks.yml`; `.github/workflows/trusted-verifier.yml` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `tests/cli/test_gate.py::FactoryGateTest::test_gate_discovers_multiple_accepted_features_and_passes`; `tests/cli/test_gate.py::FactoryGateTest::test_gate_fails_on_frozen_suite_regression`; `tests/cli/test_gate.py::FactoryGateTest::test_gate_fails_when_protect_detects_tampering`; `tests/cli/test_gate.py::FactoryGateTest::test_repository_gate_verifies_both_specd_and_taskhub` |
| SC-002 | `bp check --feature 015-factory-gate-and-seam2` (11 clean), `bp reconcile --feature 015-factory-gate-and-seam2` (0 errors, 1 signed exclusion warning for `GET /health`), and `tests/frozen/taskhub.http@1` (11/11 pass) |
| SC-003 | `bp metrics --feature 015-factory-gate-and-seam2 --mutants mutations/taskhub.yaml --format json` -> `mutation_score: 1.0` (7/7 killed) |
| SC-004 | `tests/cli/test_gate.py::FactoryGateTest::test_default_feature_falls_back_to_002_specd_seam_only_when_present`; `python3 -m unittest discover -s tests -t .` |

## Commands

```bash
python3 -m cli spec check --strict
python3 -m cli spec trace 015-factory-gate-and-seam2
python3 -m cli check --feature 015-factory-gate-and-seam2
python3 -m cli reconcile --feature 015-factory-gate-and-seam2
python3 -m cli gate --format json
python3 -m cli metrics --feature 002-specd-seam --mutants mutations/specd.yaml --format json
python3 -m cli metrics --feature 015-factory-gate-and-seam2 --mutants mutations/taskhub.yaml --format json
python3 -m unittest tests.cli.test_gate
python3 -m unittest discover -s tests -t .
```
