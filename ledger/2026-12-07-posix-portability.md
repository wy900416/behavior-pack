# Cross-OS portability (2026-12-07)

The framework previously had no cross-OS evidence: CI ran only on Ubuntu, and
three concrete assumptions made a Windows checkout unsafe.

## What was wrong

1. **Frozen bytes depended on the host.** `engine/frozen/generator.py` used
   `Path.write_text` without `newline="\n"`, so a Windows freeze wrote CRLF.
   The manifest hashes those bytes, so a suite frozen on Windows would not match
   the same suite frozen on Linux. There was also no `.gitattributes`, so a
   Windows checkout could convert the checked-in `tests/frozen/**` files to CRLF
   and break `sha256`/`suite_hash` validation.
2. **Child output was decoded with the host locale.** The runner set
   `PYTHONIOENCODING=utf-8` for the child but let the parent decode with
   `text=True` only; on Windows that can be cp1252.
3. **The example seam rendered host paths.** `legacy/specd/specd.py` used
   `str(Path(...))` in diagnostics, producing `corpus\fixtures\...` on Windows
   while the corpus expects `corpus/fixtures/...`. Several `check` and
   `render --check` traces would have failed for the wrong reason.

## What changed

- `.gitattributes`: text files are LF in the checkout and in Git; frozen and
  corpus snapshots are pinned to LF.
- `engine/frozen/generator.py`, reports, prompts, and ledger writers use
  `newline="\n"`; a freeze is byte-identical on every OS.
- `engine/runner.py` sets `PYTHONUTF8=1` and decodes child output as UTF-8.
- `legacy/specd/specd.py` has one local portability patch: a `posix()` helper
  renders path-bearing diagnostics with `/`. On POSIX every output is
  byte-identical to before; on Windows the corpus stays valid.
- `.github/workflows/checks.yml` runs the gates on Ubuntu, Windows, and macOS,
  Python 3.10 and 3.13, and asserts (a) no CRLF in `tests/frozen/**` and
  (b) a fresh freeze reproduces the checked-in `@6` suite hash.

## Evidence

On Linux, after the patch:

- `bp check --feature 002-specd-seam` → 25 clean, exit 0
- frozen `@6` → 25/25
- mutation → 9/9, score 1.0
- full suite → 249 tests OK
- fresh freeze → the same `suite_hash` as `tests/frozen/specd.cli@6`

Windows/macOS are now external evidence. The pre-bundle run
[47815772858](https://github.com/wy900416/behavior-pack/actions/runs/47815772858)
passed all six jobs; the self-contained `@6` run
[47819826295](https://github.com/wy900416/behavior-pack/actions/runs/47819826295)
also passed all six, including the "no CRLF" and "freeze is byte-identical"
assertions.

## Upstream patch

`specs/002-specd-seam/runner.yaml` records the patch and the local file hash
`f38275823220461b2d6fb48f3f2c38de984f514889644bcf9334c1bd3fadf059`. The frozen
suite remains the oracle; the corpus and behavior pack were not changed by this patch.
