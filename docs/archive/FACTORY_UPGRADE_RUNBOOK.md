---
protocol: behavior-pack.self-upgrade-runbook/v1
target_repository: behavior-pack
base_branch: docs/verification-v2-design
owner: yukun-wang
status: ready-for-execution
---
# Orchestrator Execution Plan: Evolving `behavior-pack` for the Software Factory

> **Audience**: Autonomous Coding Orchestrator / Multi-Agent Harness working inside the `behavior-pack` repository.
> **Mission**: Upgrade `behavior-pack` from a *read-only CLI proof-of-concept* into a *Software Factory Behavioral Verification Engine* supporting **mutable state (`mode: inside`)**, **downstream stub replay (`mode: outside`)**, **HTTP service seams (`protocol: http`)**, and a **single-command repository gate (`bp gate`)**, proven on a realistic second worked seam.

---

## 1. Global Invariants & Hard Stop Rules

Every worker spawned by the Orchestrator MUST obey [`AGENTS.md`](../AGENTS.md) and these hard constraints:

1. **Zero New Third-Party Dependencies**: Keep `requirements.txt` and `pyproject.toml` strictly on **Python 3.10+ stdlib + `PyYAML`** (`sqlite3`, `http.server`, `http.client`, `urllib.request`, `tempfile` are all stdlib).
2. **Do NOT Build `Verification v2` Meta-Governance Bloat**:
   - Do **not** implement Slices 2–5 of `docs/DESIGN-verification-v2.md` (no `result/v2` cache database, no AST dependency-closure hashing, no revival of `engine/evidence.py` or `engine/acceptance.py`).
   - Trust and anti-tampering rely on `bp protect`, `bp obligations plan`, and dual-checkout `.github/workflows/trusted-verifier.yml`.
3. **Never Touch Historical Frozen Oracles**:
   - Do **not** edit, re-freeze, or re-hash `tests/frozen/specd.cli@1` through `tests/frozen/specd.cli@6`, `specs/002-specd-seam/behaviors.yaml`, or `specs/002-specd-seam/corpus.jsonl`.
   - All files MUST use LF (`\n`) line endings.
4. **Mandatory SDD Vertical-Slice Protocol**:
   - Every slice in **Section 3** is one SDD feature (`011` through `015`) executed sequentially.
   - Do **not** start Slice `N+1` until Slice `N` is `accepted`, passes the full gate in **Section 2**, and is committed to Git.

---

## 2. Standard Execution Loop Per Slice (Orchestrator SOP)

For each slice (`SLICE_1` .. `SLICE_5`), execute the following 6 steps in order:

1. **Scaffold Feature**:
   ```bash
   # IMPORTANT: Never put a leading number like "011-" in the title (rejected by B-064).
   python3 -m cli spec new "<TITLE>" --slug "<SLUG>" --owner yukun-wang
   ```
2. **Author SDD Artifacts (`specify` → `plan` → `tasks`)**:
   - Populate `specs/<FEATURE_ID>/spec.md` (`US-*`, testable `FR-*`, measurable `SC-*`, `Non-goals`, `Open questions: None.`, zero `TODO`/`TBD`).
   - Populate `specs/<FEATURE_ID>/plan.md` including a Constitution check table covering **all 8 principles (`P1`..`P8`)** from `specs/constitution.md` (`PASS` / `N/A` / `EXCEPTION`).
   - Populate `specs/<FEATURE_ID>/tasks.md` with ordered `- [ ] T001 ...` items, each citing `FR-*` IDs and exact file paths.
   - Advance status and check structure:
     ```bash
     python3 -m cli spec status "<FEATURE_ID>" specified
     python3 -m cli spec status "<FEATURE_ID>" planned
     python3 -m cli spec status "<FEATURE_ID>" tasked
     python3 -m cli spec check "<FEATURE_ID>" --json
     ```
     *(Must return exit `0` and `summary.errors == 0` before writing engine code.)*
3. **Implement & Unit-Test (`implement`)**:
   - Write engine/CLI changes and unit tests under `tests/`.
   - If the slice owns an executable seam (`SLICE_5`), also write `specs/systems/<sys>.boundary.yaml`, `behaviors.yaml` (with `>= 1` discriminating trace per behavior), `corpus.jsonl`, `runner.yaml`, and freeze with `python3 -m cli freeze --feature "<FEATURE_ID>"`.
