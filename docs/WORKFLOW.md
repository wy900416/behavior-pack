# Workflow — one feature, one vertical slice

> The front half (specification) and the back half (executable behavior) live in
> the same feature directory. There is no separate `pack/` tree and no FR → BEH
> mapping table: a behavior names its requirements, and the trace matrix derives
> the rest.

## 1. The shape of a feature

```text
specs/
  constitution.md                 # mission, principles, quality gates
  roadmap.md                      # phase | feature | status
  systems/
    specd.boundary.yaml           # shared boundary for a system
  002-specd-seam/
    spec.md                       # why, users, US, FR, SC, non-goals
    plan.md                       # approach + Constitution check
    tasks.md                      # T001.. cites FR + file path
    behaviors.yaml                # optional executable contract
    corpus.jsonl                  # optional traces
    runner.yaml                   # optional implementation metadata (never frozen)
    validation.md                 # evidence rows only
corpus/
  fixtures/ views/ baselines/     # shared fixture inputs (paths stable)
tests/frozen/specd.cli@6/         # immutable frozen suite (fixtures + requires)
changes/CHG-*.yaml                # declared change scopes
```

A docs-only feature has no `behaviors.yaml`/`corpus.jsonl`; its validation
evidence is a test reference or a command. An executable feature has both, and
its `behaviors.yaml` links each behavior to the requirements it advances:

```yaml
pack: specd/cli
version: 5
boundary: specd@1
owner: yukun-wang
updated_at: 2026-12-05

behaviors:
  - id: BEH-SPECD-001
    requirements: [FR-001]
    title: check a clean root reports zero blocks
    given: a root whose specs, plans, and changes pass validation
    when: check DIR or check FILE
    then: exit 0, a summary on stdout with 0 block(s), nothing on stderr
    examples: [TR-0001, TR-0002]
    invariants: [summary-counts-match-records]
    comparators: [exit_code, stdout, stderr]
    since: 1
```

`requirements: [FR-...]` is the only link between the spec and the behavior. The
corpus trace's own `behavior` field must agree with the behavior that lists it as
an example, and every example must exist in the feature's `corpus.jsonl`.

**`requirements` is stripped from the frozen snapshots.** It is SDD metadata,
not behavior: keeping it would make the oracle depend on the FR ids and break
reproducibility. The consequence is deliberate: a frozen suite proves behavior,
not requirement coverage. Use `bp spec trace` and the live `behaviors.yaml` for
the FR → BEH → TR matrix; do not reconstruct requirement coverage from a suite.

Implementation metadata (`source`, upstream commit, interpreter prefix, declared
commands) belongs in `runner.yaml`, not in `behaviors.yaml` or the boundary.
`bp check` reads it to
find the executable; `bp freeze` never copies it into a suite. The generator
strips top-level `source`/`implementation`/`runner`, upstream `entry`, and each
behavior's `requirements` from the frozen snapshots. None of these are behavior:
they are runner/SDD metadata. Stripping them keeps the oracle free of
implementation paths and makes a suite reproducible from the current contract.

## 2. Verify the checkout

```bash
git clone https://github.com/wy900416/behavior-pack.git
cd behavior-pack
python3 -m pip install -r requirements.txt
export PATH="$PWD/cli:$PATH"   # or run ./cli/bp explicitly

bp spec check                  # SDD: 0 errors
bp spec trace 002-specd-seam   # 12/12 requirements complete
bp check --feature 002-specd-seam
bp reconcile --feature 002-specd-seam
bp freeze --feature 002-specd-seam --out /tmp/specd.cli@6-copy   # optional
python3 -m engine.frozen run tests/frozen/specd.cli@6 \
  --source legacy/specd/specd.py
python3 -m unittest discover -s tests -t .
```

`bp` is the only user entry point. `python3 -m sdd` and `./cli/sdd` no longer
exist; SDD commands are `bp spec ...`.

## 3. Start a project

```bash
bp spec init --root /path/to/project
bp spec new "Add CSV export" --owner me --root /path/to/project
bp spec next --root /path/to/project
```

For an existing repository, install the Copilot CLI integration and the SDD
workspace in one additive step:

```bash
cd /path/to/existing/project
bp adopt --root . --owner NAME --dry-run
bp adopt --root . --owner NAME
```

`adopt` preserves existing `AGENTS.md` and
`.github/copilot-instructions.md` content through marked blocks. It creates the
constitution and roadmap only when absent, then installs a `behavior-pack`
custom agent and skill under `.github/`. The agent uses the repository root as
its working directory, runs `bp spec next`, emits each stage prompt with
`bp spec prompt`, and executes the deterministic finish commands.

