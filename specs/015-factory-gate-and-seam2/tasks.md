---
feature: 015-factory-gate-and-seam2
spec: spec.md
updated: 2026-12-23
---
# Tasks: Unified factory gate and stateful HTTP worked example

## Tasks

- [x] T001 Implement `engine/gate.py` (`GateCheck`, `GateReport`, `run_gate`) and wire `bp gate` in `cli/bp.py`. (FR-001)
- [x] T002 Implement `legacy/taskhub/taskhub.py` (~180 LOC stdlib-only HTTP + SQLite + webhook service). (FR-002, FR-003)
- [x] T003 Author `specs/systems/taskhub.boundary.yaml`, `specs/015-factory-gate-and-seam2/behaviors.yaml`, `specs/015-factory-gate-and-seam2/corpus.jsonl`, `corpus/fixtures/taskhub-seed.sql`, `specs/015-factory-gate-and-seam2/runner.yaml`, and `mutations/taskhub.yaml`, then freeze `tests/frozen/taskhub.http@1`. (FR-002, FR-003)
- [x] T004 Update `.github/workflows/checks.yml`, `.github/workflows/trusted-verifier.yml`, and `sdd/workspace.py` (`default_feature` fallback to `002-specd-seam`). (FR-004)
- [x] T005 Add `tests/cli/test_gate.py` covering multi-feature discovery, frozen-suite regression failure, `bp protect` failure, `default_feature` fallback, and repository-level `bp gate` pass. (FR-001, FR-002, FR-003, FR-004)
