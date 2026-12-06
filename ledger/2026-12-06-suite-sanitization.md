# 2026-12-06 — frozen-suite sanitization

## Why

A frozen suite is an oracle, not an implementation record. The checked-in
`boundary.json` snapshots still carried the pre-merge implementation provenance
(`source.repo`, `source.entry`) and an upstream invocation `entry`
(`python3 tools/specd.py`). New freezes now strip these, but the historical
snapshots were still readable.

## What changed

Removed from each checked-in `boundary.json`:

- top-level `source` (repository/commit/entry/python/deps)
- `faces.upstream[].entry` (implementation invocation)
- stale `tools/specd.py` path in the exclude prose (rewritten to "the CLI")

The implementation location now lives only in
`specs/002-specd-seam/runner.yaml`, which is never frozen.

`pack.json`, `cases.json`, and `corpus.jsonl` were not changed. The boundary
change affects the manifest hash of `boundary.json` and therefore `suite_hash`.

## Hash migration

| suite | old suite_hash | new suite_hash |
|---|---|---|
| `specd.cli@1` | `be122394f2722e30977daa7fb592b1d146657bf065e881fa84215ddfd212d82a` | `fe6258a6a62ac6920ddb352b4ebf260b603c1c956a576d633fd301b75b0a8b68` |
| `specd.cli@2` | `bf3d603e6008922ef164886da8c04df78256ba4431d30bfa279cca9933f9b907` | `66f95fb4c6566fe9ed3e8fb72b71af5d8fa93a4a749978729dba5396ba9ea910` |
| `specd.cli@3` | `b4905bd382edf104c4c223ed07a8c84b232cd26e99cffd88946962c9e082925f` | `ed3395564a212ba2eef2505f0c13a227281739fa6cb25940ef00d5b8fe7fe729` |
| `specd.cli@4` | `ba5ae4c760156b2104dab179ce01abbffb1cd16dfd8fc8ef3e165383cffd5589` | `1de979e346ef2c2439a5bc9e8473d4061a8e8ca1da794ac9af1b74f017be083a` |

The hashes recorded in `ledger/*/eval.json` are historical: those experiments
ran against the pre-sanitization snapshots. The current checked-in suites load,
run, and audit with the new hashes; behavior and cases are unchanged.

## Verification

```bash
python3 -m engine.frozen run tests/frozen/specd.cli@4 --source legacy/specd/specd.py
python3 -m engine.frozen audit tests/frozen/specd.cli@3 tests/frozen/specd.cli@4 \
  --change changes/CHG-4.yaml
```
