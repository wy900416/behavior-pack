---
feature: 003-acceptance-policy
spec: spec.md
updated: 2026-12-16
---
# Plan: Acceptance policy and trust boundary

## Summary

Make acceptance a recomputable decision over content-addressed evidence rather
than a locally writable status. Add a deterministic evidence engine and an
acceptance policy evaluator, extend `bp spec status ... accepted` to use them,
add a base-to-candidate CI protection command, and wire the policy and host
controls into docs, CODEOWNERS, and the checks workflow.

The feature itself is a **docs-only governance feature**: it has no
`behaviors.yaml`, corpus, runner, or frozen suite. Its implementation is
verified by the repository unit tests and the documented acceptance commands;
the same docs-only policy the feature defines applies to it.

## Technical context

- Evidence engine: `engine/evidence.py` records candidate, input, runner,
  environment, selection, observation, check, exception, and result fields.
  Verification recomputes the identity and reconciles recorded observations
  against current inputs without executing prose commands.
- Acceptance policy: `engine/acceptance.py` evaluates docs-only and executable
  policies, calls evidence verification, and keeps `ordinary` distinct from
  accepted-with-exception.
- Exceptions: `engine/exceptions.py` models attributable, scoped, expiring
  waivers in `ledger/exceptions.yaml`.
- Status gate: `sdd/scaffold.py` calls the acceptance policy after the
  structural check for `bp spec status <feature> accepted`.
- CI protection: `engine/protection.py` and `bp protect` compare trusted base
  and candidate Git objects, run the existing suite-change audit against
  accepted scopes on base, block widening/self-approval, and report
  protected-path review requirements.
- Existing check reuse: `engine.check.evaluate_check` and
  `engine.frozen.runner.run_suite` retain structured observations; no Markdown
  command parser is introduced.
- Host controls: `.github/CODEOWNERS`, `.github/workflows/checks.yml`, and
  `docs/ACCEPTANCE.md` document which protections require branch protection,
  rulesets, required checks, review, and release-environment configuration.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | The policy treats evidence and trusted records as versioned assets; implementation code remains replaceable. |
| P2 | PASS | Boundary/comparator changes list `boundary-owner` review; known deviations retain owner and review date. |
| P3 | PASS | Exact comparison remains the default; known deviations and waivers are explicit, scoped, and visible. |
| P4 | PASS | Acceptance requires oracle reconciliation and frozen-suite verification; candidate edits to the oracle are rejected. |
| P5 | PASS | Regressions, declared changes, previews, known deviations, and waivers are classified distinctly; ordinary acceptance is never claimed for an exception. |
| P6 | PASS | Ambiguity remains part of the behavior report and cannot be silently accepted as an ordinary pass. |
| P7 | PASS | Every requirement links to tasks and evidence commands/test references in `validation.md`; evidence records exact inputs and outputs. |
| P8 | PASS | Change scopes, frozen suites, exceptions, known deviations, and acceptance records are protected by audit and host review. |
