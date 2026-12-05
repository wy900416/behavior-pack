# behavior-pack

**Behavior is the asset. Code is a build artifact.**

behavior-pack is a framework for **behavior-driven regeneration**. You declare a
system's boundary and behaviors, freeze real traces as an executable suite, and
then verify independently written implementations against it. A regenerated
implementation is accepted only if it reproduces the frozen behavior; every
difference must be classified before it can land.

It is not a code generator and not a spec language. It is the loop that makes
regeneration safe and the evidence that "nothing changed" is true.

## Why

- Prose specs drift, and an agent can satisfy their letter without preserving the
  behavior users depend on.
- Tests written from an implementation tend to confirm that implementation, not
  the system's contract.
- Legacy behavior lives in traces, contracts, and edge cases that were never
  written down.
- Regeneration is only useful if there is an oracle that is independent of the
  code being regenerated.

behavior-pack makes the behavior pack that oracle, and turns every disagreement
into a concrete question about the pack.

## The loop

```text
boundary + behavior pack + corpus
                │
          validate / reconcile
                │
           freeze a suite  ──────────────┐
                │                        │
     run an implementation               │
                │                        │
            compare  ◄───────────────────┘
                │
   classify: clean / declared change / regression / ambiguity / known deviation
```

## Core concepts

| Concept | What it is |
|---|---|
| **Boundary** | What enters the system, what consumers observe, which stores exist, and which faces are explicitly unprotected. |
| **Behavior pack** | Stable behavior ids with given/when/then, invariants, comparators, and executable examples. |
| **Corpus** | Recorded or constructed traces: one complete input tuple and its expected observation. |
| **Comparator** | How one observable is compared: exact by default; normalized or invariant only with a reason and an owner. |
| **Frozen suite** | A content-addressed snapshot of a pack, its corpus, and the selected cases, signed in under `tests/frozen/`. |
| **Change scope** | A declared set of behaviors allowed to differ. Anything outside it is a regression. |
| **Known deviation** | An old behavior explicitly kept, with an owner and a review date. |
| **Ambiguity** | A case where two independent implementations disagree. It is a pack question, not a verdict about who is right. |

## Quickstart

Requirements: Python 3.10+ and PyYAML.

```bash
git clone https://github.com/wy900416/behavior-pack.git
cd behavior-pack
python3 -m pip install -r requirements.txt

# 1. Validate the declarations.
python3 -m engine.validate \
  pack/systems/specd.boundary.yaml \
  pack/behaviors/specd.pack.yaml

# 2. Run the implementation against the corpus.
python3 -m engine.check \
  pack/systems/specd.boundary.yaml \
  pack/behaviors/specd.pack.yaml \
  corpus/specd.cli.jsonl \
  --source legacy/specd/specd.py

# 3. Run the frozen suite.
python3 -m engine.frozen run tests/frozen/specd.cli@1 \
  --source legacy/specd/specd.py

# 4. Run the framework's own tests.
python3 -m unittest discover -s tests -t .
```

Expected: `24 clean`, `24/24 case(s) pass`, and `135 tests ... OK`.

`engine.check` exits `0` when there is no regression, `1` on a regression, and
`2` when the declarations, corpus, or observations are unusable.

## Use it on your system

1. **Pick one seam.** Low blast radius, one to three known consumers, no real
   PII, and small enough to describe in a day.
2. **Declare the boundary** in `pack/systems/<system>.boundary.yaml`: upstream
   operations, user observables, downstream calls, outcome classes, stores,
   environment, comparators, and explicit exclusions.
3. **Write the behavior pack** in `pack/behaviors/<system>.pack.yaml`: stable
   behavior ids, given/when/then, invariants, and examples.
4. **Record at least 20 traces** in `corpus/<system>.jsonl`, covering every
   declared outcome class, not just the happy path.
5. **Declare comparators.** Default to exact. Any normalization needs a rule, a
   reason, and an owner; any clock-derived value needs an explicit declaration.
