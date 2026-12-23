---
feature: 014-http-service-runner
spec: spec.md
updated: 2026-12-23
---
# Plan: HTTP upstream service runner and route reconciliation

## Summary

Add stdlib-only `engine/http_runner.py` for executing HTTP service seams per
trace (composing `engine/state.py` and `engine/replay.py` directly), add
unified `run_traces` dispatch across `check`, `frozen`, `diff`, `mutation`,
and `metrics`, extend `sdd/workspace.py` with validated HTTP `runner.yaml`
metadata, and extend `engine/reconcile.py` with HTTP `"METHOD /path"` route
scanning and corpus operation coverage verification.

## Technical context

- `sdd/workspace.py`: add optional `protocol`, `serve_args`, `port_env`,
  `health_path`, `startup_timeout`, `routes` validation and `runner_config()`.
- `engine/http_runner.py`: `is_http_boundary`, `_find_free_port`,
  `_wait_until_ready`, `_terminate_process`, `_execute_request`, `run_http`
  using stdlib `socket`, `http.client`, `subprocess`, `json`, `time`.
- `engine/runner.py`: add `run_traces(...)` dispatching between `run_http` and
  `run_cli`.
- `engine/check.py`, `engine/frozen/runner.py`, `engine/regenerate/ambiguity.py`,
  `engine/mutation.py`, `engine/metrics.py`, `cli/bp.py`: forward optional
  `runner_config` and accept `--runner-config-json`.
- `engine/reconcile.py`: HTTP-aware `declared_commands`, `scan_http_routes`,
  `scan_http_routes_file`, HTTP exclusion matching, and corpus operation
  coverage checks.
- Tests: `tests/engine/test_http_runner.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | HTTP contracts, corpora, and suites remain versioned assets; `runner.yaml` HTTP metadata is never frozen into the oracle. |
| P2 | PASS | Every HTTP upstream operation is declared as `"METHOD /path"` in `boundary.faces.upstream` and reconciled against routes and corpus traces. |
| P3 | PASS | HTTP responses (`status`, lowercased `headers`, decoded `body`), `state`, and `downstream` ledgers compare via declared comparators. |
| P4 | PASS | Each trace spawns a fresh isolated server with isolated `inside` state and local replay stubs; `specd.cli@1`–`@6` are untouched. |
| P5 | PASS | HTTP response, state, and downstream mismatches flow through the same four-class classifier. |
| P6 | PASS | `bp diff` and `compare_implementations` dispatch through `run_suite` -> `run_traces` so HTTP services support pairwise ambiguity detection. |
| P7 | PASS | Every FR and SC maps to tests in `tests/engine/test_http_runner.py`. |
| P8 | PASS | CLI seams continue to route through `run_cli` unchanged with zero breaking changes. |

## Decisions

- **Default readiness check is TCP connect rather than `GET /`.** Avoids
  triggering application side effects or polluting the downstream call ledger
  before the trace request runs; services needing an explicit readiness probe
  set `health_path`.
- **Support both single-request `inbound` and multi-step `inbound.requests`.**
  Multi-step traces enable read-after-write verification (e.g. `POST /tasks`
  followed by `GET /tasks`) within a single isolated SQLite/server lifecycle,
  returning `responses` plus `response = responses[-1]`.
- **Dispatch via `engine/runner.py:run_traces`.** Centralizes protocol
  selection in one place so `check`, `frozen`, `diff`, `mutation`, and
  `metrics` all gain HTTP support consistently.
- **Static HTTP route extraction covers `ROUTES` literals and common decorators.**
  Dynamic HTTP routers declare explicit `routes:` in `runner.yaml`, mirroring
  the `commands:` pattern from `007-configurable-runners`.
