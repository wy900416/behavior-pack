---
feature: 014-http-service-runner
updated: 2026-12-23
---
# Validation: HTTP upstream service runner and route reconciliation

## Strategy

Engine feature verified by `tests/engine/test_http_runner.py`, existing
reconciliation, runner, frozen-suite, ambiguity, mutation, and CLI tests, strict
SDD checks, and the full regression gate on `002-specd-seam`.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_http_runner.py::HttpRunnerTest::test_end_to_end_check_reconcile_freeze_diff_and_mutation`; `tests/engine/test_http_runner.py::HttpRunnerTest::test_http_route_scanning_and_reconciliation` |
| FR-002 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_http_runner.py::HttpRunnerTest::test_end_to_end_check_reconcile_freeze_diff_and_mutation`; `tests/engine/test_http_runner.py::HttpRunnerTest::test_port_env_tcp_readiness_and_crash_timeout_cleanup` |
| FR-003 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_http_runner.py::HttpRunnerTest::test_http_route_scanning_and_reconciliation` |
| FR-004 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_http_runner.py::HttpRunnerTest::test_end_to_end_check_reconcile_freeze_diff_and_mutation` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `tests/engine/test_http_runner.py::HttpRunnerTest::test_end_to_end_check_reconcile_freeze_diff_and_mutation`; `tests/engine/test_http_runner.py::HttpRunnerTest::test_port_env_tcp_readiness_and_crash_timeout_cleanup` |
| SC-002 | `tests/engine/test_http_runner.py::HttpRunnerTest::test_port_env_tcp_readiness_and_crash_timeout_cleanup` |
| SC-003 | `tests/engine/test_http_runner.py::HttpRunnerTest::test_http_route_scanning_and_reconciliation` |
| SC-004 | `tests/engine/test_http_runner.py::HttpRunnerTest::test_end_to_end_check_reconcile_freeze_diff_and_mutation` |

## Commands

```bash
python3 -m cli spec check --strict
python3 -m cli spec trace 002-specd-seam
python3 -m cli check --feature 002-specd-seam
python3 -m cli reconcile --feature 002-specd-seam
python3 -m engine.frozen run tests/frozen/specd.cli@6 --source legacy/specd/specd.py
python3 -m unittest tests.engine.test_http_runner tests.engine.test_downstream_replay tests.engine.test_stateful_runner tests.engine.test_stateful_freeze tests.engine.test_reconcile tests.engine.test_runner
python3 -m unittest discover -s tests -t .
```