After adoption, start `copilot` in the repository and select `behavior-pack`
with `/agent`, or start it programmatically:

```bash
copilot --agent=behavior-pack --prompt "Cover the existing checkout command"
```

For a codebase that already has an implementation, create one feature and emit
the brownfield discovery prompt:

```bash
bp spec new "Cover the checkout command" --owner NAME --root .
bp discover --feature 001-cover-the-checkout-command \
  --source src/cli.py --root .
```

The discovery prompt tells the agent to inspect the current entrypoint, tests,
state, environment, outputs, and failure classes; write the boundary, behaviors,
corpus, and runner metadata; verify them against the existing code; and freeze
the reviewed baseline. The existing source is evidence, not automatically the
specification: current bugs and uncertain behavior remain explicit exclusions or
known deviations.

`--dry-run` reports every create, append, update, skip, or mkdir action without
writing. Re-running adoption is idempotent for managed files. A conflicting
unmanaged custom agent or skill is preserved; `--force` replaces only the
generated path selected by the command.

`init` creates `specs/constitution.md`, `specs/roadmap.md`, and an empty
`specs/systems/`. `new` allocates the next three-digit feature, scaffolds the
four Markdown artifacts, and appends the roadmap row. A title that starts with a
feature number (`003-demo`) is rejected: the tool owns the numeric prefix.

For a feature that touches a system, write or reuse
`specs/systems/<system>.boundary.yaml` and add a `behaviors.yaml` next to
`spec.md`. The boundary is shared across features; behaviors and traces belong
to the feature.

## 4. Move a feature through the stages

Status lives in `spec.md`; the roadmap row must agree. Move it with
`bp spec status <feature> <status>`. Checks get stricter at each stage.

| Status | Complete artifact | What becomes blocking |
|---|---|---|
| `draft` | templates | structure only |
| `specified` | `spec.md` | requirements/stories/criteria, no placeholders |
| `planned` | `plan.md` | every principle checked; exceptions need evidence |
| `tasked` | `tasks.md` | every FR covered by a task; tasks cite FRs |
| `implemented` | `validation.md` | every FR has evidence; executable features also need behavior + trace |
| `accepted` | all four | no open questions, no unfinished tasks, zero errors; `bp spec status` runs the feature-kind acceptance policy |
| `rejected` | any | terminal |

Moving to `accepted` is gated: `bp spec status <feature> accepted` first runs
`bp spec check` and then `bp spec gate` for that feature. Executable features
require fresh, full evidence from `bp evidence record`; docs-only features use
their explicit structural/coverage policy. A refusal restores the previous
spec/roadmap. `--force` is a local, non-trusting escape hatch and prints
`forced: accepted with N error(s)`; it never becomes ordinary or trusted
acceptance in CI. Backwards moves also need `--force`.

Per stage, load the brief prompt into an agent that can read the repository:

```bash
bp spec prompt specify 002-specd-seam > /tmp/prompt.md
bp spec prompt plan 002-specd-seam
bp spec prompt tasks 002-specd-seam
bp spec prompt implement 002-specd-seam
bp spec prompt validate 002-specd-seam
bp spec prompt accept 002-specd-seam
```

The brief prompt contains the stage rules, hard constraints, an artifact index,
and the actionable excerpt for that stage. Add `--full` when the prompt must be
self-contained because the receiving model cannot read repository files:

```bash
bp spec prompt plan 002-specd-seam --full
```

## 5. Move a feature through the stages

### `spec.md`

```markdown
## User stories
### US-001 — Validate a spec store

## Requirements
| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | check a clean root exits 0 | must | US-001 |

## Success criteria
| ID | Criterion | How verified |
|---|---|---|
| SC-001 | all 25 traces replay | bp check --feature ... |
```

Every FR names a defined story; every story has at least one FR. Ids are stable
and never renumbered.

### `plan.md`

```markdown
## Constitution check
| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | spec.md |
```

Every principle from `specs/constitution.md` appears exactly once with `PASS`,
`EXCEPTION` (evidence required), or `N/A`.

### `tasks.md`

```markdown
- [ ] T001 Add the check trace (`specs/002-specd-seam/corpus.jsonl`) (FR-001)
```

Each task cites its FR ids and the file path it touches. Every FR must be
covered by at least one task once the feature is `tasked`.

### `behaviors.yaml` + `corpus.jsonl`

