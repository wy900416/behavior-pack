---
feature: 001-sdd-workflow
updated: 2026-12-05
---
# Validation: Spec-driven development workflow

## Strategy

Three layers, cheapest first:

1. **Unit tests** for parsing, scaffolding, and each validator rule, using
   temporary roots so no real workspace is mutated.
2. **CLI tests** for exit codes, JSON shape, prompts, and status transitions.
3. **Self-hosting** — this feature's own artifacts must pass `sdd check`, and the
   bundled seam's feature must trace into the real behavior pack. A framework
   that cannot describe itself is not evidence.

No executable behavior is declared for this feature; it changes the authoring
toolchain, not the runtime seam. Behavior and trace are therefore `n/a`, with the
test command as evidence.

## Behavior mapping

| Requirement | Behavior | Trace | Evidence |
|---|---|---|---|
| FR-001 | n/a | n/a | `tests/sdd/test_scaffold.py::InitTest` — init creates both files, refuses overwrite |
| FR-002 | n/a | n/a | `tests/sdd/test_scaffold.py::NewTest` — next number, four artifacts, roadmap row |
| FR-003 | n/a | n/a | `tests/sdd/test_check.py::StructureTest` — sections, ids, status, placeholders |
| FR-004 | n/a | n/a | `tests/sdd/test_check.py::TraceabilityTest` — story/task/validation/criterion coverage |
| FR-005 | n/a | n/a | `tests/sdd/test_check.py::ConstitutionCheckTest` — missing, unknown, exception-without-evidence |
| FR-006 | n/a | n/a | `tests/sdd/test_check.py::PackBridgeTest` — unknown behavior and trace rejected |
| FR-007 | n/a | n/a | `tests/sdd/test_trace.py::TraceTest` — matrix, coverage, gaps |
| FR-008 | n/a | n/a | `tests/sdd/test_prompt.py::PromptTest` — constitution, artifacts, rules, finish commands |
| FR-009 | n/a | n/a | `tests/sdd/test_cli.py::NextCliTest` — one line per unfinished feature |
| FR-010 | n/a | n/a | `tests/sdd/test_scaffold.py::StatusTest` — spec and roadmap move together |
| FR-011 | n/a | n/a | `tests/sdd/test_cli.py::CheckCliTest` — 0/1/2 and `--json` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `python3 -m sdd check` → `summary: 2 feature(s), 0 error(s), 0 warning(s)` |
| SC-002 | `python3 -m unittest discover -s tests -t .` → all tests pass |
| SC-003 | `tests/sdd/test_scaffold.py` and `tests/sdd/test_check.py` use temp roots; broken fixtures assert a non-zero exit and a named error |
| SC-004 | `python3 -m sdd trace 002-specd-seam` → 12/12 requirements complete, 12 behaviors and 24 traces linked |
| SC-005 | `tests/sdd/test_prompt.py` asserts the constitution, the spec body, `## Stage`, and each finish command are present |

## Commands

```bash
python3 -m sdd check
python3 -m sdd trace
python3 -m unittest discover -s tests -t .
python3 -m sdd prompt plan 001-sdd-workflow
```

Expected: exit 0 for the first three; the prompt command prints a prompt and
exits 0. `sdd check` exits 1 for any error and 2 for an unusable root.
