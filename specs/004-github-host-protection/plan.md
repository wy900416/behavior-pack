---
feature: 004-github-host-protection
spec: spec.md
updated: 2026-12-16
---
# Plan: GitHub host protection provisioning and audit

## Summary

Keep the existing repository/CI boundary from B-074 and add the missing host
operating layer:

1. a precise GitHub provisioning runbook with UI paths, API payloads, rollout
   order, rollback, and troubleshooting;
2. a read-only `bp hostcheck` command that derives required status checks from
   the workflow matrix and audits normalized live/offline GitHub state;
3. workflow least-privilege permissions and a docs-only governance feature.

The feature is docs-only in the behavior-pack taxonomy (no executable
`behaviors.yaml`/corpus); its command behavior is covered by unit/CLI tests.

## Technical context

- Runbook: `docs/GITHUB_PROTECTION.md`.
- Audit engine: `engine/hostprotection.py` (ruleset and legacy branch-protection
  normalization, Actions/Environment checks, CODEOWNERS completeness, exact
  workflow-derived status-check names, read-only REST fetch).
- CLI: `bp hostcheck` in `cli/bp.py`.
- CI least privilege: `permissions: contents: read` in
  `.github/workflows/checks.yml`.
- Tests: `tests/engine/test_hostprotection.py` covers compliant and weakened
  states and CLI exit codes.
- Host authority: `bp hostcheck` never writes settings and never treats local
  status fields as host approval.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Runbook and audit code are versioned assets; no generated secret or mutable host state is checked in. |
| P2 | PASS | Boundary/contract/oracle review ownership is checked through CODEOWNERS and host ruleset validation. |
| P3 | PASS | Exact status-check names and strict up-to-date checks are required; no relaxed matching is introduced. |
| P4 | PASS | Oracle and contract protections remain in repository-owned CI checks; host checks are additive. |
| P5 | PASS | Omitted or weakened host controls fail the audit instead of being treated as an ordinary pass. |
| P6 | PASS | N/A: this feature configures enforcement and does not change behavior comparison semantics. |
| P7 | PASS | Every requirement maps to tasks and validation evidence; CLI behavior has tests. |
| P8 | PASS | Host settings are documented as external trusted controls, with migration/rollback steps. |
