---
feature: 009-multi-file-mutations
spec: spec.md
updated: 2026-12-16
---
# Plan: Multi-file mutation targets with isolated implementation mirrors

## Summary

Refactor `run_mutations` around a temporary implementation mirror:

- validate `source` and every mutation `file` against an explicit project root;
- copy the project tree once per call, excluding non-implementation artifacts;
- apply each mutation to its declared copied file, run the frozen suite from the
  mirrored entrypoint, and restore the file before the next mutant;
- thread `project_root` through `bp metrics --mutants`, evidence
  `mutation-check`, and the standalone mutation CLI.

This is a docs-only governance feature verified by unit/CLI tests.

## Technical context

- Engine: `engine/mutation.py` (`run_mutations(..., project_root=)`).
- Callers: `cli/bp.py` (`bp metrics --mutants`), `engine/evidence.py`
  (`_mutation_check`), `engine/mutation.py` CLI (`--project-root`).
- Tests: `tests/engine/test_multi_file_mutations.py`,
  `tests/engine/test_mutation.py`, `tests/engine/test_mutation_evidence.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Mutation definitions and implementation trees remain versioned assets. |
| P2 | PASS | Mutation targets are bounded to the declared project root. |
| P3 | PASS | Behavior comparison remains exact; only mutation execution isolation changes. |
| P4 | PASS | Mutants run against the frozen oracle in an isolated mirror. |
| P5 | PASS | Escaping/missing targets fail explicitly rather than matching wrong files. |
| P6 | PASS | N/A: ambiguity semantics are unchanged. |
| P7 | PASS | Multi-file behavior is covered by tests and remains recorded in evidence. |
| P8 | PASS | Source checkout is never modified; mutation evidence still binds exact inputs. |
