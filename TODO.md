# TODO — behavior-pack

> Backlog for behavior-pack. **Done when** must be reproducible; a task is done
> only when its statement is true.

## P0 — Prove the data model first (no engine code)

- [x] **B-001 Pick the first seam** — 2026-12-04: chose A, the `specd` CLI
  (`docs/B-001-seam-selection.md`).
  Conditions: low blast radius, one to three known consumers, recordable
  traffic, no real PII, someone who understands the business, and describable in
  a few days.
  **Done when:** a one-page score of eight conditions picks one and explains why
  not the other two.
- [x] **B-002 Fill the boundary declaration** — `specs/systems/specd.boundary.yaml`,
  `unknowns: []`, all six exclusions classified with reasons.
  `specs/systems/<id>.boundary.yaml`: three faces, exclusions, state map,
  environment, comparators.
  **Done when:** `unknowns: []`, every store classified, every exclusion has a
  reason + risk_owner.
- [x] **B-003 Record 20 traces** — 23 traces at P0, 24 after `TR-0024` (pack v3),
  12 behaviors, replay clean (`ledger/2026-12-04-replay.md`).
  Covers happy path, 4xx, 5xx/timeout, idempotency, and downstream failure.
  **Done when:** 20 entries in `corpus/*.jsonl`, `sanitized: true`, replayable.
- [x] **B-004 Hand-write the comparator table** — `docs/B-004-comparators.md`,
  one normalization (`index.generated_at`) with a reason and an owner.
  **Done when:** every observable has a mode + rule; every normalization has a
  reason and an owner.
- [x] **B-005 Old vs. new manual diff + four classes** — `docs/B-005-diff-report.md`:
  1 declared + 1 regression + 1 ambiguity + 1 known deviation, 0 unexplained.
  **Done when:** zero unexplained diffs outside the declared behavior; at least
  one `declared change` classified correctly.
- [x] **B-006 Data-model conclusion** — `docs/B-006-conclusion.md`: P0 passes;
  MODEL v0 had seven gaps for CLI seams, to fix before P1.
  **Done when:** a one-page record of pass/fail signals. On failure, fix
  `MODEL.md` and retry; do not write the engine.

## P0.5 — Model revision (follow-up to B-006)

- [x] **B-007 Revise MODEL to v1** — 2026-12-04: all seven gaps in `MODEL.md` §9
  are landed; specd's boundary/pack/corpus are migrated; 23/23 replay clean.
  **Done when:** v1 is consistent with the existing specd artifacts; zero
  behavior change.

## P1 — Minimal engine

- [x] **B-010 Corpus loader + validation** (reject missing state/env; reject
  unsanitized prod) — `engine/corpus/loader.py`, `tests/engine/test_corpus_loader.py`
  (16 tests).
- [x] **B-011 Comparator registry executor** (exact / normalized / invariant /
  membership / distributional / sequence) — `engine/compare/registry.py`, 28 tests
  (44 total).
- [x] **B-012 Diff report + four classes** (regression / declared change /
  ambiguity / known deviation) — `engine/classify/`; change-scope data +
  JSON/Markdown report, 19 tests.
- [x] **B-013 Mechanical pack/boundary validation** (structure, references,
  `unknowns`, unclassified stores) — `engine/validate.py` + CLI, 17 tests.
- [x] **B-014 Reconciliation**: actual routes/pages/topics/stores vs. declared
  faces — `engine/reconcile.py` + `bp reconcile` (argparse choices,
  outcome/behavior/store coverage), exposed with feature/root overrides and run
  in CI as SC-004.

**Done when:** one command over a given `pack + corpus` outputs a machine-readable
diff report and the exit code distinguishes clean from regression.
**Achieved:** `python3 -m engine.check ...` (24 clean / exit 0), see
`docs/P1-engine.md`.

## P2 — Tests and regeneration

- [x] **B-020 Test generator**: generated from the pack, information-isolated,
  never reads the implementation; varies by agent/model — `engine/frozen/generator.py`
  (template generation, no model in the loop); 11 tests.
- [x] **B-021 Frozen suite**: binds behavior id + `since`; checked in per
  `pack@version` — `tests/frozen/specd.cli@1`, `@2`, and `@3` (24 cases), each 100% pass.
