---
version: 1.0.0
ratified: 2026-12-05
owner: yukun-wang
---
# Constitution

> behavior-pack's governing principles. The specification and the behavior pack
> both answer to this page; a plan that violates it records an exception with
> evidence, not a silent deviation.

## Mission

Make regeneration safe by replacing prose acceptance with frozen, executable
behavior — and record the intent that produced it.

The SDD layer is the front half: it captures *what* and *why*, with traceable
requirements and decisions, before code exists. The behavior pack is the back
half: it freezes *what must not change*, and proves an independently written
implementation still honors it. Neither half replaces the other. A spec without
an oracle drifts; an oracle without a spec cannot say what is out of scope.

## Principles

### P1 — Behavior is the asset; code is a build artifact

The behavior pack, the corpus, and the frozen suites are versioned assets.
Implementations are disposable and must be regenerable from the pack.

### P2 — The boundary is declared and signed

An owner declares upstream, user, and downstream faces, outcome classes, stores,
environment, comparators, and exclusions. Undeclared behavior is unprotected and
is a risk the owner accepts in writing.

### P3 — Default to exact; relaxation is debt

Comparison is exact unless a comparator explicitly relaxes it. Every
normalization, invariant, or membership rule carries a written reason and an
owner. Every clock-derived observable is declared.

### P4 — The oracle is independent of the implementation

Tests and expected observations come from the specification and the pack, never
from the code being judged. Frozen suites are content-addressed and checked in;
changing one requires an accepted change scope.

### P5 — A diff is classified before it lands

Every difference is `regression`, `declared change`, `ambiguity`, or `known
deviation`. A difference outside the declared scope is a regression even when it
looks like the intended change.

### P6 — Ambiguity is measured, not assumed

Independent regenerations are compared pairwise. A fork is a pack question, not
a verdict about which implementation is right. The ambiguity rate is tracked,
not hand-waved.

### P7 — Every requirement is traceable to evidence

An SDD requirement names its user story, at least one task, at least one
validation row, and an executable evidence command. A success criterion without
re-runnable evidence is a wish.

### P8 — Specifications evolve by change scope, not by drift

Specs, packs, corpora, and suites change together and explicitly. Old evidence
is kept for audit. Weakening a test is a change to the contract, never a
convenience.

## Quality gates

- QG-01: `bp spec check` reports 0 errors for every accepted feature.
- QG-02: every requirement maps to at least one task and one validation row.
- QG-03: every success criterion has recorded, re-runnable evidence.
- QG-04: no accepted feature contains an open question or an unfinished task.
- QG-05: `python3 -m unittest discover -s tests -t .` passes.
- QG-06: `python3 -m engine.check` is clean on the bundled seam, or every diff is
  inside an accepted `changes/<id>.yaml` scope.
- QG-07: no frozen suite, corpus entry, or known deviation is edited without a
  change scope and a ledger record.
- QG-08: executable-feature acceptance is verified by fresh deterministic
  checks (`bp spec check`, `bp check`, `bp reconcile`, `engine.frozen run`),
  `bp protect`, and the dual-checkout trusted verifier workflow
  (`.github/workflows/trusted-verifier.yml`); local status fields and
  `--force` are never merge or release authority.

## Non-goals

- Not a code generator: regeneration is performed by an external agent or model.
- Not byte identity: equivalence is under the declared comparators.
- Not a one-shot perfect spec: ambiguity is exposed through regeneration and diff.
- Not a replacement for product judgment: taste and risk stay with humans.
- Not a spec language: the SDD artifacts are Markdown plus tables, checked
  mechanically; the behavior pack is the executable contract.
