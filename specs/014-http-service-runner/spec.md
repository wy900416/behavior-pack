---
feature: 014-http-service-runner
title: HTTP upstream service runner and route reconciliation
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-23
updated: 2026-12-23
---
# Feature: HTTP upstream service runner and route reconciliation

## Why

`engine/runner.py` currently assumes CLI `inbound.argv` and one-shot process
exit. Most Software Factory applications expose HTTP APIs
(`faces.upstream[].protocol: http`). To verify them end-to-end with `bp check`,
`bp freeze`, `engine.frozen run`, `bp diff`, and `bp metrics --mutants`, the
engine needs a per-trace HTTP server lifecycle runner, unified protocol
dispatch, and HTTP route reconciliation.

## Users

- **Contract authors** declaring HTTP upstream operations and optional
  `runner.yaml` service configuration (`protocol`, `serve_args`, `port_env`,
  `health_path`, `startup_timeout`, `routes`).
- **Verification runners and CI** executing stateless, stateful, and
  downstream-replayed HTTP services with full lifecycle cleanup.

## User stories

### US-001 — Configure and run HTTP service traces

As a verification runner, I want `engine/http_runner.py` to launch a target HTTP
server per trace on an ephemeral localhost port, wait for readiness, execute
single or multi-step `requests` traces, collect canonical HTTP response, `inside`
state, and `downstream` call-ledger observations, and terminate the server
cleanly even on errors or timeouts, so that HTTP services verify reliably.

### US-002 — Reconcile declared HTTP routes against implementation and corpus

As a contract author, I want `engine/reconcile.py` to preserve `"METHOD /path"`
for HTTP upstream faces, scan static Python route declarations (or read
`runner.yaml` `routes`), and require every declared HTTP operation to have at
least one matching corpus trace, so that missing or untested endpoints fail
reconciliation.

### US-003 — Unified protocol dispatch across check, frozen, diff, and mutation

As a maintainer, I want `engine/runner.py:run_traces`, `engine/check.py`,
`engine/frozen/runner.py`, `engine/regenerate/ambiguity.py`,
`engine/mutation.py`, `engine/metrics.py`, and `cli/bp.py` to dispatch
automatically between `run_cli` and `run_http` based on the boundary and
`runner_config`, so that every behavior command works seamlessly on HTTP
services.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `sdd/workspace.py` exposes and validates optional HTTP runner fields on `Contract` (`protocol`, `serve_args`, `port_env`, `health_path`, `startup_timeout`, `routes`, and `runner_config()`). | must | US-001 |
| FR-002 | `engine/http_runner.py` implements `is_http_boundary` and `run_http`, launching the server per trace on a free `127.0.0.1:<port>` with expanded `serve_args` and `port_env`, polling TCP or `health_path`, executing single or multi-step `requests` via stdlib `http.client`, preserving `read-only` tamper checks, integrating `prepare_trace_workspace` and `ReplayContext`, attaching `response` (plus `responses`, `state`, `downstream`), and cleanly terminating processes on exit, error, or timeout. | must | US-001 |
| FR-003 | `engine/reconcile.py` keeps normalized `"METHOD /path"` for `protocol: http` upstream faces, provides `scan_http_routes` and `scan_http_routes_file`, supports HTTP exclusions, verifies every declared HTTP operation is covered by at least one trace (matching `{param}` segments and stripping `?query`, across single and multi-step requests), and `cli/bp.py:cmd_reconcile` forwards `routes` or `commands`. | must | US-002 |
| FR-004 | `engine/runner.py:run_traces` dispatches to `run_http` or `run_cli` and is wired with optional `runner_config` through `engine/check.py`, `engine/frozen/runner.py`, `engine/regenerate/ambiguity.py`, `engine/mutation.py`, `engine/metrics.py`, and `cli/bp.py` (`--runner-config-json` and automatic `contract.runner_config()`). | must | US-003 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | HTTP server lifecycle startup/teardown (`PORT` and `serve_args`), `health_path` vs TCP readiness polling, single and multi-step read-after-write traces, and combined HTTP + SQLite `inside` state + `outside` webhook replay pass with zero cross-trace leakage. | `tests/engine/test_http_runner.py` |
| SC-002 | Server crashes during startup, 500 responses, and request timeouts terminate the server process cleanly with no zombie processes or leaked open pipes. | `tests/engine/test_http_runner.py` |
| SC-003 | HTTP route reconciliation detects missing routes, extra undeclared routes, and uncovered HTTP operations while accepting valid static `ROUTES` / decorator declarations and `runner.yaml` `routes`. | `tests/engine/test_http_runner.py` |
| SC-004 | `bp check`, `bp freeze`, `engine.frozen run`, `bp diff`, and `bp metrics --mutants` all run end-to-end on an HTTP service seam, and all existing regression gates exit 0. | `tests/engine/test_http_runner.py` and full Section 2 gate |

## Non-goals

- Supporting HTTP/2, TLS termination, or WebSockets.
- Replacing external WSGI/ASGI servers with a framework; targets run as
  subprocesses speaking HTTP/1.1 over localhost.
- Creating the second worked example `legacy/taskhub/` or `bp gate` (those
  belong to `015-factory-gate-and-seam2`).
- Adding new third-party dependencies.

## Open questions

None.
