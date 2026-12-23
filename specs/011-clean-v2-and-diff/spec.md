---
feature: 011-clean-v2-and-diff
title: Clean v2 baseline and non-Python diff parity
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-23
updated: 2026-12-23
---
# Feature: Clean v2 baseline and non-Python diff parity

## Why

Commit `6d6ad93` removed the v1 acceptance governance layer (`engine/evidence.py`,
`engine/acceptance.py`, `engine/exceptions.py`, `engine/hostprotection.py`),
leaving stale references in active documentation (`README.md`,
`specs/constitution.md`, `docs/WORKFLOW.md`, `.github/CODEOWNERS`) and
unarchived v1 manuals (`docs/ACCEPTANCE.md`, `docs/GITHUB_PROTECTION.md`).

In addition, `engine/regenerate/ambiguity.py:compare_implementations`,
`engine/metrics.py:flaky_rate`, and `cli/bp.py` (`cmd_diff` and `cmd_metrics`)
do not yet forward configured non-Python runner `interpreter` prefixes, leaving
an unfinished runner parity gap from `007-configurable-runners`.

## Users

- **Maintainers and agents** reading `README.md`, `specs/constitution.md`, and
  `docs/WORKFLOW.md` to run active v2 verification commands.
- **Authors of non-Python CLI seams** who need `bp diff`, `bp metrics --impl`,
  and `bp metrics --runs` to execute implementations with their configured
  interpreter prefix.

## User stories

### US-001 — Non-Python diff and metrics parity

As a seam author, I want `compare_implementations`, `bp diff`,
`bp metrics --impl`, and `bp metrics --runs` to forward configured interpreter
prefixes, so that N-version ambiguity and flaky metrics work identically for
non-Python and Python implementations.

### US-002 — Clean v2 documentation alignment

As a maintainer, I want obsolete v1 governance documents archived and active docs
updated to remove references to deleted v1 commands, so that repository guidance
matches the live CLI and CI trust model.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `engine/regenerate/ambiguity.py:compare_implementations` accepts optional `interpreter` (shared argv prefix) and `interpreters` (per-implementation argv prefix map), executes each implementation via `engine.frozen.runner.run_suite`, preserves default Python execution when unset, and detects both zero and non-zero divergence accurately. | must | US-001 |
| FR-002 | `cli/bp.py` (`cmd_diff`, `cmd_metrics`), `engine/regenerate/__main__.py`, and `engine/metrics.py:flaky_rate` forward `contract.interpreter` automatically when `--feature` is used and accept `--interpreter-json` for standalone `--suite` invocations, rejecting malformed JSON or invalid argv prefixes with exit code `2`. | must | US-001 |
| FR-003 | `docs/ACCEPTANCE.md` and `docs/GITHUB_PROTECTION.md` are moved to `docs/archive/` with a top archive banner explaining replacement by direct deterministic checks, `bp protect`, `bp obligations plan`, and `.github/workflows/trusted-verifier.yml`. | must | US-002 |
| FR-004 | Active documentation (`README.md`, `specs/constitution.md` `QG-08`, `docs/WORKFLOW.md`, `.github/CODEOWNERS`) contains no broken links to `docs/ACCEPTANCE.md` or `docs/GITHUB_PROTECTION.md` and does not present deleted v1 commands (`bp evidence`, `bp spec gate`, `bp hostcheck`) as active commands. | must | US-002 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | `compare_implementations`, `bp diff`, and `bp metrics --impl` execute non-Python scripts using configured interpreter prefixes (including per-implementation mapping, feature runner config, and standalone `--interpreter-json`), detect both 0 and >0 divergence, and preserve default Python behavior when unset. | `tests/engine/test_nonpython_diff.py` |
| SC-002 | `docs/archive/ACCEPTANCE.md` and `docs/archive/GITHUB_PROTECTION.md` exist with archive banners, and zero references to deleted v1 commands or dead v1 doc paths remain in `README.md`, `specs/constitution.md`, `docs/WORKFLOW.md`, or `.github/CODEOWNERS`. | `tests/engine/test_nonpython_diff.py` and doc link check |
| SC-003 | All existing regression gates (`bp spec check --strict`, `bp spec trace 002-specd-seam`, `bp check --feature 002-specd-seam`, `bp reconcile --feature 002-specd-seam`, `engine.frozen run tests/frozen/specd.cli@6`, and `unittest discover`) pass with exit 0. | Full Section 2 regression gate |

## Non-goals

- Implementing `Verification v2` cache databases, AST dependency-closure hashing,
  or reviving removed v1 governance modules (`engine/evidence.py`,
  `engine/acceptance.py`, `engine/exceptions.py`, `engine/hostprotection.py`).
- Modifying historical frozen suites (`tests/frozen/specd.cli@1` through `@6`),
  `specs/002-specd-seam/behaviors.yaml`, or `specs/002-specd-seam/corpus.jsonl`.
- Editing historical validation records (`specs/010-mutation-cache-isolation/validation.md`)
  or existing protection tests (`tests/engine/test_protection.py`).
- Adding new third-party dependencies.

## Open questions

None.
