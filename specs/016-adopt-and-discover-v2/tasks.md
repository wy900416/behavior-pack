---
feature: 016-adopt-and-discover-v2
updated: 2026-12-23
---
# Tasks: Update adopt, discover, and regen prompts for stateful HTTP seams and bp gate

## Tasks

- [x] T001 [FR-001] Update `sdd/discover.py` to document native HTTP `runner.yaml` keys, `mode: inside` (`fs`/`sqlite`) state stores, `base_url_env` HTTP downstream replay, and `bp gate --root .`.
- [x] T002 [FR-002] Update `sdd/templates/adopt-behavior-pack.skill.md`, `sdd/templates/adopt-agents.md`, `sdd/prompt.py`, and `README.md` to include `bp gate` verification guidance.
- [x] T003 [FR-003] Update `engine/regenerate/prompt.py` to emit HTTP service, `inside` state store, and `base_url_env` downstream guidance when declared by the boundary.
- [x] T004 [FR-001, FR-002, FR-003] Add unit tests in `tests/sdd/test_discover.py`, `tests/sdd/test_adopt.py`, `tests/sdd/test_prompt.py`, and `tests/engine/test_regenerate_prompt.py`, and archive `docs/FACTORY_UPGRADE_RUNBOOK.md` under `docs/archive/`.
