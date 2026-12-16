---
feature: 009-multi-file-mutations
title: Multi-file mutation targets with isolated implementation mirrors
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-16
updated: 2026-12-16
---
# Feature: Multi-file mutation targets with isolated implementation mirrors

## Why

`Mutation` records a target `file`, but the runner only read and mutated the
single entrypoint `source`. A mutation targeting an imported module either
failed the occurrence check or silently changed the wrong file, and executing a
temporary mutant from a different directory broke relative imports. Mutation
evidence was therefore only meaningful for single-file implementations.

This feature applies each mutation to its declared file inside an isolated copy
of the implementation tree, preserving relative imports and never changing the
checkout.

## Users

- **Maintainers of multi-module CLI implementations** who need mutations in
  imported files to execute correctly.
- **Reviewers** who need mutation targets validated and contained within the
  project.
- **CI/evidence users** who need `bp metrics --mutants` and advisory mutation
  evidence to use the same project-root semantics.

## User stories

### US-001 — Target imported modules

As a maintainer, I want a mutation's `file` field to select the file that is
actually modified, so imported modules can be mutated.

### US-002 — Preserve imports in an isolated mirror

As a maintainer, I want each mutation run to use an isolated project mirror so
relative imports continue to resolve and the checkout stays untouched.

### US-003 — Keep mutation paths safe and consistent

As an auditor, I want absolute/escaping/missing targets and sources outside the
project root rejected, and I want CLI, metrics, and evidence to pass the same
project/execution roots and interpreter.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | Every mutation `file` is resolved relative to the project root; absolute paths, `..` escapes, and missing target files are `MutationError`s, and the entrypoint source must also be inside the project root. | must | US-003 |
| FR-002 | Mutation execution copies the project tree once per run into a temporary isolated mirror (excluding VCS/cache/frozen-suite/evidence/acceptance data), applies each mutation to its declared file there, runs the frozen suite from the mirrored entrypoint, and restores the target after each mutant. | must | US-001 |
| FR-003 | `bp metrics --mutants`, evidence mutation-check, and the `engine.mutation` CLI pass compatible project-root, suite-execution-root, and interpreter settings; the standalone CLI exposes `--project-root`. | must | US-003 |
| FR-004 | Killed/survived results, failing trace IDs, advisory review semantics, and evidence binding remain unchanged; no mutation modifies the source checkout. | must | US-002 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | A mutation targeting an imported helper module is killed and reports the failing trace while the original helper remains unchanged. | `tests/engine/test_multi_file_mutations.py` |
| SC-002 | `bp metrics --mutants` runs multi-file mutations with the project root and preserves the score. | `tests/engine/test_multi_file_mutations.py` |
| SC-003 | Missing/escaping mutation targets and out-of-root entrypoints are rejected, while existing single-file mutation tests stay green. | `tests/engine/test_multi_file_mutations.py` and `tests/engine/test_mutation.py` |

## Non-goals

- Mutating binary files or non-UTF-8 sources.
- Copying ignored dependency trees (`.venv`, `node_modules`) into the mirror.
- Changing the advisory mutation evidence contract from B-079.
- Providing cross-language AST-aware mutation generation.

## Open questions

None.
