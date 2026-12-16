---
feature: 004-github-host-protection
updated: 2026-12-16
---
# Tasks: GitHub host protection provisioning and audit

## Tasks

- [x] T001 Write the GitHub host provisioning runbook with UI, API, ordering, rollback, and troubleshooting (`docs/GITHUB_PROTECTION.md`) (FR-001, FR-002)
- [x] T002 Derive required status-check names from the CI workflow matrix (`engine/hostprotection.py`, `.github/workflows/checks.yml`) (FR-005)
- [x] T003 Implement ruleset/legacy branch-protection, review, status-check, bypass, Actions, environment, and CODEOWNERS auditing (`engine/hostprotection.py`) (FR-003, FR-004)
- [x] T004 Implement read-only live API fetch and offline state-file audit (`engine/hostprotection.py`) (FR-003)
- [x] T005 Expose `bp hostcheck` in the CLI (`cli/bp.py`) (FR-003)
- [x] T006 Add compliant/weakened/CLI regression tests (`tests/engine/test_hostprotection.py`) (FR-003, FR-004, FR-005)
- [x] T007 Link the host runbook from acceptance/workflow/README docs and mark the governance feature accepted (`docs/ACCEPTANCE.md`, `docs/WORKFLOW.md`, `README.md`, `specs/004-github-host-protection/spec.md`) (FR-001, FR-002)
