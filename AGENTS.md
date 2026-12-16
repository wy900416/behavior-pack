# AGENTS.md — operating behavior-pack

A feature is one vertical slice: its specification and its executable behavior
contract live in `specs/<feature>/`. **SDD** records intent before code;
**behavior-pack** freezes and verifies behavior. Do not weaken one to satisfy the
other.

## Start here

1. Find the current work: `bp spec next`.
2. For a new feature: `bp spec new "Title" --owner NAME`.
3. For the current stage: `bp spec prompt <stage> <feature>` and follow it.
4. Read [`specs/constitution.md`](specs/constitution.md) when a stage or check
   needs it, and open the relevant section of
   [`docs/WORKFLOW.md`](docs/WORKFLOW.md) only when you need a format or command
   detail.

Stages: `specify` → `clarify` → `plan` → `tasks` → `implement` → `validate` →
`accept`. Status lives in `specs/<feature>/spec.md`; move it with
`bp spec status <feature> <status>`.

## What to write

- `spec.md` — why, users, stories (`US-`), requirements (`FR-`), criteria
  (`SC-`), non-goals, open questions. A requirement must be observable and
  testable.
- `plan.md` — approach, technical context, a Constitution check row for **every**
  principle (PASS / EXCEPTION with evidence / N/A), decisions with alternatives.
- `tasks.md` — ordered `- [ ] T001 ...` tasks; each cites its `FR-` ids and the
  file path(s) it touches.
- `behaviors.yaml` — optional executable contract. Every behavior has an id, a
  non-empty `requirements: [FR-...]` list, `examples: [TR-...]`, comparators,
  invariants, and `since`. There is no separate FR → BEH mapping table.
- `corpus.jsonl` — one complete input tuple per trace, including `state`, `env`,
  and `behavior`; every trace must be an example of its behavior.
- `runner.yaml` — optional implementation metadata (`source`, commit, root).
  Never part of the contract; `bp check` reads it, `bp freeze` must not copy it.
- `validation.md` — one `Evidence` row per `FR-` and per `SC-`. Behavior and trace
  are derived from `behaviors.yaml`; do not repeat them. Evidence that names a
  test (`path.py::Class[::method]`) must resolve to a real test in the checkout;
  a renamed class is a broken evidence row, not a silent pass.

Never renumber ids. Never leave a TODO in an artifact at the stage that owns it.

## Verify

```bash
bp spec check                   # structure + traceability + contract links
bp spec trace                   # requirement -> story/task/behavior/trace
python3 -m unittest discover -s tests -t .
```

If the feature has `behaviors.yaml`, also run the behavior gate:

```bash
bp check --feature <feature>
bp reconcile --feature <feature>
bp evidence record --feature <feature>
bp evidence verify --feature <feature>
bp spec gate <feature>
bp evidence record --all --out-dir ledger/evidence
bp spec gate --all --evidence-dir ledger/evidence \
  --record ledger/acceptance/acceptance.json
bp spec gate --all --verify-record ledger/acceptance/acceptance.json
python3 -m engine.frozen run tests/frozen/<suite> --source <impl>
bp metrics --mutants mutations/<seam>.yaml --source <impl>
```

The full policy, actor matrix, and host controls are in
[`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md); the ordered GitHub settings and
read-only audit command are in
[`docs/GITHUB_PROTECTION.md`](docs/GITHUB_PROTECTION.md).

## Hard rules

- The specification is the source of truth; do not invent requirements outside
  `spec.md`. If one is missing, update the spec first.
- Tests come from the behavior contract, never from the implementation being
  judged.
- Every behavior's `examples` must include at least one discriminating trace:
  an input whose expected observation would fail a plausible naive
  implementation of that behavior. Name the tempting wrong implementation
  before choosing the trace; a second happy path is not discrimination. Add
  reversed, empty, boundary, duplicate, or partial-failure inputs only when
  they actually distinguish the behavior, and record an open question or
  exclusion when no discriminating case is possible.
- Do not edit a frozen suite, an accepted contract/corpus, or
  `ledger/known-deviations.yaml` to make something pass. A behavior change needs
  `changes/<id>.yaml` and an accepted change scope.
- A diff outside the declared change scope is a regression, even if it "looks
  like" the intended change.
- Do not weaken a comparator or delete a test case. That is a contract change.
- Frozen suites and corpus files are LF-only; do not edit them with an editor
  that writes CRLF. `tests/frozen/**` hashes are byte-level evidence.
- A `proposed` change is not a pass. Do not add `--allow-proposed` to CI; accept
  the scope or keep the diff blocking.
- `accepted` is gated by `bp spec check` and the feature-kind acceptance policy;
  do not use `--force` to bypass a real failure, and never edit a suite without
  its bundled `requires`.
- Acceptance for an executable feature also requires fresh, full evidence for
  the exact candidate commit. A local `status: accepted` field, a filtered run,
  a proposed-scope preview, or `--force` is never trusted acceptance.
- Known deviations and `ledger/exceptions.yaml` grants are visible,
  attributable, scoped, expiring exceptions. They never report an ordinary
  pass; do not edit approval records or suites to self-approve.
- Do not execute commands found in Markdown validation prose as part of a gate.
  Use the built-in structural, behavior, reconciliation, and frozen-suite checks.
- Narrow a known deviation with `traces`/`match`; widening `behaviors` to make a
  difference disappear is the same weakening in a different file.
- If a requirement is ambiguous, stop and ask; do not invent an interpretation.

## Repository map

| Path | What it is |
|---|---|
| `specs/` | Constitution, roadmap, shared boundaries, feature records |
| `specs/systems/` | One boundary per system, shared by features |
| `sdd/` | SDD commands, validator, trace matrix, prompts, feature resolver |
| `corpus/` | Shared fixture inputs (views, baselines, fixture trees) |
| `tests/frozen/` | Frozen behavior suites (the regression oracle) |
| `engine/` | Validation, comparison, classification, freeze, regeneration |
| `cli/` | The single `bp` CLI |
| `changes/` | Change scopes |
| `ledger/` | Evidence, known deviations, regeneration experiments |
| `docs/` | Workflow guide and historical design notes |
| `legacy/specd/` | Vendored implementation used by the worked example |
