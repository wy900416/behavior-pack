---
feature: 006-acceptance-records
title: Content-addressed acceptance records
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-16
updated: 2026-12-16
---
# Feature: Content-addressed acceptance records

## Why

B-076 made CI record evidence and evaluate every accepted feature, but the
decision existed only in process output. The policy documents describe
`ledger/acceptance/**` as a trusted acceptance record, yet no command emitted,
bound, or verified one. Without a durable record an auditor cannot answer:
which candidate, evidence IDs, per-feature decisions, exceptions, and CI run
supported this acceptance?

This feature emits a deterministic, content-addressed acceptance record from
the verified accepted set and verifies it against a fresh gate. The record is
an attestation, not merge/release authority; the host still controls reviewer
identity and storage trust.

## Users

- **Auditors** who need one artifact tying accepted features to exact evidence,
  candidate identity, and issuing context.
- **CI maintainers** who need the gate to emit and immediately verify a record
  artifact.
- **Maintainers** who need tampering, stale candidates, and rejected gates to
  be obvious rather than silently treated as acceptance.

## User stories

### US-001 — Emit a verifiable acceptance record

As a CI maintainer, I want `bp spec gate --all --record PATH` to write a
content-addressed record of the verified accepted set.

### US-002 — Verify a record against current inputs

As an auditor, I want `bp spec gate --all --verify-record PATH` to recompute
the record ID, candidate identity, and fresh accepted-set decisions so old or
edited records are rejected.

### US-003 — Keep host trust explicit

As a maintainer, I want local and CI issuer metadata distinguished, and I want
the record to state that host review and trusted artifact storage are still
required.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | A `behavior-pack.acceptance-record/v1` JSON record contains deterministic `record_id`, candidate commit/content digest, policy, evidence directory, overall decision/summary, compact per-feature decisions/evidence IDs/check statuses/exceptions, issuer context, and an explicit host-authority disclaimer. | must | US-001 |
| FR-002 | `bp spec gate --all --record PATH` writes the record after evaluating every accepted feature, including rejected decisions when the gate fails; `bp spec gate --all --verify-record PATH` verifies record integrity, candidate freshness, evidence-directory consistency, and agreement with a fresh gate. | must | US-002 |
| FR-003 | Record verification rejects edited content, stale candidate commits/content, mismatched evidence directories, omitted/extra features, changed decisions/check statuses, and records whose fresh gate is not accepted. | must | US-002 |
| FR-004 | Issuer metadata records local versus GitHub Actions context when present, but never claims cryptographic identity or merge/release authority; trusted records still require host-controlled storage and review, and `bp protect` keeps rejecting candidate edits under `ledger/acceptance/**`. | must | US-003 |
| FR-005 | CI issues `ledger/acceptance/acceptance.json`, verifies it in a separate step, and uploads acceptance evidence plus the record as an artifact. | must | US-001 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | A passing accepted set emits a record whose ID matches its contents and verifies successfully against a fresh gate. | `tests/engine/test_continuous_acceptance.py` |
| SC-002 | Edited, stale, mismatched, or rejected records fail verification with attributable errors. | `tests/engine/test_continuous_acceptance.py` |
| SC-003 | CI issues, verifies, and uploads the record, while local/CI issuer metadata remains explicitly non-authoritative. | `tests/engine/test_continuous_acceptance.py` and `.github/workflows/checks.yml` |

## Non-goals

- Cryptographically signing records or authenticating a GitHub actor in a local
  CLI.
- Replacing GitHub branch protection, required checks, CODEOWNERS review, or
  release-environment approval.
- Treating a local `status: accepted` field or local evidence file as a trusted
  acceptance record.
- Storing long-lived GitHub tokens in the repository.

## Open questions

None.
