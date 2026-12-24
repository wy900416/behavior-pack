---
feature: 011-clean-v2-and-diff
updated: 2026-12-23
---
# Validation: Clean v2 baseline and non-Python diff parity

## Strategy

Docs-only governance and engine parity feature verified by unit tests in
`tests/engine/test_nonpython_diff.py`, strict SDD checks, the existing
`002-specd-seam` checks, and the full unittest suite.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | unverified: docs-only governance/parity feature with no frozen behavior contract; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_compare_implementations_with_configured_interpreter_zero_and_nonzero_divergence`; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_compare_implementations_per_impl_interpreters_mapping`; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_default_python_behavior_preserved_when_interpreter_unset` |
| FR-002 | unverified: docs-only governance/parity feature with no frozen behavior contract; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_bp_diff_uses_feature_runner_interpreter_and_standalone_override`; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_bp_metrics_impl_uses_configured_interpreter` |
| FR-003 | unverified: docs-only governance/parity feature with no frozen behavior contract; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_v1_docs_archived_and_active_docs_clean` |
| FR-004 | unverified: docs-only governance/parity feature with no frozen behavior contract; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_v1_docs_archived_and_active_docs_clean` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_compare_implementations_with_configured_interpreter_zero_and_nonzero_divergence`; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_compare_implementations_per_impl_interpreters_mapping`; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_bp_diff_uses_feature_runner_interpreter_and_standalone_override`; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_bp_metrics_impl_uses_configured_interpreter`; `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_default_python_behavior_preserved_when_interpreter_unset` |
| SC-002 | `tests/engine/test_nonpython_diff.py::NonPythonDiffParityTest::test_v1_docs_archived_and_active_docs_clean` |
| SC-003 | `python3 -m cli spec check --strict`, `python3 -m cli spec trace 002-specd-seam`, `python3 -m cli check --feature 002-specd-seam`, `python3 -m cli reconcile --feature 002-specd-seam`, `python3 -m engine.frozen run tests/frozen/specd.cli@6 --source legacy/specd/specd.py`, and `python3 -m unittest discover -s tests -t .` |

## Commands

```bash
python3 -m cli spec check --strict
python3 -m cli spec trace 002-specd-seam
python3 -m cli check --feature 002-specd-seam
python3 -m cli reconcile --feature 002-specd-seam
python3 -m engine.frozen run tests/frozen/specd.cli@6 --source legacy/specd/specd.py
python3 -m unittest tests.engine.test_nonpython_diff tests.engine.test_nonpython_runner tests.engine.test_ambiguity tests.cli.test_metrics
python3 -m unittest discover -s tests -t .
```
