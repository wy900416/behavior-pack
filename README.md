# behavior-pack

**Behavior is the asset. Code is a build artifact.**

behavior-pack is a framework for **spec-driven, behavior-verified regeneration**.
A feature is one vertical slice: its specification, plan, tasks, executable
behaviors, corpus, and evidence all live in `specs/<feature>/`. You freeze the
accepted behavior as an executable suite, then verify independently written
implementations against it. A regenerated implementation is accepted only if it
reproduces the frozen behavior; every difference must be classified.

It is not a code generator and not a spec language. It is the loop that makes
regeneration safe and the evidence that "nothing changed" is true.

## Why

- Prose specs drift, and an agent can satisfy their letter without preserving the
  behavior users depend on.
- Tests written from an implementation tend to confirm that implementation, not
  the system's contract.
- Legacy behavior lives in traces, contracts, and edge cases that were never
  written down.
- Regeneration is only useful if there is an oracle independent of the code being
  regenerated.

The framework makes the feature's behavior contract that oracle. The
specification and the executable contract are in the same directory, so there is
no separate `pack/` tree and no FR → BEH mapping table to keep in sync: each
behavior names its `requirements: [FR-...]`, and the trace matrix derives the
rest.

## The loop

```text
constitution -> spec -> plan -> tasks
                         │
                 behaviors.yaml + corpus.jsonl
                         │
              validation.md (evidence only)
                         │
                 freeze a suite
                         │
          run an implementation / regenerate
                         │
                 compare + classify
                         │
   clean / declared change / regression / ambiguity / known deviation
```

## Quickstart

Requirements: Python 3.10+ and PyYAML.

```bash
git clone https://github.com/wy900416/behavior-pack.git
cd behavior-pack
python3 -m pip install -e .    # installs `bp` (and `bp.exe` on Windows)
# offline: python3 -m pip install -r requirements.txt && export PATH="$PWD/cli:$PATH"
# Windows without installing: python -m cli --help

# SDD: the feature's specification and traceability
bp spec check
bp spec trace 002-specd-seam

# behavior: run the corpus against the implementation
bp check --feature 002-specd-seam
bp check --feature 002-specd-seam --trace TR-0021   # fast inner loop
bp reconcile --feature 002-specd-seam

# frozen oracle
python3 -m engine.frozen run tests/frozen/specd.cli@6 \
  --source legacy/specd/specd.py --behavior BEH-SPECD-011

# framework tests
python3 -m unittest discover -s tests -t .
```

Expected: `bp spec check` 0 errors; `bp spec trace` 12/12 requirements
complete; `bp check` 25 clean; `bp reconcile` 0 errors / 0 warnings; frozen suite
25/25; tests green.

`bp` is the only user entry point. SDD commands are `bp spec ...`; behavior
commands are `bp check|reconcile|diff|regen|freeze|accept|metrics`.

## One feature, one directory

```text
specs/
  constitution.md                 mission, principles, quality gates
  roadmap.md                      phase | feature | status
  systems/
    specd.boundary.yaml           shared system boundary
  002-specd-seam/
    spec.md                       why / users / US / FR / SC / non-goals
    plan.md                       approach + Constitution check
    tasks.md                      T001.. each cites FR + file path
    behaviors.yaml                executable contract; requirements: [FR-...]
    corpus.jsonl                  one complete input tuple per trace
    runner.yaml                   implementation metadata (never frozen)
    validation.md                 evidence rows only
corpus/
  fixtures/ views/ baselines/     shared fixture inputs (stable paths)
tests/frozen/specd.cli@6/         immutable frozen suite
changes/CHG-*.yaml                declared change scopes
ledger/                           evidence, known deviations, experiments
legacy/specd/                     vendored implementation for the example
```

A docs-only feature has no `behaviors.yaml`/`corpus.jsonl`; its validation
evidence is a test reference or a command. An executable feature owns both and
links them into the spec. Its `runner.yaml` (source, interpreter prefix,
declared commands, optional mutation file, commit) is runner metadata:
`bp check`, reconcile, the frozen runner, and evidence use it, but `bp freeze`
never copies it into a suite. The behavior links itself to the spec:

```yaml
behaviors:
  - id: BEH-SPECD-001
    requirements: [FR-001]
    examples: [TR-0001, TR-0002]
    # title/given/when/then/comparators/invariants/since
```

## Use it on your system

1. **Start a feature.** `bp spec init --root .` once, then
   `bp spec new "..." --owner you`.
2. **Write the specification.** `spec.md` with stories, requirements, and
   success criteria; `bp spec status <feature> specified`.
3. **Write the plan.** Approach, technical context, and a Constitution check row
   for every principle; `planned`.