4. **Record Validation & Close Feature (`validate` → `accept`)**:
   - Check off all completed tasks (`- [x]`) in `specs/<FEATURE_ID>/tasks.md`.
   - Populate `specs/<FEATURE_ID>/validation.md`: every `FR-*` and `SC-*` row MUST reference real `tests/.../test_*.py::TestClass::test_method` symbols (AST-verified by `sdd/check.py`!) and have front-matter `updated` `>=` `spec.md`'s `updated`.
   - Advance status without `--force`:
     ```bash
     python3 -m cli spec status "<FEATURE_ID>" implemented
     python3 -m cli spec status "<FEATURE_ID>" accepted
     ```
5. **Run Full Regression Gate (All Must Exit `0`)**:
   ```bash
   python3 -m cli spec check --strict
   python3 -m cli spec trace 002-specd-seam
   python3 -m cli check --feature 002-specd-seam
   python3 -m cli reconcile --feature 002-specd-seam
   python3 -m engine.frozen run tests/frozen/specd.cli@6 --source legacy/specd/specd.py
   python3 -m unittest discover -s tests -t .
   ```
6. **Commit Slice**:
   Create one atomic Git commit (`feat: ...`) before advancing to the next slice.

---

## 3. Ordered Work Slices (`011` – `015`)

### `SLICE_1` → `011-clean-v2-and-diff`
- **Scaffold command**:
  `python3 -m cli spec new "Clean v2 baseline and non-Python diff parity" --slug clean-v2-and-diff --owner yukun-wang`
- **Problem**:
  1. Commit `6d6ad93` removed v1 governance (`evidence.py`, `acceptance.py`, `hostprotection.py`), leaving stale references in `README.md`, `specs/constitution.md` (`QG-08`), and unarchived v1 docs (`docs/ACCEPTANCE.md`, `docs/GITHUB_PROTECTION.md`).
  2. `README.md` notes an unfinished runner gap from `007-configurable-runners`: `bp diff` and `bp metrics --impl` (`engine/regenerate/ambiguity.py:compare_implementations`) still invoke `run_suite` with `interpreter=None`, breaking N=2 ambiguity detection for non-Python implementations.
- **Required Changes**:
  1. **`engine/regenerate/ambiguity.py` & `cli/bp.py`**:
     - Allow `compare_implementations` to accept `interpreter: Sequence[str] | None = None` and `interpreters: Mapping[str, Sequence[str] | None] | None = None`, forwarding the resolved prefix to `run_suite(..., interpreter=...)`.
     - In `cli/bp.py` (`cmd_diff` and `cmd_metrics`), automatically forward `contract.interpreter` when `--feature` resolves a contract, and add optional `--interpreter-json` CLI override when `--suite` is used standalone.
  2. **Clean v2 Doc Alignment**:
     - Move v1-specific `docs/ACCEPTANCE.md` and `docs/GITHUB_PROTECTION.md` to `docs/archive/` (adding a top banner noting replacement by `bp protect` and `.github/workflows/trusted-verifier.yml`).
     - Update `specs/constitution.md` (`QG-08`) and `README.md` (`Limitations` & `Design notes`) so no broken links or deleted v1 commands (`bp evidence`, `bp spec gate`, `bp hostcheck`) remain presented as active commands.
- **Required Tests**:
  - `tests/engine/test_nonpython_diff.py`: verify `bp diff` and `bp metrics --impl` execute two non-Python scripts (e.g. `/bin/sh` or custom interpreter argv prefix), detect both `0` divergence and `>0` divergence accurately, and preserve default Python behavior when unset.
- **Done When**:
  - `bp diff` works identically for Python and configured non-Python runners; zero references to deleted v1 CLI subcommands remain in active docs; all Section 2 gates exit `0`.

---

### `SLICE_2` → `012-stateful-seams`
- **Scaffold command**:
  `python3 -m cli spec new "Isolated mutable state and post-run state assertions" --slug stateful-seams --owner yukun-wang`
- **Problem**:
  `engine/runner.py` currently supports only `mode: read-only` (`state.paths`) and throws `RunnerError("read-only state changed")` on any write. Real Software Factory targets mutate filesystem trees and SQLite databases (`mode: inside` in `MODEL.md` §1).
