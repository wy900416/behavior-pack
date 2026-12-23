---
feature: 011-clean-v2-and-diff
spec: spec.md
updated: 2026-12-23
---
# Tasks: Clean v2 baseline and non-Python diff parity

## Tasks

- [x] T001 Update `compare_implementations` in `engine/regenerate/ambiguity.py` to accept `interpreter` and `interpreters` and execute via `engine.frozen.runner.run_suite`. (FR-001)
- [x] T002 Update `engine/regenerate/__main__.py` and `engine/metrics.py` (`flaky_rate`) to accept and forward configured interpreter prefixes. (FR-001, FR-002)
- [x] T003 Update `cli/bp.py` (`_parse_interpreter_json`, `cmd_diff`, `cmd_metrics`, parser flags) to forward `contract.interpreter` and accept `--interpreter-json`. (FR-002)
- [x] T004 Move `docs/ACCEPTANCE.md` and `docs/GITHUB_PROTECTION.md` to `docs/archive/ACCEPTANCE.md` and `docs/archive/GITHUB_PROTECTION.md` with archive banners. (FR-003)
- [x] T005 Align `README.md`, `specs/constitution.md`, `docs/WORKFLOW.md`, and `.github/CODEOWNERS` with the clean v2 CLI and trust model. (FR-004)
- [x] T006 Add unit and CLI parity tests in `tests/engine/test_nonpython_diff.py` covering shared/per-implementation interpreters, divergence detection, `--interpreter-json`, malformed input, and default Python behavior. (FR-001, FR-002, FR-003, FR-004)
