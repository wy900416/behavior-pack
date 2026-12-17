---
feature: 010-mutation-cache-isolation
spec: spec.md
updated: 2026-12-17
---
# Plan: Isolate Python bytecode caches between mutation runs

## Summary

Keep the B-080 isolated-mirror mutation runner and make Python bytecode state
per-mutant:

- snapshot the `.pyc`/`.pyo` files that were copied from the project before the
  first mutant (baseline bytecode);
- restore each mutated target, then purge generated `__pycache__` directories
  and generated `.pyc`/`.pyo` files from the mirror for every mutation run,
  regardless of runner, while preserving baseline bytecode;
- for Python runners, also pass `PYTHONDONTWRITEBYTECODE=1` as an explicit child
  environment override so mutants do not write new bytecode;
- accept an explicit `env` override on `engine.frozen.run_suite` and forward it
  to `engine.runner.run_cli`, leaving the default allowlist untouched for all
  other commands.

This is a docs-only governance feature verified by unit tests.

## Technical context

- Engine: `engine/mutation.py` (`_purge_python_cache`, baseline bytecode
  snapshot, `PYTHONDONTWRITEBYTECODE` child env, restore-then-purge in the
  per-mutant `finally` block), `engine/frozen/runner.py` (`run_suite(...,
  env=)` forwarded to `engine.runner.run_cli`).
- Scope of the isolation: the mirror purge runs unconditionally in the
  per-mutant `finally` for every runner; only the `PYTHONDONTWRITEBYTECODE=1`
  child-environment override is gated by `engine.runner.is_python_runner`.
- `engine.runner.is_python_runner` is a heuristic (`.py` source plus an
  interpreter prefix whose basename is `py` or starts with `python`). Wrappers or
  direct execution can therefore skip the bytecode-writing env override while
  still receiving the mirror purge.
- `engine.runner.build_env` applies the existing allowlist and overlays the
  explicit override; `run_cli` already accepted `env` from B-053.
- Tests: `tests/engine/test_mutation_cache.py`, plus the existing
  `tests/engine/test_mutation.py`, `tests/engine/test_multi_file_mutations.py`,
  `tests/engine/test_mutation_evidence.py`, `tests/engine/test_runner.py`, and
  `tests/engine/test_nonpython_runner.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Mutation definitions, frozen suites, and the mirror-copy model remain versioned assets; only execution hygiene changes. |
| P2 | PASS | The isolated mirror and bytecode purge stay inside the declared project root; no new store or external path is introduced. |
| P3 | PASS | Behavior comparison stays exact; the change removes stale cache reuse rather than relaxing comparisons. |
| P4 | PASS | Mutants still run against the frozen oracle in the isolated mirror; the oracle is unchanged. |
| P5 | PASS | Killing a mutant remains a classified result; the fix prevents a stale cache from misclassifying a neutral mutation as killed or a behavior-changing mutation as survived. |
| P6 | PASS | N/A: ambiguity semantics are unchanged. |
| P7 | PASS | Cache isolation is covered by unit tests and recorded in the feature's mutation evidence path. |
| P8 | PASS | The source checkout is never modified, baseline project bytecode is preserved, and no frozen suite or contract is edited. |

## Decisions

- **Purge per mutant after restore, in `finally`, for every runner.** A single
  purge before or after the whole run would leave stale bytecode available to
  the next mutant; putting it in `finally` also cleans up after a runner error.
  The purge is filesystem cleanup inside the mirror, so it applies regardless of
  runner. Alternative: clearing and re-copying the mirror for every mutant —
  correct but wasteful, since B-080 already copies the tree once.
- **Disable bytecode writing via `PYTHONDONTWRITEBYTECODE=1` for Python runners
  only.** This is the portable Python mechanism and avoids relying on timestamp
  bumping. The override is gated by the `is_python_runner` heuristic, so wrappers
  or direct execution may skip it and rely on the mirror purge; non-Python child
  environments are unchanged. Alternative: touching or padding mutated files to
  force a cache miss — rejected because mutation text must stay exact and
  same-length mutants can still collide.
- **Preserve baseline `.pyc`/`.pyo` files copied from the project.** A project
  may vendor a compiled module, including bytecode inside `__pycache__`;
  deleting it would break unrelated behavior. Generated nested `__pycache__`
  directories, `.pyc`, and `.pyo` files are removed. Alternative: purge every
  `.pyc`/`.pyo` unconditionally — rejected because it changes the implementation
  under test.
- **Forward an explicit `env` override through `run_suite` instead of widening
  `ENV_ALLOWLIST`.** Other commands must retain the existing default allowlist;
  the override is scoped to mutation calls, and `run_cli` already accepts
  `env`. Alternative: add `PYTHONDONTWRITEBYTECODE` to `ENV_ALLOWLIST` or read
  it from the caller's environment — rejected because it changes unrelated runs
  and lets caller state leak into the child.

What would change the plan: a future non-Python runner that generates its own
cache artifacts would need an equivalent runner-specific purge hook, and a
feature that depends on bytecode reuse would need a per-mutant cache directory
instead of disabling writes.
