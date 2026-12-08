# Self-contained suite execution root (2026-12-08)

## Finding

`specd.cli@6` bundled its fixtures, but the runner exposed the suite directory
as cwd. The only implementation that passed at that root was the vendored
reference, because its runner-only patch treated `.bp-root` as a repository-root
marker. Independent implementations correctly followed the declared
`env.repo_root` / `env.git` inputs and looked for `.git`, so their provenance
paths acquired the `tests/frozen/specd.cli@6/` prefix.

The frozen cases did not change; the execution environment did. That made the
oracle depend on a reference-only convention and misclassified a harness
configuration difference as implementation divergence.

## Fix

- A self-contained suite is loaded and hash-verified from its immutable
  directory.
- Its declared fixtures are copied into an isolated temporary execution root.
  The legacy `.bp-root` suite marker is not exposed.
- `.git` is created at that root when the boundary declares `git: present`.
  Implementations run with the temporary repository root as cwd.
- `engine.frozen run`, `bp diff`, `bp metrics`, ambiguity, flaky, and mutation
  runs all use the same execution-root path.
- The regeneration prompt now includes the boundary execution environment, so
  an independent implementer receives the same root and `.git` inputs.
- The reference-only `.bp-root` patch was removed from
  `legacy/specd/specd.py`; its local hash in `runner.yaml` was updated.

The checked-in `specd.cli@6` suite bytes, cases, comparators, and corpus were
not edited.

## Evidence

On the default self-contained execution root:

```text
legacy/specd/specd.py             25/25
ledger/.../regen3/impl-a.py       25/25
ledger/.../regen3/impl-b.py       25/25
```

Regression coverage:

```text
python3 -m unittest \
  tests.engine.test_frozen_suite.FrozenSuiteTest.test_self_contained_suite_exposes_only_declared_environment
→ 1 test OK
```

The test asserts that cwd contains `.git`, does not contain `.bp-root`, and all
three implementations match all 25 cases when run without an explicit root.
