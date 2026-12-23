---
feature: 013-downstream-replay
title: Deterministic downstream HTTP stub replay and call ledger
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-23
updated: 2026-12-23
---
# Feature: Deterministic downstream HTTP stub replay and call ledger

## Why

Real Software Factory targets call external HTTP services (webhooks, payment
gateways, LLM APIs). Without `mode: outside` deterministic stub replay,
implementations cannot be verified offline or tested reliably under downstream
error codes (`503`, `429`), connection drops (`fault: close`), or latency
(`delay_ms`), nor can regressions in outbound request payloads, ordering, or
retry counts be caught.

## Users

- **Contract authors** declaring HTTP downstream dependencies and per-trace
  stub exchanges in boundaries and corpora.
- **Verification runners and CI** executing outbound HTTP implementations
  offline with deterministic responses and canonical call-ledger assertions.

## User stories

### US-001 — Declare and validate downstream HTTP faces and stubs

As a contract author, I want boundary validation for `faces.downstream` HTTP
entries (`name`, `kind: http`, `base_url_env`, optional `record_headers`) and
corpus validation for `trace.downstream` stub entries, so that malformed
downstream contracts fail early.

### US-002 — Replay downstream HTTP exchanges offline and assert the call ledger

As a verification runner, I want an ephemeral stdlib `ThreadingHTTPServer` per
trace that serves ordered stubs (including `503`, `fault: close`, `delay_ms`,
and `599` stub-miss responses), records every call chronologically, attaches
`"downstream"` to `actuals[trace.id]`, and shuts down cleanly even on timeout or
crash, so that outbound HTTP behavior is verified deterministically offline.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `engine/validate.py` validates non-empty `boundary.faces.downstream` entries requiring non-empty `name` and `kind`; `kind: http` entries require unique non-empty `base_url_env` and accept optional `record_headers` string lists. | must | US-001 |
| FR-002 | `engine/corpus/loader.py` validates `trace.downstream` as a list of stub objects with declared `service`, `match` mapping (`method`, `path`, `body`, `headers`), and `respond` mapping (either `fault: close` or integer `status` 100..599 with optional `headers`, `body`, and non-negative `delay_ms`). | must | US-001 |
| FR-003 | `engine/replay.py` implements `http_downstream_faces` and `ReplayContext` using stdlib `ThreadingHTTPServer` bound to `("127.0.0.1", 0)` per trace, injects `base_url_env` URLs, matches unconsumed stubs in order, returns `599` JSON on stub miss, supports `fault: close` and `delay_ms`, records canonical chronological call entries (with optional `record_headers`), and shuts down servers and threads cleanly in `__exit__`. | must | US-002 |
| FR-004 | `engine/runner.py` activates `ReplayContext` per trace when HTTP downstream faces are declared, overlays replay env vars onto the child process environment, attaches `"downstream": replay.recorded_calls()` to `actuals[trace.id]`, and guarantees socket cleanup on timeout or non-zero exit. | must | US-002 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | Happy-path `200` webhook calls, sequential retry stubs (`503` then `200`), `fault: close`, and `delay_ms` execute 100% offline with exact `downstream` call-ledger matching. | `tests/engine/test_downstream_replay.py` |
| SC-002 | Unexpected extra outbound calls receive `599` and classify as `regression`; missing expected outbound calls classify as `regression`; child timeout or crash closes the ephemeral socket cleanly. | `tests/engine/test_downstream_replay.py` |
| SC-003 | A frozen suite with HTTP downstream replay stubs executes cleanly offline via `engine.frozen run`, and all existing regression gates pass exit 0. | `tests/engine/test_downstream_replay.py` and Section 2 gate |

## Non-goals

- Supporting non-HTTP downstream protocols (gRPC, Kafka, SMTP).
- Recording live internet traffic or providing a proxy capture tool.
- Implementing HTTP upstream server execution (`014-http-service-runner`).
- Adding new third-party dependencies.

## Open questions

None.
