---
feature: 007-configurable-runners
spec: spec.md
updated: 2026-12-16
---
# Plan: Configurable runners for non-Python executable features

## Summary

Keep the existing Python default and generalize the runner boundary:

- `runner.yaml` gains optional `interpreter` and `commands`;
- `run_cli` / `run_suite` accept an argv prefix before `source`;
- `bp check`, frozen suites, evidence, and acceptance pass the contract's
  interpreter through;
- reconciliation uses explicit commands for non-Python runners and retains AST
  scanning for Python;
- evidence records interpreter/commands and invalidates old records when runner
  metadata changes.

The feature is docs-only in the behavior-pack taxonomy; behavior is verified by
runner and non-Python end-to-end tests.

## Technical context

- Contract metadata and validation: `sdd/workspace.py`.
- Runner hardening and prefix execution: `engine/runner.py` (`RUNNER_VERSION`
  bumped to `engine.runner@2`).
- Check/frozen/reconcile/evidence integration: `engine/check.py`,
  `engine/frozen/runner.py`, `engine/reconcile.py`, `engine/evidence.py`,
  `cli/bp.py`.
- Tests: `tests/engine/test_runner.py`, `tests/engine/test_nonpython_runner.py`.
- Discovery/help: `sdd/discover.py`, `README.md`, `docs/WORKFLOW.md`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Runner metadata remains outside frozen suites; implementations stay replaceable. |
| P2 | PASS | Non-Python commands are explicitly declared and reconciled against the boundary. |
| P3 | PASS | Exact trace comparison is unchanged; only the process invocation changes. |
| P4 | PASS | Frozen suites remain implementation-independent and run through the configured interpreter. |
| P5 | PASS | Non-Python without commands fails rather than silently passing reconciliation. |
| P6 | PASS | N/A: this feature does not change ambiguity measurement. |
| P7 | PASS | Runner metadata is recorded in evidence and all requirements have tests. |
| P8 | PASS | Changes to interpreter/commands invalidate evidence and follow normal review controls. |
