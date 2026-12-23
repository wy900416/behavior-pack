---
feature: 012-stateful-seams
title: Isolated mutable state and post-run state assertions
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-23
updated: 2026-12-23
---
# Feature: Isolated mutable state and post-run state assertions

## Why

`engine/runner.py` currently supports only `mode: read-only` (`state.paths`)
and fails with `RunnerError("read-only state changed")` whenever the target
writes to disk. Real Software Factory workloads mutate filesystem directories
and SQLite databases (`mode: inside`), so the engine must isolate each trace,
initialize mutable stores from snapshots, and observe canonical post-run state
deterministically while preserving read-only tamper detection.

## Users

- **Contract authors** modeling filesystem or SQLite state mutations in
  boundaries, corpora, and comparators.
- **Verification runners and CI** executing stateful frozen suites offline and
  deterministically without cross-trace leakage.

## User stories

### US-001 — Declare and validate mutable `inside` stores

As a contract author, I want boundary and corpus validation to support
`mode: inside` stores with `kind: fs | sqlite` and `target`, mixed with optional
`read-only` `state.paths`, so that stateful seams can be declared safely.

### US-002 — Run traces in isolated mutable workspaces and observe post-run state

As a verification runner, I want every trace of a stateful boundary to run in
its own isolated temporary workspace with materialized `fs`/`sqlite` snapshots,
canonical post-run state observations, and preserved `read-only` tamper
detection, so that state never leaks between traces and post-run mutations are
checked deterministically.

### US-003 — Freeze self-contained stateful suites

As a CI maintainer, I want `bp freeze` to bundle every `inside` store fixture
into `tests/frozen/<suite>/` with `sha256` entries in `manifest.json`
`requires`, so that frozen stateful suites run outside the original repository.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `engine/validate.py` validates `boundary.state.<store>` entries with `mode: inside` accepting either `snapshot`+`reset` or `kind` (`fs` or `sqlite`) + relative non-escaping `target`. | must | US-001 |
| FR-002 | `engine/corpus/loader.py` and `engine/reconcile.py` allow `trace.state` to mix optional `paths` with `<store>: "<fixture-path>"` or `"empty"`, expose `Trace.state_stores`, and validate referenced fixture existence when `check_paths=True`. | must | US-001 |
| FR-003 | `engine/state.py` and `engine/runner.py` execute each trace with declared `inside` stores inside a fresh temporary directory (`bp-trace-*`), materialize `fs` (file/dir/`"empty"`) and `sqlite` (`.sql`/`.db`/`.sqlite`/`"empty"`) stores plus relative `state.paths`, preserve `read-only` tamper detection via before/after fingerprinting, and keep read-only seams on the fast path. | must | US-002 |
| FR-004 | `engine/state.py`, `engine/runner.py`, and `engine/compare/registry.py` attach canonical `"state": {<store>: <observation>}` to `actuals[trace.id]` (`fs` sorted posix path map with UTF-8 or `"sha256:"` hex; `sqlite` sorted user table map ordered by PK or rowid), and support dotted-path lookup including dotted filename keys. | must | US-002 |
| FR-005 | `engine/check.py` and `engine/frozen/runner.py` pass `boundary` to `run_cli`, and `engine/frozen/generator.py` bundles all non-`"empty"` `trace.state_stores` fixture paths into `manifest.json` `requires` so frozen stateful suites run self-contained outside the repository. | must | US-003 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | Trace 1 mutating an `inside` SQLite database or `fs` directory does not leak state into Trace 2; post-run row/file mismatches classify as `regression` (or `declared change` under an accepted `CHG`); mutating a `read-only` path alongside an `inside` store raises `RunnerError`. | `tests/engine/test_stateful_runner.py` |
| SC-002 | Dotted comparator path lookup resolves both nested SQLite table paths (`state.orders_db.orders`) and dotted `fs` file keys (`state.files.out.txt`). | `tests/engine/test_stateful_runner.py` |
| SC-003 | A frozen stateful suite copied to an isolated temporary directory outside the project passes `engine.frozen run` on the clean implementation and fails exit 1 on a mutant implementation, while `specd.cli@6` remains byte-identical. | `tests/engine/test_stateful_freeze.py` and full Section 2 gate |

## Non-goals

- Supporting non-stdlib database engines (Postgres, MySQL, Redis).
- Implementing downstream HTTP replay (`013-downstream-replay`) or HTTP service
  execution (`014-http-service-runner`).
- Modifying `tests/frozen/specd.cli@1` through `@6` or `002-specd-seam`
  contracts/corpora.
- Adding new third-party dependencies.

## Open questions

None.
