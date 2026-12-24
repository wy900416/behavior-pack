---
feature: 012-stateful-seams
updated: 2026-12-23
---
# Validation: Isolated mutable state and post-run state assertions

## Strategy

Engine feature verified by `tests/engine/test_stateful_runner.py`,
`tests/engine/test_stateful_freeze.py`, existing engine unit tests, strict SDD
checks, and the full regression gate on `002-specd-seam`.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_validate_inside_kind_and_target`; `tests/engine/test_validate.py::ValidateBoundaryTest::test_inside_needs_snapshot_and_reset` |
| FR-002 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_sqlite_traces_are_isolated_and_mixed_with_read_only`; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_missing_inside_fixture_rejected_by_check_paths` |
| FR-003 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_sqlite_traces_are_isolated_and_mixed_with_read_only`; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_read_only_tamper_alongside_inside_store_raises_runner_error`; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_fs_isolation_binary_hash_and_dotted_comparator_paths` |
| FR-004 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_sqlite_post_run_mismatch_classifies_regression_and_declared_change`; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_fs_isolation_binary_hash_and_dotted_comparator_paths` |
| FR-005 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_stateful_freeze.py::StatefulFreezeTest::test_frozen_stateful_suite_runs_self_contained_outside_repo` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_sqlite_traces_are_isolated_and_mixed_with_read_only`; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_sqlite_post_run_mismatch_classifies_regression_and_declared_change`; `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_read_only_tamper_alongside_inside_store_raises_runner_error` |
| SC-002 | `tests/engine/test_stateful_runner.py::StatefulRunnerTest::test_fs_isolation_binary_hash_and_dotted_comparator_paths` |
| SC-003 | `tests/engine/test_stateful_freeze.py::StatefulFreezeTest::test_frozen_stateful_suite_runs_self_contained_outside_repo` |

## Commands

```bash
python3 -m cli spec check --strict
python3 -m cli spec trace 002-specd-seam
python3 -m cli check --feature 002-specd-seam
python3 -m cli reconcile --feature 002-specd-seam
python3 -m engine.frozen run tests/frozen/specd.cli@6 --source legacy/specd/specd.py
python3 -m unittest tests.engine.test_stateful_runner tests.engine.test_stateful_freeze tests.engine.test_validate tests.engine.test_corpus_loader tests.engine.test_runner tests.engine.test_compare_registry tests.engine.test_frozen_suite tests.engine.test_reconcile
python3 -m unittest discover -s tests -t .
```
