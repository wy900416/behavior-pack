---
feature: 013-downstream-replay
spec: spec.md
updated: 2026-12-23
---
# Tasks: Deterministic downstream HTTP stub replay and call ledger

## Tasks

- [x] T001 Extend `validate_boundary` in `engine/validate.py` to validate `faces.downstream` HTTP entries (`name`, `kind`, unique `base_url_env`, optional `record_headers`). (FR-001)
- [x] T002 Extend `engine/corpus/loader.py` to validate `trace.downstream` stub entries against declared downstream services, `match`, and `respond` schemas. (FR-002)
- [x] T003 Create `engine/replay.py` with `http_downstream_faces` and `ReplayContext` (ephemeral `127.0.0.1:0` server, ordered matching, `599` miss, `fault: close`, `delay_ms`, canonical ledger, clean teardown). (FR-003)
- [x] T004 Wire `ReplayContext` into `engine/runner.py` to inject replay env vars and attach `"downstream"` call ledgers to `actuals[trace.id]`. (FR-004)
- [x] T005 Add `tests/engine/test_downstream_replay.py` covering `200`, `503` retries, `fault: close`, `delay_ms`, extra/missing call regressions, timeout socket cleanup, and offline frozen-suite execution. (FR-001, FR-002, FR-003, FR-004)
