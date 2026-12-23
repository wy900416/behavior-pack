# Verification obligation plans

`bp obligations plan` is the first, plan-only part of the verification v2
design described in [`DESIGN-verification-v2.md`](DESIGN-verification-v2.md).
It maps the paths changed between two Git commits to declared surfaces and the
method types a policy requires.

It does not execute a method or consume a result. Every obligation in its
output has `"result": "not_run"`, even when path mapping is complete. The
command does not change `bp check`, `bp evidence`, `bp reconcile`, or
`bp spec gate`.

## Policy

The caller supplies a policy file:

```yaml
schema: behavior-pack.policy/v1
profile: behavior-change@1
surface_rules:
  documentation:
    required_methods: [structure]
  behavior:
    required_methods: [behavior-contract, frozen-suite]
  automation:
    required_methods: [test-program]
```

Each key selects a supported surface kind. A path mapped to that surface is
incomplete when its declaration has no obligation with one of the required
method types.

The prototype reads the policy from the supplied filesystem path. It does not
authenticate that file. A CI integration must supply a policy selected by its
trusted configuration and treat the local result as advisory unless the host
also protects the policy and declaration inputs.

## Declaration

Put a declaration in the candidate Git object and pass its repository-relative
path:

```yaml
schema: behavior-pack.verification-declaration/v1
feature: 010-install-plan

surfaces:
  - id: CLI-INSTALL
    kind: behavior
    paths:
      - src/installer/
      - src/cli/install.py

obligations:
  - id: OB-001
    subject: Installation planning preserves the declared command behavior.
    surface: CLI-INSTALL
    method:
      type: behavior-contract

  - id: OB-002
    subject: The frozen behavior suite covers the installation contract.
    surface: CLI-INSTALL
    method:
      type: frozen-suite
```

Paths are repository-relative POSIX paths. An exact path applies to one file;
a directory prefix must end in `/`. Globs, absolute paths, and parent
traversal are rejected. A changed path matching no surface is reported as
`unclassified`, not assumed to be documentation.

Declarations are control inputs. Their changes are shown under
`control_changes` with `requires_review: true`; they do not need a behavior
obligation to cover the declaration file itself. This prototype does not yet
compare the candidate declaration with a trusted base declaration, so a host
cannot treat that review marker as completed authorization.

## Command

```bash
bp obligations plan \
  --base origin/main \
  --head HEAD \
  --policy verification/policies/behavior.yaml \
  --declaration specs/010-install-plan/verification.yaml
```

Repeat `--declaration` when one change set contains several features. The
command reads declarations from the named head commit rather than the working
tree. The policy comes from the supplied file.

Exit status is:

- `0`: every changed non-control path has a surface and every required method
  is declared;
- `1`: at least one path is unclassified, uses a surface kind not allowed by
  the profile, or lacks a required method declaration;
- `2`: an input is malformed or cannot be read.

Use `--format markdown` and `--out PATH` for a readable report. A complete
mapping means only that the plan is ready for methods to run. It says nothing
about whether any method passed.