Each behavior has a stable `BEH-*` id, `requirements: [FR-*]`, a non-empty
`examples` list of trace ids, comparators, invariants, and `since`. Each corpus
line is one complete input tuple with `id`, `behavior`, `outcome`, `inbound`,
`state`, `env`, `outbound`, and `effects`; see
[`specs/002-specd-seam/corpus.jsonl`](../specs/002-specd-seam/corpus.jsonl) and
the boundary for the specd seam.

The boundary declares faces, outcomes, stores, environment, comparators, and
explicit exclusions. State modes: `inside` (snapshot+reset), `outside`
(replay+contract), `shared` (cross-system contract), `read-only` (paths per
trace). Default to exact comparison; any normalization needs `rule`, `reason`,
and `owner`; clock-derived observables need `clock: true`.

### `validation.md`

Evidence only — behavior and trace are derived from the contract:

```markdown
## Evidence
| Requirement | Evidence |
|---|---|
| FR-001 | bp check --feature 002-specd-seam → 25 clean |

## Success criteria evidence
| Criterion | Evidence |
|---|---|
| SC-001 | bp check --feature 002-specd-seam → 25 clean, exit 0 |
```

Evidence should be re-runnable. A test reference (`path.py::Class::method`) is
resolved with AST; a renamed class is a broken evidence row, not a silent pass.
A feature with no `behaviors.yaml` may use a test reference or command as
evidence; an executable feature should prefer the engine command.

Validation prose is never executed by the acceptance gate. Built-in checks
(`spec-check`, `requirement-coverage`, `oracle-reconciliation`,
`behavior-check`, `reconcile`, `frozen-suite`) run through the CLI and bind
their results to exact inputs in a `behavior-pack.evidence/v1` record.

The complete policy — four decision layers, actors, agent-writable versus
trusted records, overrides, exceptions, and host-only controls — is in
[`ACCEPTANCE.md`](ACCEPTANCE.md).

## 6. Behavior commands

```bash
bp check [--feature 002-specd-seam]        # run the corpus against the implementation
bp check --feature 002-specd-seam --trace TR-0021
bp check --feature 002-specd-seam --behavior BEH-SPECD-011 --limit 1
bp check --actuals actuals.jsonl           # recorded observations instead of --source
bp reconcile [--feature 002-specd-seam]    # declarations vs source + corpus
bp evidence record --feature 002-specd-seam
bp evidence verify --feature 002-specd-seam
bp spec gate 002-specd-seam                # evaluate the acceptance policy
bp evidence record --all --out-dir ledger/evidence
bp spec gate --all --evidence-dir ledger/evidence \
  --record ledger/acceptance/acceptance.json --json
bp spec gate --all --verify-record ledger/acceptance/acceptance.json --json
bp protect --base origin/main --head HEAD  # CI oracle/approval-record guard
bp diff --impl a=... --impl b=...           # pairwise regeneration divergence
bp regen                                    # emit the pack-only regeneration prompt
bp freeze --feature 002-specd-seam          # write tests/frozen/specd.cli@6
bp accept --old ... --new ... --change changes/CHG-5.yaml
bp metrics --runs 3 --impl a=... --impl b=...
bp metrics --mutants mutations/specd.yaml --source legacy/specd/specd.py
```

- `bp check` resolves the boundary, `behaviors.yaml`, corpus, and source from the
  feature directory (`runner.yaml` holds the source). Explicit
  `--boundary/--pack/--corpus/--source` override it. Every behavior command
  takes `--root`, so the same checkout can verify another project:
  `bp check --root /path/to/project --feature 001-add-csv-export`.
- The runner defaults to `sys.executable <source> <argv...>`. A non-Python CLI
  declares:

  ```yaml
  source: dist/cli.js
  root: .
  interpreter: [node]
  commands: [run, check]
  mutants: mutations/cli.yaml   # optional advisory mutation evidence
  ```

  `interpreter: []` executes the source directly; omitting `interpreter` keeps
  the Python default. Explicit `commands` supply the implemented top-level
  commands so reconciliation does not parse a non-Python source as Python. A
  non-Python runner without `commands` is rejected during reconciliation and
  therefore cannot pass acceptance.
- `--trace`, `--behavior`, and `--limit` narrow what `bp check` or
  `python3 -m engine.frozen run` executes for fast inner-loop feedback.
  Repeated trace/behavior values are ORed, trace and behavior filters are
  ANDed, and `--limit` takes the first N matches in input order. Contract,
  coverage, change-scope, and known-deviation validation still use the complete
  corpus/suite; the report includes a `selection` count so a filtered run is
  never mistaken for a full run.
- `bp reconcile` complements `bp check`: check compares recorded observations,
  while reconcile catches declared commands, outcomes, behaviors, and stores
  that have no implementation or corpus coverage. It scans the source's
  argparse command choices and exits 1 on inconsistencies.
