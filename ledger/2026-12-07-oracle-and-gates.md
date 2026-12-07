# Self-contained oracle and status gates (2026-12-07)

Three review findings were reproduced and fixed: the frozen suite was not
self-contained, `accepted` was only a string, and `bp spec new` silently
double-prefixed a numbered title.

## 1. The suite now carries its inputs

`bp freeze` expands every trace's `state.paths` into files, copies them into the
suite, records `manifest.requires` with per-file sha256 values, and writes a
`.bp-root` marker. `engine.frozen run` defaults to the suite directory for a
self-contained suite; `load_suite` verifies every required file before running.

Evidence:

```text
$ python3 -m cli freeze --feature 002-specd-seam
froze specd.cli@6 at .../tests/frozen/specd.cli@6
requires: 17 entries (16 fixtures + .bp-root)

$ cp -r tests/frozen/specd.cli@6 /tmp/copy6
$ python3 -m engine.frozen run /tmp/copy6 --source legacy/specd/specd.py
suite specd.cli@6: 25/25 case(s) pass

$ rm /tmp/copy6/corpus/views/url-shortener.md
$ python3 -m engine.frozen run /tmp/copy6 --source legacy/specd/specd.py
error: /tmp/copy6: missing fixture: corpus/views/url-shortener.md   (exit 2)
```

The intentionally missing path `corpus/fixtures/nope` is not in `requires`; it
is covered by the `usage-error` trace and remains absent. `specd.cli@5` stays as
the historical pre-bundle suite; the current suite is `@6` (`CHG-6`, pack@6).

`bp check` uses the same wording for a missing declared input:
`missing fixture: '...'` (exit 2), so a missing fixture no longer looks like a
regression.

## 2. `accepted` is gated

`bp spec status <feature> accepted` runs `bp spec check` for that feature after
writing the new status. On errors it restores the previous spec/roadmap and
exits 2. `--force` keeps the move and prints the count. Backwards moves also
require `--force`.

Evidence from a fresh scaffold:

```text
$ bp spec status 001-demo accepted
bp spec: error: refusing accepted: 10 error(s); first: ... unresolved placeholder(s): TODO
$ grep status specs/001-demo/spec.md
status: draft

$ bp spec status 001-demo accepted --force
forced: accepted with 10 error(s)
001-demo: status -> accepted
```

The second command is the only way to get an accepted-with-errors feature, and
it is explicit in the output. `bp spec next` still filters accepted features;
the gate is what prevents an accidental one.

## 3. Numbered titles and the stripped `requirements`

```text
$ bp spec new 003-demo
bp spec: error: title must not start with a feature number; use e.g. 'demo', not '003-demo'
```

`requirements` is deliberately stripped from frozen pack snapshots. This is now
stated in `docs/WORKFLOW.md` and `MODEL.md`: a suite proves behavior, not FR
coverage; use `bp spec trace` and the live `behaviors.yaml` for the matrix.

## Verification

- full suite: 259 tests OK
- `bp check --feature 002-specd-seam` → 25 clean
- `engine.frozen run tests/frozen/specd.cli@6` → 25/25
- mutation on @6 → 9/9
- copied @6 → 25/25; missing fixture → exit 2 with `missing fixture`
- `bp spec status accepted` on a TODO scaffold → exit 2; `--force` → `forced: accepted with 10 error(s)`
- CI run [47819826295](https://github.com/wy900416/behavior-pack/actions/runs/47819826295): all six jobs (Ubuntu/Windows/macOS × Python 3.10/3.13) green
