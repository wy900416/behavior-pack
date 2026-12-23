---
feature: 011-clean-v2-and-diff
spec: spec.md
updated: 2026-12-23
---
# Plan: Clean v2 baseline and non-Python diff parity

## Summary

Close the remaining runner parity gap from `007-configurable-runners` by
forwarding configured interpreter prefixes through `compare_implementations`,
`flaky_rate`, `engine.regenerate.__main__`, `bp diff`, and `bp metrics`. At the
same time, archive the two obsolete v1 governance manuals under `docs/archive/`
and align `README.md`, `specs/constitution.md`, `docs/WORKFLOW.md`, and
`.github/CODEOWNERS` with the clean v2 verification model.

## Technical context

- `engine/regenerate/ambiguity.py`: route `compare_implementations` through
  `engine.frozen.runner.run_suite`, accepting optional `interpreter` and
  `interpreters`.
- `engine/regenerate/__main__.py`: accept `--interpreter-json` for standalone CLI
  execution.
- `engine/metrics.py`: accept optional `interpreter` in `flaky_rate` and forward
  it to `run_suite`.
- `cli/bp.py`: add `_parse_interpreter_json`, add `--interpreter-json` to `diff`
  and `metrics`, and forward `contract.interpreter` when `--feature` is used.
- Docs: move `docs/ACCEPTANCE.md` and `docs/GITHUB_PROTECTION.md` into
  `docs/archive/` with archive banners, and update `specs/constitution.md`,
  `README.md`, `docs/WORKFLOW.md`, and `.github/CODEOWNERS`.
- Tests: add `tests/engine/test_nonpython_diff.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Behavior packs, corpora, and frozen suites remain versioned assets; only runner forwarding and v2 doc alignment change. |
| P2 | PASS | No new boundary, face, or store is introduced; existing `specd@1` boundary is unchanged. |
| P3 | PASS | Pairwise comparison continues to use the suite's exact declared comparators without relaxation. |
| P4 | PASS | `tests/frozen/specd.cli@1` through `@6` and `002-specd-seam` contract/corpus remain completely untouched. |
| P5 | PASS | Ambiguity divergence semantics remain unchanged; non-Python implementations are now measurable under the same classification. |
| P6 | PASS | Extends pairwise ambiguity measurement (`bp diff`, `bp metrics --impl`) to configured non-Python runners. |
| P7 | PASS | Every requirement and success criterion maps to executable tests in `tests/engine/test_nonpython_diff.py` and the full regression gate. |
| P8 | PASS | Obsolete v1 manuals are preserved in `docs/archive/` with clear banners rather than silently deleted; no contract or suite is mutated. |

## Decisions

- **Delegate `compare_implementations` to `engine.frozen.runner.run_suite`.**
  This eliminates duplicate `run_cli` wiring and ensures `bp diff` and
  `bp metrics --impl` automatically inherit future stateful, replay, and HTTP
  execution support in slices `012`–`014`. Alternative: call `run_cli` directly
  with `command_prefix` — rejected because it would duplicate runner dispatch
  logic in subsequent slices.
- **Support both `interpreter` and `interpreters` on `compare_implementations`.**
  Most comparisons run two versions under one interpreter prefix, while
  cross-runtime regeneration compares implementations with different runtimes.
  Allowing `interpreters[name]` to override the shared `interpreter` handles both
  cleanly.
- **Archive `ACCEPTANCE.md` and `GITHUB_PROTECTION.md` instead of deleting.**
  Preserving them under `docs/archive/` with a top banner maintains audit
  history while preventing active links from misleading operators.