4. **Write the tasks.** Ordered, each cites its FR ids and file path; `tasked`.
5. **Declare the boundary.** `specs/systems/<system>.boundary.yaml` — faces,
   outcomes, stores, environment, comparators, exclusions, `unknowns: []`.
6. **Write the behavior contract.** `behaviors.yaml` links each behavior to its
   `requirements`; `corpus.jsonl` records at least 20 traces covering every
   outcome class. Default to exact comparison; any relaxation needs a rule,
   reason, and owner.
7. **Write evidence.** `validation.md` has one evidence row per FR and per SC;
   behavior and trace are derived from the contract.
8. **Verify.** `bp spec check --root .`, `bp check --root . --feature <feature>`,
   then freeze: `bp freeze --root . --feature <feature>`.
9. **Change safely.** A suite change needs `changes/<id>.yaml` and passes
   `engine.frozen audit` / `bp accept`. Removing a case or weakening a
   comparator is blocked. A `proposed` scope blocks by default; accept it, or
   use `--allow-proposed` only for a preview.
10. **Measure ambiguity and mutation coverage.** `bp regen` emits the pack-only
    prompt; give it to an isolated agent/model, then `bp diff`. Add declarative
    mutants and run `bp metrics --mutants mutations/<seam>.yaml --source <impl>`.

The full walkthrough, formats, and command reference are in
**[docs/WORKFLOW.md](docs/WORKFLOW.md)**. Agent rules are in
[`AGENTS.md`](AGENTS.md).

## Commands

| Command | Purpose |
|---|---|
| `bp adopt --root . --owner NAME` | Install the SDD workspace and Copilot CLI custom agent in an existing repository |
| `bp spec init` / `new` / `status` | Initialize, scaffold, move a feature |
| `bp spec check [feature]` | Structure, traceability, behavior links, evidence |
| `bp spec trace [feature]` | FR → story/task/BEH/TR matrix and gaps |
| `bp spec next` | Next stage for each unfinished feature |
| `bp spec prompt <stage> <feature>` | Brief stage prompt; `--full` embeds the constitution and artifacts |
| `bp spec gate <feature>` / `--all --evidence-dir DIR [--record PATH]` | Evaluate the accepted set and emit or verify a content-addressed acceptance record (`--verify-record PATH`) |
| `bp check [--feature] [--trace ID] [--behavior ID] [--limit N]` | Run boundary + behaviors + corpus against the source; filters shorten execution, not validation |
| `bp reconcile [--feature]` | Compare declared commands/outcomes/behaviors/stores with the source and corpus |
| `bp evidence record [--feature]` / `--all --out-dir DIR` | Record full bound evidence for one feature or every accepted feature |
| `bp evidence verify [--feature] [--evidence PATH]` | Recompute input identity and reject stale, filtered, or edited evidence |
| `bp freeze [--feature]` | Freeze the current contract into `tests/frozen/` |
| `bp discover [--feature] --source PATH` | Emit the brownfield discovery prompt for an existing implementation |
| `bp diff --impl a=... --impl b=...` | Pairwise divergence / ambiguity |
| `bp regen` | Pack-only regeneration prompt |
| `bp accept` | Audit an old → new suite against a change scope |
| `bp metrics` | Flaky / ambiguity / diff noise / human minutes / mutation score |
| `bp protect --base REF --head REF` | CI guard for suite changes, deviation widening, accepted scopes, and approval records |
| `bp hostcheck [--repo OWNER/REPO] [--state PATH]` | Read-only audit of GitHub rulesets, CODEOWNERS review, Actions permissions, and release environment protection |
| `python3 -m engine.check` | Advanced: explicit boundary/pack/corpus paths and trace filters |
| `python3 -m engine.frozen run` | Run a frozen suite against an implementation; accepts trace/behavior filters |
| `python3 -m engine.reconcile` | Advanced: explicit reconcile inputs |

`sdd` is no longer a separate CLI; `bp spec` is the SDD front-end.

## Adopt an existing repository

Install behavior-pack once, then initialize an existing checkout from its root:

```bash
python3 -m pip install -e /path/to/behavior-pack
cd /path/to/existing-repository
bp adopt --root . --owner your-team
```

Adoption is additive. It preserves an existing `AGENTS.md` and
`.github/copilot-instructions.md`, appending only marked behavior-pack blocks.
It also installs:

```text
specs/constitution.md
specs/roadmap.md
specs/systems/
.github/agents/behavior-pack.agent.md
.github/skills/behavior-pack/SKILL.md
```

The generated custom agent discovers the next unfinished feature with
`bp spec next`, loads the authoritative stage prompt with `bp spec prompt`, and
runs the deterministic checks. Start Copilot CLI in the repository, select the
`behavior-pack` custom agent with `/agent`, and describe the seam to cover. For a
non-interactive start:

