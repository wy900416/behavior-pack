---
feature: 008-mutation-evidence
title: Bind mutation evidence to verification and acceptance
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-16
updated: 2026-12-16
---
# Feature: Bind mutation evidence to verification and acceptance

> **Status note (2026-12-23):** Decoupled under Verification v2 Slice 5.
> Mutation checks are no longer executed or bound inside `evidence.py` or
> `acceptance.json`. Mutation testing remains available as an independent
> diagnostic through `bp metrics --mutants`.

## Why

The project treats mutation score as advisory evidence of oracle strength, not
an automatic gate. Today it is produced only by a separate `bp metrics
--mutants` command, so it is not bound to the candidate/evidence identity and
does not appear in acceptance records. A suite can therefore look ordinary
while mutation evidence is stale, missing, or never reviewed.

This feature makes mutation evidence part of exact verification evidence when a
feature declares a mutation file, while preserving the policy that surviving
mutants require human review rather than silently blocking ordinary acceptance.

## Users

- **Maintainers** who need mutation score and survivor IDs attached to the
  exact evidence and acceptance record.
- **Reviewers** who need survivors surfaced as visible advisory review work.
- **Auditors** who need changes to implementation, suite, or mutation file to
  invalidate stale mutation evidence.

## User stories

### US-001 — Declare mutation evidence for a feature

As a maintainer, I want `runner.yaml` to point at the feature's mutation file so
evidence collection knows what oracle-strength checks to bind.

### US-002 — Record survivors visibly without pretending they are a gate

As a reviewer, I want surviving mutants recorded as review-required advisory
evidence, so they are visible without contradicting the policy that mutation
score is not an automatic gate.

### US-003 — Reject stale or broken mutation evidence

As an auditor, I want missing/malformed mutation configuration, edited summary
math, or changed source/suite/mutation inputs to reject the evidence.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `runner.yaml` accepts an optional repository-relative `mutants` path; the path and file hash are contract/evidence inputs and changes invalidate old evidence. | must | US-001 |
| FR-002 | When `mutants` is declared, evidence collection runs the mutation file against the frozen suite and records a `mutation-check` with advisory/required flags, percent score, killed/survived counts, survivor IDs, and per-mutant results. | must | US-001 |
| FR-003 | A zero-survivor mutation check reports `pass`; survivors report `review` with `review_required: true`, do not fail required checks, and are printed as human-review warnings and retained in acceptance records. | must | US-002 |
| FR-004 | Missing/malformed/unrunnable mutation configuration fails `mutation-check` and acceptance; verification checks count/score/survivor/status consistency so edited summaries do not pass. | must | US-003 |
| FR-005 | The worked example declares `mutants: mutations/specd.yaml`; runner metadata is review-protected; CI aggregate evidence and acceptance records include the advisory mutation result without changing ordinary-pass rules. | must | US-001 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | Killed mutants produce an advisory pass and survivors produce visible review-required evidence and acceptance-record data. | `tests/engine/test_mutation_evidence.py` |
| SC-002 | Missing mutation files, changed mutation inputs, and edited mutation summaries fail evidence verification/acceptance. | `tests/engine/test_mutation_evidence.py` |
| SC-003 | The worked example's nine mutants are recorded in full evidence, and CI aggregate evidence includes the mutation check. | `bp evidence record --all` + `tests/engine/test_mutation_evidence.py` |

## Non-goals

- Treating surviving mutants as an automatic acceptance rejection.
- Generating mutations for arbitrary languages automatically.
- Replacing `bp metrics --mutants` CLI reporting.
- Expanding known deviations or changing suite-change audit semantics.

## Open questions

None.
