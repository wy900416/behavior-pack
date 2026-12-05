# AGENTS.md — operating behavior-pack

This repository has two layers. **SDD** records intent before code. **behavior-pack**
proves that a regenerated implementation did not change behavior. Do not confuse
them; do not weaken one to satisfy the other.

## Start here

1. Read [`specs/constitution.md`](specs/constitution.md) and
   [`docs/SDD.md`](docs/SDD.md).
2. Find the current work: `python3 -m sdd next`.
3. For a new feature: `python3 -m sdd new "Title" --owner NAME`.
4. For the current stage: `python3 -m sdd prompt <stage> <feature>` and follow it.

Stages: `specify` → `clarify` → `plan` → `tasks` → `implement` → `validate` →
`accept`. The feature's status lives in `specs/<id>/spec.md`; move it with
`python3 -m sdd status <feature> <status>`.

## What to write

- `spec.md` — why, users, stories (`US-`), requirements (`FR-`), criteria
  (`SC-`), non-goals, open questions. A requirement must be observable and
  testable.
- `plan.md` — approach, technical context, a Constitution check row for **every**
  principle (PASS / EXCEPTION with evidence / N/A), decisions with alternatives.
- `tasks.md` — ordered `- [ ] T001 ...` tasks; each cites its `FR-` ids and the
  file path(s) it touches.
- `validation.md` — every `FR-` maps to a `BEH-` id and `TR-` trace with
  re-runnable evidence; the trace must belong to that behavior and be one of its
  pack examples. Every `SC-` has evidence. Evidence that names a test
  (`path.py::Class[::method]`) must resolve to a real test in the checkout; a
  renamed class is a broken evidence row, not a silent pass. `n/a` is allowed
  only for a feature that touches no executable behavior, covers both cells, and
  still needs evidence; do not mix `n/a` with real behavior rows.

Never renumber ids. Never leave a TODO in an artifact at the stage that owns it.

## Verify

```bash
python3 -m sdd check            # structure + traceability + pack ids; 0/1/2
python3 -m sdd trace            # requirement -> story/task/behavior/trace
python3 -m unittest discover -s tests -t .
```

If the feature touches a behavior seam, also run the engine gate:

```bash
python3 -m engine.check \
  pack/systems/specd.boundary.yaml \
  pack/behaviors/specd.pack.yaml \
  corpus/specd.cli.jsonl \
  --source legacy/specd/specd.py
python3 -m engine.frozen run tests/frozen/specd.cli@4 --source legacy/specd/specd.py
```

## Hard rules

- The specification is the source of truth; do not invent requirements outside
  `spec.md`. If one is missing, update the spec first.
- Tests come from the behavior pack, never from the implementation being judged.
- Do not edit `tests/frozen/**`, `corpus/**`, or `ledger/known-deviations.yaml`
  to make something pass. A behavior change needs `changes/<id>.yaml` and an
  accepted change scope.
- A diff outside the declared change scope is a regression, even if it "looks
  like" the intended change.
- Do not weaken a comparator or delete a test case. That is a contract change.
- If a requirement is ambiguous, stop and ask; do not invent an interpretation.

## Repository map

| Path | What it is |
|---|---|
| `specs/` | SDD constitution, roadmap, and feature records |
| `sdd/` | SDD scaffolder, validator, trace matrix, prompt emitter |
| `pack/` | boundary declarations and behavior packs |
| `corpus/` | recorded traces and fixtures |
| `tests/frozen/` | frozen behavior suites (the regression oracle) |
| `engine/` | validation, comparison, classification, freeze, regeneration |
| `cli/` | `bp` and `sdd` launchers |
| `ledger/` | evidence, known deviations, regeneration experiments |
| `docs/` | guide, SDD guide, design notes |
| `legacy/specd/` | vendored implementation used by the worked example |
