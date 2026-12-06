# pack@2 — isolated regeneration rerun (B-023, second round)

> 2026-12-04. Repeats the pack@1 experiment (`../README.md`) against `pack specd/cli@2`,
> which added the three formats that round exposed (`changes/CHG-2.yaml`).
> Question: does the held-out set rise from 0/3?

## 1. Protocol (unchanged from round 1, so the numbers are comparable)

| item | value |
|---|---|
| seam | specd CLI, boundary `specd@1`, pack `specd/cli@2` |
| training | 20 of 23 traces; held out `TR-0011`, `TR-0016`, `TR-0020` |
| each implementer got | `prompt.md`, `boundary.yaml` (no `source`/`entry`), `pack.yaml` (examples filtered to training), `corpus.jsonl` (20), `corpus/fixtures|views|baselines`, `training-suite/` (20 cases), `engine/` copy |
| isolation | instruction-based, not a sandbox; no old implementation, no repo path, no held-out expected output |
| self-check | `python3 -m engine.frozen run training-suite --source impl.py --root .` |
| evaluation | full `tests/frozen/specd.cli@2` (23 cases), then pairwise ambiguity |

`build_kit.py` rebuilds the kits (`--out /tmp/bp-regen-v2`, one dir per implementer).
Use `--suite tests/frozen/specd.cli@2` for this round; omit `--suite` for the live
contract, or use `--suite tests/frozen/specd.cli@4` for the round-3 kit (21
training / 3 held-out).
`evaluate.py` scores whatever `impl-*.py` files sit here against suite v2 and writes `eval.json`.

Two notes on kit fidelity, both learned the hard way:

- The kit root needs a `.git`. The seam labels `source=` relative to the nearest `.git`;
  without one it falls back to the nearest `specs/` inside the fixture and every label drifts
  (`specs/system/url-shortener.slf` instead of `corpus/fixtures/...`). The reference implementation
  scores 20/20 on the training suite only after `git init`.
- Kit text is scrubbed of `tools/specd.py`, `legacy/specd`, and the held-out trace ids;
  `build_kit.py` fails with exit 3 if any of them survives.

## 2. Results

| impl | training 20 | held-out 3 | full 23 |
|---|---|---|---|
| A (`impl-a.py`, 1025 lines) | 20/20 | **3/3** | **23/23** |
| B (`../2026-12-05-external-b/impl-b.py`, 982 lines) | 20/20 | **2/3** | **22/23** |

Round 1 for comparison: A 20/23, B 20/23, held-out 0/3 on both, ambiguity 0.167.

**Held-out: 0/6 → 5/6.** `BEH-SPECD-005` (card) and `BEH-SPECD-007` (bad-marker error text) are now
reproduced byte-for-byte by both implementers; `TR-0020` is still split.

**Ambiguity: 0.167 → 0.083** (1 divergent case / 1 divergent behavior / 12 declared behaviors).
The single divergence is `TR-0020` (`BEH-SPECD-010`, digest `--baseline` diff lines):

```
A: ~ req REQ-URL-SHORTENER-002  title: "Resolve a short link" -> "Resolve a short code"
B: ~ req REQ-URL-SHORTENER-002  t: "Resolve a short link" -> "Resolve a short code"
```

`CHG-2` fixed two of the three formats it targeted and left this one open: the label table in
`BEH-SPECD-010` lists `p,s,g,w,th,q,alt,rev,non_goals` but not `title`, and `th` being the
abbreviation for `then` reads as evidence that `t` is taken. A fell back to the field name and
happened to match the expected output; B took the inference. Both readings are legitimate under
the pack — the expected output is not derivable from it.

That is the whole point of the metric: A's 23/23 alone would have hidden this.

## 3. What is still unspecified (candidates for pack@3)

Confirmed by divergence (one of the two got it right only by luck):

- **`title` has no label** in the `BEH-SPECD-010` diff table, and it is the field that actually
  changes in `url-shortener-changed.digest`. Highest priority: it is the failing held-out case.
  **Fixed in pack@3** (`CHG-3`).

Reported by A and/or B but not exercised by any trace — evidence is one-sided, so they are
worth one trace each rather than a blanket rewrite:

- `<summary>` in `+ <type> <id>  <summary>` is undefined per record type;
- `goal`'s `maps` is "comma-separated"; real output is `,` with no space, `, ` is a legal reading;
  **fixed in pack@3** (`CHG-3`, now pinned by `TR-0024`).
- `--risks`: the no-match line (`no high-risk or unconfirmed assumptions` vs an invented one), the
  bracket form, and the risk-column padding for `medium`/`low`;
- `check --root` semantics (does it change the target or only the printed path);
- what produces `warning(s)` at all — every trace has `0 warning(s)`, so both implementers skip it;
- `source=` repo-root resolution: both implementations ignore `.git` and still match, because
  cwd and repo root coincide in all 20 traces.

Do not fix these by transcribing one implementer's guesses (`B-023` §5.3): the honest move is one
held-out trace per ambiguity, then re-measure.

## 4. Kit placement (operational)

The kits must live on a durable path. The first attempt built them under `/tmp/bp-regen-v2`;
the implementer's sandbox had an empty `/tmp`, so B saw none of the inputs and B-023 round 2
stalled once. The working location was a durable path under the external session workspace
(`<external-workdir>/regen-kits/{a,b}`, built with `build_kit.py --out ...`), and the kit root
still needs `git init`.


## 5. pack@3 sanity check (2026-12-05)

`CHG-3` names `title` in the label table and adds the multi-map card trace `TR-0024` (now training
data for any pack@3 run). The two pack@2 implementations predate it:

| impl | v2 (23 cases) | v3 (24 cases) | v3 failures |
|---|---|---|---|
| A | 23/23 | 23/24 | `TR-0024`: maps printed as `, `; empty `non-goals` printed as `| non-goals: ` |
| B | 22/23 | 22/24 | `TR-0020` (`t:`); `TR-0024` (maps kept as `;`, so the canonical hash differs too) |

This is **not** a pack@3 round: both implementations were built from pack@2, and `TR-0024` is
training data in pack@3. It shows that the separator now has an executable example, and it exposes
one new candidate: the pack does not say to omit the `non-goals` segment when the list is empty.

```bash
python3 evaluate.py --suite tests/frozen/specd.cli@3 --out eval-v3.json \
  --impl a=impl-a.py --impl b=../2026-12-05-external-b/impl-b.py
```
