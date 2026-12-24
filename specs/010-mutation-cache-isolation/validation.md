---
feature: 010-mutation-cache-isolation
updated: 2026-12-17
---
# Validation: Isolate Python bytecode caches between mutation runs

## Strategy

This is a docs-only governance feature. Acceptance uses the structural policy:
`bp spec check`, complete requirement/SC evidence, and host review. Bytecode
cache isolation is verified by unit tests in `tests/engine/test_mutation_cache.py`
and by keeping the existing mutation, multi-file mutation, mutation-evidence,
runner, and non-Python runner tests green, plus the full test suite.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_mutation_cache.py::MutationCacheIsolationTest::test_stale_bytecode_does_not_leak_between_mutants`; `tests/engine/test_mutation_cache.py::MutationCacheIsolationTest::test_purge_removes_generated_bytecode_but_keeps_baseline`; `engine/mutation.py` |
| FR-002 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_mutation_cache.py::MutationCacheIsolationTest::test_no_bytecode_cache_is_written_or_left_between_mutants`; `tests/engine/test_mutation_cache.py::MutationCacheIsolationTest::test_frozen_suite_forwards_explicit_environment`; `tests/engine/test_runner.py::RunnerHardeningTest::test_environment_is_allowlisted`; `tests/engine/test_runner.py::RunnerHardeningTest::test_explicit_env_can_be_added`; `engine/frozen/runner.py` |
| FR-003 | unverified: docs-only governance feature with no frozen behavior contract; `tests/engine/test_mutation_cache.py::MutationCacheIsolationTest::test_stale_bytecode_does_not_leak_between_mutants`; `tests/engine/test_mutation_cache.py::MutationCacheIsolationTest::test_stale_bytecode_does_not_mask_a_later_mutant`; `tests/engine/test_mutation.py::MutationRunnerTest::test_kills_a_behavior_change`; `tests/engine/test_multi_file_mutations.py::MultiFileMutationTest::test_mutation_targets_imported_file_in_isolated_mirror` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `test_stale_bytecode_does_not_leak_between_mutants` runs a same-length helper mutation followed by a neutral mutation and asserts 1 killed / 1 survived (`helper-wrong` killed on `TR-0001`, `neutral-demo` surviving); `test_stale_bytecode_does_not_mask_a_later_mutant` runs a neutral same-size helper mutation before a behavior-changing same-size helper mutation, preventing both a stale-cache false kill and a stale-cache false survivor |
| SC-002 | `test_no_bytecode_cache_is_written_or_left_between_mutants` observes no cache files before or after each mutant; `test_purge_removes_generated_bytecode_but_keeps_baseline` removes generated nested `__pycache__` directories, `.pyc`, and `.pyo` files while preserving baseline bytecode, including baseline bytecode inside `__pycache__` |
| SC-003 | `tests/engine/test_mutation_cache.py`, `tests/engine/test_mutation.py`, `tests/engine/test_multi_file_mutations.py`, `tests/engine/test_mutation_evidence.py`, `tests/engine/test_runner.py`, and `tests/engine/test_nonpython_runner.py` all pass, and `python3 -m unittest discover -s tests -t .` passes |

## Commands

```bash
python3 -m cli spec check 010-mutation-cache-isolation
python3 -m cli spec trace 010-mutation-cache-isolation
python3 -m unittest tests.engine.test_mutation_cache tests.engine.test_mutation tests.engine.test_multi_file_mutations tests.engine.test_mutation_evidence tests.engine.test_runner tests.engine.test_nonpython_runner
python3 -m unittest discover -s tests -t .
python3 -m cli spec gate 010-mutation-cache-isolation --json
```

Expected: `spec check` exits 0 with 0 errors for `010-mutation-cache-isolation`,
`spec trace` shows full requirement coverage, the mutation, runner, and
non-Python runner tests pass, the full suite passes, and the docs-only gate
accepts the feature.
