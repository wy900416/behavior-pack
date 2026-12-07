---
feature: 002-specd-seam
updated: 2026-12-04
---
# Tasks: specd CLI seam (worked example)

> One task at a time, in order. Every task cites the requirements it advances
> and the file it touches. Mark `[x]` only after the task is verified.

## Tasks

- [x] T001 Declare the seam's boundary and behavior pack (`specs/systems/specd.boundary.yaml`, `specs/002-specd-seam/behaviors.yaml`) (FR-001, FR-002, FR-003)
- [x] T002 Record the clean, blocked, and empty-root traces (`specs/002-specd-seam/corpus.jsonl`) (FR-001, FR-002, FR-003)
- [x] T003 Record the hash behavior and its trace (`specs/002-specd-seam/corpus.jsonl`) (FR-004)
- [x] T004 Pin the `ctx` provenance and card formats in the pack (`specs/002-specd-seam/behaviors.yaml`) (FR-005)
- [x] T005 Pin the `render` provenance line (`specs/002-specd-seam/behaviors.yaml`) (FR-006)
- [x] T006 Pin the `render --check` stale/tampered/bad-marker wording (`specs/002-specd-seam/behaviors.yaml`) (FR-007)
- [x] T007 Record the `index` generated_at line and sorted rows (`specs/002-specd-seam/corpus.jsonl`) (FR-008)
- [x] T008 Pin the `digest/2` manifest format (`specs/002-specd-seam/behaviors.yaml`) (FR-009)
- [x] T009 Pin the baseline diff labels and record the nil baseline (`corpus/baselines/url-shortener.digest`, `corpus/baselines/url-shortener-changed.digest`) (FR-010)
- [x] T010 Record the `--risks` ordering trace (`specs/002-specd-seam/corpus.jsonl`) (FR-011)
- [x] T011 Cover usage and missing-path exit codes 2 (`specs/002-specd-seam/corpus.jsonl`) (FR-012)
- [x] T012 Freeze the accepted suites v1–v6 (`tests/frozen/specd.cli@6/`) (FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, FR-008, FR-009, FR-010, FR-011, FR-012)
- [x] T013 Measure two independent regenerations and record ambiguity 0.000 (`ledger/2026-12-05-regen3/`) (FR-005, FR-010)
- [x] T014 Record this feature's evidence rows (behavior/trace are derived from `behaviors.yaml`) (`specs/002-specd-seam/validation.md`) (FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, FR-008, FR-009, FR-010, FR-011, FR-012)
- [x] T015 Merge the contract into this feature: boundary under `specs/systems/`, behaviors/corpus/runner in `specs/002-specd-seam/`, requirements linked directly (FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, FR-008, FR-009, FR-010, FR-011, FR-012)
- [x] T016 Close the hash-order oracle gap: add a reordered-record trace `TR-0025`, bump the pack to `5`, record `changes/CHG-5.yaml`, and freeze `tests/frozen/specd.cli@5` (FR-004)
- [x] T017 Make the frozen suite self-contained: bundle the declared fixtures, record `requires` hashes, and freeze `tests/frozen/specd.cli@6` under `CHG-6` (FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, FR-008, FR-009, FR-010, FR-011, FR-012)
