---
feature: 001-sdd-workflow
updated: 2026-12-05
---
# Tasks: Spec-driven development workflow

> One task at a time, in order. Every task cites the requirements it advances
> and the file it touches. Mark `[x]` only after the task is verified.

## Tasks

- [x] T001 Parse front matter, sections, and pipe tables into a deterministic model (`sdd/model.py`) (FR-003, FR-011)
- [x] T002 Write the constitution, roadmap, spec, plan, tasks, and validation templates (`sdd/templates/`) (FR-001, FR-002)
- [x] T003 Implement `init`, `new`, and `status` with roadmap synchronisation (`sdd/scaffold.py`) (FR-001, FR-002, FR-010)
- [x] T004 Validate the constitution, roadmap, and spec structure, ids, and stage-scoped placeholders (`sdd/check.py`) (FR-003)
- [x] T005 Validate requirement/story/criteria traceability in the spec (`sdd/check.py`) (FR-003, FR-004)
- [x] T006 Validate the Constitution check table and the task/validation coverage rules (`sdd/check.py`) (FR-004, FR-005)
- [x] T007 Cross-check behavior ids and corpus traces against the pack (`sdd/check.py`) (FR-006)
- [x] T008 Build the requirement → story/task/behavior/trace matrix (`sdd/trace.py`) (FR-007)
- [x] T009 Emit stage prompts and the next-stage report (`sdd/prompt.py`, `sdd/cli.py`) (FR-008, FR-009)
- [x] T010 Wire the CLI, exit codes, JSON output, and `./cli/sdd` launcher (`sdd/cli.py`, `cli/sdd`) (FR-011)
- [x] T011 Add the SDD test suite (`tests/sdd/test_scaffold.py`, `tests/sdd/test_check.py`, `tests/sdd/test_trace.py`, `tests/sdd/test_prompt.py`, `tests/sdd/test_cli.py`) (FR-003, FR-004, FR-006, FR-008, FR-011)
- [x] T012 Self-host this feature's artifacts and document the workflow (`specs/001-sdd-workflow/`, `docs/SDD.md`, `AGENTS.md`) (FR-001, FR-007)