- [x] **B-022 Change protocol**: test changes need pack-diff authorization;
  weakening detection (hash / mutation score) — `engine/frozen/audit.py`: change
  authorization + removal/weakening blocks; 8 tests.
- [x] **B-023 N-version regeneration + ambiguity rate** — `engine/regenerate/`:
  regeneration prompt, pairwise diff, ambiguity rate; real experiment (two
  isolated implementers, 20 training / 3 held out): training 20/20, held-out 0/3,
  ambiguity 2/12; see `docs/B-023-regeneration-experiment.md`.
- [x] **B-024 Known-deviation ledger + expiry review** —
  `ledger/known-deviations.yaml` + `engine/known.py` (expiry check, 7 tests).
- [x] **B-025 Close the three pack gaps from the regeneration experiment** —
  `pack@2` specifies the `ctx --format card` rendering, the `render --check`
  bad-marker wording, and the `digest --baseline` diff format; suite v2 is
  checked in; `CHG-2` audits with 0 errors.
- [x] **B-026 Pin the title label and the multi-map separator** — `pack@3` names
  `title` and adds the multi-map card trace `TR-0024`; suite v3 has 24 cases;
  `CHG-3` audits with 0 errors.
- [x] **B-027 Omit an empty non-goals segment in the card** — `pack@4` makes the
  omission explicit; suite v4 has 24 cases; `CHG-4` audits with 0 errors.
- [x] **B-028 Round 3: pack@4, 21 training / 3 held-out** — A and B both
  24/24, held-out 3/3 each, ambiguity 0.000; evidence in
  `ledger/2026-12-05-regen3/`.

**Done when:** one seam can demonstrate three cases: refactor (old tests all
green), increment (new tests pass, old zero diff), and behavior change (only
declared failures).
**Achieved:** `tests/engine/test_p2_scenarios.py`; the increment scenario uses a
temporary `pack@2`.

## P3 — Experience and productization

- [x] **B-030 CLI**: `bp check` / `bp diff` / `bp regen` / `bp accept` —
  `cli/bp.py` (also `python3 -m cli`); 8 tests.
- [x] **B-031 Metrics** — `bp metrics` reports flaky, ambiguity, diff noise,
  human minutes, and mutation score (`--mutants`); 8 tests.
- [x] **B-032 app** — won't do (2026-12-07): the specification/behavior loop is
  the deliverable; no UI shell is planned.

## P4 — SDD front-end

- [x] **B-040 Constitution, roadmap, and status ladder** — `specs/constitution.md`
  (8 principles, 7 quality gates), `specs/roadmap.md`, and the
  `draft → specified → planned → tasked → implemented → accepted` ladder.
  **Done when:** every accepted feature agrees with its roadmap row.
- [x] **B-041 Scaffolding** — `sdd/scaffold.py`: `init`, `new` (next number,
  four artifacts, roadmap row), and `status` (spec + roadmap together).
  **Done when:** a fresh temp project can `init → new → check` cleanly.
- [x] **B-042 Validator** — `sdd/check.py`: constitution/roadmap/spec/plan/
  tasks/validation structure, ids, placeholders by stage, traceability, and
  stage-gated coverage. Exit 0/1/2, `--json`, `--strict`.
  **Done when:** each broken fixture names its rule and fails.
- [x] **B-043 Behavior-pack bridge** — the feature's `behaviors.yaml` links each
  behavior to `requirements: [FR-...]`; examples must exist in the feature's
  `corpus.jsonl` and belong to the behavior. Validation carries evidence only.
  **Done when:** an unknown FR/BEH/TR link fails; a valid one passes.
- [x] **B-044 Trace and prompts** — `sdd/trace.py` (requirement matrix, coverage,
  gaps) and `sdd/prompt.py` (seven stages, self-contained prompts).
  **Done when:** `002-specd-seam` traces 12/12 requirements to behaviors/traces.
- [x] **B-045 CLI** — one `bp` entry point: `bp spec ...` for SDD,
  `bp check|reconcile|diff|regen|freeze|accept|metrics` for behavior.
  **Done when:** all commands return documented exit codes.
- [x] **B-046 Self-host the workflow** — `specs/002-specd-seam` is accepted and
  the repository's own `bp spec check` is clean.
  **Done when:** `bp spec check` reports 0 errors.
