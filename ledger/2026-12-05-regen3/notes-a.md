# Implementer A — closing report (summary)

Self-check: `python3 -m engine.frozen run training-suite --source impl.py --root .` → **21/21 pass**.

## Implemented

`check`, `hash`, `ctx` (slf/card), `render`, `render --check`, `index`, `digest`
(`--baseline`, `--risks`), plus usage/missing-path handling.

## Guesses / ambiguities

1. Canonical record serialization: scalar fields escape `;`→`\;` (and `\`→`\\`); list fields
   (ctx non-goals, goal maps, dec alternatives, conf options) split on unescaped `;` and rejoin with
   `;`; records sorted lexicographically; hash = sha256 of newline-join, no trailing newline.
2. Per-record field layout/names: spec 9 fields, req 8 (trailing empty field), dec/asm/ctx/goal as in
   the examples; names for the empty spec field and trailing req/val fields inferred.
3. Validation rules: only `th` is demonstrated; required-field sets for other record types, and the
   warning taxonomy, are guesses (warnings are always 0 in the corpus).
4. Card `ctx` non-goals join: used `"; "` per the pack notation; no non-empty non-goals card example
   in training.
5. `digest --baseline` changed output: diff lines only, no header/summary.
6. `digest --risks` no-match line: guessed.
7. `index.open_conflicts`: conf records with empty resolution.
8. `--root`: treated as the root for repo-relative display paths.
9. `render --check`: compares bytes after the marker against a fresh render; marker not re-validated.
10. `render`: empty sections omitted.

Also manually probed the held-out shapes from the unused fixtures:
bad-marker error text and the `title` field diff both matched the pack-derived expectations.
