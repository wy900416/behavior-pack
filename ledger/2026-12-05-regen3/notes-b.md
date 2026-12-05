# Implementer B — closing report (summary)

Self-check: `python3 -m engine.frozen run training-suite --source impl.py --root .` → **21/21 pass**.

## Implemented

`check`, `hash`, `ctx` (slf/card), `render`, `render --check`, `index`, `digest`
(`--baseline`, `--risks`), plus usage/missing-path handling.

## Guesses / ambiguities

1. Record layouts absent from fixtures: `conf` and `link`, plus spec field 4 (`kind`) and the empty
   fifth slot; inferred from card/digest formats.
2. Unclear fields: req and val trailing empty fields preserved but not validated.
3. `check` validation: only what the corpus proves (missing spec record, duplicate id, required
   empty fields); the rest of the invalid-file/warning taxonomy is a guess.
4. Plan/change validation: counts only; plan `spec_sha` mismatch as warning; no oracle for wording.
5. `digest --baseline` changed: diff lines only, no header/summary; field order = record order.
6. `digest --risks`: exact match line derived from TR-0021; no-match line and agent-only tag guessed.
7. `render` sections with no fixture (`## Conflicts`, `## Links`) invented; other sections match.
8. `ctx --req` with no matching req: assumed provenance + spec + ctx only.
9. `--root`: repo-root override for display/source paths; positional fallback.
10. `index`: hash first 12, `open_conflicts` = conf with empty resolution, `sort_keys`.
11. `render --check`: accepts `>` or `#` marker; stale checked before body tampering.

Also manually exercised the held-out shapes:
bad-marker → exit 2 with the pack's exact error text; changed baseline → exit 1 with
`~ req REQ-URL-SHORTENER-002  title: ...`; card on the multi-map fixture matched.
