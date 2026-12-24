---
feature: 007-configurable-runners
updated: 2026-12-16
---
# Validation: Configurable runners for non-Python executable features

## Strategy

This is a docs-only governance feature. Acceptance uses the structural policy:
`bp spec check`, complete requirement/SC evidence, and host review. Runner and
end-to-end non-Python behavior is verified by unit/CLI tests.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_nonpython_runner.py::ConfigurableRunnerTest::test_contract_loads_interpreter_and_explicit_commands`; `tests/engine/test_nonpython_runner.py::ConfigurableRunnerTest::test_invalid_interpreter_and_commands_are_contract_errors` |
| FR-002 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_nonpython_runner.py::ConfigurableRunnerTest::test_check_and_reconcile_use_configured_runner`; `tests/engine/test_runner.py::RunnerHardeningTest::test_explicit_command_prefix_runs_non_python_style_source` |
| FR-003 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_nonpython_runner.py::ConfigurableRunnerTest::test_non_python_reconcile_requires_explicit_commands` |
| FR-004 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_nonpython_runner.py::ConfigurableRunnerTest::test_contract_loads_interpreter_and_explicit_commands`; `sdd/workspace.py` |
| FR-005 | unverified: docs-only governance feature with no frozen behavior contract; `README.md` runner/limitations sections; `docs/WORKFLOW.md` runner section; `tests/sdd/test_discover.py::DiscoverPromptTest::test_prompt_describes_brownfield_discovery_and_gates` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `test_check_and_reconcile_use_configured_runner` runs a non-`.py` source with explicit interpreter and commands through check and reconcile |
| SC-002 | `test_non_python_reconcile_requires_explicit_commands` and `test_invalid_interpreter_and_commands_are_contract_errors` cover missing/malformed metadata |
| SC-003 | `tests/engine/test_runner.py` checks prefix/direct execution; v1 evidence invalidation removed with v1 governance |

## Commands

```bash
bp spec check 007-configurable-runners
python3 -m unittest tests.engine.test_runner tests.engine.test_nonpython_runner
```

Expected: structure checks pass, docs-only gate accepts, and all runner tests
pass.
