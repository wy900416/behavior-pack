---
feature: 008-mutation-evidence
spec: spec.md
updated: 2026-12-16
---
# Plan: Bind mutation evidence to verification and acceptance

## Summary

Add opt-in mutation evidence to the existing evidence pipeline:

- `runner.yaml` gains optional `mutants`;
- `engine/evidence.py` hashes the mutation file, runs the declarative mutants
  against the frozen suite, and records an advisory `mutation-check`;
- survivors are visible as `review_required` but do not make the feature fail
  required checks;
- missing/broken mutation configuration fails evidence and acceptance;
- `verify_evidence_record` validates recorded mutation math/status/survivors;
- the worked example enables `mutations/specd.yaml`, and CI/all-feature
  evidence records keep the advisory result in acceptance records.

This is a docs-only governance feature verified by unit/CLI tests.

## Technical context

- Contract: `sdd/workspace.py` (`Contract.mutants`, validation).
- Mutation runner: `engine/mutation.py` (`run_mutations(..., interpreter=)`).
- Evidence: `engine/evidence.py` (`_mutation_check`, input snapshot,
  verification consistency, `review_required`/`advisory` fields).
- CLI/CI: `cli/bp.py` review warnings; `specs/002-specd-seam/runner.yaml`;
  `.github/CODEOWNERS`, `engine/protection.py`, `engine/hostprotection.py`
  protect runner metadata.
- Tests: `tests/engine/test_mutation_evidence.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Mutation file and evidence are versioned inputs; implementation stays replaceable. |
| P2 | PASS | Runner metadata is review-protected; mutation configuration is explicit in runner.yaml. |
| P3 | PASS | Exact trace comparisons are unchanged; mutation evidence is advisory only. |
| P4 | PASS | Mutation evidence is bound to frozen suite and exact candidate inputs. |
| P5 | PASS | Survivors are visible review items; missing or inconsistent mutation evidence still fails. |
| P6 | PASS | N/A: this feature changes oracle-strength evidence, not ambiguity semantics. |
| P7 | PASS | Mutation evidence is recorded in checks/acceptance records and covered by tests. |
| P8 | PASS | Runner/mutation metadata changes invalidate evidence and require normal review. |
