# behavior-pack

**Behavior is the asset. Code is a build artifact.**

behavior-pack is a framework for **behavior-driven regeneration**. You declare a
system's boundary and behaviors, freeze real traces as an executable suite, and
then verify independently written implementations against it. A regenerated
implementation is accepted only if it reproduces the frozen behavior; every
difference must be classified before it can land.

It is not a code generator and not a spec language. It is the loop that makes
regeneration safe and the evidence that "nothing changed" is true.

The repository is two layers that fit together:

- **SDD (front)** — a constitution, a per-feature specification, a plan, tasks,
  and a validation record that traces every requirement to a behavior and a
  corpus trace. Author, review, and hand off with `python3 -m sdd`.
- **behavior pack (back)** — the executable oracle: boundary, pack, corpus,
  frozen suites, diff classification, and regeneration experiments.

A spec without an oracle drifts; an oracle without a spec cannot say what is out
of scope. `validation.md` is the hinge between them.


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

## Spec-driven development (SDD)

Behavior is the asset, but intent comes first. The `sdd` layer gives every
feature a constitution, a specification, a plan, a task list, and a validation
record — and a deterministic validator that refuses to let a requirement go
untraced. It is inspired by [GitHub Spec Kit](https://github.com/github/spec-kit)
and the [DeepLearning.AI SDD course](https://github.com/https-deeplearning-ai/sc-spec-driven-development-files),
with one addition: validation rows must resolve to real behavior ids and corpus
traces in this repository's pack.

```text
specs/constitution.md             mission, principles, quality gates
specs/roadmap.md                  phase | feature | status
specs/001-sdd-workflow/
  spec.md                         why / users / US / FR / SC / non-goals
  plan.md                         approach + Constitution check table
  tasks.md                        T001.. each cites FR + file path
  validation.md                   FR -> BEH -> TR -> evidence; SC -> evidence
```

```bash
# this repository is already initialized; validate it:
python3 -m sdd check                             # 0 clean, 1 violation, 2 unusable
python3 -m sdd trace                             # requirement -> behavior matrix
python3 -m sdd next                              # the next stage for each feature

# in another project (the checkout is the tool):
python3 -m sdd init --root /path/to/project
python3 -m sdd new "My feature" --owner me --root /path/to/project
python3 -m sdd prompt plan <feature-id> --root /path/to/project
```

Statuses move `draft → specified → planned → tasked → implemented → accepted`
with `python3 -m sdd status <feature> <stage>`; checks become stricter at each
stage. `sdd check` verifies cited `BEH-*` ids against `pack/behaviors/*.yaml` and
`TR-*` ids against `corpus/*.jsonl`, but it does not run the engine — freezing,
diffing, and change scopes stay with behavior-pack. The full walkthrough is in
**[docs/SDD.md](docs/SDD.md)**; agent rules live in [`AGENTS.md`](AGENTS.md).

This repository self-hosts the workflow: [`specs/001-sdd-workflow`](specs/001-sdd-workflow/spec.md)
describes the SDD layer itself, and [`specs/002-specd-seam`](specs/002-specd-seam/spec.md)
maps the bundled CLI's 12 behaviors to all 24 corpus traces.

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

# 0. Check the SDD artifacts and traceability.
python3 -m sdd check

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
python3 -m engine.frozen run tests/frozen/specd.cli@4 \
  --source legacy/specd/specd.py

# 4. Run the framework's own tests.
python3 -m unittest discover -s tests -t .
```

Expected: `summary: 2 feature(s), 0 error(s), 0 warning(s)`, a report with
24 clean cases, `24/24 case(s) pass`, and `210 tests ... OK`.

`engine.check` exits `0` when there is no regression, `1` on a regression, and
`2` when the declarations, corpus, or observations are unusable.

## Use it on your system

1. **Write the feature record.** `python3 -m sdd new "..."`, fill `spec.md`
   (stories, requirements, criteria), then `plan.md`, `tasks.md`, and
   `validation.md`. `sdd check` keeps them honest at every stage.
2. **Pick one seam.** Low blast radius, one to three known consumers, no real
   PII, and small enough to describe in a day.
3. **Declare the boundary** in `pack/systems/<system>.boundary.yaml`: upstream
   operations, user observables, downstream calls, outcome classes, stores,
   environment, comparators, and explicit exclusions.
4. **Write the behavior pack** in `pack/behaviors/<system>.pack.yaml`: stable
   behavior ids, given/when/then, invariants, and examples.
5. **Record at least 20 traces** in `corpus/<system>.jsonl`, covering every
   declared outcome class, not just the happy path.
6. **Declare comparators.** Default to exact. Any normalization needs a rule, a
   reason, and an owner; any clock-derived value needs an explicit declaration.
7. **Validate and run** with `engine.validate`, `engine.reconcile`, and
   `engine.check`.
8. **Freeze** the accepted behavior as a suite under `tests/frozen/`.
9. **Change safely.** A suite change needs a `changes/<id>.yaml` scope and passes
   `engine.frozen audit`. Removing a case or weakening a comparator is blocked.
10. **Measure ambiguity.** Give a fresh agent/model only the pack, corpus, and
    regeneration prompt; run `engine.regenerate` over the implementations.
11. **Accept the feature.** Map each `FR-` to a real `BEH-` id and `TR-` trace in
    `validation.md`, run `sdd check` and the engine gate, then
    `sdd status <feature> accepted`.

The full walkthroughs are in **[docs/SDD.md](docs/SDD.md)** (front half) and
**[docs/GUIDE.md](docs/GUIDE.md)** (behavior pack).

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
| `sdd/` | SDD scaffolder, validator, trace matrix, and agent prompt emitter. |
| `specs/` | Constitution, roadmap, and per-feature specification records. |

## Repository layout

```text
specs/              constitution, roadmap, per-feature SDD records
sdd/                SDD scaffolder, validator, trace matrix, prompts
pack/systems/       boundary declarations
pack/behaviors/     behavior packs
corpus/             traces + fixtures
tests/frozen/       frozen suites
tests/engine/       framework tests
tests/sdd/          SDD tests
changes/            change scopes
ledger/             evidence, known deviations, experiments
legacy/specd/       vendored implementation used by the bundled example
engine/             the framework
docs/               guide + SDD guide + design notes + reports
AGENTS.md           short operating rules for coding agents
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
- **SDD front-end** available: `sdd init|new|check|trace|next|prompt|status`,
  210 tests, self-hosted as [`specs/001-sdd-workflow`](specs/001-sdd-workflow/spec.md)
  and [`specs/002-specd-seam`](specs/002-specd-seam/spec.md).

The bundled example is a small CLI under [`legacy/specd`](legacy/specd/README.md).
It is a test seam, not a framework dependency: delete it and the engine still
works.

## Design notes

The long-form rationale and data model live in [`GOAL.md`](GOAL.md) and
[`MODEL.md`](MODEL.md). The SDD workflow and its rules live in
[`docs/SDD.md`](docs/SDD.md); agent rules are in [`AGENTS.md`](AGENTS.md).
[`TODO.md`](TODO.md) tracks the backlog and the done-when criteria.

## Limitations

- Regeneration is performed by an external agent or model; this repository
  provides the contract, the freeze, and the verification, not the generator.
- The built-in runner executes Python CLIs. Other protocols need a runner; the
  comparison and classification layers are protocol-agnostic.
- "Equivalent" means "equal under the declared comparators", not "correct".
  Known deviations are explicit, not fixed.
- The framework protects declared faces. Undeclared behavior is an accepted risk
  signed by the boundary owner.
- SDD validation is structural, not semantic: a well-formed specification can
  still be a bad one. Review and the executable corpus are what catch that.
  `sdd check` does not run the engine; the freeze and diff gates do.
