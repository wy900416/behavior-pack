---
feature: 016-adopt-and-discover-v2
updated: 2026-12-23
---
# Validation: 016-adopt-and-discover-v2

## Strategy

Unit tests verify that `bp discover`, `bp adopt` templates, `bp spec prompt accept`,
and `bp regen` render native HTTP service, `mode: inside` (`fs` / `sqlite`)
state, `base_url_env` HTTP downstream replay, and `bp gate` instructions while
preserving CLI prompt compatibility and adoption idempotency.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | unverified: prompt/template feature with no frozen behavior contract; `tests/sdd/test_discover.py::DiscoverPromptTest::test_prompt_describes_brownfield_discovery_and_gates` verifies native HTTP runner keys, `mode: inside` (`kind: sqlite`), `base_url_env` downstream replay, and `bp gate --root .`, and confirms CLI-wrapper advice for HTTP seams is removed. |
| FR-002 | unverified: prompt/template feature with no frozen behavior contract; `tests/sdd/test_adopt.py::AdoptTest::test_generated_guidance_requires_discriminating_traces` and `tests/sdd/test_prompt.py::PromptTest::test_accept_prompt_summarizes_gate` verify `bp gate` guidance in generated adoption templates and the SDD `accept` stage prompt. |
| FR-003 | unverified: prompt/template feature with no frozen behavior contract; `tests/engine/test_regenerate_prompt.py::RegenerationPromptTest::test_http_stateful_downstream_prompt_describes_service_and_stores` and `tests/engine/test_regenerate_prompt.py::RegenerationPromptTest::test_prompt_covers_the_pack_and_hides_the_implementation` verify HTTP/stateful/downstream and CLI regeneration prompts. |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `tests/sdd/test_discover.py::DiscoverPromptTest::test_prompt_describes_brownfield_discovery_and_gates` passes exit 0. |
| SC-002 | `tests/sdd/test_adopt.py::AdoptTest` and `tests/sdd/test_prompt.py::PromptTest` pass exit 0. |
| SC-003 | `tests/engine/test_regenerate_prompt.py::RegenerationPromptTest` passes exit 0. |
| SC-004 | `python3 -m cli gate` and `python3 -m unittest discover -s tests -t .` pass with 0 errors and 0 warnings (`tests/cli/test_gate.py::FactoryGateTest`). |

## Commands

```bash
python3 -m unittest tests.sdd.test_discover tests.sdd.test_adopt tests.sdd.test_prompt tests.engine.test_regenerate_prompt
python3 -m cli gate --format markdown
python3 -m unittest discover -s tests -t .
```
