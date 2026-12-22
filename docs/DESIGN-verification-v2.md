# Verification v2: obligations, trusted execution, and reusable results

Status: proposed for review, 2026-12-22

This document designs an evolution of acceptance evidence and verification. It
does not change the current policy. The proposal has three parts:

1. replace the overloaded feature kinds and `accepted` result with explicit
   obligations, changed surfaces, policy profiles, and protected oracle inputs;
2. identify and isolate verification: executable component identity, execution
   from a trusted verifier bundle, and per-trace isolation of mutable state;
3. reuse exact verification results across invocations, while keeping mutation
   output in a separate diagnostic system.

The central rule is that a result describes which questions a trusted verifier
answered under which exact inputs. It does not turn a passing check into a
claim that a specification is complete or that software is correct.

## 1. Decisions

The design makes these decisions up front:

- A feature never receives one generic `accepted` disposition. An evaluation
  records coverage and conclusions for the obligations selected by a named,
  trusted policy profile.
- A candidate cannot establish which paths it changed. A trusted host supplies
  the change set, normally the diff between a protected base and the candidate.
  Local evaluations may use an explicitly supplied base and are labelled local.
- A file with no declared surface is not treated as documentation. It is
  unclassified, and profiles that govern executable work reject it.
- A check's conclusions are reusable only under the exact algorithm, inputs,
  environment, and selection that produced them. A filtered run is never an
  acceptance input.
- Verification procedure identity comes from immutable executable components,
  not from a string such as `engine.runner@2`. A label remains useful for
  display but is not the authority for invalidation.
- A verifier that runs from the candidate checkout is part of the thing being
  judged. Trusted profiles require a verifier bundle materialized from a
  protected ref; candidate-code runs are labelled `development-local`.
- Mutable state is an executable isolation plan, not a pair of descriptive
  fields. An operation excluded from verification is a coverage hole, not an
  ordinary pass.
- Oracle expectations are protected inputs. A new suite version must carry a
  structured diff authorized by an accepted change scope on the trusted base,
  and every trace states whether its expectation is specified behavior, a
  recorded defect, or still unclassified.
- Content hashes establish integrity, not trust in the producer. A host either
  repeats verification with its own verifier or checks a result issued by a
  producer that its policy already trusts.
- Mutation results remain diagnostics. Their counts and triage never determine
  an obligation's coverage or conclusion.

This preserves the useful separation already present in behavior-pack:
structural validation, behavioral verification, feature policy, and merge or
release authorization remain different decisions.

## 2. Obligations and changed surfaces

### 2.1 Replace feature kind with two independent facts

The current feature kind says whether executable contract files exist. That is
useful information about artifact shape, but it does not answer whether a
candidate changed executable behavior. A feature can add only specification
files and still claim a behavior. Another can create `behaviors.yaml` while
changing only documentation.

A verification declaration therefore separates:

| Fact | Meaning | Established by |
|---|---|---|
| Changed surface | What kind of artifact changed | Trusted change set and declared surface ownership |
| Obligation | What evidence is requested for that surface | Feature declaration and trusted policy |

The initial surface kinds are deliberately small:

- `documentation`: prose, diagrams, and non-executed examples;
- `behavior`: an externally observable operation or result;
- `automation`: executable code used to build, verify, operate, or maintain
  something without a frozen user-visible behavior contract;
- `unclassified`: no trusted rule applies.

These are declarations, not guesses based on filenames. A policy can require a
more specific classification for a path. Unknown paths and ambiguous
classifications make coverage incomplete.

A feature declaration gives each obligation a stable ID and states what the
evidence must demonstrate. It does not contain its own verdict:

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
      contract: specs/010-install-plan

  - id: OB-002
    subject: The package's installer tests pass on the supported toolchain.
    surface: CLI-INSTALL
    method:
      type: test-program
      program: tests.install
      runner: python-unittest