- **Required Changes**:
  1. **Boundary & Corpus State Schema (`engine/validate.py`, `engine/corpus/loader.py`)**:
     - Support `boundary.state.<store>` with `mode: inside` and `kind: fs | sqlite`, plus `target` (relative path inside execution workspace, e.g. `"data/"` or `"app.db"`).
     - Allow `trace.state` to mix optional `paths: [...]` (for `read-only` fixtures) with `<store>: "<fixture-path>"` (or `"empty"`) for each declared `inside` store. Validate that every referenced snapshot path exists under `root` when `check_paths=True`.
  2. **Per-Trace Isolated Workspace & Snapshot Reset (`engine/runner.py`)**:
     - When any `inside` store is declared, execute **each trace** inside its own fresh `tempfile.TemporaryDirectory(prefix="bp-trace-")`:
       - Copy `read-only` `state.paths` into the trace workspace and fingerprint them before/after (preserving read-only tamper detection!).
       - Materialize each `inside` store at its declared `target`:
         - `kind: fs`: copy initial directory/file fixture (or create empty dir when `"empty"`).
         - `kind: sqlite`: if fixture ends with `.sql`, initialize a fresh SQLite DB at `target` using `sqlite3.connect` + `executescript`; if `.db`/`.sqlite`, copy bytes; if `"empty"`, create an empty file/dir parent.
     - Traces without `inside` stores keep existing fast-path execution unchanged.
  3. **Post-Run Canonical State Observation (`engine/runner.py`, `engine/compare/registry.py`)**:
     - When `inside` stores exist, attach `"state": {<store>: <observation>}` to `actuals[trace.id]`:
       - `kind: fs`: deterministic dict `{rel_posix_path: utf8_content_or_"sha256:" + hex}` sorted by path.
       - `kind: sqlite`: deterministic dict `{table_name: [dict_row_by_pk_or_rowid, ...]}` reading user tables (`type='table' AND name NOT LIKE 'sqlite_%'`) via stdlib `sqlite3`.
     - Existing comparator paths (e.g. `path: state.orders_db.orders` with `mode: exact` or `normalized`) work automatically via `engine/compare/registry.py` dotted-path lookup (verify dict-key / list traversal and extend path lookup if needed).
  4. **Self-Contained Freeze Support (`engine/frozen/generator.py`, `engine/frozen/suite.py`, `engine/frozen/runner.py`)**:
     - Bundle all `trace.state.<store>` fixture files/directories into `tests/frozen/<suite>/` and record their `sha256` in `manifest.json` `requires`, so frozen stateful suites remain 100% self-contained.
- **Required Tests**:
  - `tests/engine/test_stateful_runner.py`:
    - Verify Trace 1 mutating an `inside` SQLite DB or `fs` directory does **not** leak state into Trace 2.
    - Verify mismatch in post-run DB row or written file classifies as `regression` (or `declared change` under an accepted `CHG`).
    - Verify mutating a `read-only` path alongside an `inside` store still raises `RunnerError`.
  - `tests/engine/test_stateful_freeze.py`: freeze a stateful contract, copy the suite to an isolated temp folder outside the repo, and run `engine.frozen run` cleanly.
- **Done When**:
  - Both `fs` and `sqlite` mutable seams execute in per-trace isolation, assert post-run state deterministically, freeze self-contained suites, and leave `specd.cli@6` untouched.

---

### `SLICE_3` → `013-downstream-replay`
- **Scaffold command**:
  `python3 -m cli spec new "Deterministic downstream HTTP stub replay and call ledger" --slug downstream-replay --owner yukun-wang`
- **Problem**:
  Autonomous agents building real applications call external HTTP APIs (webhooks, payment gateways, LLM APIs). Without `mode: outside` replay, implementations cannot be verified offline or deterministically under downstream failures (`500`, `429`, connection drop/timeout).