```bash
copilot --agent=behavior-pack \
  --prompt "Cover the existing checkout command with behavior-pack"
```

Use `bp adopt --root . --owner your-team --dry-run` to preview changes. Re-running
adoption updates only behavior-pack-managed files; an unmanaged file at a
generated path is preserved and reported. `--force` is required to replace that
one path explicitly.

After creating the first feature, generate its current behavior contract from
an existing implementation with:

```bash
bp spec new "Cover the checkout command" --owner your-team --root .
bp discover --feature 001-cover-the-checkout-command \
  --source src/cli.py --root .
```

`discover` is the reverse of `regen`: it emits an agent prompt for turning an
existing implementation into a candidate boundary, behaviors, and corpus. The
agent must inspect and review the current behavior, record known defects, run
`bp check` and `bp reconcile`, and freeze the baseline before implementation code
is changed.

## What is in the box

| Path | Role |
|---|---|
| `sdd/` | SDD commands, validator, trace matrix, prompts, feature resolver |
| `sdd/workspace.py` | Resolves the merged feature layout (spec + contract + suite) |
| `engine/corpus/` | Load and validate corpus traces against boundary and pack |
| `engine/compare/` | Comparator registry: exact, normalized, invariant, membership, distributional, sequence |
| `engine/classify/` | Diff report and four-class classification with change scopes |
| `engine/validate.py` | Mechanical boundary/pack validation |
| `engine/reconcile.py` | Declared commands/outcomes/behaviors/stores vs. the implementation |
| `engine/frozen/` | Generate, load, run, and audit content-addressed suites |
| `engine/regenerate/` | Pairwise ambiguity measurement and a pack-only prompt |
| `engine/known.py` | Known-deviation ledger, narrowing, and expiry review |
| `engine/evidence.py` | Content-addressed verification evidence and freshness verification |
| `engine/acceptance.py` | Feature-kind acceptance policy (ordinary vs exception outcomes) |
| `engine/exceptions.py` | Scoped, attributable, expiring check-waiver ledger |
| `engine/protection.py` | Base→candidate CI protection for the oracle and approval records |
| `scripts/hostprotection.py` | Read-only GitHub host-protection audit and workflow check-name derivation |
| `engine/mutation.py` | Declarative mutation runner with isolated mirrors and per-mutant bytecode cache cleanup; mutation score |
| `mutations/` | Mutation definitions for the bundled seam |
| `cli/bp.py` | The single `bp` CLI: `spec` + behavior commands |
| `specs/` | Constitution, roadmap, shared boundaries, feature records |
| `tests/frozen/` | Frozen suites (the regression oracle) |
| `changes/` | Change scopes |
| `ledger/` | Evidence, known deviations, experiments |
| `legacy/specd/` | Vendored implementation used by the example |

## Status

- **P0 (data model)** passed: one seam, 12 behaviors, 25 traces, replay clean.
- **P1 (minimal engine)** passed: one command produces a machine-readable diff
  and distinguishes clean from regression.
- **P2 (tests, freeze, audit)** passed: frozen suites, change audit, known
  deviations, ambiguity measurement, and the three acceptance scenarios.
- **P3 CLI** available: `bp check|reconcile|diff|regen|accept|metrics`.
- **P4 SDD** merged into the feature directory: behaviors link requirements
  directly; validation is evidence only; one `bp` entry point.
- **Trusted acceptance (B-070–B-074)** — `docs/ACCEPTANCE.md` defines the four
  decision layers and trust boundary; `bp evidence record|verify` binds checks
  to exact candidate inputs; `bp spec status ... accepted` gates executable
  features on fresh full evidence and reconciles requirement coverage with the
  frozen oracle; overrides and waivers never become ordinary passes;
  `bp protect` + CODEOWNERS + CI protect suites and approval records. The
  governance feature is accepted at `specs/003-acceptance-policy/`.
- **GitHub host protection (B-075)** — `docs/GITHUB_PROTECTION.md` gives exact
  UI/API setup, ordering, rollback, and troubleshooting for rulesets, required
  matrix checks, CODEOWNERS review, read-only Actions tokens, and the protected
  `release` environment. `bp hostcheck` verifies the live or captured host
  state read-only. The governance feature is accepted at
  `specs/004-github-host-protection/`.
- **Continuous acceptance (B-076)** — `bp evidence record --all` writes
  per-feature evidence for every accepted feature into an identity-excluded
  directory, and `bp spec gate --all` applies the docs-only/executable policy
  to that whole accepted set. CI no longer hard-codes feature IDs; accepted
  governance feature: `specs/005-continuous-acceptance-ci/`.
