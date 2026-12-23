---
feature: 013-downstream-replay
spec: spec.md
updated: 2026-12-23
---
# Plan: Deterministic downstream HTTP stub replay and call ledger

## Summary

Add stdlib-only `engine/replay.py` providing per-trace ephemeral localhost HTTP
stub replay servers (`ThreadingHTTPServer` bound to `127.0.0.1:0`), validate
HTTP downstream faces in `engine/validate.py` and stub exchanges in
`engine/corpus/loader.py`, and integrate `ReplayContext` into
`engine/runner.py`.

## Technical context

- `engine/validate.py`: validate `faces.downstream` entries (unique `name`,
  `kind`, `base_url_env` for `kind: http`, optional `record_headers`).
- `engine/corpus/loader.py`: validate `trace.downstream` stub shape, matching
  service names, `match`, and `respond` (including `fault: close` and
  `delay_ms`).
- `engine/replay.py`: `http_downstream_faces` and `ReplayContext` with
  thread-safe chronological call ledger, chunked and Content-Length body
  decoding, `599` stub-miss response, interruptible `delay_ms` wait via
  `threading.Event`, `fault: close`, and guaranteed shutdown/join in `__exit__`.
- `engine/runner.py`: wrap child execution in `ReplayContext` when HTTP
  downstream faces exist, overlay injected env vars, and attach `"downstream"`
  to `actuals[trace.id]`.
- Tests: `tests/engine/test_downstream_replay.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Downstream stub exchanges live inside `corpus.jsonl` and are frozen verbatim into versioned suites. |
| P2 | PASS | Every outbound HTTP dependency is explicitly declared in `boundary.faces.downstream` with its env var name. |
| P3 | PASS | Call ledger records canonical method, path+query, decoded body, and declared headers in chronological order for exact/sequence comparison. |
| P4 | PASS | Stubs run locally on `127.0.0.1:0` with zero external network access; historical `specd.cli@1`–`@6` suites are untouched. |
| P5 | PASS | Extra, missing, or altered outbound HTTP calls surface as comparator differences classified as `regression`. |
| P6 | PASS | N/A: ambiguity measurement inherits `run_suite` without changing ambiguity semantics. |
| P7 | PASS | Every FR and SC maps to executable tests in `tests/engine/test_downstream_replay.py`. |
| P8 | PASS | Empty `faces.downstream: []` boundaries remain untouched with zero overhead. |

## Decisions

- **Use `ThreadingHTTPServer` bound to `("127.0.0.1", 0)` per trace.** Avoids
  port collisions across parallel runs and handles concurrent outbound requests
  cleanly using stdlib only.
- **Interruptible delay with `stop_event.wait(delay_ms / 1000.0)`.** Ensures
  teardown after a child timeout never hangs waiting for a sleeping stub handler.
- **Return `599` JSON on stub miss and still record the call.** Both the child
  implementation and the post-run ledger comparator immediately observe the
  unexpected request.
- **Consume stubs in order unless `repeat: true`.** Makes retry scenarios
  (`503` then `200`) trivial and deterministic without extra state machines.
