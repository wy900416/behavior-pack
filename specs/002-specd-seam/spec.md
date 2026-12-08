---
feature: 002-specd-seam
title: specd CLI seam (worked example)
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-04
updated: 2026-12-08
---
# Feature: specd CLI seam (worked example)

## Why

The framework is only credible if it is applied to a real seam. `specd` is a
small spec-store CLI that predates this repository: it validates SLF records,
renders Markdown views, hashes specs, indexes a store, and diffs digests. Its
behavior is small enough to describe completely and old enough that "do not
change what consumers depend on" is a real constraint.

This feature is the SDD record of that seam. It is deliberately a worked example:
it shows how a specification, its tasks, and its validation rows land in the
behavior pack, the corpus, and the frozen suites that the engine already checks.
It is not a plan to rebuild `specd`; the implementation under test is vendored at
a pinned commit plus one recorded portability patch (POSIX-style paths in
diagnostics; no change on POSIX).

## Users

- **Maintainers** who need a complete, accepted example of the workflow.
- **Regenerating agents** who receive the pack without the implementation and
  must reproduce the CLI's observable behavior.
- **Reviewers** who need to see which requirement a behavior protects and which
  corpus traces prove it.

## User stories

### US-001 — Validate a spec store

As a maintainer, I want `check` to accept a clean root and block a broken one, so
that a spec store cannot pass silently.

### US-002 — Inspect one spec

As a reviewer, I want `hash`, `ctx`, and `render` to show a spec's canonical
content and its saved views, so that I can audit a spec without reading raw SLF.

### US-003 — Summarize a store

As a maintainer, I want `index` to emit one machine-readable row per spec, so
that another tool can inventory a store.

### US-004 — Compare spec stores

As a reviewer, I want `digest` and `digest --baseline` to produce and compare a
canonical manifest, so that I can see exactly which records changed.

### US-005 — Fail safely on bad usage

As a consumer, I want bad arguments and bad paths to exit 2 with an error on
stderr, so that a script can distinguish a usage error from a blocked store.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `check DIR` on a clean root exits 0 and prints a summary with zero blocks. | must | US-001 |
| FR-002 | `check` blocks invalid records, duplicate spec ids, and orphan spec files with one `block:` line per violation, exiting 1 while still printing the summary. | must | US-001 |
| FR-003 | `check` on an empty root exits 2 unless `--allow-empty` is given, in which case it exits 0 with a note. | must | US-001 |
| FR-004 | `hash FILE` prints one sha256 line over the canonical records, excluding `hash` records, independent of record order. | must | US-002 |
| FR-005 | `ctx FILE` prints the `specd-view` provenance line and selected records; `--format card` prints one stable card line per record and omits the non-goals segment when the list is empty. | must | US-002 |
| FR-006 | `render FILE` prints a Markdown view whose first line is the `specd-view` provenance marker. | must | US-002 |
| FR-007 | `render --check` returns 0 for a current view, 1 for a stale or tampered view, and 2 for an unusable marker or missing source. | must | US-002 |
| FR-008 | `index DIR` prints a `generated_at` JSON line followed by one sorted JSON row per spec. | must | US-003 |
| FR-009 | `digest` prints a `digest/2` header and one canonical record line per record, sorted. | must | US-004 |
| FR-010 | `digest --baseline` prints `unchanged:` and exits 0 when equal; otherwise exits 1 and reports per-field changes plus added and removed records. | must | US-004 |
| FR-011 | `digest --risks` lists high-risk and agent-confirmed assumptions, or a no-match line. | must | US-004 |
| FR-012 | An invalid flag combination or a non-existent path exits 2 with an error on stderr for every command. | must | US-005 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | All 25 corpus traces reproduce exactly under the declared comparators. | `python3 -m engine.check` exits 0 with `25 clean` |
| SC-002 | The frozen suite at `tests/frozen/specd.cli@6` passes 25/25 against the pinned implementation. | `python3 -m engine.frozen run tests/frozen/specd.cli@6 --source legacy/specd/specd.py` |
| SC-003 | Two independently written implementations agree on all 25 cases (ambiguity 0.000), including the reordered-record hash trace `TR-0025`. | `ledger/2026-12-05-regen3/eval.json` (24 cases at pack@4) and `bp diff --suite tests/frozen/specd.cli@6 --impl a=... --impl b=...` (25 cases at pack@6) |
| SC-004 | Every behavior has at least one corpus trace, every declared outcome class (success, blocked, usage-error) is covered, and every declared command is present in the implementation. | `bp spec trace 002-specd-seam` (12/12 complete) and `bp reconcile --feature 002-specd-seam` (0 errors) |

## Non-goals

- Changing `specd` behavior; the vendored implementation is pinned by commit and
  a recorded path-rendering patch, and the frozen suite is the oracle.
- Rewriting `specd` in the framework.
- Performance, throughput, or latency contracts.
- Uncaught tracebacks on missing files: this is a recorded known deviation
  (`KD-001`), not part of the equivalence claim.
- Importing `specd.py` as a module or calling internal functions.
- Argparse `--help` wording, which follows the Python version.

## Open questions

None. The remaining risk is the upstream license, tracked outside this feature.