- Exit codes: `0` clean or accepted-scope diffs only, `1` regression or an
  unaccepted `declared change` (`--allow-proposed` relaxes the latter for a
  preview), `2` unusable input.
- `bp freeze` writes a content-addressed suite; the generator never reads the
  implementation. It also expands every trace's `state.paths`, copies the
  required fixtures into the suite, and records their hashes in
  `manifest.requires`. A self-contained suite is loaded from its immutable
  directory, then its verified fixtures are materialized into an isolated
  execution root. The implementation runs there with cwd as the declared
  repository root; `.git` is created when the boundary declares `git: present`.
  Suite metadata such as the legacy `.bp-root` marker is never exposed. A
  missing fixture is reported as `missing fixture: ...` (exit 2), never as a
  regression.
- `bp freeze` warns before writing when the live `pack@version` has no matching
  change scope, and it rejects an explicit `tests/frozen/<suite>` directory
  whose name disagrees with `behaviors.yaml`. `bp accept` repeats the alignment
  check across old suite, new suite, and `change.pack`, naming the expected
  suite directory before you repair and re-freeze.
- `bp diff`, `bp metrics`, and the underlying regenerate/mutation commands run
  through that same isolated execution root, so they use the bundled fixture
  bytes even when `--root` names a project without loose fixtures. Historical
  suites without `requires` still use the project root.
- `bp diff` compares implementations on a frozen suite; `bp regen` emits the
  pack-only prompt for an isolated implementer, including the boundary's
  execution environment.
- `bp metrics --mutants` applies the declarative mutants in `mutations/<seam>.yaml`
  and reports killed/total; a survivor is an oracle gap (or a documented
  equivalent). The score is advisory evidence, not an automatic gate: the CLI
  highlights it and a human reviews it before accepting a change.
- Mutation `file` paths resolve against the project root (`--project-root` for
  the standalone mutation CLI). The runner copies the implementation tree to an
  isolated mirror, applies and restores one mutation at a time on its declared
  file, and runs from the mirrored entrypoint so relative imports in multi-file
  implementations still resolve. Absolute/escaping/missing targets are errors;
  the checkout itself is never modified.
- The mutation runner restores each target and purges generated
  `__pycache__`/`.pyc`/`.pyo` caches from the isolated mirror after every
  mutant, for every runner, while preserving baseline project bytecode. Python
  runs (detected by the `is_python_runner` heuristic: `.py` source and
  interpreter basename `py`/`python*`) also disable bytecode writing
  (`PYTHONDONTWRITEBYTECODE=1`) through an explicit child-environment override
  passed to `run_suite`. Non-Python child environments and the default allowlist
  are unchanged, and stale bytecode can no longer produce a false kill or a
  false survivor between same-length mutants.
- When `runner.yaml` declares `mutants`, `bp evidence record` runs the
  declarative mutations against the frozen suite and records a bound
  `mutation-check`: counts, score, survivor IDs, and `review_required`.
  Survivors stay visible in evidence and acceptance records but do not become
  an automatic rejection; missing/malformed mutation input or edited mutation
  summary fails verification.
- `bp accept` audits an old → new suite against an accepted change scope and
  writes an evidence record under `ledger/`.
- `bp evidence record` runs the feature-kind required checks and writes a
  deterministic record of candidate commit/working tree, contract/corpus/suite
  and fixture hashes, runner version, environment identity, selected cases,
  observations, and results. `bp evidence verify` recomputes the identity;
  changing code, a fixture, a comparator, or another relevant input makes old
  evidence stale. A filtered run is marked `selection.full: false` and cannot
  satisfy acceptance.
- `bp spec gate` is the acceptance policy evaluator. It distinguishes
  `accepted` (ordinary), `accepted_with_exceptions`, `preview`, and `rejected`.
  A local `status: accepted` field is not identity.
- Aggregate runs discover every feature whose spec status is `accepted`.
  `bp evidence record --all --out-dir DIR` writes
  `DIR/<feature>.json` for each and excludes the entire directory from
  candidate identity; `bp spec gate --all --evidence-dir DIR` evaluates the
  same discovered set. Filter and preview flags are rejected with `--all`, and
  one rejected feature makes the aggregate exit nonzero.
- `bp spec gate --all --record PATH` writes a content-addressed
  `behavior-pack.acceptance-record/v1` attestation; `--verify-record PATH`
  recomputes its ID, candidate identity, evidence directory, and fresh gate.
  Issuer metadata (`local` or `ci`) is audit context, not merge/release
  authority.
