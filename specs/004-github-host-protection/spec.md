---
feature: 004-github-host-protection
title: GitHub host protection provisioning and audit
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-16
updated: 2026-12-16
---
# Feature: GitHub host protection provisioning and audit

## Why

B-070 through B-074 intentionally draw a boundary between repository files and
GitHub host authority. `.github/CODEOWNERS` and `.github/workflows/checks.yml`
are reviewable in Git, but they do not themselves enforce:

- protected default branch rules,
- required code-owner review,
- required matrix status checks,
- non-bypassable review/review-thread rules,
- read-only Actions tokens, or
- release environment approval.

Without an exact provisioning guide and a way to inspect the live settings, the
host boundary remains an assumption. This feature supplies the runbook and a
read-only audit command.

## Users

- **Repository administrators** who must configure GitHub rulesets, Actions,
  and environments without accidentally leaving a bypass.
- **Security reviewers** who need to verify the live host state against the
  repository's declared checks and CODEOWNERS.
- **CI maintainers** who need the required status-check names to match the
  workflow matrix exactly.

## User stories

### US-001 — Provision host protections from a known sequence

As a repository administrator, I want an ordered UI and API runbook for branch
rulesets, required checks, CODEOWNERS, Actions permissions, and release
environments, so I can enable protection without locking the repository out.

### US-002 — Audit the live host state without changing it

As a security reviewer, I want a read-only command that compares GitHub's live
settings with the repository's expected controls, so I can identify missing or
weakened protection.

### US-003 — Keep check names synchronized with the workflow

As a CI maintainer, I want required status-check names to be derived from the
workflow matrix, so GitHub host configuration does not drift from CI.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `docs/GITHUB_PROTECTION.md` documents ordered GitHub UI and REST/`gh api` steps for a default-branch ruleset (PR-only, no deletion/force-push, approvals, stale-review dismissal, CODEOWNERS, last-push approval, conversation resolution, strict status checks), empty bypass list, and legacy-protection migration/rollback. | must | US-001 |
| FR-002 | The runbook documents CODEOWNERS coverage, read-only Actions workflow permissions with PR approval disabled, and a protected `release` environment with required reviewers, self-review prevention, and branch/tag deployment restrictions. | must | US-001 |
| FR-003 | `bp hostcheck` performs a read-only audit, supports live GitHub API reads with `GITHUB_TOKEN`/`GH_TOKEN` and offline normalized JSON via `--state`, returns 0 for compliant, 1 for gaps, and 2 for unusable input/API state, and never mutates GitHub settings. | must | US-002 |
| FR-004 | Host audit fails on missing/wrong-branch protection, weak review settings, missing expected matrix checks, non-strict checks, bypass actors, write/PR-approving Actions defaults, missing release reviewers/self-review prevention/deployment restriction, or missing CODEOWNERS patterns. | must | US-002 |
| FR-005 | Required status-check names are derived from `.github/workflows/checks.yml` matrix expansion rather than a separate hand-maintained list, and the workflow declares least-privilege `contents: read` permissions. | must | US-003 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | An administrator can follow `docs/GITHUB_PROTECTION.md` from read-only inventory through ruleset, Actions, environment setup, verification, and rollback. | Review of `docs/GITHUB_PROTECTION.md` and `bp hostcheck --state ...` |
| SC-002 | The six matrix check names match the checked-in workflow and are required by a compliant audit. | `tests/engine/test_hostprotection.py` |
| SC-003 | A compliant normalized state passes `bp hostcheck`; each weakened control fails with an attributable error; live mode is read-only and token-gated. | `tests/engine/test_hostprotection.py` and `docs/GITHUB_PROTECTION.md` |

## Non-goals

- Automatically mutating GitHub repository settings from this repository.
- Storing GitHub tokens or other secrets in the repository.
- Replacing GitHub branch protection/rulesets with local `bp` status fields.
- Provisioning organization-level policies outside this repository.

## Open questions

None.