```

`subject` is a statement for a reviewer. The machine can establish only that
the selected method ran, under its bound inputs, and produced the recorded
result. It cannot determine that the subject is adequately worded or that the
method proves everything the sentence suggests.

Methods are implemented by trusted adapters. The first adapters correspond to
current checks: specification structure, requirement coverage, behavior
contract, command reconciliation, and frozen-suite execution. A test-program
adapter binds a declared test selection to a completed test run. It records a
passing test result; it does not claim that every changed line was exercised.

### 2.2 Establish changes outside the candidate

A candidate-controlled manifest cannot be the authority for its own diff. A
change set contains at least:

- a base object and a candidate object;
- the changed paths derived from those objects;
- the policy profile to evaluate; and
- the source of those decisions, such as a protected branch comparison or a
  local command that supplied an explicit base.

For a pull request, the host derives the change set from its protected base.
For a release, the host compares the last authorized baseline with the release
candidate. Several feature declarations can contribute obligations to one
change set.

A path is covered only by an obligation that both applies to the path and
addresses its declared surface. A documentation obligation cannot cover a
changed implementation file. An automation test obligation can cover an
automation surface, but a policy that requires behavior evidence will still
report that behavior evidence is missing.

Path rules are exact paths or directory prefixes. Patterns that can negate,
reorder, or silently exclude a path are not needed for coverage and make
review harder. The declaration must resolve to normalized repository-relative
paths. Symlinks and generated files follow the same rules as their containing
tree.

This can detect omissions in the mapping; it cannot prove that a runtime
dependency has been mapped correctly. Changes to surface ownership or to the
dependency mapping are themselves profile-governed changes and require review
by the owner of that mapping.

### 2.3 Policy profiles select obligations

A candidate does not select the policy under which it passes. A trusted policy
profile maps surfaces and change contexts to required methods. Examples can
ship with behavior-pack, but a repository chooses and versions its profiles.

| Profile, for illustration | May cover | Requires |
|---|---|---|
| `documentation@1` | changes whose surfaces are all documentation | structure |
| `behavior-change@1` | behavior surfaces | behavior contract, frozen suite, reconciliation, structure |
| `tooling-change@1` | automation surfaces | a bound test program and structure |
| `release@1` | any supported surface | the union of applicable profiles and host review |

Profiles do not waive a missing obligation implicitly. A profile can permit a
trusted, scoped, expiring exception, but the evaluation keeps the original
coverage and records `waived` separately.

Manual review is a host fact. A local evaluation can say that review is
required, but it cannot record its own review as satisfied. The host supplies
an attributed review event when it evaluates the profile.

### 2.4 Coverage and conclusions are different

Every selected obligation has two independent fields:

| Coverage | Result |
|---|---|
| `covered`: an applicable bound result exists | `pass`, `fail`, or `error` |
| `missing`: no applicable result exists | `not_run` |
| `waived`: a permitted exception applies | the underlying result, if one exists |

This distinction prevents a missing required check from looking like a failed
test and prevents an exception from looking like a pass. A coverage plan is
complete when every required obligation is covered or explicitly waived. That
does not make its checks successful.

An evaluation contains:

```json
{
  "schema": "behavior-pack.evaluation/v2",
  "candidate": {},
  "change_set": {},
  "profile": {},
  "coverage": {
    "complete": true,
    "missing": [],
    "waived": []
  },
  "obligations": [
    {
      "id": "OB-001",
      "coverage": "covered",
      "result": "pass",
      "result_id": "sha256:...",
      "reused": false
    }
  ],
  "review_required": true,
  "authority": "local verifier"
}
```

Consumers query the fields they require. A documentation pipeline can require
complete structural coverage for a documentation profile. A release gate can
require every applicable obligation to pass and require an attributed host
review. There is no single `accepted` value that means all of these at once.

### 2.5 Declarations are protected policy inputs

A candidate can add an obligation. It cannot weaken or remove a trusted one as
an ordinary consequence of passing its own checks.

The evaluator compares the candidate declarations with declarations at the
trusted base. Added obligations enter the new plan. A changed ID, subject,
method, path, surface, or policy binding is shown as a declaration change and
is governed by the repository's existing protected-contract mechanism. Removal
does not erase the base obligation until the corresponding accepted change
exists.

The trusted host, not a flag in a generated evaluation, decides whether those
changes have authority. Existing `--force` behavior can remain a local preview
escape hatch without producing a trusted evaluation.

### 2.6 Oracle changes are protected policy inputs

An oracle is the recorded expected behavior: the corpus outbound, the frozen
suite snapshot, its comparators, its bundled state baselines, and the trace
intent that says whether an expectation is desired behavior or a recorded
defect. Changing any of those is an oracle change, not an implementation
detail.

Freezing does not read the implementation. `bp freeze` snapshots the declared
boundary, pack, corpus, and fixtures into a new suite version. A broken
implementation therefore cannot move the oracle by itself; the path that can is
editing the declared corpus and freezing a new version.

The manifest hashes make a checked-in suite tamper-evident and make in-place
suite edits illegal. They cannot decide whether a deliberate new expectation
is legitimate. That decision belongs to the contract/oracle owner. The machine
contribution is to make the change exact and reviewable:

- every new suite version carries a structured diff against the previous
  suite: added/removed traces, changed outbound fields, comparators, boundary,
  bundled state baselines, and trace intent;
- an accepted change scope on the trusted base must enumerate the oracle
  changes it authorizes, with the diff digest and a reason;
- a new suite version whose diff is not fully covered by that accepted change
  is rejected by the trusted verifier.

The trust boundary is therefore explicit: integrity and completeness are
machine-enforced; whether new expected behavior is correct is a human
authorization recorded in the base-branch change scope.

### 2.7 Trace intent separates desired behavior from recorded defects

A first oracle is captured from existing behavior, defects included. The corpus
must say which traces are commitments and which preserve known defects.

Each corpus trace carries an explicit intent:

| Intent | Meaning | Difference from expected output |
|---|---|---|
| `specified` | Desired behavior; the expectation is a requirement | Regression unless covered by an accepted change |
| `observed-defect` | Current behavior is known to be wrong; the expectation records the defect | Improvement candidate or declared change; linked to a known-deviation entry and review date |
| `unclassified` | Triage debt; no statement has been made | Visible debt; a policy may refuse ordinary coverage |

Missing intent on legacy corpora is `unclassified`, never silently
`specified`. A trace marked `observed-defect` must link to a current
known-deviation entry, and a known-deviation entry that names traces must agree
with their intent. This keeps the debt ledger and the corpus from drifting into
two hand-maintained stories.

The classifier does not know which side of a difference is "correct" without a
declared expectation. For `observed-defect`, a difference is reported as an
improvement candidate or declared change requiring an accepted scope instead
of blocking as an automatic regression; a trace that still matches the defect
expectation is reported as defect-locked debt.

Intent is part of the oracle snapshot and task identity. Changing a trace from
`observed-defect` to `specified` is an oracle change governed by §2.6. Reports
and gates surface the split between committed behavior, defect-locked traces,
and unclassified traces so an oracle does not silently become a museum of
current bugs.

## 3. Verifier identity and task identity

### 3.1 Identity follows executable components

A version label does not identify an implementation. Two builds can both call
themselves `engine.runner@2`, and a changed helper can alter results without
changing that label.

Verifier functionality is packaged as independently addressable components.
Each component has:

- a stable name for diagnostics;
- a format or compatibility label;
- an immutable artifact digest;
- an effect class such as comparator, runner, result parser, or test adapter;
- its declared component dependencies.

A method resolves to an adapter component and the transitive closure of the
components it imports. The procedure identity is a digest of that closure and
its machine-readable parameters. It does not depend on the name of the package
that happens to contain the component.

Components are loaded from a trusted verifier bundle. A process cannot combine
the declared digest of one component with arbitrary code imported from the
candidate checkout. In a repository where the verifier is developed in place,
its changed files are candidate inputs and its procedure identity is marked as
development-local until a trusted bundle is built.

For example, changing a formatter used only by documentation reports does not
invalidate a behavior comparator. Changing the comparator component changes
every task whose closure contains it. A shared result parser affects all of the
methods that use that parser.

This is finer than hashing a whole installed package yet still conservative:
links through a declared dependency are never ignored merely because the
component has a different version string.

### 3.2 A verification task is closed over its inputs

A task is the request to apply one adapter to one complete selection. Its
identity includes:

- the adapter and component closure;
- a manifest of every candidate file, contract, comparator, test, fixture, or
  other input the adapter reads;
- a declared toolchain or environment image identity;
- method parameters, including comparators and expected outcomes;
- a complete-selection declaration; and
- execution constraints that affect the observation, such as a locale,
  timezone, random seed, network policy, or service image.

The identity of a file input is its content digest and logical role. Paths are
recorded for explanation, but a path alone is not an input identity.

An adapter must declare its input kinds and construct a canonical input
manifest before execution. It must reject an undeclared dynamic read when the
execution backend can observe file access. Where a backend cannot enforce that
rule, the result is labelled best-effort and cannot be reused under a profile
that requires reproducible verification.

External state is an input too. A test that reads a mutable service, current
time, environment variable, or downloaded artifact must bind the observed
version, fixture identity, clock control, or image digest. If no stable
identity exists, the method is fresh-only and cannot reuse an older result.

Secrets are represented by host-issued version or reference IDs, never by their
values or hashes of low-entropy values. Rotating a secret invalidates a task
only when the adapter declares that secret version as an input.

### 3.3 Execution environment remains a separate dimension

A procedure answers a question in a particular environment. Python version,
CPU architecture, operating-system image, and child environment can change an
observation even when the procedure and source files do not change.

The environment record therefore contains:

- an image or machine class identity when the host can attest one;
- the interpreter implementation and version;
- the relevant platform and execution policy;
- an environment-variable closure limited to variables the adapter consumes.

The entire parent environment is not a useful identity for unrelated tasks. It
is unpredictable, can contain secrets, and invalidates work for variables no
component reads.

For reproducible profiles, the trusted executor uses an immutable image digest
and records that digest. Local machine details can produce a local result, but
another host treats them as a different environment unless policy places both
under the same declared environment class.

### 3.4 Complete selection is part of the task

The plan first establishes the population a task must observe. For a frozen
suite that population is the suite's complete case set; for a test program it
is the selected immutable test collection. A task observes every member or
records the omitted members and the reason.

Filters create diagnostic tasks. They are useful in an inner loop, but their
identities include the filter and cannot satisfy an obligation that requires
the complete population. This rule follows the task rather than relying on a
later `selection.full` assertion that could be lost or rewritten.

### 3.5 Results and identity are linked, not interchangeable

A result object contains the observations produced for a task, including
started and completed times, executor identity, output digest, and a
content-addressed result ID. Reusing a result copies the old observations; it
does not claim the task ran again.

Verification recomputes the task identity from current trusted inputs and checks
that the result names that identity exactly. It then verifies the result's
content and any allowed producer authority. A result ID by itself is only an
integrity reference.

### 3.6 The verifier executes from a trusted bundle

A verifier whose code comes from the candidate checkout is part of the thing it
is judging. CI must run a trusted verifier against candidate artifacts, not run
candidate verifier code over candidate data.

The trusted artifact is a verifier bundle: the verifier packages (`engine/`,
`sdd/`, `cli/`), their component manifest, and a compatibility label. The CI
job materializes the bundle from a protected ref (the pull request base or a
protected release tag) outside the candidate tree, then executes it with the
candidate checkout supplied only as the evaluated root. `bp protect` runs from
the same bundle.

The host must make the workflow itself trusted: protected workflow files or a
required workflow from a trusted repository, plus branch protection and
CODEOWNERS for the verifier and workflow paths. In-repository code cannot
attest those GitHub settings. A verifier running from the candidate checkout is
labelled `development-local` and cannot satisfy a profile that requires a
trusted bundle. Host protection is audited by a required check that runs with
the host's read-only token; missing host state is a failure to verify
authority, not a pass.

A newer candidate may use a schema the trusted verifier does not understand.
The trusted verifier must fail closed on unknown schema or component versions;
adopting a newer verifier is its own protected change.

### 3.7 Mutable state and side effects are isolated per trace

A read-only fingerprint can prove that an input did not change. It cannot make
a write-side seam testable: databases, files, queues, and external services all
begin from or leave behind state.

State declarations therefore name an executable plan, not a pair of strings:

- `read-only`: existing before/after fingerprint of declared paths;
- `isolated`: a declared state path and baseline fixture; the executor restores
  the baseline before every trace and discards the mutation afterwards;
- `external`: an explicit adapter (command or service image) with setup, reset,
  and teardown steps and a bound version or image digest.

A state declaration without an executable adapter fails validation. A trace
whose effects write to a store must name an isolated or external store; writing
to a read-only store is an error. Baseline fixtures are bundled into a frozen
suite and bound by the manifest, so changing the initial state invalidates the
oracle like any other input.

An operation excluded from verification is a coverage hole, not a green check.
It appears as a missing obligation (or a visible non-ordinary exception where a
profile permits one). A candidate cannot turn an uncovered write seam into
ordinary acceptance by listing it under `boundary.exclude`.

Execution backends differ in what they can isolate. A backend that cannot
restore or observe a store may run the method fresh, but it must record that
limitation and cannot claim coverage for the unbound state.

## 4. Reusing exact results

### 4.1 Reuse by exact identity, not by feature or file comparison

The reusable key is the task identity from section 3. There is no separate
"nothing important changed" heuristic. A changed input that the task consumes
changes its identity. An unconsumed change of the same kind does not.

The verifier walks the required task graph in dependency order:

1. resolve trusted declarations, profile, change set, and procedure closures;
2. construct the complete input manifest for each task;
3. look for an authorized result with the exact identity;
4. execute only tasks without a usable result; and
5. create a new evaluation that references both reused and fresh results.

Result reuse does not alter trust. A local cache can avoid repeated local work.
A shared or remote cache is used only when its namespace, producer, integrity,
and retention rules fit the active policy. One candidate cannot populate a
namespace trusted by another project.

### 4.2 Reuse policy belongs to the method

Exact inputs do not make every observation reproducible. A compiler run,
pure comparison, and call to a remote service require different reuse rules.

Each method declares one of:

- `reusable`: the executor can establish all observation inputs, so an exact
  result remains applicable;
- `fresh`: the method can observe unbound state and must execute for this
  evaluation;
- `bounded`: a trusted environment class or observation lets the host give the
  result a limited validity window.

`bounded` is a host decision with an explicit basis, not a timestamp added to
an otherwise inapplicable result. Profiles can require fresh execution even
for a reusable method.

Failures and execution errors can be reused under the same rules. Reusing a
failure avoids wasted work and does not convert it into a pass. A policy that
needs a new attempt after infrastructure errors can request fresh execution of
only those error tasks.

### 4.3 A reusable result is an object

Large observations, test output, and artifacts live in content-addressed
objects. Evaluation manifests reference those objects by digest. A tool can
stream or garbage-collect them without changing an evaluation as long as its
policy says those objects are available.

The evidence bundle contains the manifest and every object needed to evaluate
it, or a trusted locator plus digest for objects governed by a retention
policy. A missing object makes that task unusable; it does not silently make
the conclusion disappear from the evaluation.

Reuse metadata records the original result, current evaluation, task identity,
cache or store, and whether the store was trusted for this policy. Retained
results can then be audited without pretending they ran again.

### 4.4 Why this is safe to make selective

Selective execution is a consequence of exact closure, not a separate
optimizer. If a documentation component changes, the tasks that did not use
it keep their identities. If a comparison algorithm, fixture, environment, or
complete case set changes, every task that used it gets a different identity.

The remaining assumption is that an adapter's declared input manifest is
honest. Immutable components, execution-level read observation where
available, and a trusted result producer constrain that assumption. Profiles
that cannot meet it require fresh results.

### 4.5 Same-run deduplication is exact reuse

CI runs the same closed task more than once in one job: once to record
evidence, once to gate, and once to verify the acceptance record. The design
does not add a separate "trust the freshly written file" flag. That shortcut
would be indistinguishable from trusting any other agent-written JSON.

Instead, the job uses a run-scoped local result store. Each step derives the
task identity for the work it needs and reuses an authorized result only when
the procedure closure, input manifest, environment, selection, and reuse policy
all match. A changed candidate, verifier component, state baseline, comparator,
or fixture produces a different task identity and therefore a fresh run.

Reused results are labelled as reused in the evaluation. The store is local to
the job and does not carry authority beyond it; cross-run or shared caches
remain governed by the trusted-store rules in §4.1–§4.2. The same mechanism
that avoids the redundant CI runs is the one that makes any reuse auditable.

## 5. Mutation results are diagnostics

Mutation output does not appear in the obligation result table. It is produced
under the same input identity rules and stored as a report, but a report does
not make a requirement covered or change a passing result to failing.

The diagnostic record separates:

- the mutation generator, operator set, and seed, when a generator produced
  the mutants;
- an authored mutation file and its exact digest, when a person selected the
  changes;
- source and test-suite inputs;
- generated, valid, invalid, equivalent, and untested mutants;
- whether a running suite detected each valid mutant; and
- runner failures or environment errors, which are not detections.

An invalid mutant, such as one that produces text the compiler rejects before
the test suite runs, is listed as invalid. It is not counted as a kill. An
equivalent mutant remains in the report as equivalent with an attributed,
reviewed reason and is excluded from the denominator only under a diagnostic's
declared method.

The label follows the population:

- a systematic, versioned generator reports a mutation score over its valid
  non-equivalent mutants;
- a hand-authored list reports the kill rate for that declared list.

Calling the second number a mutation score hides that choosing the denominator
is doing most of the work. Neither number proves that test coverage is
adequate. A report can be compared across generator versions and suites, or
used to choose tests to improve, without entering feature acceptance.

## 6. Interfaces and data ownership

The evolution introduces four versioned schemas:

- `behavior-pack.verification-declaration/v1`: feature surfaces, obligations,
  and method references;
- `behavior-pack.policy/v1`: trusted profiles, required methods, allowed
  exceptions, and authority rules;
- `behavior-pack.result/v2`: a closed task identity, observations, executor,
  selection, and result content;
- `behavior-pack.evaluation/v2`: the selected plan, coverage, result
  references, declaration changes, review requirements, and authority.

It also extends existing protected inputs with versioned fields: boundary state
plans gain executable isolation adapters, corpus traces gain intent, and
change scopes gain the oracle diff they authorize. A verifier bundle manifest
identifies the executable components and their digests; it is a host input,
not a schema produced by the candidate.

Existing evidence and acceptance records keep schema version 1. They are
imported into an evaluation as legacy facts only when their inputs can be
reconstructed. A legacy `accepted` value is never promoted to a v2 pass. For
example:

| Legacy record | v2 interpretation |
|---|---|
| docs-only, structurally valid | known structural checks; no claim about changed surfaces |
| executable evidence with known checks | known method results when inputs still resolve; procedure identity incomplete if only a version label exists |
| filtered evidence | diagnostic result only |
| advisory mutation record | diagnostic report only |
| local `status: accepted` or forced record | untrusted metadata |

The host owns the change set, profiles, trusted verifier bundles, and review
events. A feature owns its declarations. Evidence owns immutable manifests and
results. Mutation owns diagnostic reports. A display command can summarize
these together, but the stored authority of each fact does not move.

The existing commands can remain entry points while producing clearer objects.
For example, `bp evidence record` can resolve a plan, reuse exact results,
execute missing tasks, and emit an evaluation. `bp spec gate` must be given or
configured with a profile and reports coverage and conclusions instead of
inventing a universal acceptance policy. `bp metrics --mutants` remains a
diagnostic command and updates to the separated report.

## 7. Delivery in small slices

Each slice must remain useful with the previous slice absent.

### Slice 1: declarations, surfaces, and profiles

Add the declaration and policy schemas, read trusted change sets, resolve path
coverage, and emit the evaluation fields. Existing checks become initial
methods, with procedure identity temporarily shown as unknown. No v1 record is
upgraded to a pass.

This slice fixes the most misleading part of the current model: a feature that
changed executable code will visibly lack evidence for that surface even if
its Markdown validation is complete.

### Slice 2: trusted task identity and isolated adapters

Package the initial methods as components, calculate dependency closures, bind
complete input manifests, and have a trusted executor create closed task
results. Keep execution fresh. This establishes the identity needed by both
reproducibility and later reuse.

Adding a bound test-program adapter here gives automation changes an honest
path that does not require inventing a user-visible behavior contract.

### Slice 3: trusted verifier and protected oracle inputs

Run the gate from a trusted verifier bundle external to the candidate checkout,
and label local candidate-code runs as `development-local`. Make mutable state
declarations executable (isolated/external plans with bundled baselines) and
turn excluded write seams into visible coverage holes. Add trace intent
(`specified`, `observed-defect`, `unclassified`) and structured oracle diffs
backed by accepted change scopes on the trusted base.

This slice is what makes the task identity protect something: the code running
the method is trusted, the state it observes is isolated and bound, and the
meaning of the expected output is explicit and protected.

### Slice 4: exact result reuse

Add the local result store and exact lookup, trusted-store policy, object
storage, and explicit fresh/bounded methods. Report reused results alongside
fresh ones. Do not add broader cache matching.

CI's record → gate → verify-record sequence uses a run-scoped local result
store and reuses exact task results across steps. There is no separate
"same-run trust" flag: a result is reused only when the full task identity
matches, and the evaluation marks it as reused.

Upgrade cost can now be expressed as the changed procedure closures and their
dependent tasks rather than as a whole-repository rerun.

### Slice 5: diagnostic separation

Move mutation evidence out of obligation results, fix the accounting of
invalid and equivalent mutants, and distinguish generated mutation scores from
authored-list kill rates. Retain report bindings so diagnostics still
invalidate when their own inputs change.

The ordering keeps acceptance semantics stable before changing how expensive
they are to reproduce. Result reuse depends on trustworthy procedure identity
and protected execution inputs, and is therefore deliberately after slices 2
and 3.

## 8. Required regression cases

Implementation is not complete unless the following cases are observable:

- A documentation-only change can satisfy `documentation@1`.
- Changing an implementation file under a documentation-only profile produces
  a missing obligation, not success.
- An automation change with a passing bound test can satisfy a tooling profile
  while still reporting that no behavior contract covers it.
- A failed test, a missing result, an infrastructure error, and a permitted
  waiver remain distinct.
- A host-derived base cannot be replaced by a declaration in the candidate.
- Removing a trusted obligation is a protected declaration change.
- The same displayed version with a changed comparator produces a different
  procedure and task identity.
- A change to an unrelated diagnostic component does not invalidate a behavior
  task.
- A change to a fixture, complete case set, environment image, or consumed
  environment variable invalidates every task that declares it.
- A filtered result and a reused complete result cannot satisfy the same
  obligation.
- A candidate-modified verifier (`engine/`, `sdd/`, `cli/`) cannot make a
  trusted-bundle gate pass, and a local candidate-code run is labelled
  `development-local`.
- A write-side trace is isolated per trace; without baseline/reset the second
  trace fails, and an excluded write seam is a coverage hole rather than
  ordinary acceptance.
- A new suite version whose oracle diff is not covered by an accepted base
  change is rejected; an accepted change with the full diff is allowed, while
  comparator loosening and case removal remain errors.
- An `observed-defect` trace cannot silently become a regression or a specified
  requirement without a governed oracle change, and unclassified traces surface
  as oracle debt.
- The record → gate → verify-record CI steps reuse exact task results within
  the run; a changed candidate, verifier, or state baseline changes the task
  identity and forces a fresh run.
- Missing host credentials make the host-protection check fail rather than
  report authority as verified.
- An untrusted cache entry and a valid result with the same digest remain
  different trust decisions.
- An expired or missing result object is not interpreted as success.
- Invalid, equivalent, escaped, and test-detected mutants have distinct
  outcomes, and runner errors are not counted as detections.
- A v1 docs-only acceptance record never appears as behavior evidence in a v2
  evaluation.

## 9. Consequences and accepted limitations

This design deliberately gives up a single `accepted` boolean. Consumers have
to name the policy profile and required facts they use, which costs integration
work. In return, a structural review cannot accidentally be consumed as
behavioral assurance.

It also cannot eliminate judgment. Someone still decides which surfaces a
change affects, what an obligation means, which method can answer it, and
whether a generated or authored mutation set is useful. What the system can
do is keep those decisions attributable and keep execution facts separate from
them.

Finally, exact reuse applies only to facts a method can bind. Tests that depend
on an unrepresentable external world remain fresh. That is a limit on reuse,
not a reason to call an older pass current.

The repository also cannot prove its own host settings. Trusted workflow
provenance, branch protection, and CODEOWNERS remain host obligations; the
verifier can audit them with host-issued credentials but cannot replace them.
Likewise, deciding that a new oracle expectation or trace intent is correct is
human judgment. The machine binds the diff, the inputs, and the authorization,
and keeps them attributable.
