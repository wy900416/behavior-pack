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
| FR-001 | `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_evidence_and_acceptance_do_not_include_mutation_check`; `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_surviving_or_missing_mutation_file_does_not_affect_evidence` |
| FR-002 | `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_metrics_still_runs_mutation_diagnostics_independently` |
| FR-003 | `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_surviving_or_missing_mutation_file_does_not_affect_evidence` |
| FR-004 | `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_surviving_or_missing_mutation_file_does_not_affect_evidence` |
| FR-005 | `specs/002-specd-seam/runner.yaml`; `.github/CODEOWNERS`; `tests/engine/test_mutation_evidence.py::MutationEvidenceTest::test_evidence_and_acceptance_do_not_include_mutation_check` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | Decoupled under Verification v2 Slice 5: `test_evidence_and_acceptance_do_not_include_mutation_check` and `test_metrics_still_runs_mutation_diagnostics_independently` verify mutation diagnostics stay outside evidence and acceptance |
| SC-002 | Decoupled under Verification v2 Slice 5: `test_surviving_or_missing_mutation_file_does_not_affect_evidence` confirms missing/edited mutation files no longer affect acceptance evidence |
| SC-003 | `bp metrics --mutants` remains the standalone diagnostic entry point for the worked example's nine mutants |

## Commands

```bash
bp spec check 008-mutation-evidence
bp spec gate 008-mutation-evidence --json
python3 -m unittest tests.engine.test_mutation_evidence
bp evidence record --feature 002-specd-seam --out /tmp/002-evidence.json
```

Expected: structure and docs-only gate pass, mutation evidence tests pass, and
the worked example records nine killed mutants with score 1.0.
