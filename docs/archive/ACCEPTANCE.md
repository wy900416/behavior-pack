> **Archived (v1 governance)**: This document describes the removed v1 acceptance
> governance layer (`engine/evidence.py`, `engine/acceptance.py`,
> `engine/exceptions.py`, `engine/hostprotection.py`, removed in commit `6d6ad93`).
> It is replaced by direct deterministic checks (`bp spec check`, `bp check`,
> `bp reconcile`, `engine.frozen run`), `bp protect`, `bp obligations plan`, and
> `.github/workflows/trusted-verifier.yml`.

# Acceptance policy and trust boundary

> Governing decisions for TODO B-070 through B-079. The machine-readable
> implementations are `engine/evidence.py`, `engine/acceptance.py`,
> `engine/exceptions.py`, `engine/protection.py`, and the `bp evidence`,
> `bp spec gate`, and `bp protect` commands.

## 1. Four distinct decisions

A green command is not an acceptance decision, and an accepted feature is not
by itself authorization to merge or release.

| Layer | Question | Produced by | Proves | Does not prove |
|---|---|---|---|---|
| Structural validation | Are the SDD artifacts well formed, explicit, and traceable? | `bp spec check` | Sections, ids, tasks, validation rows, plan checks, contract links | That the implementation behaves correctly |
| Behavioral verification | Do the exact candidate inputs produce the declared behavior? | `bp evidence record` / `bp evidence verify` | Exact input identity, full selection, observations, check results, oracle reconciliation | That a human authorized the change |
| Feature acceptance | Does this feature satisfy the policy for its kind, including authorized exceptions? | `bp spec gate`; `bp spec status ... accepted` uses the same evaluator | Acceptance policy satisfied for the bound candidate and evidence | That the repository reviewer approved the merge |
| Merge/release authorization | May this commit land or ship? | Repository host: protected branch/ruleset, required checks, CODEOWNERS review, release environment | Attributed approval by authorized actors | Correctness beyond the checks performed |

**A local `status: accepted` field is agent-writable metadata. It is never
acceptance identity.** CI and release controls must recompute verification from
the candidate commit and must not trust a status field, a local JSON file, or a
candidate-edited approval record as authority.

## 2. Feature kinds and required checks

The feature kind is derived from the presence of the executable contract, not
from a status flag:

- **Executable**: both `behaviors.yaml` and `corpus.jsonl` are present.
- **Docs-only**: neither file is present.
- **Invalid**: only one is present, the contract is malformed, or validation
  links are broken.

### Executable features

All of these checks are required. A filtered inner-loop run is useful evidence
for a developer but is recorded with `selection.full: false` and cannot satisfy
acceptance.

| Check | Command/source | Requirement |
|---|---|---|
| `spec-check` | `bp spec check <feature>` | 0 errors, no placeholders, complete tasks, validation rows |
| `requirement-coverage` | requirement -> task/evidence/behavior/trace matrix | every FR and SC covered; every behavior has known requirements and examples |
| `oracle-reconciliation` | live contract vs frozen suite | boundary/comparators, sanitized pack, corpus, cases, and bundled fixture hashes all agree; every FR-linked behavior is in the frozen oracle |
| `behavior-check` | `bp check --feature <feature>` (full selection) | no regressions; no unapproved declared changes; known deviations are explicit exceptions |
| `reconcile` | `bp reconcile --feature <feature>` | declared commands, outcomes, behaviors, stores agree with source and corpus |
| `frozen-suite` | `python3 -m engine.frozen run tests/frozen/<suite> --source ...` (full selection) | 0 unexcused failures; known deviations are explicit exceptions |

Requirement coverage and the frozen oracle are reconciled: a trace matrix
without a matching frozen suite does not prove the oracle exists, and a passing
frozen suite without FR -> BEH -> TR coverage does not prove the requirements
are protected.

If `runner.yaml` declares `mutants`, evidence also records a bound advisory
`mutation-check`. Survivors produce `status: review`, `review_required: true`,
survivor IDs, and a review warning; they are visible in evidence and acceptance
records but do not become an automatic gate. Missing/malformed mutation input,
stale mutation/source/suite inputs, or an edited mutation summary fails
verification.

