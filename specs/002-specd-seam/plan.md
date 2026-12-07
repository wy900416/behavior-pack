---
feature: 002-specd-seam
spec: spec.md
updated: 2026-12-04
---
# Plan: specd CLI seam (worked example)

## Summary

Treat the vendored `specd.py` as the implementation under test and describe its
observable CLI behavior as a behavior pack. Record one complete input tuple per
trace (argv, fixture tree, environment, expected exit code / stdout / stderr),
then verify the implementation through the engine. Freeze the accepted pack so a
regenerated implementation is judged by an oracle it did not produce.

The seam is a read-only CLI: no network, no downstream service, and no writable
store. The only clock read is `datetime.now(timezone.utc)` in `index`, which is
confined to one normalized field with a reason and an owner.

## Technical context

- Implementation: `legacy/specd/specd.py` (stdlib only, pinned upstream commit
  `e90eb13c3b805d94813d390aa2e46aa432de2242`, plus the POSIX-path diagnostics
  patch recorded in `runner.yaml`).
- Shared boundary: `specs/systems/specd.boundary.yaml` (`specd@1`).
- Feature behavior contract: `specs/002-specd-seam/behaviors.yaml`
  (`specd/cli@6`), with `requirements: [FR-...]` linking each behavior to the
  spec. There is no separate FR → BEH mapping table.
- Corpus: `specs/002-specd-seam/corpus.jsonl` — 25 traces across 12 behaviors.
  Shared fixture inputs remain under `corpus/fixtures/` so the trace argv and
  expected outputs stay stable.
- State: `read-only` fixture trees under `corpus/fixtures/`; the tool writes
  nothing. The feature owns the traces; the fixture tree is shared state.
- Comparators: `exit_code` exact, `stdout` normalized for one JSON field
  (`generated_at`), `stderr` exact.
- Frozen suites: `tests/frozen/specd.cli@1` … `@6`; the current suite is
  `@6` (25 cases). Suites are immutable snapshots and stay in `tests/frozen/`.
- Runner metadata: `runner.yaml` holds the source path and upstream commit. It is
  not part of the behavior contract and is stripped from frozen snapshots.
- Runner: `python3 <source> <argv>` with the repository root as cwd.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Behavior is in `specs/002-specd-seam/behaviors.yaml`; the CLI is replaceable and regenerated. |
| P2 | PASS | Boundary declares faces, outcomes, read-only state, environment, comparators, and six signed exclusions. |
| P3 | PASS | One normalization (`generated_at`) with rule, reason, owner, and a declared debt; everything else exact. |
| P4 | PASS | Tests are generated from the pack into `tests/frozen/specd.cli@6`; the generator does not read the implementation. |
| P5 | PASS | `engine.check`/`engine.frozen audit` classify every difference; `CHG-1` … `CHG-4` are recorded. |
| P6 | PASS | Round 3 measured two independent implementations at ambiguity 0.000 (`ledger/2026-12-05-regen3/`). |
| P7 | PASS | All 12 requirements map to behavior ids and traces in `validation.md`. |
| P8 | PASS | Pack versions 1–4 are kept; suites 1–4 are kept; known deviation `KD-001` is recorded and dated. |

## Decisions

1. **Pin the implementation by commit and sha256.** The example is evidence, not
   a moving dependency. The boundary's `source` block records the same commit.
2. **Normalize exactly one field.** `generated_at` is read from the wall clock
   outside the input tuple. The comparator masks that value only, leaving keys,
   order, and every other byte exact. The debt (clock injection) is recorded.
3. **Record the tracebacks as a known deviation.** The uncaught traceback on a
   missing file embeds environment paths; freezing it would be a flaky oracle.
   `KD-001` keeps the behavior explicit and reviewable rather than silently
   excluded.
4. **Freeze per pack version.** Each behavior change (`ctx --format card`,
   bad-marker wording, digest diff, title label, empty non-goals) produced a new
   suite; old suites stay for audit.
5. **Keep the traceback exclusion narrow.** Only the traceback shape is excluded;
   exit code 2 for a missing path stays covered by FR-012.
6. **Merge the contract into the feature.** Behaviors, corpus, and evidence live
   in `specs/002-specd-seam/`. The boundary is shared under `specs/systems/`.
   `validation.md` carries evidence only; the FR → BEH → TR link is derived from
   `requirements` and `examples`, so there is one source of truth.