- [x] **B-047 Merge the front and back** — boundary is shared at
  `specs/systems/`; behaviors, corpus, spec, plan, tasks, and validation live in
  `specs/<feature>/`; FR ↔ BEH is direct; validation is evidence only; the
  duplicate self-spec `001-sdd-workflow` and the second CLI were removed.
  **Done when:** `bp spec check` is clean, `bp check --feature 002-specd-seam` is
  25 clean, and the full suite passes.
- [x] **B-048 Keep implementation metadata out of frozen suites** — move the
  implementation source/commit to `runner.yaml` (never frozen); the generator
  strips top-level `source`/`implementation`/`runner` and upstream `entry` from
  the boundary/pack snapshots. A frozen suite is an oracle, not an implementation
  record.
  **Done when:** a freshly frozen `pack.json`/`boundary.json` contains no
  implementation path; regression test in `tests/engine/test_frozen_suite.py`.
- [x] **B-049 Wire the known-deviation ledger into `bp check`** — `engine.check`
  accepts `--known-deviations`; `bp check` loads
  `ledger/known-deviations.yaml` by default. Open entries name `behaviors`, so a
  matching diff classifies as `known deviation`, not `regression`.
  **Done when:** a mutated TR-0008 is recorded as KD-001 and exits 0.
- [x] **B-050 Sanitize historical frozen suites** — remove the implementation
  `source`/upstream `entry` from `specd.cli@1..4` boundary snapshots, update
  manifest/suite hashes, and record the old → new hashes in
  `ledger/2026-12-06-suite-sanitization.md`.
  **Done when:** no checked-in frozen snapshot contains the old implementation
  path, and the suites still load/run/audit.
- [x] **B-051 Keep frozen suites reproducible** — strip behavior `requirements`
  (SDD metadata) from the frozen pack snapshot, like `source`/`entry`. A fresh
  freeze of the live contract reproduced `specd.cli@4` at the time and now
  reproduces `specd.cli@6`; `build_kit.py` gained `--suite` so rounds 2 and 3
  can be rebuilt from their snapshots.
  **Done when:** a live freeze hash equals the current suite, and `build_kit.py --suite`
  rebuilds the round-2 (20 training) and round-3 (21 training) kits.

**Done when:** one feature demonstrates the whole slice (specified → planned →
tasked → implemented → accepted) and its evidence resolves through the same
feature's behavior contract, corpus, and frozen suite.
**Achieved:** `bp spec check` → 1 accepted feature, 0 errors; `bp spec trace` →
12/12 requirements complete; full suite 259 tests.

## P5 — Review hardening (2026-12-07)

- [x] **B-052 Make behavior commands root-portable** — `bp check/reconcile/diff/regen/accept/freeze/metrics`
  take `--root`; feature, suite, source, ledger, and output paths resolve against
  the target project, not this checkout. Tested with a copied fixture project.
- [x] **B-053 Harden the runner** — per-trace timeout, allowlisted child
  environment, and before/after fingerprints for every read-only `state.paths`.
  A changed input or a hung implementation is an error, not a diff.
- [x] **B-054 Narrow known deviations** — entries may declare `traces` and a
  `match: {path, contains|regex|equals}` signature; `bp check` rejects unknown
  behaviors/traces/comparator paths and blocks entries whose `review_by` passed.
- [x] **B-055 Block unapproved change scopes** — a `declared change` under a
  `proposed` scope exits 1 by default; `--allow-proposed` is the explicit preview
  switch. A CI job can no longer pass a change that was never accepted.
- [x] **B-056 Close the `hash-order-independent` oracle gap** — add `TR-0025`
  (reordered fixture), `pack@5`, `CHG-5`, and `tests/frozen/specd.cli@5`
  (25 cases); the `canon` sort-key mutation is now killed. Both independent
  implementations pass 25/25 (`ledger/2026-12-07-accept-CHG-5.md`).
- [x] **B-057 Mutation runner** — `engine/mutation.py` + `mutations/specd.yaml`:
  nine declarative mutants, all killed by `specd.cli@6` (score 1.0); the
  `canon` sort-key mutant is killed only by the new `TR-0025`. `bp metrics
  --mutants` reports the score; evidence in `ledger/2026-12-07-mutation-specd.json`.