### Docs-only features

The explicit docs-only policy requires:

1. `bp spec check <feature>` reports 0 errors.
2. Every FR maps to at least one completed task and a non-empty validation
   evidence row.
3. Every SC has a non-empty validation evidence row.
4. Test references in prose resolve structurally when they use the supported
   `path.py::Class::method` form.
5. A human reviewer approves the merge under the repository's normal review
   policy.

No `behaviors.yaml`, `corpus.jsonl`, `runner.yaml`, reconciliation, or frozen
suite is required for a docs-only feature. Behavior checks are recorded as
`not_applicable` with `required: false`, never as a skipped required check.

**The acceptance gate never executes commands embedded in `validation.md` or
any other prose artifact.** Only built-in checks run. A prose command is
supporting documentation for a human reviewer, not a program the gate silently
runs.

## 3. Evidence and exact input identity

`bp evidence record --feature <feature>` writes a canonical
`behavior-pack.evidence/v1` record. `bp evidence verify` recomputes the identity
and rechecks recorded observations against current inputs without re-running
arbitrary prose.

The record contains:

- `candidate.commit`, `candidate.working_tree`, and
  `candidate.content_sha256`;
- feature artifact hashes; boundary/comparator, contract, corpus, runner,
  implementation source, fixture, frozen-suite manifest/files/`requires`,
  change-scope, and known-deviation hashes;
- `runner.version`, Python/platform details, and the runner child-environment
  identity;
- selection (`full`, selected cases, total, filters);
- per-check results and raw observations;
- visible exceptions and a deterministic `evidence_id`.

Local status/update metadata in feature Markdown, the roadmap, `ledger/evidence`,
and `ledger/acceptance` are excluded from candidate identity so a status
transition or writing the evidence file does not invalidate the same content.
Everything that can change the result remains bound.

Changing any of the following makes the record stale:

- implementation code or other candidate content;
- the candidate commit;
- a fixture or declared read-only input;
- a comparator or boundary declaration;
- the contract, corpus, runner metadata, frozen suite, or known-deviation
  ledger;
- the runner version or environment identity.

Repeating a verification with identical inputs and deterministic observations
produces the same evidence ID. Raw observations remain in the record for audit;
for an explicitly normalized clock field, the observation value may differ
while the input identity and verdict remain comparable.

### Acceptance records

`bp spec gate --all --record PATH` converts an all-feature gate result into a
`behavior-pack.acceptance-record/v1` record. The record contains:

- a deterministic `record_id` (hash of the record without that field);
- candidate commit/content digest, policy, evidence directory, and overall
  decision/summary;
- each accepted feature's kind, decision, evidence ID, required checks,
  exceptions, and compact check statuses;
- `issuer` metadata (`local` or `ci`, plus GitHub repository/workflow/run/actor
  fields when available);
- an explicit statement that this is a verification attestation, not
  merge/release authority.

`bp spec gate --all --verify-record PATH` recomputes the record ID, candidate
identity, and fresh accepted-set gate. Edited records, stale candidates,
evidence-directory mismatches, omitted/extra features, changed decisions, and
failed gates are rejected. The issuer fields are audit context, not
cryptographic identity: trusted storage and reviewer identity remain
host-controlled.

## 4. Overrides, exceptions, and non-ordinary outcomes

| Mechanism | Ordinary acceptance? | Behavior |
|---|---|---|
| Clean required checks | Yes | `decision: accepted`, `ordinary: true` |
| `--force` on `bp spec status` | **No** | Local status escape hatch only; prints `forced` and creates no trusted acceptance; `bp spec gate` still rejects |
| `--allow-proposed` / proposed change scope | **No** | Preview only; evidence has `status: preview` and `acceptance_eligible: false` |
| `not_applicable` | Only docs-only optional checks | Required checks cannot be marked N/A; executable checks cannot use docs-only N/A |
| Known deviation ($KD-*) | **No** | Run with `bp check` and the frozen-suite check, scope-narrowed by behavior/trace/match; owner and `review_by` must be current; result is `accepted_with_exceptions` |
| Check waiver ($EX-*) | **No** | Only from `ledger/exceptions.yaml`; names feature, check, reason, owner, `approved_by`, scope, grant date, expiry; rejected if expired, revoked, wrong feature/check/commit, or outside behavior/trace scope |
| Missing runner or skipped required check | **No** | Blocks ordinary acceptance; only a valid scoped waiver can produce a visible non-ordinary result |