6. **Validate and run** with `engine.validate`, `engine.reconcile`, and
   `engine.check`.
7. **Freeze** the accepted behavior as a suite under `tests/frozen/`.
8. **Change safely.** A suite change needs a `changes/<id>.yaml` scope and passes
   `engine.frozen audit`. Removing a case or weakening a comparator is blocked.
9. **Measure ambiguity.** Give a fresh agent/model only the pack, corpus, and
   regeneration prompt; run `engine.regenerate` over the implementations.

The full walkthrough, file formats, and command reference are in
**[docs/GUIDE.md](docs/GUIDE.md)**.

## What is in the box

| Path | Role |
|---|---|
| `engine/corpus/` | Load and validate corpus traces against boundary and pack. |
| `engine/compare/` | Comparator registry: exact, normalized, invariant, membership, distributional, sequence. |
| `engine/classify/` | Diff report and five-class classification with change scopes. |
| `engine/validate.py` | Mechanical boundary/pack validation. |
| `engine/reconcile.py` | Declared commands/outcomes/behaviors/stores vs. the implementation and corpus. |
| `engine/frozen/` | Generate, load, run, and audit content-addressed frozen suites. |
| `engine/regenerate/` | Pairwise ambiguity measurement and a pack-only regeneration prompt. |
| `engine/known.py` | Known-deviation ledger and expiry review. |
| `engine/check.py` | One command over boundary + pack + corpus. |

## Repository layout

```text
pack/systems/       boundary declarations
pack/behaviors/     behavior packs
corpus/             traces + fixtures
tests/frozen/       frozen suites
tests/engine/       framework tests
changes/            change scopes
ledger/             evidence, known deviations, experiments
legacy/specd/       vendored implementation used by the bundled example
engine/             the framework
docs/               guide + design notes + reports
```

## Status

- **P0 (data model)** passed: one seam, 12 behaviors, 24 traces, 24/24 replay.
- **P1 (minimal engine)** passed: one command produces a machine-readable diff
  and distinguishes clean from regression.
- **P2 (tests, freeze, audit)** passed: frozen suite, change audit, known
  deviations, ambiguity measurement, and the three acceptance scenarios
  (refactor, increment, declared behavior change).
- **Pack v2** closes the three format gaps found by the regeneration experiment
  (`ctx --format card`, `render --check` bad-marker wording, `digest --baseline`
  diff); suite v2 is checked in and `CHG-2` audits clean.
- **Pack v3** pins the `title` label and adds a multi-map card trace (`TR-0024`)
  to pin the maps separator; suite v3 has 24 cases and `CHG-3` audits clean.
- **Pack v4** omits the `non-goals` segment when the card list is empty; suite v4
  has 24 cases and `CHG-4` audits clean.
- **Round 3 (pack@4, 21 training / 3 held-out)** passed: A and B both
  **24/24**, held-out **3/3 each**, ambiguity **0.000**.
- **P3 CLI** available: `./cli/bp check|diff|regen|accept|metrics`. Metrics cover
  flaky, ambiguity, diff noise, and human minutes; mutation score is still pending.

The bundled example is a small CLI under [`legacy/specd`](legacy/specd/README.md).
It is a test seam, not a framework dependency: delete it and the engine still
works.

## Design notes

The long-form rationale and data model live in [`GOAL.md`](GOAL.md) and
[`MODEL.md`](MODEL.md). [`TODO.md`](TODO.md) tracks the backlog and the
done-when criteria.

## Limitations

- Regeneration is performed by an external agent or model; this repository
  provides the contract, the freeze, and the verification, not the generator.
- The built-in runner executes Python CLIs. Other protocols need a runner; the
  comparison and classification layers are protocol-agnostic.
- "Equivalent" means "equal under the declared comparators", not "correct".
  Known deviations are explicit, not fixed.
- The framework protects declared faces. Undeclared behavior is an accepted risk
  signed by the boundary owner.
