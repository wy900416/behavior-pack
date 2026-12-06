# 2026-12-05 — round 3: pack@4, 21 training / 3 held-out

- system: specd CLI, boundary `specd@1`, pack `specd/cli@4`
- full suite: `tests/frozen/specd.cli@4`, 24 cases, suite_hash `ba5ae4c7…`
  (2026-12-06 sanitization: current hash is in `ledger/2026-12-06-suite-sanitization.md`; the recorded hash is the pre-sanitization snapshot.)
- training: 21 of 24 — all except `TR-0011` (ctx card), `TR-0016` (bad marker), `TR-0020` (digest diff)
- held out: those three
- training suite: 21 cases, suite_hash `99ddcd2c…`
- kits: boundary sanitized (no `source`, no upstream `entry`, neutral env labels), pack examples
  filtered to 21, corpus 21, `corpus/fixtures|views|baselines`, training suite, `engine/` copy,
  and a fresh empty `.git` at the kit root
- isolation: instruction-based, not a sandbox. The kit contains no old implementation and no repo
  path. It does contain the held-out *inputs* (`views/bad-marker.md`,
  `baselines/url-shortener-changed.digest`, and the card fixture), so an implementer can probe
  those shapes; the held-out expected outputs are not present.

## Results

| impl | training 21 | held-out 3 | full 24 |
|---|---|---|---|
| A (`impl-a.py`, 1093 lines) | 21/21 | **3/3** | **24/24** |
| B (`impl-b.py`, 1078 lines) | 21/21 | **3/3** | **24/24** |

Ambiguity: **0 divergent cases / 0 behaviors / 12 declared = 0.000**.

Both implementations had 21/21 on their training suite before evaluation. Search of both files found
no trace ids, no `training-suite`/`corpus.jsonl` reads, no subprocess/shell-out, and no old
implementation references; they only read the files the CLI is supposed to read.

## Round comparison

| round | pack | training | A | B | held-out | ambiguity |
|---|---|---|---|---|---|---|
| 1 | `specd/cli@1` | 20 | 20/23 | 20/23 | 0/6 | 0.167 |
| 2 | `specd/cli@2` | 20 | 23/23 | 22/23 | 5/6 | 0.083 |
| 3 | `specd/cli@4` | 21 | **24/24** | **24/24** | **6/6** | **0.000** |

Round 3 used pack@4, which added the empty-`non-goals` rule on top of pack@3 (`title` label +
multi-map `TR-0024`). `TR-0024` is training data in this round, so the maps separator has an
executable example as well as a written rule.

## Files

| file | sha256 |
|---|---|
| `impl-a.py` | `9ea0330330932807ddde0394c8b51cfb82587793a2162d435ff4247fe931559b` |
| `impl-b.py` | `2eccfeae327652d390d6a0d8a1a7b5cc7d55e85f7c6a4fdfa5b59eda9f35c6f6` |
| `eval.json` | `8f0957e20a6405bb01eb44b09568e0cf10f1dc7d4a2c2513181f673399c7e18d` |

Reproduce:

```bash
cd ledger/2026-12-05-regen3
python3 evaluate.py

# rebuild the isolated kits from the @4 snapshot
python3 ../2026-12-04-regen/pack2/build_kit.py --out /tmp/bp-regen3 \
  --suite tests/frozen/specd.cli@4
```

## Caveats

- N=2, same provider/model. This is not a cross-model experiment.
- Only 3 held-out cases; 6/6 is a point estimate.
- Held-out inputs were discoverable in the kit; both implementers explicitly probed them. Expected
  outputs were absent, but a stricter blind round should remove those fixtures.
- Isolation is instruction-based; no filesystem sandbox.
- The implementations are evidence, not production code.
