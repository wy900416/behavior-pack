---
feature: 009-multi-file-mutations
updated: 2026-12-16
---
# Validation: Multi-file mutation targets with isolated implementation mirrors

## Strategy

This is a docs-only governance feature. Acceptance uses the structural policy:
`bp spec check`, complete requirement/SC evidence, and host review. Multi-file
mutation behavior is verified by unit/CLI tests.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_multi_file_mutations.py::MultiFileMutationTest::test_mutation_target_must_exist_inside_project_root`; `tests/engine/test_multi_file_mutations.py::MultiFileMutationTest::test_source_must_be_inside_project_root` |
| FR-002 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_multi_file_mutations.py::MultiFileMutationTest::test_mutation_targets_imported_file_in_isolated_mirror` |
| FR-003 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_multi_file_mutations.py::MultiFileMutationTest::test_cli_metrics_uses_project_root_for_multi_file_mutations`; `cli/bp.py` |
| FR-004 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_mutation.py::MutationRunnerTest::test_kills_a_behavior_change`; `tests/engine/test_multi_file_mutations.py::MultiFileMutationTest::test_mutation_targets_imported_file_in_isolated_mirror` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `test_mutation_targets_imported_file_in_isolated_mirror` kills a helper-module mutation and confirms source files are unchanged |
| SC-002 | `test_cli_metrics_uses_project_root_for_multi_file_mutations` runs `bp metrics --mutants` against an imported module |
| SC-003 | Containment tests pass and `tests/engine/test_mutation.py` remains green for single-file mutations |

## Commands

```bash
bp spec check 009-multi-file-mutations
bp spec gate 009-multi-file-mutations --json
python3 -m unittest tests.engine.test_multi_file_mutations tests.engine.test_mutation tests.engine.test_mutation_evidence
```

Expected: structure and docs-only gate pass, and all mutation tests pass.
