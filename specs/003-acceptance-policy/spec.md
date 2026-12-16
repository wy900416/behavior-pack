---
feature: 003-acceptance-policy
title: Acceptance policy and trust boundary
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-16
updated: 2026-12-16
---
# Feature: Acceptance policy and trust boundary

## Why

behavior-pack currently separates SDD structure from executable behavior, but it
does not define who may turn a passing check into an accepted feature or an
authorized merge/release. A local `status: accepted` field is writable by an
implementation agent, so it cannot be the identity of an acceptance decision.
Evidence also has to name the exact inputs it verified: evidence for another
commit, a changed fixture/comparator, or a filtered subset must not authorize
acceptance.

This feature defines the repository policy and the mechanical controls behind
it. It is a governance feature, not a new executable seam: its deliverable is
the acceptance contract, the evidence/acceptance engine, and the repository/CI
protections that enforce them.

## Users

- **Maintainers** who need one unambiguous rule for accepting executable and
  docs-only features.
- **Reviewers and auditors** who need to see what was verified, on which exact
  inputs, and by whom.
- **Implementing agents** that must produce evidence without being able to
  approve their own work.
- **CI maintainers** who need semantic checks that complement branch protection
  and required review.

## User stories

### US-001 — Distinguish verification from authorization

As a maintainer, I want structural validation, behavioral verification, feature
acceptance, and merge/release authorization to be separate decisions so that a
green local check or status field cannot authorize a release.

### US-002 — Bind evidence to exact inputs

As an auditor, I want verification evidence to record the exact candidate and
input identities so that old evidence cannot be reused after code, fixture,
comparator, contract, corpus, suite, runner, or environment changes.

### US-003 — Gate acceptance on executable verification

As a maintainer, I want executable features to require fresh, full behavioral
evidence and reconciled requirement/frozen-oracle coverage so that neither a
trace matrix nor a passing suite alone can accept a feature.

### US-004 — Keep docs-only and exception paths explicit

As a maintainer, I want docs-only features to follow a defined structural
policy, and I want force flags, proposed-scope previews, known deviations, and
check waivers to remain visible non-ordinary outcomes rather than hidden passes.

### US-005 — Protect the oracle and approval records

As a maintainer, I want contract, comparator, corpus, frozen-suite, deviation,
exception, and acceptance-record changes to be reviewable, and I want a
candidate implementation to be unable to obtain trusted acceptance by
weakening the oracle or editing its own approval record.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | The policy separates structural validation (`bp spec check`), behavioral verification (evidence-bound checks), feature acceptance (policy evaluation), and merge/release authorization (repository host controls), and states that a local status field is not acceptance identity. | must | US-001 |
| FR-002 | The policy defines required checks for executable and docs-only features, identifies agent-writable versus trusted records, and names the actors allowed to approve boundary, contract, change-scope, exception, acceptance, and release decisions. | must | US-001 |
| FR-003 | An evidence record binds the candidate commit and relevant working-tree content, feature artifacts, boundary/comparators, contract, corpus, runner metadata and source, fixture hashes, frozen-suite identity and requires, runner version, environment identity, selected cases, observations, check results, exceptions, and a deterministic evidence ID. | must | US-002 |
| FR-004 | Evidence verification recomputes the current identity and rejects evidence when code, a fixture, a comparator/boundary, contract, corpus, suite, runner, environment, or candidate commit changed; filtered runs are recorded as filtered and cannot satisfy required full coverage. | must | US-002 |
| FR-005 | Repeating verification with identical inputs and outcomes produces the same canonical evidence fields and the same evidence ID, while keeping raw observations available for audit. | must | US-002 |
| FR-006 | Executable-feature acceptance requires fresh full evidence for structural validation, requirement coverage, oracle reconciliation, the live behavior check, declaration/implementation reconciliation, and the frozen-suite run; a requirement matrix or a frozen suite alone does not prove the other. | must | US-003 |
| FR-007 | The acceptance gate never executes arbitrary prose commands from `validation.md`; executable checks are fixed built-in commands, and docs-only acceptance uses an explicit policy requiring structural validity, trace/evidence completeness, and host review. | must | US-004 |
| FR-008 | `--force` remains a local untrusted override, proposed-scope previews are non-accepting, N/A checks are allowed only where the feature-kind policy does not require them, and known deviations are visible non-ordinary exceptions with owner, scope, match, and review date. | must | US-004 |
| FR-009 | Authorized check waivers record identity, reason, owner/approver, scope, grant date, and expiry; verification rejects revoked, expired, wrong-feature, wrong-check, wrong-commit, or out-of-scope grants, and a waiver never produces an ordinary pass. | must | US-004 |
| FR-010 | CI protection audits the base and candidate frozen suites with accepted change scopes that already exist on the base branch, blocks deletion or in-place weakening of frozen cases/comparators, rejects widened known deviations, and rejects candidate edits to acceptance or exception records. | must | US-005 |
| FR-011 | Repository and host protections are named and documented: CODEOWNERS review for contracts, comparators, corpora, suites, changes, deviations, exceptions, acceptance records, gate code, and CI workflows; required status checks; protected branches/rulesets; and protected release environments. | must | US-005 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | An accepted feature spec and `docs/ACCEPTANCE.md` define the four decision layers, executable versus docs-only checks, actors, supported exceptions, agent-writable versus trusted records, and host configuration requirements. | `bp spec check 003-acceptance-policy` and review of `spec.md`/`docs/ACCEPTANCE.md` |
| SC-002 | Changing code, a fixture, a comparator, or the candidate commit makes previously recorded evidence fail verification; repeating unchanged inputs produces the same evidence ID. | `tests/engine/test_evidence.py` |
| SC-003 | A structurally valid executable feature with a behavioral regression, missing evidence, stale evidence, or filtered-only evidence cannot be accepted; docs-only acceptance follows its explicit structural policy without executing prose commands. | `tests/engine/test_acceptance.py` |
| SC-004 | Force previews, proposed scopes, unavailable runners, skipped required checks, known deviations, and waivers cannot appear as ordinary acceptance; exception validity is enforced. | `tests/engine/test_acceptance.py` |
| SC-005 | CI protection blocks case removal, suite deletion/mutation, deviation widening, self-accepted change scopes, and acceptance/exception record edits, while reporting protected-path review requirements. | `tests/engine/test_protection.py` and `.github/workflows/checks.yml` |

## Non-goals

- Authenticating a GitHub user inside a local CLI. Reviewer identity and branch
  protection are host-owned controls; local evidence records only describe what
  was verified.
- Cryptographically signing evidence with a repository secret.
- Replacing the existing suite-change audit or known-deviation lifecycle.
- Executing shell snippets found in Markdown validation prose.
- Adding a second runtime executable contract for this governance feature.

## Open questions

None.