`spec-check`, `requirement-coverage`, and `oracle-reconciliation` are
non-waivable. A behavior regression needs a narrowed known deviation; weakening
the suite or comparator is a contract change, not a waiver.

`ledger/exceptions.yaml` is created only when an authorized waiver is needed and
is then a trusted approval record on the base branch:

```yaml
version: 1
exceptions:
  - id: EX-001
    feature: 002-specd-seam
    check: reconcile
    reason: command surface is assembled dynamically
    owner: feature-owner
    approved_by: repo-maintainer
    granted: 2026-12-16
    expires: 2027-01-15
    status: active
    scope:
      commits: [0123456789abcdef0123456789abcdef01234567]
```

`scope` accepts `commits`, `behaviors`, and/or `traces`. A behavior/trace-scoped
grant applies only when the failing items are fully inside that scope. A
missing/whole-check waiver normally uses a commit scope so its validity is
bounded to an exact candidate.

## 5. Actors and approval authority

Identity is established by the repository host (for example, a GitHub account
with CODEOWNERS/review permission and branch protection), not by a string in a
local file.

| Actor/role | May write | May approve |
|---|---|---|
| Implementing agent or feature author | Code, tests, spec/plan/tasks/validation proposals, proposed boundary/contract/corpus/suite changes, evidence drafts | Nothing on its own behalf; cannot self-approve change scopes, exceptions, acceptance records, or merge |
| Feature owner | Feature specification and implementation artifacts | Proposes acceptance and exceptions; may review feature-scoped content when not the sole author |
| Boundary owner | Boundary declaration proposals | Boundary, comparator, state, and exclusion changes; risk acceptance |
| Contract/oracle owner | `behaviors.yaml`, corpus, frozen-suite changes | Accepted change scopes, suite changes, and oracle integrity |
| Acceptance/repository maintainer | Trusted acceptance and exception records | Feature acceptance, known-deviation widening, check waivers, and merge authorization |
| CI | Generates verification evidence, runs checks, reports decisions | Cannot author policy or approve its own changes; enforces deterministic checks |
| Release approver | Release environment approval | Release/deployment authorization under protected environment rules |

## 6. Agent-writable versus trusted records

| Record | Classification | Why |
|---|---|---|
| `specs/*/{spec,plan,tasks,validation}.md` | Agent-writable | Intent and evidence text; structural validator constrains it |
| `behaviors.yaml`, `corpus.jsonl`, `runner.yaml` | Agent-writable **proposal** | Contract/runner work; interpreter, commands, and mutation-file changes are execution inputs and require review |
| Source, tests, scripts, `validation.md` commands | Agent-writable | Implementation; never executed as prose by the gate |
| `changes/*.yaml` with `status: proposed` | Agent-writable proposal | Preview only |
| `changes/*.yaml` with `status: accepted` | **Trusted record** | Must exist on the protected base branch; candidate cannot accept its own scope |
| `tests/frozen/**` | **Trusted oracle** | Immutable checked-in suite; changes require new suite version + accepted base change |
| `ledger/known-deviations.yaml` | **Trusted exception record** | Narrowing/closing can be reviewed; widening cannot be self-approved |
| `ledger/exceptions.yaml` | **Trusted approval record** | Must be merged separately; candidate edits are rejected |
| `ledger/acceptance/**` | **Trusted acceptance record** | CI/host-issued content-addressed record; candidate edits are rejected |
| `engine/**`, `sdd/**`, `cli/**`, `.github/workflows/**`, `.github/CODEOWNERS` | **Protected checks** | Must be reviewed as gate code; requires host CODEOWNERS/ruleset enforcement |
| `ledger/evidence/<feature>.json` | Untrusted candidate evidence | Recomputable input; never accepted as approval |

