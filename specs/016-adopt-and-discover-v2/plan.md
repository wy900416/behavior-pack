---
feature: 016-adopt-and-discover-v2
spec: spec.md
updated: 2026-12-23
---
# Plan: Update adopt, discover, and regen prompts for stateful HTTP seams and bp gate

## Summary

Update the prompt builders and adoption templates so agent guidance matches the
capabilities shipped in `012`–`015`:

1. **`sdd/discover.py`**: Expand the `runner.yaml`, `boundary.yaml`, `corpus.jsonl`,
   review rules, and gate sections to explain CLI vs native HTTP (`protocol: http`,
   `serve_args`, `port_env`, `health_path`, `startup_timeout`, `routes`),
   `mode: read-only` vs `mode: inside` (`kind: fs | sqlite`, `target`),
   `faces.downstream` HTTP stub replay (`base_url_env`), and `bp gate --root .`.
   Reserve thin adapters strictly for protocols other than CLI and HTTP (e.g.
   message queues or gRPC).
2. **`sdd/templates/` + `sdd/prompt.py` + `README.md`**: Add `bp gate` to the
   adopted Copilot skill, managed `AGENTS.md` block, `accept` stage prompt, and
   `README.md` command reference without disturbing existing context-hygiene or
   idempotency invariants.
3. **`engine/regenerate/prompt.py`**: Inspect the parsed boundary for HTTP
   upstream faces, `inside` state stores, and HTTP downstream faces; render
   state/downstream sections and an HTTP service deliverable block when HTTP is
   declared while keeping CLI prompt output backward-compatible.

## Technical context

- Language: Python 3.10+ stdlib + `PyYAML`.
- Seams touched: `sdd/discover.py`, `sdd/prompt.py`,
  `sdd/templates/adopt-behavior-pack.skill.md`, `sdd/templates/adopt-agents.md`,
  `engine/regenerate/prompt.py`, `README.md`, and unit tests under `tests/sdd/`
  and `tests/engine/`.
- Feature type: tooling / prompt-generation slice (verified by deterministic
  unit tests; no separate `behaviors.yaml` required).

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Teaches adopted agents and regeneration workers how to freeze HTTP, stateful, and downstream behaviors natively. |
| P2 | PASS | Explicit instructions for `inside` state targets, `outside` HTTP `base_url_env` downstream faces, and `exclude` risk owners. |
| P3 | PASS | Preserves exact-by-default comparator guidance across response, state, and downstream ledgers. |
| P4 | PASS | `bp regen` continues to omit implementation paths while accurately describing declared boundary faces. |
| P5 | PASS | Prompts wire adopted repositories directly to `bp gate` and `bp protect`. |
| P6 | PASS | Protocol-aware `bp regen` enables N-version regeneration on HTTP + stateful packs. |
| P7 | PASS | FR-001..FR-003 map to unit tests in `tests/sdd/` and `tests/engine/`. |
| P8 | PASS | No existing frozen suite or accepted contract is modified. |

## Decisions

1. **Keep thin-adapter advice only for non-CLI, non-HTTP protocols**:
   - *Chosen*: Document native `protocol: http` directly in `sdd/discover.py`
     and recommend thin adapters only for other protocols (such as message
     brokers or raw RPC).
   - *Alternative rejected*: Leaving CLI-wrapper guidance for HTTP services,
     which causes adopted agents to bypass `engine/http_runner.py`.
2. **Branch `bp regen` deliverable wording on `is_http_boundary(boundary)`**:
   - *Chosen*: Render HTTP service instructions (`PORT` / `--port`, routes,
     `inside` state targets, `base_url_env`) only when the boundary declares
     HTTP/state/downstream faces, keeping CLI-only prompt output unchanged.
   - *Alternative rejected*: Replacing CLI deliverable text unconditionally,
     which would mislead CLI regenerations.
