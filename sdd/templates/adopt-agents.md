<!-- BEGIN behavior-pack:managed -->
## Behavior-pack workflow

This repository adopts behavior-pack for explicitly covered seams. The project
root is the repository root; all `bp` commands use `--root .`.

Before changing a covered seam:

1. Read `specs/constitution.md`.
2. Run `bp spec next --root .`.
3. If no matching covered feature exists, run `bp spec new`.
4. Generate the current-stage prompt with `bp spec prompt`.
5. Follow that prompt, then run its finish commands.
6. Never edit `tests/frozen/**`, an accepted corpus, or the known-deviation
   ledger to make a check pass.
7. A behavior change needs a declared `changes/CHG-*` scope.
8. Stop and ask when requirements conflict or behavior is ambiguous.

If `bp` is unavailable, stop and ask the developer to install behavior-pack.
Do not reproduce its checks by hand.

<!-- END behavior-pack:managed -->
