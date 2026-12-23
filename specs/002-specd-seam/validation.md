---
feature: 002-specd-seam
updated: 2026-12-08
---
# Validation: specd CLI seam (worked example)

## Strategy

The behavior contract lives in this feature's `behaviors.yaml`; every behavior
names its requirements (`requirements: [FR-...]`) and its corpus examples
(`examples: [TR-...]`). The trace matrix derives the FR → BEH → TR link from
those two fields, so this file records **evidence only** and never repeats the
mapping.

The seam is a CLI, so the runner invokes `python3 legacy/specd/specd.py` with the
trace's argv from the repository root. State is a read-only fixture tree; the
clock is real but confined to one normalized JSON field.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | `bp check --feature 002-specd-seam` → clean check traces; frozen suite `@6` 25/25; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-002 | `bp check --feature 002-specd-seam` → block lines match on stderr, exit 1; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-003 | `bp check --feature 002-specd-seam` → exit 2 and `--allow-empty` exit 0; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-004 | `bp check --feature 002-specd-seam` → sha256 line exact; `TR-0025` proves the same digest over a reordered fixture; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-005 | `bp check --feature 002-specd-seam` → slf/card outputs exact; `CHG-2`/`CHG-3`/`CHG-4` audit clean; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-006 | `bp check --feature 002-specd-seam` → render output exact; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-007 | `bp check --feature 002-specd-seam` → ok/stale/tampered/unusable exit codes match; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-008 | `bp check --feature 002-specd-seam` → generated_at normalized, rows sorted; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-009 | `bp check --feature 002-specd-seam` → digest/2 header and records exact; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-010 | `bp check --feature 002-specd-seam` → unchanged/changed exit codes and field labels; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-011 | `bp check --feature 002-specd-seam` → risks ordering exact; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |
| FR-012 | `bp check --feature 002-specd-seam` → exit 2 and stderr exact; `tests/engine/test_check.py::CheckCommandTest::test_end_to_end_against_specd` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `bp check --feature 002-specd-seam` → `25 clean`, exit 0 |
| SC-002 | `python3 -m engine.frozen run tests/frozen/specd.cli@6 --source legacy/specd/specd.py` → `25/25 case(s) pass` |
| SC-003 | `ledger/2026-12-05-regen3/eval.json` → both implementations 24/24 at pack@4; `bp diff --suite tests/frozen/specd.cli@6 --impl a=... --impl b=...` → both 25/25, ambiguity 0.000 |
| SC-004 | `bp spec trace 002-specd-seam` → all 12 requirements complete with behavior + trace; 3/3 outcome classes covered. `bp reconcile --feature 002-specd-seam` → 25 traces, 0 errors, 0 warnings |

## Commands

```bash
bp spec check 002-specd-seam
bp spec trace 002-specd-seam
bp check --feature 002-specd-seam
bp reconcile --feature 002-specd-seam
bp freeze --feature 002-specd-seam --out tests/frozen/specd.cli@6
python3 -m engine.frozen run tests/frozen/specd.cli@6 \
  --source legacy/specd/specd.py
```

Expected: `bp spec check` 0 errors, `bp check` 25 clean, `bp reconcile` 0
errors, and the frozen suite 25/25 pass.
