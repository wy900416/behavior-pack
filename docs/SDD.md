# SDD — spec-driven development in behavior-pack

> The front half of the loop: turn intent into a traceable specification, then
> hand the executable behaviors to the behavior pack. `sdd` records and checks;
> the engine freezes and proves.

## 1. Why this exists

The repository originally answered one question extremely well: *did the
regenerated code change anything it must not change?* It had boundaries, packs,
corpora, frozen suites, diff classification, and known deviations. It did not
have a structured answer to the earlier questions: *what are we building, for
whom, which requirement does this task serve, and where is the evidence?*

That gap is the SDD gap. [GitHub Spec Kit](https://github.com/github/spec-kit)
and the [DeepLearning.AI spec-driven development course](https://github.com/https-deeplearning-ai/sc-spec-driven-development-files)
both close it with a constitution, a per-feature specification, a plan, tasks,
and validation. This directory adopts that shape and adds the piece neither of
them has: an executable oracle already living in the same repository.

The two halves are complementary:

```text
SDD (front)                                  behavior-pack (back)
constitution -> spec -> plan -> tasks        boundary -> pack -> corpus
                    |                                  |
              validation.md  ── BEH / TR ──►  frozen suite -> compare
                    |                                  |
              acceptance gate  ◄── engine.check ───────┘
```

A spec without an oracle drifts. An oracle without a spec cannot say what is out
of scope. `validation.md` is the hinge: it names the behavior ids and corpus
traces that prove each requirement, and the validator checks those ids against
the real pack.

## 2. Artifacts

```text
specs/
  constitution.md          # mission, principles, quality gates, non-goals
  roadmap.md               # phase | feature | status
  001-sdd-workflow/
    spec.md                # why, users, user stories, FR, SC, non-goals, questions
    plan.md                # approach, technical context, constitution check, decisions
    tasks.md               # ordered checklist, each task cites FR + file path
    validation.md          # FR -> BEH -> TR -> evidence; SC -> evidence; commands
```

The format is plain Markdown with YAML front matter and pipe tables. That is a
deliberate trade: a DSL would be stricter, but a table survives hand-editing by
humans and agents, reviews as a diff, and needs no runtime.

### Status ladder

`spec.md` front matter is the single source of the feature's stage. The roadmap
row must agree.

| Status | The artifact that must be complete | The check that becomes blocking |
|---|---|---|
| `draft` | templates only; placeholders allowed | structure only |
| `specified` | `spec.md` | requirements, stories, criteria, no placeholders in the spec |
| `planned` | `plan.md` | every principle checked; exceptions need evidence; no placeholders in the plan |
| `tasked` | `tasks.md` | every requirement covered by a task; tasks cite requirements |
| `implemented` | `validation.md` | every requirement and criterion evidenced; unfinished tasks warn |
| `accepted` | all four | no open questions, no unfinished tasks, zero errors |
| `rejected` | any | terminal; the roadmap must agree |

Move a feature with `python3 -m sdd status 001-demo tasked`, then run
`python3 -m sdd check`. A check is stage-scoped on purpose: a `specified` feature
is allowed to still have an unfilled plan, but a `planned` one is not.

### Ids

- `US-001` user story, `FR-001` functional requirement, `SC-001` success
  criterion, `T001` task. Ids are stable and never renumbered.
- Every requirement names a story, and every story has at least one requirement.
- Every task cites the requirements it advances (in parentheses is enough) and
  the file path it touches.
- Every requirement has a validation row and at least one task; every criterion
  has an evidence row, once the feature reaches `implemented`.

## 3. Commands

Run these from the behavior-pack checkout; pass `--root DIR` to target another
project.

```bash
# start a project (or add the SDD layer to one)
python3 -m sdd init

# scaffold the next feature; appends its roadmap row
python3 -m sdd new "Spec-driven development workflow" --owner yukun-wang

# emit a stage prompt for any coding agent
python3 -m sdd prompt specify 001-sdd-workflow

# validate everything; --strict also fails on warnings
python3 -m sdd check
python3 -m sdd check 001-sdd-workflow --json

# requirement -> story / task / behavior / trace
python3 -m sdd trace
python3 -m sdd trace 002-specd-seam --json

# what is next
python3 -m sdd next

# move one stage; keeps spec.md and roadmap.md in sync
python3 -m sdd status 001-sdd-workflow implemented
```

`./cli/sdd <command>` is a thin launcher, matching `./cli/bp`.

| Exit | Meaning |
|---|---|
| `0` | no violations (warnings are allowed unless `--strict`) |
| `1` | at least one violation (or a warning under `--strict`) |
| `2` | unusable input: missing root, missing feature, unreadable pack |

### Stages

`specify` → `clarify` → `plan` → `tasks` → `implement` → `validate` → `accept`.
`clarify` is optional but must come before `plan` when open questions affect a
requirement. Each prompt embeds the constitution, the relevant artifacts, the
hard rules, and the exact finish commands.

## 4. The bridge to the behavior pack

`validation.md` has two machine-checked tables:

```markdown
| Requirement | Behavior | Trace | Evidence |
|---|---|---|---|
| FR-001 | BEH-SPECD-001 | TR-0001, TR-0002 | `python3 -m engine.check` → 24 clean |

| Criterion | Evidence |
|---|---|
| SC-001 | `python3 -m engine.check` → `24 clean`, exit 0 |
```

When `pack/` exists (or `--pack DIR` is passed), `sdd check`:

- requires each cited `BEH-*` to exist in `pack/behaviors/*.yaml`;
- requires each cited `TR-*` to exist in `corpus/*.jsonl`;
- requires each cited trace to belong to the cited behavior in the corpus and to
  be one of that behavior's `examples` (the edge, not just the two ids);
- rejects a row that mixes `n/a` with a real behavior/trace, and a feature that
  mixes `n/a` rows with executable behavior rows;
- warns when a pack behavior or corpus trace is referenced by no validation row,
  and when `validation.md` is older than `spec.md`;
- resolves every `path.py::Class[::method]` reference in an evidence cell
  (including the test classes used by `n/a` features); a missing file, class, or
  method is an error;
- rejects an id that only exists in the spec.

It does **not** run the engine, freeze suites, or decide semantic equivalence.
Those stay with `engine.check`, `engine.frozen`, `engine.classify`, and the change
protocol. A feature with no executable behavior writes `n/a` for both cells and
supplies evidence — the validator distinguishes "not applicable" from
"forgotten".

The full behavior loop remains in [`docs/GUIDE.md`](GUIDE.md): boundary, corpus,
comparators, freeze, diff, change scope, known deviations, ambiguity.

## 5. Working with a coding agent

Any agent can run the workflow:

1. `python3 -m sdd next` — find the feature and stage.
2. `python3 -m sdd prompt <stage> <feature>` — paste the prompt into the agent.
3. Review the artifact, not just the code.
4. `python3 -m sdd check` — the agent's claim is checked mechanically.
5. For behavior changes: `engine.check` / `engine.frozen run` and the accepted
   change scope.

[`AGENTS.md`](../AGENTS.md) carries the short version for agents that read the
repository root on their own.

The prompt is not a sandbox. An agent can ignore it; that is why the check exists
and why acceptance is a separate, recorded stage.

## 6. Worked example

This repository self-hosts:

- [`specs/001-sdd-workflow`](../specs/001-sdd-workflow/spec.md) — the framework
  itself, 11 requirements, 12 tasks, `n/a` behavior (toolchain-only), accepted.
- [`specs/002-specd-seam`](../specs/002-specd-seam/spec.md) — the bundled legacy
  CLI, 12 requirements mapped to all 12 behavior ids and 24 corpus traces,
  accepted.

`python3 -m sdd check` must stay at zero errors; the repository's own
constitution makes that a quality gate.

## 7. Differences from Spec Kit and the course

| Concern | Spec Kit | This layer |
|---|---|---|
| Agent interface | slash commands installed per agent | `sdd prompt <stage>` emits a self-contained prompt |
| Artifact format | Markdown templates + scripts | Markdown + tables + deterministic parser |
| Governance | constitution + templates | constitution + `plan.md` check table with exceptions |
| Traceability | tasks/plan references | enforced FR → story/task/validation/SC, plus BEH/TR against the pack |
| Acceptance | implement + converge | `implemented` → `validate` → `accepted`, gated by `check` |
| Oracle | byo tests | the bundled behavior-pack engine and frozen suites |
| Extensibility | extensions, presets, bundles | edit the templates or add a validator rule |

The course's structure — mission / tech stack / roadmap as a constitution — is
collapsed into one `constitution.md` with principles and quality gates. That is
smaller, and the plan's constitution-check table gives it teeth.

## 8. Validation rules

Constitution:

- required sections: Mission, Principles, Quality gates, Non-goals;
- `version` and `ratified` in front matter;
- at least one `P<n>` principle and one `QG-<n>` gate;
- duplicate principle ids rejected.

Spec:

- front matter feature/title/status/phase/owner; status in the ladder;
- required sections; no duplicate `##` sections; `# Feature:` heading;
- requirements table with id/requirement/priority/story; priority is
  must/should/could/wont; story resolves; every story has a requirement;
- criteria table with unique ids; no placeholders at `specified`+.

Plan (`planned`+):

- required sections: Summary, Technical context, Constitution check;
- `spec: spec.md`;
- every principle exactly once; status `PASS`/`EXCEPTION`/`N/A`; exception
  evidence non-empty; unknown principles rejected.

Tasks (`tasked`+):

- at least one `- [ ] T001 ...`; unique task ids; every task cites a known
  requirement; every requirement covered; a task without a file path warns.

Validation (`implemented`+):

- every requirement mapped with evidence; every `BEH`/`TR` resolvable; the cited
  trace must belong to the cited behavior and be one of its examples; duplicate
  requirement rows are rejected; a real behavior requires at least one trace;
  `n/a` must cover both cells and still needs evidence; a feature may not mix
  `n/a` with executable behavior rows; stale `updated` warns; every criterion
  evidenced; evidence test references resolve to a real test class/function;
  unfinished tasks warn (error at `accepted`).

Roadmap:

- every feature listed once; status agrees with `spec.md`; no rows for missing
  features; phase is an integer.

## 9. Limits and non-goals

- **Structural, not semantic.** A well-formed, well-tabled bad spec passes. The
  validator cannot tell whether a requirement is useful; review and the behavior
  corpus can.
- **No code generation.** `sdd` never writes application code or calls a model.
- **No automatic acceptance.** `accepted` is a human decision recorded by
  `sdd status`; the gate is evidence, not consensus.
- **One feature directory per feature.** Splitting a feature across directories
  is not supported.
- **The prompt is advisory.** The check is the enforcement.
- **Behavior coverage is by reference, with a warning for orphans.** The bridge
  checks the cited edge and warns when a pack behavior or corpus trace is
  unclaimed; `--strict` can turn those warnings into a CI failure. It still does
  not judge semantic equivalence—use `engine.reconcile`/`engine.check` and
  `sdd trace` together.
- **Evidence is resolved, not executed.** `sdd check` verifies that a
  `path.py::Class[::method]` exists and is a test; it does not run it. CI runs
  `python3 -m unittest discover` and the engine gates separately.
- **Not a replacement** for the guide's boundary/corpus/freeze discipline, and
  not a license to edit frozen suites: those still need a change scope.

## 10. CI

```yaml
- run: python3 -m sdd check
- run: python3 -m unittest discover -s tests -t .
- run: |
    python3 -m engine.check \
      pack/systems/specd.boundary.yaml \
      pack/behaviors/specd.pack.yaml \
      corpus/specd.cli.jsonl \
      --source legacy/specd/specd.py
```

`--strict` is available for teams that want warnings (for example a task without
a file path) to fail CI. The default keeps the check useful while artifacts are
still being authored.
