---
feature: 015-factory-gate-and-seam2
title: Unified factory gate and stateful HTTP worked example
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-23
updated: 2026-12-23
---
# Feature: Unified factory gate and stateful HTTP worked example

## Why

`.github/workflows/checks.yml` and `.github/workflows/trusted-verifier.yml`
currently hardcode `--feature 002-specd-seam` and manually invoke `specd.cli@6`.
Meanwhile, slices `012`–`014` added isolated mutable state (`mode: inside`),
downstream HTTP stub replay (`mode: outside`), and an HTTP upstream service
runner (`protocol: http`), which need one end-to-end worked example proving that
a stateful HTTP + SQLite + outbound-webhook service verifies cleanly, freezes
self-contained, and achieves a 1.0 mutation score.

## Users

- **CI workflows and autonomous orchestrators** needing one deterministic
  `bp gate` command that validates every accepted executable feature in the
  repository.
- **Maintainers and regeneration agents** using `legacy/taskhub/taskhub.py` and
  `tests/frozen/taskhub.http@1` as a realistic stateful HTTP reference seam.

## User stories

### US-001 — Single-command repository gate

As a CI maintainer, I want `bp gate` to run optional `bp protect`, strict
`bp spec check`, and `check` + `reconcile` + frozen-suite verification for every
accepted executable feature, emitting JSON or Markdown and exiting `0`/`1`/`2`,
so that new seams are gated automatically without hardcoding feature IDs.

### US-002 — TaskHub stateful HTTP + SQLite + webhook service

As a seam author, I want a compact stdlib-only HTTP task service
(`legacy/taskhub/taskhub.py`) with SQLite persistence, input validation,
idempotent creation and completion, and outbound webhook notification with
atomic failure handling, so that slices `012`–`014` are proven end-to-end.

### US-003 — CI workflow integration and default-feature compatibility

As a repository maintainer, I want `.github/workflows/checks.yml` and
`.github/workflows/trusted-verifier.yml` to run `python -m cli gate` instead of
hardcoding `002-specd-seam`, and `sdd.workspace.default_feature()` to retain
`002-specd-seam` as the bundled default when multiple executable features exist,
so that existing CLI workflows remain backward-compatible.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `engine/gate.py` and `bp gate` in `cli/bp.py` accept `--root`, optional `--base`/`--head`, `--format json` or `markdown`, and `--out`; run `bp protect` when `--base` is supplied, strict `bp spec check`, and for every `accepted` feature with `behaviors.yaml` + `corpus.jsonl` run `check`, `reconcile`, and its frozen suite; exit `0` if all pass, `1` on any violation/regression, `2` on usage/config error. | must | US-001 |
| FR-002 | `legacy/taskhub/taskhub.py` implements `POST /tasks` (trimming `title`, returning `201` on create, `400` on invalid JSON or blank title, `200` idempotently on duplicate `idempotency_key`) and `GET /tasks` (returning tasks sorted by ascending `id`) backed by SQLite `tasks.db`. | must | US-002 |
| FR-003 | `legacy/taskhub/taskhub.py` implements `POST /tasks/{id}/complete` (returning `404` without webhook for unknown tasks, `200` idempotently without duplicate webhook when already `done`, POSTing JSON to `WEBHOOK_BASE_URL/notify` on open tasks, committing `done` only on `2xx`, and returning `502` leaving the task `open` on downstream failure). | must | US-002 |
| FR-004 | `.github/workflows/checks.yml` and `.github/workflows/trusted-verifier.yml` invoke `python -m cli gate` instead of hardcoding `002-specd-seam`, and `sdd/workspace.py:default_feature` falls back to `002-specd-seam` when multiple executable features exist and `002-specd-seam` is present (still raising when absent). | must | US-003 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | `bp gate` automatically discovers multiple accepted executable features, exits `1` when a frozen suite regresses or `bp protect` detects tampering, and exits `0` on the repository itself verifying both `002-specd-seam` (`specd.cli@6`) and `015-factory-gate-and-seam2` (`taskhub.http@1`). | `tests/cli/test_gate.py` |
| SC-002 | `taskhub/http@1` freezes cleanly into `tests/frozen/taskhub.http@1`, passes `bp check`, `bp reconcile`, and `engine.frozen run`, and covers `200`, `201`, `400`, `404`, and `502` outcomes including downstream `503` rollback and idempotency. | `python3 -m cli check --feature 015-factory-gate-and-seam2` and `tests/cli/test_gate.py` |
| SC-003 | `bp metrics --feature 015-factory-gate-and-seam2 --mutants mutations/taskhub.yaml` kills all 7 mutants with `mutation_score == 1.0`. | `bp metrics --feature 015-factory-gate-and-seam2 --mutants mutations/taskhub.yaml --format json` |
| SC-004 | `sdd.workspace.default_feature` preserves backward compatibility for existing CLI tests while raising on ambiguous roots without `002-specd-seam`, and all existing regression gates and unit tests pass exit 0. | `tests/cli/test_gate.py` and full `unittest discover` |

## Non-goals

- Weakening `engine/protection.py` (new pack `taskhub/http@1` uses prerequisite accepted scope `changes/CHG-7.yaml`).
- Adding new third-party dependencies.
- Modifying historical frozen suites `tests/frozen/specd.cli@1` through `@6` or `002-specd-seam` contract/corpus.
- Adding authentication or TLS to the `taskhub` worked example.

## Open questions

None.