## 7. Repository and CI controls

### In this repository

- `.github/CODEOWNERS` assigns review ownership for boundary/comparator,
  contract/corpus, frozen-suites, change scopes, deviations, exceptions,
  acceptance records, gate code, and CI workflows.
- `.github/workflows/checks.yml` runs structural checks, the full behavior and
  frozen-suite checks, `bp evidence record`/`verify`, `bp spec gate`, and
  `bp protect --base <base> --head <candidate>`.
- `bp protect` applies the existing suite-change audit to the trusted base and
  candidate suites using only accepted change scopes that already exist on the
  base branch. It blocks suite deletion/in-place mutation, removal of cases,
  comparator weakening, deviation widening, and candidate edits to
  acceptance/exception records.
- `bp spec status <feature> accepted` runs structural validation and the
  acceptance policy. `--force` is explicitly local and non-trusting.

### Requires host configuration

These cannot be enforced by repository files alone and must be configured on
the Git/GitHub host. The exact UI/API procedure, payloads, rollout order,
rollback, and troubleshooting are in
[`GITHUB_PROTECTION.md`](GITHUB_PROTECTION.md):

1. Protect the default branch (or equivalent ruleset) against direct pushes and
   force pushes.
2. Require CODEOWNERS review for every protected path above, with stale-review
   dismissal on new commits and at least one approval from a trusted owner who
   is not the implementer.
3. Make the CI jobs (`bp spec check`, `bp evidence verify`, `bp spec gate`,
   `bp protect`, the frozen-suite run, and framework tests) required status
   checks.
4. Restrict who may modify workflow files, rulesets, CODEOWNERS, and gate code;
   require review from the `ci-owner`/`gate-owner` roles.
5. Protect release environments/tags with required reviewers and restrict
   deployment secrets to that environment.
6. Use the base branch's accepted change scopes and exception ledger when
   evaluating a candidate. A pull request that edits its own acceptance or
   exception record must not gain trusted status.
7. Issue trusted acceptance records from CI or a protected-branch workflow, not
   from an implementation candidate checkout.

After configuring the host, verify the live state read-only:

```bash
python3 -m cli hostcheck --repo wy900416/behavior-pack --branch master --json
```

`bp hostcheck` requires a token with read access to rulesets/Actions/environments
and never changes GitHub settings. See
[`GITHUB_PROTECTION.md`](GITHUB_PROTECTION.md) §7.

Without these host controls, local commands can prove verification freshness,
but cannot prove who approved the merge or release.

## 8. Operating procedure

```bash
# Executable feature, after committing the candidate content:
bp evidence record --feature <feature>
bp evidence verify --feature <feature>
bp spec gate <feature>

# Bind the transition to fresh evidence:
bp spec status <feature> accepted --evidence ledger/evidence/<feature>.json

# Docs-only feature:
bp spec check <feature>
bp spec gate <feature>
bp spec status <feature> accepted

# CI / repository-wide accepted set:
bp evidence record --all --out-dir ledger/evidence
bp spec gate --all --evidence-dir ledger/evidence \
  --record ledger/acceptance/acceptance.json --json
bp spec gate --all --verify-record ledger/acceptance/acceptance.json --json

# CI protection (base is trusted):
bp protect --base origin/main --head HEAD
```

If evidence is stale, missing, filtered, for another commit, or reports a
regression, acceptance is refused. If a legitimate divergence is covered by an
accepted exception, the result is attributable and visible as
`accepted_with_exceptions`, never as an ordinary pass.

`--all` operates only on features whose spec status is `accepted`; it does not
treat draft or rejected features as accepted. It rejects `--feature`, `--out`,
`--trace`, `--behavior`, `--limit`, `--change`, and `--allow-proposed` so an
aggregate result always means full coverage of the accepted set.