- [x] **B-058 Distribution and CI** — `pyproject.toml` exposes the `bp` console
  script; `.github/workflows/checks.yml` runs QG-01…07 on Python 3.10 and 3.13.
- [x] **B-059 Licensing** — won't do (2026-12-07): personal project, not
  published; no `LICENSE` is added and public adoption is out of scope. The
  vendored seam stays a test fixture.

- [x] **B-060 Cross-OS determinism** — `.gitattributes` pins LF; frozen/report
  writes use `newline="\n"`; the runner forces UTF-8; the vendored seam renders
  diagnostics with `/`; CI matrix covers Ubuntu/Windows/macOS × Python 3.10/3.13.
  Linux gates stay 25/25, 9/9, 259 tests; see `ledger/2026-12-07-posix-portability.md`.
- [x] **B-061 Record the first Windows/macOS CI run** — run
  [47815772858](https://github.com/wy900416/behavior-pack/actions/runs/47815772858)
  passed all six jobs (Ubuntu/Windows/macOS × Python 3.10/3.13), including the LF
  and freeze-reproducibility assertions.

- [x] **B-062 Make the frozen suite self-contained** — `bp freeze` expands
  every trace's `state.paths`, copies the fixtures into the suite, records
  `requires` hashes and a `.bp-root` marker. The initial runner defaulted to the
  suite directory; B-066 replaced that with an isolated materialized root. A
  copied `specd.cli@6` runs 25/25; a deleted fixture reports
  `missing fixture: ...` (exit 2), not a regression. `CHG-6`/pack@6 froze @6;
  @5 stays as the historical pre-bundle suite. Evidence:
  `ledger/2026-12-07-oracle-and-gates.md`; CI run
  [47819826295](https://github.com/wy900416/behavior-pack/actions/runs/47819826295)
  passed all six jobs.
- [x] **B-063 Gate `accepted` on a clean check** — `bp spec status ... accepted`
  now runs `bp spec check` for that feature first; errors refuse the move and
  restore the previous spec/roadmap, while `--force` records
  `forced: accepted with N error(s)`. Backwards moves also require `--force`.
  Evidence: `ledger/2026-12-07-oracle-and-gates.md`.
- [x] **B-064 Reject a feature number in `bp spec new`'s title** — `bp spec new
  003-demo` now fails with a clear message instead of creating `001-003-demo`.
  Evidence: `ledger/2026-12-07-oracle-and-gates.md`.
- [x] **B-065 Document the `requirements` stripping tradeoff** — WORKFLOW and
  MODEL now state that a frozen suite proves behavior, not FR coverage; use
  `bp spec trace` for the matrix.
- [x] **B-066 Remove the hidden suite-root marker requirement** — self-contained
  suites now materialize verified fixtures into an isolated execution root,
  create `.git` from the declared boundary environment, and never expose
  `.bp-root` to an implementation. The three pack-only implementations from
  regen3 all pass `specd.cli@6` without relying on the reference patch. Evidence:
  `ledger/2026-12-08-suite-execution-root.md`.
- [x] **B-067 Expose reconciliation on the main CLI** — `bp reconcile` now
  resolves a feature contract or explicit boundary/pack/corpus/source paths,
  supports `--root`, blocks undeclared or missing commands, and runs in CI.
  Operational Chinese engine/P2 docs now use the merged feature paths. Evidence:
  `tests/cli/test_bp.py` and `.github/workflows/checks.yml`.
- [x] **B-068 Bootstrap an existing repository for Copilot CLI** — `bp adopt`
  additively installs the SDD workspace, a managed `AGENTS.md` bridge,
  Copilot instructions, and the `behavior-pack` custom agent/skill. It preserves
  existing files, supports `--dry-run`, and updates only generated files on
  subsequent runs. Evidence: `tests/sdd/test_adopt.py` and
  `tests/cli/test_bp.py`.
- [x] **B-069 Discover behavior from an existing implementation** — `bp
  discover` emits a brownfield prompt that inventories an existing seam, writes
  its boundary/behaviors/corpus/runner metadata, verifies the baseline, and stops
  for human review before acceptance. The generated Copilot agent routes existing
  code to this workflow. Evidence: `tests/sdd/test_discover.py` and
  `tests/cli/test_bp.py`.
- [x] **B-070 Define the acceptance policy and trust boundary** —
  [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) and the accepted
  [`specs/003-acceptance-policy/spec.md`](specs/003-acceptance-policy/spec.md)
  distinguish structural validation, behavioral verification, feature
  acceptance, and merge/release authorization; define executable versus
  docs-only checks, actors, exceptions, and agent-writable versus trusted
  records; and name repository/host controls. A local status field is not
  identity. Evidence: `specs/003-acceptance-policy/validation.md`.
- [x] **B-071 Bind verification evidence to exact inputs** — `engine/evidence.py`
  and `bp evidence record|verify` record candidate commit/content, feature and
  contract/boundary/corpus/suite/runner/fixture hashes, runner version,
  environment identity, selection, observations, check results, exceptions, and
  a deterministic evidence ID. Code, fixture, comparator, commit, or other
  input changes invalidate old evidence; filtered runs cannot satisfy full
  coverage. Evidence: `tests/engine/test_evidence.py`.
- [x] **B-072 Gate executable acceptance on verification** — `bp spec status
  <feature> accepted` now runs structure plus the acceptance policy. Executable
  features require fresh full evidence and reconcile requirement coverage with
  the frozen oracle; missing/stale/filtered evidence and regressions are
  refused. Docs-only features follow an explicit structural/coverage policy and
  prose evidence commands are never executed. Evidence:
  `tests/engine/test_acceptance.py`.
- [x] **B-073 Keep overrides distinct from ordinary passes** — `--force` is
  local and non-trusting; proposed-scope previews are non-accepting; N/A applies
  only to docs-only optional checks; known deviations and `ledger/exceptions.yaml`
  waivers are visible, attributable, scoped, expiring, and never ordinary
  acceptance. Evidence: `engine/exceptions.py` and
  `tests/engine/test_acceptance.py`.
- [x] **B-074 Protect the oracle and acceptance records in CI** — `.github/CODEOWNERS`
  and `bp protect` require review for contract/comparator/corpus/suite/change/
  approval/gate paths, audit base→candidate suites with accepted scopes from the
  base branch, block suite deletion/mutation, deviation widening, self-accepted
  scopes, and candidate edits to approval records. Host-required protections are
  documented in `docs/ACCEPTANCE.md`. Evidence: `tests/engine/test_protection.py`.
- [x] **B-075 Provision and audit GitHub host protection** — `docs/GITHUB_PROTECTION.md`
  gives ordered GitHub UI and `gh api`/REST steps for default-branch rulesets,
  required matrix status checks, CODEOWNERS review, read-only Actions tokens,
  protected `release` environments, rollout, rollback, and troubleshooting.
  `bp hostcheck` audits live GitHub settings (read-only) or an offline state
  snapshot, derives required check names from `.github/workflows/checks.yml`,
  and rejects missing/weakened protection. Evidence:
  `tests/engine/test_hostprotection.py` and the accepted
  `specs/004-github-host-protection/spec.md`.
- [x] **B-076 Gate every accepted feature in CI** — `bp evidence record --all
  --out-dir DIR` records full evidence for every accepted feature and excludes
  the aggregate evidence directory from candidate identity; `bp spec gate --all
  --evidence-dir DIR` evaluates the docs-only/executable policy for the same
  discovered set, reports compact per-feature decisions, and rejects filters or
  previews. CI no longer hard-codes accepted feature IDs. Evidence:
  `tests/engine/test_continuous_acceptance.py` and the accepted
  `specs/005-continuous-acceptance-ci/spec.md`.
- [x] **B-077 Emit and verify content-addressed acceptance records** —
  `bp spec gate --all --record PATH` writes a
  `behavior-pack.acceptance-record/v1` record binding candidate
  commit/content, policy, evidence IDs, per-feature decisions/exceptions, and
  issuer context with a deterministic `record_id`;
  `--verify-record PATH` rejects tampering, stale candidates, evidence-dir
  mismatch, and disagreement with a fresh accepted-set gate. CI issues,
  verifies, and uploads the record as an artifact; host review/storage remains
  the authority. Evidence: `tests/engine/test_continuous_acceptance.py` and the
  accepted `specs/006-acceptance-records/spec.md`.
- [x] **B-078 Support configurable non-Python runners** — `runner.yaml` accepts
  optional `interpreter` (argv prefix, default `sys.executable`, empty list for
  direct execution) and explicit `commands` for non-Python reconciliation.
  `bp check`, frozen-suite execution, evidence, and acceptance use the
  configured prefix with existing timeout/environment/read-only protections;
  non-Python without commands fails reconciliation and acceptance. Evidence:
  `tests/engine/test_nonpython_runner.py`, `tests/engine/test_runner.py`, and
  the accepted `specs/007-configurable-runners/spec.md`.
- [x] **B-079 Bind mutation evidence to verification and acceptance** —
  `runner.yaml` may declare `mutants`; evidence records a bound advisory
  `mutation-check` with killed/survived counts, score, survivor IDs, and
  review-required status. Survivors are visible human-review items and do not
  become an automatic gate; missing/malformed mutation input, stale mutation
  inputs, or edited mutation summaries fail verification/acceptance. The
  worked example includes `mutations/specd.yaml`, and runner metadata is
  review-protected. Evidence: `tests/engine/test_mutation_evidence.py` and the
  accepted `specs/008-mutation-evidence/spec.md`.
- [x] **B-080 Support multi-file mutation targets** — each mutation's `file` is
  resolved and validated inside the project root; the runner copies the project
  tree to an isolated mirror, applies/restores the target per mutant, runs the
  frozen suite from the mirrored entrypoint, and preserves relative imports.
  `bp metrics --mutants`, evidence mutation-check, and the standalone mutation
  CLI pass project root/interpreter correctly; the checkout is never mutated.
  Evidence: `tests/engine/test_multi_file_mutations.py` and the accepted
  `specs/009-multi-file-mutations/spec.md`.
- [x] **B-081 Isolate Python bytecode caches between mutation runs** — the
  mutation runner snapshots baseline project bytecode, restores each target,
  and purges generated `__pycache__`/`.pyc`/`.pyo` caches from the isolated
  mirror after every mutant for every runner. Python runs (via the
  `is_python_runner` heuristic) also disable bytecode writing
  (`PYTHONDONTWRITEBYTECODE=1`) through an explicit child-environment override
  on `engine.frozen.run_suite`; non-Python child environments and the default
  allowlist are unchanged, and baseline project bytecode is preserved. Stale
  bytecode can no longer cause a false kill or a false survivor between
  same-length mutants, while result schema, failing trace IDs, advisory
  evidence semantics, and checkout immutability remain intact. Evidence:
  `tests/engine/test_mutation_cache.py`, `tests/engine/test_runner.py`,
  `tests/engine/test_nonpython_runner.py`, and
  `specs/010-mutation-cache-isolation/spec.md`.

## Decisions (2026-12-07)

The eight open questions are closed for this project's scope:

- **Boundary ownership** — the repository owner signs the boundary; an empty
  `owner` or an unclassified exclusion is invalid (`engine/validate.py`). A
  boundary without an owner cannot be declared.
- **Corpus source and sanitization** — the corpus is hand-recorded
  (`source: hand`, `sanitized: true`); a `prod` capture must be sanitized or the
  loader rejects it. Production intake is out of scope.
- **UI equivalence** — N/A: the seam is a CLI; no UI face is declared.
- **Async ordering** — `sequence` is the default; an unordered relaxation needs
  `rule` + `reason` + `owner` in the comparator.
- **Known bugs** — keep by default, but only as an explicit
  `ledger/known-deviations.yaml` entry with a behavior, owner, and `review_by`
  (KD-001). A diff that is not listed is a regression, never a silent keep.
- **Test weakening** — frozen hashes plus change authorization, with the
  mutation score as advisory evidence: `bp metrics --mutants` highlights the
  score and a human reviews it before acceptance. Not an automatic gate.
- **Regeneration worker** — model-agnostic: regeneration happens outside this
  repository, so there is no Copilot SDK lock-in.
- **Shared state** — N/A: the declared seam has `downstream: []` and read-only
  state; a shared store would be a new boundary.

## Out of scope

- Do not extend a legacy spec store's `validate → demote` lifecycle
- Do not build the app/UI first
- Do not build the regeneration engine first
