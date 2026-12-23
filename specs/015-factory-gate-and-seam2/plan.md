---
feature: 015-factory-gate-and-seam2
spec: spec.md
updated: 2026-12-23
---
# Plan: Unified factory gate and stateful HTTP worked example

## Summary

Implement `engine/gate.py` and the `bp gate` CLI subcommand to run protection
audits, strict SDD validation, and `check` + `reconcile` + frozen-suite runs
across every accepted executable feature automatically. Update both GitHub
Actions workflows to invoke `bp gate`. Build the second worked seam
`legacy/taskhub/taskhub.py` (HTTP + SQLite + outbound webhook), declare its
boundary/behaviors/corpus/mutations, freeze `tests/frozen/taskhub.http@1` under
accepted change scope `changes/CHG-7.yaml`, and fall back to `002-specd-seam`
in `sdd/workspace.py:default_feature` when present among multiple executable
features.

## Technical context

- `engine/gate.py`: `GateCheck`, `GateReport`, and `run_gate(root, base=..., head=...)`.
- `cli/bp.py`: add `cmd_gate` and `gate` subparser (`--root`, `--base`, `--head`, `--format`, `--out`).
- `sdd/workspace.py`: update `default_feature` to prefer `002-specd-seam` when
  multiple executable features exist (still raising when `002-specd-seam` is
  not among them).
- `.github/workflows/checks.yml` and `.github/workflows/trusted-verifier.yml`:
  replace hardcoded `002-specd-seam` verification steps with `python -m cli gate`.
- `legacy/taskhub/taskhub.py`: compact stdlib-only HTTP + SQLite + webhook service.
- `specs/systems/taskhub.boundary.yaml`, `specs/015-factory-gate-and-seam2/{behaviors.yaml,corpus.jsonl,runner.yaml}`, `mutations/taskhub.yaml`, `tests/frozen/taskhub.http@1`.
- Prerequisite scope: `changes/CHG-7.yaml` (committed at `7bd85e3` before freezing `taskhub.http@1`).
- Tests: `tests/cli/test_gate.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | `taskhub.http@1` is frozen with bundled SQLite seed fixtures and verified hashes; `runner.yaml` stays excluded from the suite. |
| P2 | PASS | `specs/systems/taskhub.boundary.yaml` declares HTTP upstream operations, SQLite `inside` store, webhook `outside` face, outcomes, and exclusions with `unknowns: []`. |
| P3 | PASS | All comparators (`response.status`, `response.body`, `state.tasks_db.tasks`, `downstream`) use `mode: exact`. |
| P4 | PASS | `changes/CHG-7.yaml` was accepted and committed prior to freezing `taskhub.http@1`; `engine/protection.py` is unchanged; `specd.cli@1`–`@6` are untouched. |
| P5 | PASS | `bp gate` fails exit `1` on any regression, reconciliation error, or protection failure. |
| P6 | PASS | `taskhub` runs through `run_suite` -> `run_http`, enabling N-version `bp diff` over HTTP services. |
| P7 | PASS | Every FR maps to `behaviors.yaml` (for `FR-002`/`FR-003`) and/or tests in `tests/cli/test_gate.py` (for `FR-001`/`FR-004`). |
| P8 | PASS | `changes/CHG-7.yaml` records the new pack explicitly; `default_feature` retains backward compatibility without altering any contract. |

## Decisions

- **Keep `engine/protection.py` strictly unchanged.** Committed `changes/CHG-7.yaml`
  in a prior commit (`7bd85e3`) so `bp gate --base 7bd85e3 --head HEAD` passes
  with zero weakening of the oracle guard; `origin/master` must merge `CHG-7`
  before `bp gate --base origin/master --head HEAD` can pass.
- **Atomic webhook-before-commit in `POST /tasks/{id}/complete`.** Calling the
  downstream webhook before updating `status = 'done'` guarantees a `503` leaves
  the task `open` in SQLite and makes failure recovery deterministic.
- **Explicit `002-specd-seam` fallback in `default_feature`.** Per user
  decision, when multiple executable features exist and `002-specd-seam` is
  present, return `002-specd-seam`; arbitrary third-party roots without
  `002-specd-seam` continue to raise an ambiguity error.
