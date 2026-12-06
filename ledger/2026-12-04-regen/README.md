# 2026-12-04 — isolated regeneration run (B-023)

- system: specd CLI, boundary `specd@1`, pack `specd/cli@1`
- full suite: `tests/frozen/specd.cli@1`, 23 cases, suite_hash `be122394…`
  (2026-12-06 sanitization: current hash is in `ledger/2026-12-06-suite-sanitization.md`; the recorded hash is the pre-sanitization snapshot.)
- training suite: 20 cases, suite_hash `2c49a2b4…`
- held out: `TR-0011` (ctx --format card), `TR-0016` (render --check bad marker), `TR-0020` (digest changed baseline)
- agents: two isolated subagents, same provider/model (only one is configured), each in its own directory
  `/tmp/bp-regen/{a,b}` with a sanitized copy of boundary/pack/corpus/fixtures and an `engine/` copy
- isolation: instruction-based, not a sandbox. The inputs had `source`, upstream `entry`, and the
  `tools/specd.py` mention removed; neither directory contained the old implementation. One agent
  inferred the held-out ids from unused fixtures, but did not see their expected outputs.

## Files

| file | sha256 |
|---|---|
| `impl-a.py` (914 lines) | `3385e7eb11f83519d6f7a016a0a76257b0230c658164a3c05025e591739b4d3f` |
| `impl-b.py` (830 lines) | `6b8091763329924770b649903b553a1cd60c48a1c4c57688e84e3ccc2d631a7e` |
| `eval.json` | `5c741672b8764501525bcb769abd0166becafab45f01a9c4343455130bac590a` |

`evaluate.py` reproduces the results against the checked-in frozen suite:

```bash
cd ledger/2026-12-04-regen
python3 evaluate.py
```

## Results

| impl | training (20) | held-out (3) | full (23) |
|---|---|---|---|
| A | 20/20 | 0/3 | 20/23 |
| B | 20/20 | 0/3 | 20/23 |

Ambiguity: 2 divergent cases / 2 behaviors / 12 declared behaviors = **0.167**.
Divergences: `TR-0011` (BEH-SPECD-005), `TR-0016` (BEH-SPECD-007).
`TR-0020` is wrong in both implementations **in the same way**, so it does not count as ambiguity.

The implementations are evidence only, not production code.
