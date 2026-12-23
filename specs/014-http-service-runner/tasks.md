---
feature: 014-http-service-runner
spec: spec.md
updated: 2026-12-23
---
# Tasks: HTTP upstream service runner and route reconciliation

## Tasks

- [x] T001 Extend `sdd/workspace.py` `Contract` and `load_contract` with validated HTTP runner fields (`protocol`, `serve_args`, `port_env`, `health_path`, `startup_timeout`, `routes`, `runner_config()`). (FR-001)
- [x] T002 Create `engine/http_runner.py` implementing `is_http_boundary` and `run_http` with ephemeral ports, readiness polling, single/multi-step requests, state/replay composition, read-only verification, and clean termination. (FR-002)
- [x] T003 Extend `engine/reconcile.py` with HTTP `"METHOD /path"` `declared_commands`, `scan_http_routes`, `scan_http_routes_file`, exclusion matching, and corpus operation coverage checks, and update `cli/bp.py:cmd_reconcile`. (FR-003)
- [x] T004 Add `run_traces` in `engine/runner.py` and wire `runner_config` / `--runner-config-json` through `engine/check.py`, `engine/frozen/runner.py`, `engine/regenerate/ambiguity.py`, `engine/mutation.py`, `engine/metrics.py`, and `cli/bp.py`. (FR-004)
- [x] T005 Add `tests/engine/test_http_runner.py` covering HTTP lifecycle, multi-step traces, combined SQLite + replay isolation, error/timeout cleanup, route reconciliation, and end-to-end `bp check`/`freeze`/`frozen run`/`diff`/`metrics --mutants`. (FR-001, FR-002, FR-003, FR-004)