- `bp protect` compares trusted base and candidate Git objects, runs the
  existing suite-change audit against accepted change scopes that already exist
  on the base branch, blocks suite deletion/mutation and deviation widening,
  and rejects candidate edits to acceptance/exception records. Protected-path
  review requirements are reported for host enforcement.

## 7. Change protocol

A behavior change is not a test edit. Create `changes/CHG-<n>.yaml`:

```yaml
change: CHG-6
pack: specd/cli@6
boundary: specd@1
behaviors: [BEH-SPECD-001, ..., BEH-SPECD-012]
reason: bundle every declared fixture into the suite; no behavior change
owner: yukun-wang
status: accepted
declared_at: 2026-12-07
```

Then:

```bash
bp freeze --feature 002-specd-seam --out tests/frozen/specd.cli@6
bp accept --old tests/frozen/specd.cli@5 --new tests/frozen/specd.cli@6 \
  --change changes/CHG-6.yaml --dry-run
```

The audit blocks removed cases, removed/changed comparators, unauthorized
behavior changes, and `proposed` changes used as authorization. Old suites stay
in `tests/frozen/` for audit.

Known deviations live in `ledger/known-deviations.yaml`. Each open entry names
the `behaviors` it excuses, plus an owner and a review date. `bp check` loads
that ledger by default (override with `--known-deviations PATH`), so a matching
diff is classified `known deviation` instead of `regression`.

An entry may narrow the excuse with `traces: [TR-...]` and/or
`match: {path, contains|regex|equals}`. Without one of them the whole behavior is
excused; with `match`, only a difference that looks like the recorded symptom is
excused. `bp check` also rejects an entry whose `review_by` has passed, and an
entry that names a behavior, trace, or comparator that is not in the pack,
corpus, or boundary.

## 8. Regeneration

```bash
bp regen > /tmp/regen-prompt.md
# give that prompt to an isolated agent/model
bp diff --feature 002-specd-seam --impl a=... --impl b=...
```

A fork is a pack ambiguity, not a verdict about which implementation is right.
The ambiguity rate is divergent behaviors / declared behaviors. A high rate is a
missing or ambiguous line in `behaviors.yaml`, not a reason to accept the nicer
implementation.

## 9. Agent use

The repository root [`AGENTS.md`](../AGENTS.md) is the short operating contract.
For a specific stage, prefer:

```bash
bp spec prompt <stage> <feature> > /tmp/prompt.md
```

With `--full`, the prompt embeds the constitution, the current artifacts, the
stage rules, and the finish commands. The default brief prompt includes the
stage rules, hard constraints, an artifact index, and only the actionable
excerpt for the current stage, so the agent can read the referenced files as
needed. The agent edits the repository; `bp spec check` is the mechanical
verdict.

## 10. CI

```yaml
- run: python3 -m pip install -r requirements.txt
- run: bp protect --base origin/main --head HEAD
- run: bp spec check
- run: python3 -m unittest discover -s tests -t .
- run: bp check --feature 002-specd-seam
- run: bp reconcile --feature 002-specd-seam
- run: bp evidence record --all --out-dir ledger/evidence
- run: bp spec gate --all --evidence-dir ledger/evidence --record ledger/acceptance/acceptance.json --json
- run: bp spec gate --all --verify-record ledger/acceptance/acceptance.json --json
```

`--strict` promotes warnings (for example a task without a file path) to a
failure. The default keeps authoring usable while a feature is still `draft`.

Repository controls (CODEOWNERS, CI commands) must be paired with host
configuration: protected branches/rulesets, required status checks, mandatory
CODEOWNERS review, restricted workflow/gate edits, and protected release
environments. Exact GitHub UI/API payloads, rollout order, rollback, and
troubleshooting are in [`GITHUB_PROTECTION.md`](GITHUB_PROTECTION.md); verify
the live state read-only with `bp hostcheck --repo OWNER/REPO --json`.

## 11. Limits

- `bp spec check` is structural; it cannot judge whether a requirement is useful.
- A green local check or `status: accepted` field is not merge/release
  authorization; that requires CI evidence verification plus host review.
- The runner defaults to Python but accepts `interpreter` and explicit
  `commands` for non-Python CLIs. Non-CLI protocols still need an adapter or a
  custom harness with `--actuals` (one `{"id": ..., "actual": ...}` per line).
  `bp diff` still assumes Python implementation paths; mutation metrics and
  evidence accept configured interpreters and project roots.
- Equivalence is under the declared comparators, not byte identity.
- Known deviations are explicit, not fixed.
- The example seam (`legacy/specd/`) is vendored test data; its upstream license
  is unresolved. Do not redistribute that copy separately.
