---
feature: 004-github-host-protection
updated: 2026-12-16
---
# Validation: GitHub host protection provisioning and audit

## Strategy

This is a docs-only governance/operations feature. Acceptance uses the
docs-only structural policy: `bp spec check`, complete requirement/SC evidence,
and host review. The host-protection audit CLI is verified by unit and CLI
tests; the runbook itself is reviewed as documentation.

No Markdown command is executed by the acceptance gate.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | `docs/GITHUB_PROTECTION.md` sections 1–3, 8, 9; `docs/ACCEPTANCE.md` host-controls section |
| FR-002 | `docs/GITHUB_PROTECTION.md` sections 4–6; `.github/CODEOWNERS`; `.github/workflows/checks.yml` |
| FR-003 | `tests/engine/test_hostprotection.py::HostProtectionAuditTest::test_cli_offline_audit`; `engine/hostprotection.py` |
| FR-004 | `tests/engine/test_hostprotection.py::HostProtectionAuditTest::test_missing_protection_and_missing_check_fail`; `tests/engine/test_hostprotection.py::HostProtectionAuditTest::test_review_weakening_is_rejected`; `tests/engine/test_hostprotection.py::HostProtectionAuditTest::test_bypass_actors_and_actions_permissions_are_rejected`; `tests/engine/test_hostprotection.py::HostProtectionAuditTest::test_release_environment_requires_reviewers_and_branch_restriction` |
| FR-005 | `tests/engine/test_hostprotection.py::HostProtectionAuditTest::test_required_checks_are_derived_from_ci_matrix`; `tests/engine/test_hostprotection.py::HostProtectionAuditTest::test_compliant_ruleset_passes`; `.github/workflows/checks.yml` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `docs/GITHUB_PROTECTION.md` provides ordered UI/API setup, verification, rollback, and troubleshooting; `bp hostcheck --state ...` audits a captured state |
| SC-002 | `tests/engine/test_hostprotection.py` derives six checks from `.github/workflows/checks.yml` and requires all six in a compliant audit |
| SC-003 | `tests/engine/test_hostprotection.py` passes compliant ruleset/legacy states, rejects each weakened control, and checks CLI exit codes; `bp hostcheck` is read-only and token-gated |

## Commands

```bash
bp spec check 004-github-host-protection
bp spec gate 004-github-host-protection --json
python3 -m unittest tests.engine.test_hostprotection
```

Expected: structure and docs-only gate pass, and all host-protection tests pass.