- **Required Changes**:
  1. **Boundary Downstream Declaration (`engine/validate.py`, `engine/corpus/loader.py`)**:
     - For `faces.downstream` entries with `kind: http`, allow `base_url_env` (e.g. `"WEBHOOK_BASE_URL"`): the environment variable through which the runner injects the ephemeral local stub URL (`http://127.0.0.1:<port>`).
     - Validate `trace.downstream` (already a field on `Trace` in `engine/corpus/loader.py`!) as an ordered or route-matched list of stub exchanges:
       ```json
       {"service": "webhook", "match": {"method": "POST", "path": "/notify"}, "respond": {"status": 200, "headers": {"Content-Type": "application/json"}, "body": "{\"ok\":true}"}}
       ```
       Also support `"fault": "close"` or `"delay_ms": <int>` in `respond` to deterministically test downstream failure and timeout outcomes.
  2. **Ephemeral Local HTTP Replay Server (`engine/replay.py` + `engine/runner.py`)**:
     - Implement `engine/replay.py` using Python stdlib `http.server.ThreadingHTTPServer` bound to `("127.0.0.1", 0)` per trace (started before subprocess/request, shut down cleanly in `finally`).
     - Match incoming requests against `trace.downstream` stubs in order; return `599` stub-miss payload if an unexpected call arrives.
     - Record every received request in a canonical ledger:
       `[{"service": name, "method": method, "path": path_and_query, "body": decoded_body}]` (plus selected declared headers if configured).
     - Attach `"downstream": <recorded_calls>` to `actuals[trace.id]` whenever `faces.downstream` is non-empty, allowing `boundary.comparators` (e.g. `path: downstream`, `mode: exact` or `sequence`) to assert exact downstream call payloads, ordering, retry counts, and zero unexpected calls!
- **Required Tests**:
  - `tests/engine/test_downstream_replay.py`: test happy-path `200` stubbing, downstream `503` error handling, extra/missing downstream call detection as behavioral `regression`, and clean socket shutdown on implementation timeout/crash.
- **Done When**:
  - An implementation making external HTTP calls runs 100% offline against per-trace replay stubs, and any change in outbound HTTP requests is caught by `bp check` and `engine.frozen run`.

---

### `SLICE_4` → `014-http-service-runner`
- **Scaffold command**:
  `python3 -m cli spec new "HTTP upstream service runner and route reconciliation" --slug http-service-runner --owner yukun-wang`
- **Problem**:
  `engine/runner.py` currently requires `inbound.argv` and one-shot process exit. Most Software Factory services expose HTTP endpoints (`faces.upstream[].protocol: http`).
- **Required Changes**:
  1. **HTTP Trace Execution (`engine/http_runner.py` + `engine/runner.py`)**:
     - When `boundary.faces.upstream` declares `protocol: http` (or `runner.yaml` sets `protocol: http`), allow `runner.yaml` to configure:
       - `source`: service entrypoint script/binary
       - `serve_args`: optional argv list (e.g. `["serve", "--port", "{port}"]`) or `port_env` (e.g. `"PORT"`)
       - `health_path`: optional readiness path (default `"/"` or TCP connect poll on `127.0.0.1:<ephemeral_port>` with fast backoff up to `startup_timeout`, default `5.0s`).
     - Per trace:
       1. Materialize isolated `inside` state + start `outside` downstream replay server (`SLICE_2` + `SLICE_3`).
       2. Start the target HTTP server process on a free `127.0.0.1:<port>`, wait until listening, execute `trace.inbound` (`{"method": "POST", "path": "/tasks", "headers": {...}, "body": "..."}` or a multi-step `requests: [...]` sequence for stateful read-after-write traces!) via stdlib `http.client`.
       3. Terminate the server cleanly (`SIGTERM` → wait → `SIGKILL` fallback on POSIX / `terminate()` on Windows), collect post-run `inside` state and `downstream` call ledger, and record `actuals[trace.id]` (`{"response": {"status": ..., "headers": ..., "body": ...}, "state": ..., "downstream": ...}`).
  2. **HTTP Route Reconciliation (`engine/reconcile.py`)**:
     - Reconcile `faces.upstream[].operations` (e.g. `"POST /tasks"`, `"GET /tasks/{id}"`) against `runner.yaml` `commands` / `routes` (or static route extraction for Python stdlib/WSGI modules when declared) and ensure every declared operation and outcome class has at least one corpus trace.
  3. **Wire Through `check`, `frozen`, `diff`, and `mutation`**:
     - Dispatch automatically between `run_cli` and `run_http` based on `boundary.faces.upstream` protocol so `bp check`, `engine.frozen run`, `bp diff`, and `bp metrics --mutants` all work seamlessly on HTTP services.
- **Required Tests**:
  - `tests/engine/test_http_runner.py`: verify lifecycle startup/teardown, HTTP status/body comparison, combined HTTP + SQLite `inside` state + `outside` webhook replay, and zombie-process cleanup on server error/timeout.
