# P3 — `bp` CLI

> 2026-12-05. A thin shell over the P1/P2 engine. Run `./cli/bp <command>` or
> `python3 -m cli <command>`. Defaults point at the bundled specd seam; pass paths for another seam.

## 1. `bp check`

```bash
./cli/bp check                      # JSON report
./cli/bp check --format markdown
./cli/bp check --actuals actuals.jsonl
./cli/bp check --change changes/CHG-4.yaml
```

Runs boundary/pack validation, the corpus loader, the implementation (or recorded actuals), the
comparators, and the five-class report. Exit codes: `0` no regression, `1` regression, `2` unusable
input.

## 2. `bp diff`

```bash
./cli/bp diff --impl a=legacy/specd/specd.py --impl b=/tmp/impl-b.py
./cli/bp diff --suite tests/frozen/specd.cli@4 --format markdown \
  --impl a=... --impl b=...
```

Pairwise comparison of two or more implementations on a frozen suite. Prints divergence cases and the
ambiguity rate. Exit `1` when there is at least one divergence.

## 3. `bp regen`

```bash
./cli/bp regen > prompt.md
```

Emits the pack-only regeneration prompt (no old implementation path). Hand it to an isolated
implementer, then use `bp diff` or `engine.frozen run` to evaluate.

## 4. `bp accept`

```bash
./cli/bp accept --old tests/frozen/specd.cli@3 --new tests/frozen/specd.cli@4 \
  --change changes/CHG-4.yaml --dry-run
```

Audits the old → new suite change against an accepted `changes/<id>.yaml`. On success writes an
evidence record under `ledger/` (or `--ledger PATH`). It does **not** rewrite suites or corpus; it
records that the change was accepted after a clean audit. A `proposed` change is rejected.

## 5. `bp metrics`

```bash
./cli/bp metrics --runs 3
./cli/bp metrics --impl a=... --impl b=...
./cli/bp metrics --report report.json
./cli/bp metrics --human-minutes ledger/human-minutes.jsonl
```

| metric | input | meaning |
|---|---|---|
| flaky | `--runs N` | cases whose pass/fail changes across N runs |
| ambiguity | `--impl` ×2+ | pairwise divergence / declared behaviors |
| diff noise | `--report` | non-regression diffs / all diffs |
| human minutes | `--human-minutes` | median/total from a JSONL change ledger |
| mutation score | — | **not implemented** (needs a mutation runner) |

`human-minutes.jsonl` rows: `{"change": "CHG-4", "minutes": 5}`.

## 6. Tests

- `tests/cli/test_bp.py`: 11 tests (check, diff, regen, accept, freeze, spec passthrough).
- `tests/cli/test_metrics.py`: 7 tests (flaky, diff noise, human minutes, CLI wiring).
- Full suite: `python3 -m unittest discover -s tests -t .` (150 tests at P3;
  221 with the merged SDD suite).

## 7. Limits

- The built-in runner executes Python CLIs; other protocols need a runner.
- `accept` is evidence-only: no automatic corpus/suite rewrite.
- Mutation score is the remaining B-031 metric.
