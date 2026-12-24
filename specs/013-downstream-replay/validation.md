---
feature: 013-downstream-replay
updated: 2026-12-23
---
# Validation: Deterministic downstream HTTP stub replay and call ledger

## Strategy

Engine feature verified by `tests/engine/test_downstream_replay.py`, existing
validation/corpus/runner tests, strict SDD checks, and the full regression gate
on `002-specd-seam`.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_validate_boundary_and_corpus_downstream` |
| FR-002 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_validate_boundary_and_corpus_downstream` |
| FR-003 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_happy_path_retry_fault_close_and_delay`; `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_timeout_shuts_down_replay_socket_cleanly` |
| FR-004 | unverified: engine feature with no frozen behavior contract; `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_happy_path_retry_fault_close_and_delay`; `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_extra_call_gets_599_and_missing_call_regresses`; `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_frozen_suite_runs_offline_with_downstream_replay` |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_happy_path_retry_fault_close_and_delay` |
| SC-002 | `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_extra_call_gets_599_and_missing_call_regresses`; `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_timeout_shuts_down_replay_socket_cleanly` |
| SC-003 | `tests/engine/test_downstream_replay.py::DownstreamReplayTest::test_frozen_suite_runs_offline_with_downstream_replay` |

## Commands

```bash
python3 -m cli spec check --strict
python3 -m cli spec trace 002-specd-seam
python3 -m cli check --feature 002-specd-seam
python3 -m cli reconcile --feature 002-specd-seam
python3 -m engine.frozen run tests/frozen/specd.cli@6 --source legacy/specd/specd.py
python3 -m unittest tests.engine.test_downstream_replay tests.engine.test_stateful_runner tests.engine.test_stateful_freeze tests.engine.test_validate tests.engine.test_corpus_loader tests.engine.test_runner
python3 -m unittest discover -s tests -t .
```
