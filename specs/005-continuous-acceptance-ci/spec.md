---
feature: 005-continuous-acceptance-ci
title: Continuous acceptance gating for every accepted feature
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-16
updated: 2026-12-16
---
# Feature: Continuous acceptance gating for every accepted feature

## Why

B-072 added a feature-kind acceptance gate and B-075 documented the GitHub host
controls, but the CI workflow still hard-coded `002-specd-seam` for evidence
recording and `003-acceptance-policy` for docs-only gating. A newly accepted
feature would not automatically enter the acceptance checks unless someone
edited the workflow by hand.

The next step is to discover accepted features from `specs/` and apply the same
policy to all of them in one deterministic CI command.

## Users

- **Maintainers** who need every accepted feature re-verified on every change.
- **CI maintainers** who need the workflow to avoid hard-coded feature names.
- **Implementing agents** who need a standard evidence directory and command
  for all accepted features before a review.

## User stories

### US-001 — Record evidence for every accepted feature

As a maintainer, I want one command to record full evidence for every accepted
feature into a stable per-feature directory so CI can verify all of them.

### US-002 — Gate every accepted feature in CI

As a CI maintainer, I want one command to evaluate all accepted features and
fail if any executable or docs-only feature violates its policy.

### US-003 — Keep preview/filter controls out of aggregate runs

As an auditor, I want aggregate commands to reject single-feature filters and
preview flags so a partial run cannot masquerade as repository-wide evidence.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `bp evidence record --all --out-dir DIR` discovers every feature whose spec status is `accepted`, runs full evidence collection for each, writes `<DIR>/<feature>.json`, and excludes the entire evidence directory from candidate identity so later records do not invalidate earlier ones. | must | US-001 |
| FR-002 | `bp spec gate --all --evidence-dir DIR` evaluates every accepted feature with its feature-kind policy, using per-feature evidence for executable features and explicit structural/coverage or evidence-backed policy for docs-only features. | must | US-002 |
| FR-003 | Aggregate commands reject `--feature`, `--out`, `--trace`, `--behavior`, `--limit`, `--change`, and `--allow-proposed` where they would narrow or preview a run; a rejected feature is reported individually and makes the aggregate exit nonzero without hiding other features. | must | US-003 |
| FR-004 | CI records evidence for all accepted features and runs the aggregate gate; no accepted feature list is hard-coded in the acceptance steps. | must | US-002 |
| FR-005 | Aggregate JSON output includes per-feature kind, decision, ordinary/exception state, evidence ID, errors, and compact check summaries, plus repository-level counts and an overall ok/ordinary result. | must | US-002 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | A mixed project containing an executable and a docs-only accepted feature records two evidence files and passes `bp spec gate --all`. | `tests/engine/test_continuous_acceptance.py` |
| SC-002 | Making one accepted feature stale, regressed, or structurally incomplete makes `gate --all` fail while keeping the other feature visible. | `tests/engine/test_continuous_acceptance.py` |
| SC-003 | Aggregate CLI rejects filters/preview flags, writes no partial evidence for disallowed modes, and the CI workflow uses `--all` instead of hard-coded feature IDs. | `tests/engine/test_continuous_acceptance.py` and `.github/workflows/checks.yml` |

## Non-goals

- Evaluating draft or rejected features as if they claimed acceptance.
- Recording evidence into a tracked evidence file that would become part of
  candidate identity.
- Automatically changing a feature's status.
- Replacing `bp spec status ... accepted` for individual transitions.

## Open questions

None.
