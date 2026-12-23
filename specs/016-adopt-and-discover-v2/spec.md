---
feature: 016-adopt-and-discover-v2
title: Update adopt, discover, and regen prompts for stateful HTTP seams and bp gate
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-23
updated: 2026-12-23
---
# Feature: Update adopt, discover, and regen prompts for stateful HTTP seams and bp gate

## Why

Features `012` through `015` added native support for isolated mutable state
(`mode: inside` with `kind: fs | sqlite`), deterministic downstream HTTP stub
replay (`faces.downstream` with `kind: http` and `base_url_env`), an HTTP
upstream service runner (`protocol: http`), and the unified `bp gate` command.
However, `sdd/discover.py`, `engine/regenerate/prompt.py`, `sdd/prompt.py`, and
the `bp adopt` templates still instruct agents to wrap HTTP services in ad-hoc
CLI `argv` adapters, treat all state as `read-only`, and run manual per-feature
commands instead of `bp gate`. Updating these prompts ensures brownfield
adoption (`bp adopt` + `bp discover`) and regeneration (`bp regen`) use the
native v2 capabilities out of the box on real applications.

## Users

- **Developers adopting existing applications** with `bp adopt` and
  `bp discover`, including HTTP APIs, SQLite/filesystem stateful services, and
  services calling external HTTP dependencies.
- **Coding and regeneration agents** consuming `bp discover`, `bp spec prompt`,
  `bp regen`, and the generated Copilot `behavior-pack` skill.

## User stories

### US-001 — Native brownfield discovery for HTTP, stateful, and downstream seams

As a developer adopting an existing application, I want `bp discover` to guide
the agent through native HTTP `runner.yaml` options (`protocol: http`,
`serve_args`, `port_env`, `health_path`, `routes`), `mode: inside` (`fs` /
`sqlite`) state stores, and `kind: http` (`base_url_env`) downstream replay
stubs instead of asking for a custom CLI wrapper script, so that existing
services are covered directly.

### US-002 — Adoption skill, stage prompt, and docs reference `bp gate`

As an operator or autonomous orchestrator, I want `bp adopt` templates,
`bp spec prompt accept`, and `README.md` to include `bp gate` as the single
repository verification gate, so that adopted repositories verify all accepted
seams uniformly.

### US-003 — Protocol-aware `bp regen` prompt

As an ambiguity or regeneration worker, I want `bp regen` to describe HTTP
service deliverables, `mode: inside` store targets, and `base_url_env`
downstream endpoints when declared by the boundary while keeping CLI prompts
unchanged, so that `bp regen` works on stateful HTTP packs as well as CLI packs.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `sdd/discover.py` documents native HTTP runner configuration (`protocol: http`, `serve_args`, `port_env`, `health_path`, `startup_timeout`, `routes`), `mode: inside` (`kind: fs` and `kind: sqlite` with `target`) alongside `mode: read-only`, `faces.downstream` HTTP replay (`kind: http`, `base_url_env`, per-trace `downstream` stubs), and `bp gate --root .`, removing the outdated advice to wrap HTTP services in a CLI `argv` adapter. | must | US-001 |
| FR-002 | `sdd/templates/adopt-behavior-pack.skill.md`, `sdd/templates/adopt-agents.md`, `sdd/prompt.py` (`accept` stage), and `README.md` document `bp gate` while preserving existing additive adoption behavior and discriminating-trace guidance. | must | US-002 |
| FR-003 | `engine/regenerate/prompt.py` adapts the `bp regen` prompt when a boundary declares HTTP upstream faces, `mode: inside` stores, or HTTP downstream faces (`base_url_env`), while preserving CLI prompt output for CLI-only boundaries. | must | US-003 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | `bp discover` output includes native HTTP runner keys, `mode: inside` (`fs`/`sqlite`), `base_url_env` downstream replay, and `bp gate --root .`, and no longer tells HTTP seams to build a CLI `argv` wrapper. | `tests/sdd/test_discover.py` |
| SC-002 | `bp adopt` templates and `bp spec prompt accept` reference `bp gate`, and all existing adoption idempotency and context-budget tests pass. | `tests/sdd/test_adopt.py` and `tests/sdd/test_prompt.py` |
| SC-003 | `bp regen` emits HTTP server, `inside` store, and `base_url_env` guidance on `taskhub` while keeping all CLI `specd` regeneration prompt tests green. | `tests/engine/test_regenerate_prompt.py` |
| SC-004 | `python3 -m cli gate` and the full `unittest` suite pass with 0 errors and 0 warnings. | `python3 -m cli gate` and `python3 -m unittest discover -s tests -t .` |

## Non-goals

- Changing runner execution semantics in `engine/runner.py`,
  `engine/http_runner.py`, `engine/state.py`, or `engine/replay.py`.
- Modifying any existing frozen suite (`specd.cli@1..6` or `taskhub.http@1`).
- Adding new third-party dependencies.

## Open questions

None.
