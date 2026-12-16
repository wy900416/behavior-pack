---
feature: 003-acceptance-policy
updated: 2026-12-16
---
# Validation: Acceptance policy and trust boundary

## Strategy

This is a docs-only governance feature: it has no executable behavior contract
and does not execute commands embedded in Markdown validation prose. The
acceptance policy for docs-only features requires `bp spec check` to pass, every
requirement and success criterion to have non-empty evidence, and host review
for merge authorization.

The implementation of the policy and checks is verified by the framework unit
tests referenced below and by the policy document.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | `docs/ACCEPTANCE.md` decision-layer table; `specs/003-acceptance-policy/spec.md`; `bp spec check 003-acceptance-policy` |
| FR-002 | `docs/ACCEPTANCE.md` actors and trusted-record tables; `tests/engine/test_acceptance.py::DocsOnlyAcceptanceTest::test_docs_only_uses_structural_policy_and_does_not_run_prose` |
| FR-003 | `tests/engine/test_evidence.py::EvidenceTest::test_record_binds_exact_inputs_and_is_repeatable`; `engine/evidence.py` |
| FR-004 | `tests/engine/test_evidence.py::EvidenceTest::test_code_change_invalidates_evidence`; `tests/engine/test_evidence.py::EvidenceTest::test_fixture_change_invalidates_evidence`; `tests/engine/test_evidence.py::EvidenceTest::test_comparator_change_invalidates_evidence`; `tests/engine/test_evidence.py::EvidenceTest::test_filtered_run_cannot_stand_in_for_full_coverage` |
| FR-005 | `tests/engine/test_evidence.py::EvidenceTest::test_record_binds_exact_inputs_and_is_repeatable` |
| FR-006 | `tests/engine/test_acceptance.py::ExecutableAcceptanceTest::test_requirement_coverage_and_frozen_oracle_are_both_required`; `tests/engine/test_acceptance.py::ExecutableAcceptanceTest::test_behavior_regression_blocks_acceptance` |
| FR-007 | `tests/engine/test_acceptance.py::DocsOnlyAcceptanceTest::test_docs_only_uses_structural_policy_and_does_not_run_prose`; `tests/engine/test_acceptance.py::ExecutableAcceptanceTest::test_fresh_full_evidence_accepts_ordinarily` |
| FR-008 | `tests/engine/test_acceptance.py::ExecutableAcceptanceTest::test_force_never_becomes_trusted_or_ordinary_acceptance`; `tests/engine/test_acceptance.py::ExecutableAcceptanceTest::test_proposed_scope_preview_is_not_acceptance_evidence`; `tests/engine/test_acceptance.py::ExecutableAcceptanceTest::test_known_deviation_is_visible_and_not_ordinary` |
| FR-009 | `tests/engine/test_acceptance.py::ExecutableAcceptanceTest::test_missing_runner_requires_an_authorized_scoped_exception`; `engine/exceptions.py` |
| FR-010 | `tests/engine/test_protection.py::ProtectionTest::test_removing_a_frozen_case_is_blocked`; `tests/engine/test_protection.py::ProtectionTest::test_widening_a_known_deviation_is_blocked`; `tests/engine/test_protection.py::ProtectionTest::test_candidate_cannot_edit_its_own_acceptance_record` |
| FR-011 | `docs/ACCEPTANCE.md` host configuration checklist; `.github/CODEOWNERS`; `.github/workflows/checks.yml` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `bp spec check 003-acceptance-policy` → 0 errors; policy and actor decisions recorded in `spec.md` and `docs/ACCEPTANCE.md` |
| SC-002 | `tests/engine/test_evidence.py` → code, fixture, comparator, commit, and filtered-run cases pass; repeated record has the same evidence ID |
| SC-003 | `tests/engine/test_acceptance.py` → executable regression/missing/stale/coverage cases reject; docs-only succeeds without executing prose commands |
| SC-004 | `tests/engine/test_acceptance.py` → force/preview/known-deviation/waiver/expiry cases distinguish ordinary from accepted-with-exception |
| SC-005 | `tests/engine/test_protection.py` → suite deletion/mutation, deviation widening, self-accepted scopes, and approval-record edits are blocked; protected paths request host review |

## Commands

```bash
bp spec check 003-acceptance-policy
bp spec gate 003-acceptance-policy --json
python3 -m unittest tests.engine.test_evidence tests.engine.test_acceptance tests.engine.test_protection
```

Expected: `bp spec check` exits 0, docs-only `bp spec gate` reports an ordinary
structural acceptance, and all trust-boundary tests pass.
