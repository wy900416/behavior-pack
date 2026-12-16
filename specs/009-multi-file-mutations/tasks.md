---
feature: 009-multi-file-mutations
updated: 2026-12-16
---
# Tasks: Multi-file mutation targets with isolated implementation mirrors

## Tasks

- [x] T001 Resolve and validate source/mutation targets inside the project root (`engine/mutation.py`) (FR-001)
- [x] T002 Copy the implementation tree to a temporary mirror and apply/restore each mutation to its declared file (`engine/mutation.py`) (FR-002, FR-004)
- [x] T003 Thread project root and interpreter through metrics, evidence, and mutation CLI (`cli/bp.py`, `engine/evidence.py`, `engine/mutation.py`) (FR-003)
- [x] T004 Add multi-file import, CLI metrics, target containment, and source containment tests (`tests/engine/test_multi_file_mutations.py`) (FR-001, FR-002, FR-003, FR-004)
- [x] T005 Update documentation and roadmap for multi-file mutation behavior (`README.md`, `docs/WORKFLOW.md`, `specs/roadmap.md`) (FR-002, FR-004)
