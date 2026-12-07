# behavior-pack — Goal

> The goal and constraints of behavior-pack.
> Companion documents: `MODEL.md` (data model), `docs/WORKFLOW.md` (usage).

## In one sentence

**Humans declare behavior, machines regenerate implementations, and frozen old
behavior proves the new version did not change what it must not change.**
Code is a disposable build artifact; behavior is the asset.

A feature is one vertical slice. Its **SDD** artifacts (specification, plan,
tasks, validation) and its **behavior contract** (`behaviors.yaml`, corpus,
shared boundary) live in the same `specs/<feature>/` directory. Behaviors name
their requirements directly; validation carries evidence only. The workflow is
documented in `docs/WORKFLOW.md`; the data model in `MODEL.md`.

## Why a spec cannot be the only acceptance criterion

1. **Goodhart**: an agent optimizes for the literal text — "the response contains
   a short code" passes even when it returns `x`.
2. **Self-reference**: the spec, acceptance examples, and conformance tests are
   often produced by the same agent from the same paragraph; the test verifies
   its own interpretation.
3. **Late feedback**: the spec freezes at step one and acceptance happens at the
   end; the cost of change grows exponentially.
4. **Legacy systems**: the real constraint is "do not break X", and it lives in
   code, data, and consumers, not in prose.

Acceptance therefore has to become **executable behavioral equivalence**, not a
document.

## System definition

- **Boundary**: upstream, user, and downstream faces plus a state map
  (inside / outside / shared / read-only). Declared by the owner and reconciled
  against the actual faces (routes, pages, topics, stores).
- **Input tuple**: request/operation + downstream replay (including failures and
  timeouts) + state snapshot + environment (clock, seed, config, locale, auth).
- **Output ledger**: response + downstream calls (endpoint, payload, order,
  count, idempotency) + user-visible state + side effects.
- **Equivalence**: comparators declared per observable (exact / normalized /
  invariant / membership / distributional / sequence). Default to exact;
  normalization is a per-case exception and needs a written reason.
- **Regeneration**: the implementation is generated from the behavior pack.
  Different agents/models regenerate independently; a fork is a pack ambiguity.
- **Tests**: generated from the behavior pack, not from the implementation;
  bound to behavior id + comparison mode; frozen per behavior version.
- **Regression**: old tests + corpus + consumer contracts — all three.

## Eight invariants

1. The behavior pack is the single source of truth, versioned; code is not.
2. The boundary is declared by an owner. Undeclared faces are unprotected and a
   risk the owner signs; exclusions must be explicit.
3. "Same input" must include downstream, state, and environment; otherwise the
   comparison is undefined.
4. Prefer deterministic injection (clock, seed, ID, downstream replay);
   normalization is an exception and a debt.
5. Default to exact; every normalization or relaxation needs a reason and an
   owner.
6. Tests are generated from the pack with information isolation; changing a test
   requires a pack-diff authorization.
7. A diff is one of four classes: `regression` / `declared change` / `ambiguity`
   / `known deviation`.
8. Equivalence proves "unchanged", not "correct". Old bugs must be listed as
   known deviations, never silently regenerated.

## Where humans sit

- **Intent**: confirm examples, non-goals, and references (batched, five minutes
  at a time).
- **Taste**: react to a prototype; place it in the prototype phase.
- **Risk**: irreversible actions, money, PII, compliance.
- **Sampling**: sample behavior diffs and production behavior weekly or monthly,
  not per change.
- **Owner signs the boundary**: which faces are protected, which risks are
  accepted.

The target for routine changes: **human minutes approach zero**.

## Acceptance signals

- A real legacy seam: delete the implementation, regenerate from the pack, and
  get zero diff on the old corpus (or only within the declared scope).
- Add a behavior: old tests stay green, old corpus has zero diff, new examples
  pass, and consumer contracts pass — with no manual acceptance.
- Independent regeneration (different model/agent) has an ambiguity rate below
  the threshold, and every fork converges into a concrete behavior question.
- Median human involvement for routine changes is below the threshold; escaped
  defects are no worse than today; the flaky rate is acceptable.

## Non-goals

- Not byte-identical: equivalence is under the declared relations.
- Not responsibility-free: responsibility moves from per-change approval to
  defining rules, sampling, and handling exceptions.
- Not a one-shot perfect spec: ambiguity is exposed and converged through
  regeneration forks and diffs.
- Not a replacement for product judgment: taste and risk stay with humans,
  compressed into fewer, batched, cheaper decisions.
- Not skipping behavior recording for legacy systems: without corpus and
  contracts, regeneration is a rewrite.

## Metrics

| Metric | Definition | Direction |
|---|---|---|
| human minutes | Human involvement per accepted routine change (median) | ↓ |
| escaped defects | Behavior defects found after merge that the corpus/tests missed | ≤ status quo |
| ambiguity rate | Share of behaviors that diverge between independent regenerations | ↓ |
| diff noise | False-positive diffs / total diffs | ↓ |
| flaky rate | Non-deterministic failures / total runs | ↓ |
| mutation score | Share of implementation mutations killed by the suite | ↑ |
| behavior coverage | Share of declared behaviors with a frozen suite + corpus | ↑ |

## Risks and open questions

- Who owns the boundary of a legacy system? Can a boundary be declared without an
  owner?
- Where does the corpus come from (gateway logs / APM / DB snapshots), and who
  sanitizes it?
- Is UI equivalence semantic DOM or visual diff? What threshold?
- Under async/concurrency, is the output a sequence or a multiset?
- Policy for keeping known bugs: keep by default, or list deviations explicitly?
- Test weakening detection: hashes, mutation score, or manual sign-off?
- Copilot SDK lock-in vs. a model-agnostic worker?
- How do two systems that share a DB (shared state) coordinate regeneration?

These questions were closed for this project's scope on 2026-12-07; the decisions
are recorded in [`TODO.md`](TODO.md) § Decisions.
