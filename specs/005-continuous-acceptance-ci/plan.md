---
feature: 005-continuous-acceptance-ci
spec: spec.md
updated: 2026-12-16
---
# Plan: Continuous acceptance gating for every accepted feature

## Summary

Add aggregate discovery and execution to the existing evidence and acceptance
layers:

- `collect_all_evidence` iterates accepted feature records, writes
  `<out-dir>/<feature>.json`, and excludes the output directory from candidate
  identity;
- `evaluate_all_acceptance` iterates the same accepted set, supplies each
  feature's evidence path (when applicable), applies the docs-only/executable
  policy, and returns compact per-feature results;
- `bp evidence record --all` and `bp spec gate --all` expose these operations;
- CI uses the aggregate commands instead of a hard-coded feature list.

The feature is docs-only in the behavior-pack taxonomy; aggregate behavior is
covered by unit/CLI tests.

## Technical context

- Evidence aggregation: `engine/evidence.py` (`accepted_features`,
  `collect_all_evidence`, directory-aware candidate exclusion).
- Acceptance aggregation: `engine/acceptance.py`
  (`evaluate_all_acceptance`, compact output with per-feature decisions).
- CLI: `cli/bp.py` (`evidence record --all`, `--out-dir`) and `sdd/cli.py`
  (`spec gate --all`, `--evidence-dir`).
- CI: `.github/workflows/checks.yml` records and gates all accepted features.
- Tests: `tests/engine/test_continuous_acceptance.py`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | Evidence files are disposable, deterministic per-feature artifacts excluded from candidate identity. |
| P2 | PASS | Every accepted feature's boundary/contract/oracle checks run through the same policy; no feature-specific bypass. |
| P3 | PASS | Aggregate commands reject filters and preview flags; full coverage is required. |
| P4 | PASS | Oracle and contract protections remain active for every executable feature, not just the worked example. |
| P5 | PASS | A single rejected feature makes the aggregate result rejected; it is not hidden by other green features. |
| P6 | PASS | N/A: this feature changes acceptance orchestration, not ambiguity semantics. |
| P7 | PASS | Every requirement maps to tasks and tests in `validation.md`. |
| P8 | PASS | CI discovers accepted features rather than trusting a hand-maintained list; host controls still govern merge/release. |
