# Known deviations

Old behavior that is deliberately preserved or deliberately not protected. Every entry needs an
owner and a review point; an entry is not a license to ignore the behavior forever.

## KD-001 — missing input file raises an uncaught traceback

- **Observed**: 2026-12-04, specd @ `e90eb13`, boundary `specd@1`
- **Repro**:

  ```bash
  python3 ../specd/tools/specd.py hash corpus/fixtures/nope.slf
  # exit 1; stderr: Traceback ... FileNotFoundError: ... 'corpus/fixtures/nope.slf'
  ```

  Same for `ctx` and `render` (both call `load()`), and for `digest` on a missing file.
  `check` and `render --check` handle missing paths cleanly with exit 2.

- **Why it is a deviation**: the traceback embeds absolute paths and interpreter line numbers.
  An exact corpus entry would be machine- and patch-version-specific, so the behavior is excluded
  from `corpus/specd.cli.jsonl`.
- **Risk accepted**: a regenerated implementation that returns a clean error is *not* flagged as a
  diff; conversely, the current crash is not treated as a defect to fix in this seam.
- **Owner**: yukun-wang
- **Review**: before P1 comparator work (B-011) or any production claim; decide whether to add
  fault-shaped inputs to the corpus.