- **Acceptance records (B-077)** — `bp spec gate --all --record PATH` emits a
  deterministic `behavior-pack.acceptance-record/v1` attestation tying the
  accepted set to candidate identity and evidence IDs;
  `--verify-record PATH` rejects tampered, stale, or disagrees-with-fresh-gate
  records. CI issues, verifies, and uploads the record while host review
  remains authoritative. Accepted governance feature:
  `specs/006-acceptance-records/`.
- **Configurable runners (B-078)** — `runner.yaml` can declare an interpreter
  argv prefix and explicit top-level commands for non-Python CLI seams; check,
  reconcile, frozen suite, evidence, and acceptance share the same runner.
  Accepted governance feature: `specs/007-configurable-runners/`.
- **Mutation evidence (B-079)** — a feature can declare `mutants` in
  `runner.yaml`; evidence binds mutation score and survivor IDs as an advisory
  `mutation-check`, and acceptance records retain it. Survivors require human
  review but remain advisory, not an automatic gate. Accepted governance
  feature: `specs/008-mutation-evidence/`.
- **Mutation cache isolation (B-081)** — the mutation runner restores each
  target and purges generated `__pycache__`/`.pyc`/`.pyo` caches from the
  isolated mirror after every mutant, for every runner, while preserving
  baseline project bytecode. Python runs (detected by the `is_python_runner`
  heuristic) also disable bytecode writing (`PYTHONDONTWRITEBYTECODE=1`)
  through an explicit child-environment override; non-Python child environments
  are unchanged and other commands keep the default allowlist. Stale bytecode
  can no longer cause a false kill or a false survivor between same-length
  mutants. Feature record: `specs/010-mutation-cache-isolation/`.
- **Round 3 (pack@4)** passed: two independent implementations 24/24, held-out
  3/3 each, ambiguity 0.000 (`ledger/2026-12-05-regen3/`).
- **Round 4 (pack@5)** closes the `hash-order-independent` gap: `TR-0025` hashes a
  reordered fixture, `CHG-5` audits @4 → @5, and both independent implementations
  pass 25/25 (`ledger/2026-12-07-accept-CHG-5.md`).
- **Round 5 (pack@6)** makes the suite self-contained: every declared fixture is
  copied into `specd.cli@6` with `requires` hashes; a copied suite runs 25/25,
  and a missing fixture is a distinct error (`CHG-6`,
  `ledger/2026-12-07-accept-CHG-6.md`; CI run
  [47819826295](https://github.com/wy900416/behavior-pack/actions/runs/47819826295)).
- **Mutation check** passed: 9 declarative mutants, 9 killed (`mutation_score`
  1.0); the canonical-sort mutant is killed by `TR-0025`
  (`ledger/2026-12-07-mutation-specd.json`). The score is advisory evidence:
  `bp metrics --mutants` highlights it and a human reviews it before acceptance.

## Design notes

The long-form rationale and data model live in [`GOAL.md`](GOAL.md) and
[`MODEL.md`](MODEL.md). The workflow is [`docs/WORKFLOW.md`](docs/WORKFLOW.md);
acceptance policy and host controls are in [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md);
agent rules are [`AGENTS.md`](AGENTS.md). [`TODO.md`](TODO.md) tracks the backlog
and the done-when criteria.

## Limitations

- Regeneration is performed by an external agent or model; this repository
  provides the contract, the freeze, and the verification, not the generator.
- The runner defaults to Python (`sys.executable <source> <argv...>`). A
  non-Python CLI can set `interpreter` (argv prefix) and `commands` in
  `runner.yaml`; non-CLI protocols still need an adapter or `--actuals`.
  Configured non-Python interpreters apply to check, reconcile, frozen-suite,
  evidence, acceptance, and mutation metrics; `bp diff` still treats
  implementation paths as Python sources.
- "Equivalent" means "equal under the declared comparators", not "correct".
  Known deviations are explicit, not fixed.
- The framework protects declared faces. Undeclared behavior is an accepted risk
  signed by the boundary owner.
- This is a personal project: no `LICENSE` is published and the repository is
  not offered for public adoption. The example seam is a vendored test fixture
  whose upstream license is unresolved.
- The vendored seam carries one local portability patch: diagnostics render
  paths with `/`. The frozen suite is unchanged; the patch and local hash are in
  `specs/002-specd-seam/runner.yaml` and `ledger/2026-12-07-posix-portability.md`.
- Cross-OS and self-contained-suite behavior are verified in CI run
  [47819826295](https://github.com/wy900416/behavior-pack/actions/runs/47819826295):
  Ubuntu, Windows, and macOS on Python 3.10 and 3.13, including LF,
  freeze-reproducibility, and the bundled `specd.cli@6` fixtures.
