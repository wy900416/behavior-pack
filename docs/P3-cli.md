# P3 — `bp` CLI

> 2026-12-05. A thin shell over the P1/P2 engine. Run `./cli/bp <command>` or
> `python3 -m cli <command>`. Behavior commands take `--root` (default: the current directory), so one checkout can verify another project; `bp spec` keeps its own `--root`.

## 1. `bp check`

```bash
./cli/bp check                      # JSON report
./cli/bp check --format markdown
./cli/bp check --actuals actuals.jsonl
./cli/bp check --change changes/CHG-5.yaml
./cli/bp check --trace TR-0021
./cli/bp check --behavior BEH-SPECD-011 --behavior BEH-SPECD-012 --limit 2
```

Runs boundary/pack validation, the corpus loader, the implementation (or recorded actuals), the
comparators, and the five-class report. Exit codes: `0` clean or accepted-scope diffs only, `1`
regression or an unaccepted `declared change`, `2` unusable input. `--allow-proposed` previews a
proposed scope without blocking; `--today` pins the known-deviation expiry review date.

`--trace ID`, `--behavior ID`, and `--limit N` are repeatable/preview filters for fast inner-loop
runs. Trace and behavior values are ORed within each filter and ANDed with each other; `--limit`
keeps the first N matches. Complete contract validation still runs before filtering, and the JSON
report includes `selection: {selected, total}`. The frozen runner accepts the same flags:

```bash
python3 -m engine.frozen run tests/frozen/specd.cli@6 \
  --source legacy/specd/specd.py --trace TR-0021
```

## 2. `bp reconcile`

```bash
./cli/bp reconcile --feature 002-specd-seam
./cli/bp reconcile --boundary specs/systems/specd.boundary.yaml \
  --pack specs/002-specd-seam/behaviors.yaml \
  --corpus specs/002-specd-seam/corpus.jsonl \
  --source legacy/specd/specd.py --root .
```

Compares declared commands, outcome classes, behaviors, and stores with the
implementation's argparse choices and the corpus. This catches a declared
command that `bp check` cannot see when no trace exercises it. Exit `1` on
inconsistency, `0` when reconciled.

## 3. `bp diff`

```bash
./cli/bp diff --impl a=legacy/specd/specd.py --impl b=/tmp/impl-b.py
./cli/bp diff --suite tests/frozen/specd.cli@6 --format markdown \
  --impl a=... --impl b=...
```

Pairwise comparison of two or more implementations on a frozen suite. Prints divergence cases and the
ambiguity rate. Exit `1` when there is at least one divergence.

## 4. `bp regen`

```bash
./cli/bp regen > prompt.md
```

Emits the pack-only regeneration prompt (no old implementation path). Hand it to an isolated
implementer, then use `bp diff` or `engine.frozen run` to evaluate.

## 5. `bp accept`

```bash
./cli/bp accept --old tests/frozen/specd.cli@5 --new tests/frozen/specd.cli@6 \
  --change changes/CHG-6.yaml --dry-run
```

Audits the old → new suite change against an accepted `changes/<id>.yaml`. On success writes an
evidence record under `ledger/` (or `--ledger PATH`). It does **not** rewrite suites or corpus; it
records that the change was accepted after a clean audit. A `proposed` change is rejected. Before
the audit, pack versions are checked across the old suite, new suite, and `change.pack`; a mismatch
reports the expected suite directory so the `version`/freeze/change edits can be done together.

## 6. `bp metrics`

```bash
./cli/bp metrics --runs 3
./cli/bp metrics --impl a=... --impl b=...
./cli/bp metrics --report report.json
./cli/bp metrics --human-minutes ledger/human-minutes.jsonl
./cli/bp metrics --mutants mutations/specd.yaml --source legacy/specd/specd.py
```

| metric | input | meaning |
|---|---|---|
| flaky | `--runs N` | cases whose pass/fail changes across N runs |
| ambiguity | `--impl` ×2+ | pairwise divergence / declared behaviors |
| diff noise | `--report` | non-regression diffs / all diffs (proxy for false positives; see GOAL) |
| human minutes | `--human-minutes` | median/total from a JSONL change ledger |
| mutation score | `--mutants` | killed / total declarative mutants |

`human-minutes.jsonl` rows: `{"change": "CHG-4", "minutes": 5}`.

## 7. Tests

- `tests/cli/test_bp.py`: check, reconcile, diff, regen, accept, freeze, spec passthrough, and root portability.
- `tests/cli/test_metrics.py`: 8 tests (flaky, diff noise, human minutes, mutation, CLI wiring).
- `tests/engine/test_mutation.py`: 5 tests (load, kill, neutral survivor, bad count, duplicate ids).
- Full suite: `python3 -m unittest discover -s tests -t .` (run it; the count grows with the
  review-hardening tests).

## 8. Limits

- The built-in runner executes Python CLIs; other protocols need a runner.
- `accept` is evidence-only: no automatic corpus/suite rewrite.
- Mutation definitions target the canonical implementation path; a different implementation needs its own mutation file. A survivor is an oracle gap or an equivalent mutation that the file must document.