- **Done When**:
  - `bp check`, `bp freeze`, `engine.frozen run`, `bp diff`, and `bp metrics --mutants` all operate end-to-end on an HTTP service seam.

---

### `SLICE_5` → `015-factory-gate-and-seam2`
- **Scaffold command**:
  `python3 -m cli spec new "Unified factory gate and stateful HTTP worked example" --slug factory-gate-and-seam2 --owner yukun-wang`
- **Problem**:
  1. `.github/workflows/trusted-verifier.yml` and external orchestrators currently have to hardcode `--feature 002-specd-seam` and manually loop over frozen suite paths.
  2. `SLICE_2`–`SLICE_4` need one end-to-end worked example proving that an autonomous Coding Agent can regenerate and evolve a stateful HTTP + SQLite + downstream-webhook service with zero regressions.
- **Required Changes**:
  1. **Unified Gate Command (`bp gate` in `cli/bp.py` + `engine/gate.py`)**:
     - Add `bp gate --root . [--base REF --head REF] [--format json|markdown] [--out PATH]`:
       1. If `--base` is supplied, run `bp protect --root . --base REF --head HEAD` first.
       2. Run `bp spec check --root . --strict`.
       3. Discover **every** `accepted` feature in `specs/roadmap.md`. For each feature that owns `behaviors.yaml` + `corpus.jsonl`:
          - Run `bp check --root . --feature <id>`
          - Run `bp reconcile --root . --feature <id>`
          - Run its frozen suite `tests/frozen/<suite>` against its `runner.yaml` implementation.
       4. Emit one deterministic JSON/Markdown summary and exit `0` iff every check passes (`1` on any violation/regression, `2` on usage/config error).
     - Update `.github/workflows/checks.yml` and `.github/workflows/trusted-verifier.yml` to call `python -m cli gate` instead of hardcoding `002-specd-seam`!
  2. **Second Worked Seam (`legacy/taskhub/taskhub.py` + `specs/015-factory-gate-and-seam2/`)**:
     - Build a compact (~200 LOC, Python stdlib-only) HTTP + SQLite + outbound-webhook task service `legacy/taskhub/taskhub.py` (`POST /tasks`, `GET /tasks`, `POST /tasks/{id}/complete` which updates SQLite and POSTs a JSON notification to `WEBHOOK_BASE_URL/notify`).
     - Author `specs/systems/taskhub.boundary.yaml` (`protocol: http`, `state.tasks_db` `mode: inside, kind: sqlite`, `faces.downstream` `webhook` `kind: http`).
     - Author behaviors (`behaviors.yaml`), discriminating traces (`corpus.jsonl` covering `2xx`, `4xx`, downstream `503` failure, idempotency, and SQLite row assertions), `mutations/taskhub.yaml` (>= 5 mutants, 100% killed), and freeze `tests/frozen/taskhub.http@1`.
- **Required Tests**:
  - `tests/cli/test_gate.py`: verify `bp gate` discovers multiple accepted executable features automatically, fails exit `1` when any frozen suite regresses or `bp protect` detects tampering, and passes `0` on the repository itself.
- **Done When**:
  - `python3 -m cli gate --base origin/master --head HEAD --format json` passes with `0` errors, verifying **both** `002-specd-seam` (`specd.cli@6`) and `015-factory-gate-and-seam2` (`taskhub.http@1`), and `bp metrics --feature 015-factory-gate-and-seam2 --mutants mutations/taskhub.yaml` achieves `mutation_score == 1.0`.

---

## 4. Escalation & Completion Protocol for the Orchestrator

- **When to Pause and Ask Human**:
  - ONLY if an existing test or `002-specd-seam` expectation conflicts with a new change, or if a platform/sandbox restriction prevents binding localhost ephemeral sockets (`127.0.0.1:0`) in `SLICE_3` / `SLICE_4`.
- **Final Acceptance Command Sequence**:
  Before reporting completion of all 5 slices, run:
  ```bash
  python3 -m cli gate --format json
  python3 -m cli metrics --feature 002-specd-seam --mutants mutations/specd.yaml --format json
  python3 -m cli metrics --feature 015-factory-gate-and-seam2 --mutants mutations/taskhub.yaml --format json
  python3 -m unittest discover -s tests -t .
  git status --porcelain
  ```
  All four verification commands MUST exit `0` and `git status --porcelain` MUST be empty.
