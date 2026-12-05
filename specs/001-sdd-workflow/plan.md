---
feature: 001-sdd-workflow
spec: spec.md
updated: 2026-12-05
---
# Plan: Spec-driven development workflow

## Summary

Add an `sdd/` package that scaffolds and validates Markdown artifacts under
`specs/`. The artifacts are deliberately boring: YAML front matter, level-2
sections, and pipe tables. That keeps the parser small, keeps diffs readable in
review, and lets a coding agent fill them without proprietary tooling. A thin
CLI wraps the package; a `cli/sdd` launcher matches the existing `cli/bp`
convention.

The validator is split from the scaffolder: scaffolding writes, checking judges.
`check` is deterministic and offline; it reads the behavior pack only to confirm
that cited behavior ids and trace ids exist.

## Technical context

- Python 3.10+, standard library plus PyYAML (already required by the engine).
- New package `sdd/` (`model.py`, `check.py`, `trace.py`, `scaffold.py`,
  `prompt.py`, `cli.py`, `templates/`).
- Artifacts under `specs/`; tests under `tests/sdd/`; launcher `cli/sdd`.
- No network, no model calls, no writes outside the requested root.
- The behavior pack is optional. A feature that does not touch executable
  behavior records `n/a` for behavior and trace, with evidence.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | The feature records intent in `specs/001-sdd-workflow/`; implementation is replaceable. |
| P2 | PASS | Nothing here weakens the boundary; the pack validator stays the owner-signed contract. |
| P3 | PASS | No comparator changes; `sdd check` adds no relaxation to the engine. |
| P4 | PASS | Validation rows are authored from the spec, not from the implementation. |
| P5 | PASS | No engine diff; the feature adds a front-end only. |
| P6 | PASS | The ambiguity workflow is untouched; `002-specd-seam` still cites the measured runs. |
| P7 | PASS | This feature's own requirements map to tasks and validation rows (self-hosted gate). |
| P8 | PASS | Status transitions and roadmap rows are updated together; no silent drift. |

## Decisions

1. **Markdown tables, not a DSL.** Traceability has to survive hand-editing by
   humans and agents. Pipe tables are readable, diff-friendly, and parse without
   a grammar. The cost is a smaller set of shapes; the templates fix them.
2. **A status ladder in `spec.md`.** One source of the feature's stage avoids
   four artifacts disagreeing. `sdd status` keeps the roadmap in sync.
3. **Stage-scoped placeholder checks.** A `draft` may contain TODOs; a
   `specified` feature may still have a planned-only placeholder in `plan.md`. Each
   artifact is judged at the stage that owns it, not globally.
4. **`n/a` is explicit.** A documentation or CI feature still needs evidence, but
   pretending it has a behavior id would be worse. The validator distinguishes
   "not applicable" from "forgotten".
5. **Prompts instead of slash commands.** Spec Kit's commands are tied to an
   agent integration. Emitting one self-contained prompt keeps the workflow
   usable from any terminal or agent.
6. **Warnings do not fail by default.** The checks distinguish a missing path in
   a task (warning) from an untraced requirement (error). `--strict` promotes
   warnings for CI that wants the stronger gate.

## Risks

- The artifact format may become too rigid for unusual features. Mitigation: the
  required shapes are small, and `validation.md` accepts `n/a` with evidence.
- Agents may treat the prompt as the only source and skip reading the repo.
  Mitigation: the prompt names exact paths and finish commands.
