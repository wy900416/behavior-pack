---
feature: 001-sdd-workflow
title: Spec-driven development workflow
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-05
updated: 2026-12-05
---
# Feature: Spec-driven development workflow

## Why

The repository protects behavior after the fact, but has no structured place to
record intent before implementation. Requirements live in prose docs and commit
messages; there is no mechanical answer to "which requirement does this task
serve, and where is its evidence?" A coding agent asked to build a feature has to
invent its own process, which is exactly the failure mode SDD exists to prevent.

This feature adds the missing front half: a constitution, a per-feature
specification / plan / task list / validation record, and a deterministic
validator that refuses to let a requirement, task, or success criterion go
untraced. The behavior pack remains the executable back half; the validation
record is the bridge between the two.

## Users

- **Maintainers** who need one place to read what a feature is for and how it is
  proven.
- **Coding agents** that need a stage-by-stage contract instead of an open-ended
  prompt.
- **Reviewers** who need a traceability matrix and an acceptance gate.
- **Adopters** who want the workflow without adopting the bundled seam.

## User stories

### US-001 — Start a project

As a maintainer, I want `sdd init` to create a constitution and a roadmap, so
that every later feature has a governing page and an ordered backlog.

### US-002 — Author a feature

As a maintainer, I want `sdd new` to scaffold one feature directory with stable
ids and a roadmap row, so that I can fill four focused artifacts instead of
inventing a structure.

### US-003 — Review traceability

As a reviewer, I want `sdd check` and `sdd trace` to prove that every
requirement has a story, a task, and validation evidence, so that I can reject an
incomplete feature mechanically.

### US-004 — Hand off to the behavior pack

As a maintainer, I want validation rows to name behavior ids and corpus traces
that are checked against the real pack, so that the SDD record cannot drift away
from the executable oracle.

### US-005 — Drive an agent through the stages

As a maintainer, I want `sdd prompt <stage>` to emit a self-contained prompt with
the constitution, the current artifacts, and the stage rules, so that any coding
agent can run the workflow without tool-specific slash commands.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `sdd init` creates `specs/constitution.md` and `specs/roadmap.md` with front matter, refuses to clobber without `--force`, and prints the next command. | must | US-001 |
| FR-002 | `sdd new` allocates the next three-digit feature number, scaffolds `spec.md`, `plan.md`, `tasks.md`, and `validation.md` from templates, and appends a roadmap row. | must | US-002 |
| FR-003 | `sdd check` validates front matter, required sections, duplicate ids, the status ladder, and unresolved placeholders at the stage that owns each artifact. | must | US-003 |
| FR-004 | `sdd check` enforces traceability: each requirement names a defined story; each task cites requirements; every requirement is covered by a task and a validation row; every criterion has evidence. | must | US-003 |
| FR-005 | `sdd check` verifies the plan's Constitution check table names every principle exactly once with `PASS`, `EXCEPTION`, or `N/A`; an exception carries evidence. | must | US-003 |
| FR-006 | With a behavior pack present, `sdd check` verifies that behavior ids used in validation exist in `pack/behaviors/*.yaml` and trace ids exist in `corpus/*.jsonl`. | must | US-004 |
| FR-007 | `sdd trace` prints a requirement-by-requirement matrix of story, tasks, behaviors, and traces, plus coverage and gaps. | must | US-003 |
| FR-008 | `sdd prompt <stage>` emits the constitution, the stage's input artifacts, stage instructions, hard rules, and the finish commands. | must | US-005 |
| FR-009 | `sdd next` reports the next stage and command for every unfinished feature. | should | US-005 |
| FR-010 | `sdd status <feature> <status>` updates the spec front matter and the roadmap row together, rejecting an unknown status. | should | US-002 |
| FR-011 | Every command uses exit codes `0` success, `1` violations, `2` unusable input, and `sdd check`/`sdd trace` support `--json`. | must | US-003 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | `python3 -m sdd check` on this repository reports 0 errors and 0 warnings for both accepted features. | command exit code and summary line |
| SC-002 | The SDD test module passes, and the full project suite stays green. | `python3 -m unittest discover -s tests -t .` |
| SC-003 | A fresh `init` → `new` → `check` cycle passes, and a deliberately broken artifact fails with an actionable message. | temp-directory tests in `tests/sdd/` |
| SC-004 | The `002-specd-seam` trace maps all 12 requirements to real behavior ids and corpus traces. | `python3 -m sdd trace 002-specd-seam` |
| SC-005 | A generated prompt contains the constitution, the current spec, the stage instructions, and the finish commands. | prompt unit test |

## Non-goals

- Slash commands or IDE integrations; the prompt emitter is the agent-agnostic
  interface.
- Calling a model from the CLI; the framework records and checks, it does not
  generate.
- Replacing the behavior pack or the engine; the SDD layer hands off to them.
- Generating application code from the spec.
- A GUI for authoring.

## Open questions

None. Later phases may add review checklists and a spec-diff view; neither is
required for this feature to be useful.
