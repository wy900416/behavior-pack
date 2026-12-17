---
feature: 010-mutation-cache-isolation
updated: 2026-12-17
---
# Tasks: Isolate Python bytecode caches between mutation runs

## Tasks

- [x] T001 Add generated-bytecode purging with baseline preservation, run unconditionally after each mutant for every runner, to the mutation runner (`engine/mutation.py`) (FR-001, FR-003)
- [x] T002 Snapshot baseline bytecode and disable bytecode writing for Python mutation runs (gated by `is_python_runner`) via the child environment (`engine/mutation.py`) (FR-001, FR-002)
- [x] T003 Accept an explicit child-environment override in `run_suite` and forward it to `run_cli` (`engine/frozen/runner.py`) (FR-002)
- [x] T004 Add forward stale-bytecode, reverse stale-bytecode, no-cache-left, purge/baseline, and environment-forwarding tests (`tests/engine/test_mutation_cache.py`) (FR-001, FR-002, FR-003)
- [x] T005 Verify existing mutation, multi-file mutation, mutation-evidence, runner, and non-Python runner tests stay green (`tests/engine/test_mutation.py`, `tests/engine/test_multi_file_mutations.py`, `tests/engine/test_mutation_evidence.py`, `tests/engine/test_runner.py`, `tests/engine/test_nonpython_runner.py`) (FR-003)
- [x] T006 Document bytecode cache isolation in the roadmap, root backlog, workflow, and README (`specs/roadmap.md`, `docs/WORKFLOW.md`, `README.md`) (FR-001, FR-002, FR-003)
