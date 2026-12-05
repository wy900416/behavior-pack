---
feature: 002-specd-seam
updated: 2026-12-05
---
# Validation: specd CLI seam (worked example)

## Strategy

The behavior pack is the oracle. Every requirement names a behavior id and the
corpus traces that execute it; the traces are replayed by `engine.check` and the
frozen suite. Success criteria are verified by the engine, the frozen runner, and
the recorded regeneration experiment.

The seam is a CLI, so the runner invokes `python3 legacy/specd/specd.py` with the
trace's argv from the repository root. State is a read-only fixture tree; the
clock is real but confined to one normalized JSON field.

## Behavior mapping

| Requirement | Behavior | Trace | Evidence |
|---|---|---|---|
| FR-001 | BEH-SPECD-001 | TR-0001, TR-0002 | `python3 -m engine.check` → both clean; frozen suite `@4` cases pass |
| FR-002 | BEH-SPECD-002 | TR-0003, TR-0004, TR-0005 | `python3 -m engine.check` → block lines match on stderr, exit 1 |
| FR-003 | BEH-SPECD-003 | TR-0006, TR-0007 | `python3 -m engine.check` → exit 2 and `--allow-empty` exit 0 |
| FR-004 | BEH-SPECD-004 | TR-0008 | `python3 -m engine.check` → sha256 line exact |
| FR-005 | BEH-SPECD-005 | TR-0009, TR-0010, TR-0011, TR-0024 | `python3 -m engine.check` → slf and card outputs exact; `CHG-2`/`CHG-3`/`CHG-4` audit clean |
| FR-006 | BEH-SPECD-006 | TR-0012 | `python3 -m engine.check` → render output exact |
| FR-007 | BEH-SPECD-007 | TR-0013, TR-0014, TR-0015, TR-0016 | `python3 -m engine.check` → ok/stale/tampered/unusable exit codes match |
| FR-008 | BEH-SPECD-008 | TR-0017 | `python3 -m engine.check` → generated_at normalized, rows sorted |
| FR-009 | BEH-SPECD-009 | TR-0018 | `python3 -m engine.check` → digest/2 header and records exact |
| FR-010 | BEH-SPECD-010 | TR-0019, TR-0020 | `python3 -m engine.check` → unchanged/changed exit codes and field labels |
| FR-011 | BEH-SPECD-011 | TR-0021 | `python3 -m engine.check` → risks ordering exact |
| FR-012 | BEH-SPECD-012 | TR-0022, TR-0023 | `python3 -m engine.check` → exit 2 and stderr exact |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `python3 -m engine.check pack/systems/specd.boundary.yaml pack/behaviors/specd.pack.yaml corpus/specd.cli.jsonl --source legacy/specd/specd.py` → `24 clean`, exit 0 |
| SC-002 | `python3 -m engine.frozen run tests/frozen/specd.cli@4 --source legacy/specd/specd.py` → `suite specd.cli@4: 24/24 case(s) pass` |
| SC-003 | `ledger/2026-12-05-regen3/eval.json` → both implementations 24/24, ambiguity 0.000; `./cli/bp diff --impl a=... --impl b=...` exits 0 |
| SC-004 | `python3 -m engine.reconcile ...` reports 3/3 outcome classes covered; `python3 -m sdd trace 002-specd-seam` → 12/12 requirements complete |

## Commands

```bash
python3 -m engine.check \
  pack/systems/specd.boundary.yaml \
  pack/behaviors/specd.pack.yaml \
  corpus/specd.cli.jsonl \
  --source legacy/specd/specd.py

python3 -m engine.frozen run tests/frozen/specd.cli@4 \
  --source legacy/specd/specd.py

python3 -m sdd trace 002-specd-seam
```

Expected: exit 0 for all three; the check reports 24 clean and the frozen suite
reports 24/24 pass.
