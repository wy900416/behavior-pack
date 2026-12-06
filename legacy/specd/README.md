# legacy/specd — vendored test seam

This directory contains a vendored copy of the `specd` CLI. It exists only as the
implementation under test for the example in `pack/`, `corpus/`, and
`tests/frozen/`. The framework does not import it, and nothing outside this
directory needs it at runtime; delete the directory and the engine still works.

- file: `specd.py` (1051 lines, stdlib only)
- upstream: <https://github.com/wy900416/specd>
- upstream commit: `e90eb13c3b805d94813d390aa2e46aa432de2242`
- sha256: `7e632d2fd97f99ecca64df30ffaeb2b73d44b8f39585bf1b185ffe60284dd405`

Run it from the repository root:

```bash
python3 legacy/specd/specd.py check corpus/fixtures/url-shortener
```

The boundary declaration that applies to this copy is
`specs/systems/specd.boundary.yaml`. Implementation provenance (the same commit)
lives in `specs/002-specd-seam/runner.yaml`, which is not frozen.

**License note:** the upstream repository has no `LICENSE` file at the time of
vendoring. Treat this copy as internal-only until the license is clarified
before redistributing it separately from this repository.
