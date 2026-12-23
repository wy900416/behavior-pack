---
feature: 012-stateful-seams
spec: spec.md
updated: 2026-12-23
---
# Plan: Isolated mutable state and post-run state assertions

## Summary

Add a shared stdlib-only helper module `engine/state.py` for declaring,
materializing, isolating, and canonically observing `mode: inside` stores of
`kind: fs | sqlite`. Wire it into `engine/validate.py`,
`engine/corpus/loader.py`, `engine/reconcile.py`, `engine/compare/registry.py`,
`engine/runner.py`, `engine/check.py`, `engine/frozen/runner.py`, and
`engine/frozen/generator.py` while keeping read-only CLI seams on their existing
fast path with zero change to `specd.cli@6`.

## Technical context

- `engine/state.py`: `inside_stores`, `prepare_trace_workspace`, and
  `observe_state` using stdlib `tempfile`, `shutil`, `hashlib`, and `sqlite3`.
- `engine/validate.py`: extend `mode == "inside"` validation to accept
  `kind` (`fs`|`sqlite`) + relative non-escaping `target` alongside legacy
  `snapshot`+`reset`.
- `engine/corpus/loader.py`: add `Trace.state_stores`, permit mixed `paths` +
  named stores, and verify non-`"empty"` fixture paths when `check_paths=True`.
- `engine/reconcile.py`: allow mixed `paths` + named stores when tracking store
  usage.
- `engine/compare/registry.py`: allow dotted dictionary keys (e.g.
  `state.files.out.txt`) as a fallback in `resolve`.
- `engine/runner.py`, `engine/check.py`, `engine/frozen/runner.py`: accept and
  forward `boundary`, isolate traces with `inside` stores, fingerprint
  read-only `state.paths` in the trace workspace, and attach `"state"`.
- `engine/frozen/generator.py`: include non-`"empty"` `trace.state_stores`
  paths in `collect_required_files`.
- Tests: `tests/engine/test_stateful_runner.py` and
  `tests/engine/test_stateful_freeze.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Initial state snapshots are bundled into versioned frozen suites with `sha256` hashes in `manifest.json` `requires`. |
| P2 | PASS | Every mutable store is explicitly declared in `boundary.state` with `mode: inside`, `kind`, and `target`. |
| P3 | PASS | Canonical `fs` and `sqlite` observations sort paths, tables, and rows deterministically and compare with exact declared comparators. |
| P4 | PASS | Read-only fixtures remain fingerprinted before and after each run; historical `specd.cli@1`–`@6` suites are untouched. |
| P5 | PASS | Post-run state mismatches flow through `classify()` and report `regression` or `declared change` under an accepted change scope. |
| P6 | PASS | N/A: pairwise ambiguity inherits `run_suite` automatically without changing ambiguity semantics. |
| P7 | PASS | Every FR and SC maps to tests in `tests/engine/test_stateful_runner.py` and `tests/engine/test_stateful_freeze.py`. |
| P8 | PASS | Legacy `snapshot`+`reset` declarations remain valid so existing boundaries do not drift; new fields are additive. |

## Decisions

- **Extract `engine/state.py` instead of embedding SQLite/fs logic in
  `engine/runner.py`.** Both `run_cli` and the upcoming `run_http` (`014`) need
  identical per-trace workspace materialization and post-run observation.
- **Keep a zero-overhead fast path when no `inside` store is declared.**
  Read-only seams like `002-specd-seam` run directly in `base` with no extra
  copying or `"state"` key added to `actuals`.
- **Canonical SQLite ordering by PK, then `rowid`, then all columns.**
  Ensures deterministic row ordering across runs without requiring an external
  normalizer; `BLOB` values encode deterministically as `"sha256:<hex>"`.
- **Treat `"empty"` as an empty directory (`fs`) or absent DB path (`sqlite`).**
  Avoids requiring dummy zero-byte fixture files in `corpus/`.
