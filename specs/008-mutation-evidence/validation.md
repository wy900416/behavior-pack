---
feature: 008-mutation-evidence
updated: 2026-12-16
---
# Validation: Bind mutation evidence to verification and acceptance

## Strategy

This is a docs-only governance feature. Acceptance uses the structural policy:
`bp spec check`, complete requirement/SC evidence, and host review. Mutation
evidence behavior is verified by unit/CLI tests and an aggregate run on the
worked example.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_killed_mutation_is_advisory_and_bound_to_evidence`; `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_mutation_file_change_invalidates_evidence` |
| FR-002 | `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_killed_mutation_is_advisory_and_bound_to_evidence` |
| FR-003 | `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_surviving_mutation_requires_review_but_does_not_fake_failure` |
| FR-004 | `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_missing_mutation_file_blocks_evidence_and_acceptance`; `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_edited_mutation_summary_is_rejected` |
| FR-005 | `specs/002-specd-seam/runner.yaml`; `.github/CODEOWNERS`; `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_surviving_mutation_requires_review_but_does_not_fake_failure` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `test_killed_mutation_is_advisory_and_bound_to_evidence` and `test_surviving_mutation_requires_review_but_does_not_fake_failure` cover advisory pass/review and acceptance record visibility |
| SC-002 | `test_missing_mutation_file_blocks_evidence_and_acceptance`, `test_mutation_file_change_invalidates_evidence`, and `test_edited_mutation_summary_is_rejected` |
| SC-003 | `bp evidence record --all` includes `mutation-check` for `002-specd-seam`; tests cover the standard mutation result shape |

## Commands

```bash
bp spec check 008-mutation-evidence
bp spec gate 008-mutation-evidence --json
python3 -m unittest tests.engine.test_mutation_evidence
bp evidence record --feature 002-specd-seam --out /tmp/002-evidence.json
```

Expected: structure and docs-only gate pass, mutation evidence tests pass, and
the worked example records nine killed mutants with score 1.0.
