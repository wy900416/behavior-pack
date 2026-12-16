# Data Model (v1)

> **Merged layout (2026-12-06).** The data model below is unchanged, but the
> files moved into the feature directory: the boundary is shared at
> `specs/systems/<system>.boundary.yaml`; a feature's behaviors and corpus live
> at `specs/<feature>/behaviors.yaml` and `specs/<feature>/corpus.jsonl`. The
> behavior pack is still the logical unit; there is no top-level `pack/` tree.
>
> v1 revises v0 (2026-12-04) and closes the seven gaps in
> `docs/B-006-conclusion.md` §3. The core is unchanged: **behavior is the asset,
> code is a build artifact; "same input → same output" must be decidable.**
> §9 lists every v0 → v1 change and its implementation status.

## 0. Terms

| Term | Meaning |
|---|---|
| Behavior pack | A regenerable unit: behaviors + examples + invariants + comparators + state/environment references |
| Boundary declaration | One per system: three faces, outcome classes, exclusions, state map, environment, comparators |
| Corpus | Recorded or constructed traces; each is a complete input tuple + expected output |
| Observable | One output surface a consumer can see: HTTP status/body, stdout, exit code, ... |
| Comparator | The equivalence mode and rule for one observable |
| Outcome class | A success/error class for the seam; the corpus must cover every class |
| Change scope | The set of behaviors a change may touch; input to diff classification |
| Known deviation | Old behavior deliberately kept, with an owner and a review point |
| Frozen suite | Tests generated from a behavior version and checked in as the regression oracle |
| Regeneration | Generating an implementation from the pack; N-version regeneration detects ambiguity |

## 1. System boundary declaration

The boundary is **data**, not prose. It answers four questions: who enters, what
consumers see, which state is touched, and what differences are allowed.

`specs/systems/orders.boundary.yaml`:

```yaml
system: orders
owner: order-platform
version: 3
declared_at: 2026-12-03

faces:
  upstream:
    - protocol: http                      # http / cli / mcp / kafka / ...
      operations: ["GET /api/orders", "POST /api/orders"]
      auth: bearer
  user:
    - surface: angular                    # angular / terminal / api-client / ...
      screens: ["/orders"]
      states: [empty, loading, error, populated]
      observables: [response.status, response.body, response.headers]
  downstream:
    - name: payment-svc
      kind: http
      contract: contracts/payment@2
    - name: inventory-db
      kind: sql
      contract: contracts/inventory@5
      shared: true

outcomes:                                 # outcome classes for this seam; the corpus must cover each one
  success: "2xx"
  invalid-input: "4xx"
  server-error: "5xx"
  timeout: "no response within deadline"
  downstream-failure: "a downstream call fails"

exclude:                                  # undeclared = unprotected; exclusions must be explicit
  - what: /admin/**
    why: internal ops only, no external consumer
    risk_owner: order-platform
  - what: /v1/orders
    why: deprecated; 2 consumers migrating
    risk_owner: order-platform
    until: 2027-03

state:                                    # every store the system touches must appear here
  orders-db:
    mode: inside                          # snapshot into the input; can be rebuilt from the snapshot after deletion
    snapshot: pg_dump --table=orders
    reset: truncate
  inventory-db:
    mode: shared                          # both sides read/write; a cross-system contract is required
    contract: contracts/inventory@5
    note: never regenerate both sides at once
  redis-cache:
    mode: outside                         # someone else's state: replay requests/responses
    replay: vcr/cache

env:
  clock:
    mode: fixed                           # fixed / injectable / real
    value: 2026-01-01T00:00:00Z
  seed: 42
  timezone: UTC
  locale: en
  flags: { orders-v2: "on" }
  deps_lock: lock/deps.lock

comparators:
  - path: response.status
    mode: exact
  - path: response.body.order.created_at
    mode: normalized
    rule: mask-timestamp
    clock: true                           # this observable comes from the clock; it needs reason + owner
    reason: the value is a wall-clock timestamp
    owner: order-platform
  - path: response.body.order.id
    mode: membership
    rule: uuid
  - path: response.body.code
    mode: exact
  - path: effects.kafka.orders.created
    mode: sequence

unknowns: []                              # non-empty means no equivalence claim may be made
```

The same structure describes a CLI (an excerpt from
`specs/systems/specd.boundary.yaml`):

```yaml
faces:
  upstream:
    - protocol: cli
      operations: ["check [FILE|DIR]", "hash FILE", "render FILE --check"]
      auth: none
  user:
    - surface: terminal
      observables: [stdout, stderr, exit_code]
  downstream: []                          # empty list is valid
outcomes:
  success: "exit 0"
  blocked: "exit 1"
  usage-error: "exit 2"
state:
  repo-tree:
    mode: read-only                       # read-only input: no reset, but it must not be rewritten
    paths: "per trace, from the trace's state.paths"
env:
  clock: real
```

**Hard rules**

- Every store or input tree that is touched must be classified in `state`;
  unclassified → block.
- `inside` must support snapshot + reset; if it cannot, change it to `outside`
  or add the capability first.
- `outside` must support replay + a contract; otherwise equivalence tests will be
  flaky.
- `shared` must have a cross-system contract, and both sides must not be
  regenerated at the same time.
- A `read-only` input must list its paths per trace and stay byte-identical
  before and after the run; needing a reset means it is not read-only.
- **Clock**: when `env.clock.mode` is not `fixed`, every observable read from the
  clock must be marked `clock: true` in `comparators` and carry `reason` +
  `owner`; without that declaration → block. A `fixed` or `injectable` clock may
  use exact comparison.
- **Outcome classes**: every class in `outcomes` must be covered by the corpus;
  a corpus outcome that is not declared → block. Error shapes not listed in
  `outcomes` are unprotected and a risk the owner signs.
- Reconcile declarations with the real surface: exists but undeclared and not
  matched by `exclude` → block; matched by `exclude` → warn with the exclusion's
  owner; declared but no traffic → warn. A command cannot be both declared and
  excluded.
- Changing an ownership, an exclusion, or an outcome class is a behavior-pack
  change and goes through an explicit diff.

## 2. Behavior pack

`specs/orders/behaviors.yaml`:

```yaml
pack: orders/create
version: 7
boundary: orders@3
owner: order-platform
updated_at: 2026-12-03

behaviors:
  - id: BEH-ORDERS-001
    title: create an order
    given: inventory has the item
    when: POST /api/orders with a valid cart
    then: 201 + order id; exactly one orders.created event
    examples: [TR-0001, TR-0002]          # corpus trace ids, not separate files
    invariants: [one-event-per-order, order-id-unique]
    comparators: [response.status, effects.kafka.orders.created]
    since: 7

  - id: BEH-ORDERS-002
    title: reject an empty cart
    given: an empty cart
    when: POST /api/orders
    then: 400 with code EMPTY_CART; no event
    examples: [TR-0003]
    invariants: [no-event-on-error]
    comparators: [response.status, response.body.code, effects.kafka.orders.created]
    since: 7
```

**Rules**

- Behavior ids are stable and never reused; deleting a behavior requires an
  explicit `deprecated` marker and its `replaced_by`.
- `examples` are corpus trace ids; every example must resolve to a trace with the
  same `behavior`, and each trace belongs to exactly one behavior. Separate
  `examples/*.yaml` files are no longer used.
- `since` is the pack version that introduced the behavior; tests and corpus are
  frozen against it.
- `requirements` is SDD metadata and is stripped from the frozen pack snapshot.
  A frozen suite proves behavior, not FR coverage; use the live `spec.md` /
  `behaviors.yaml` and `bp spec trace` for the FR → BEH → TR matrix.
- The pack version increments when any behavior, example, invariant, comparator,
  state, environment, or outcome entry changes.
- `boundary` must point to an existing `boundary@version`; a dangling version →
  block.

## 3. Corpus entries

One corpus entry = one complete input tuple. The protocol determines the fields
inside `inbound` / `outbound` / `effects`, but four things are always present:
**input, downstream, state, environment**.

HTTP:

```json
{"id":"TR-0001","behavior":"BEH-ORDERS-001","boundary":"orders@3","outcome":"success",
 "inbound":{"method":"POST","path":"/api/orders","headers":{"auth":"..."},"body":{"cart":[]}},
 "downstream":[{"name":"inventory-db","request":"SELECT ...","response":"fixtures/inv-001"}],
 "state":{"orders-db":"snapshots/empty","inventory-db":"fixtures/inv-001","redis-cache":"vcr/cache/001"},
 "env":{"clock":"2026-01-01T00:00:00Z","seed":42,"flags":{"orders-v2":"on"}},
 "outbound":{"status":201,"body":{"id":"<uuid>","created_at":"<ts>"}},
 "effects":[{"kind":"kafka","topic":"orders.created","payload":{"id":"<uuid>"}}],
 "source":"prod","sanitized":true,"captured_at":"2026-11-30T10:00:00Z"}
```

CLI:

```json
{"id":"TR-0001","behavior":"BEH-SPECD-001","boundary":"specd@1","outcome":"success",
 "inbound":{"argv":["check","corpus/fixtures/url-shortener"],"cwd":"."},
 "downstream":[],
 "state":{"paths":["corpus/fixtures/url-shortener"]},
 "env":{"python":"3.13.5","locale":"en_US.UTF-8","clock":"real"},
 "outbound":{"exit_code":0,"stdout":"checked 1 spec(s), 1 plan(s), 0 change(s): 0 block(s), 0 warning(s)\n","stderr":""},
 "effects":[],
 "source":"hand","sanitized":true,"captured_at":"2026-12-04T00:00:00Z"}
```

**Rules**

- One corpus entry = one complete input tuple; an entry missing `state`, `env`,
  or `boundary` is unusable.
- `boundary`, `behavior`, and `outcome` must agree: the behavior belongs to that
  boundary, and the outcome is declared in that boundary's `outcomes`.
- `state` has two valid shapes: a store → snapshot reference map (`inside` /
  `outside` / `shared`), or `{"paths": [...]}` for a read-only seam (matching the
  boundary's `mode: read-only`). The loader normalizes both into `(store, ref)`
  pairs.
- `source` is `prod` / `test` / `hand`; `prod` requires `sanitized: true`.
- Stateful behaviors use trace sequences: several entries sharing
  `"trace": "<id>"` and ordered by `"step": 1..n`, not loose requests.
- The corpus is a regression oracle and is frozen; new entries must not rewrite
  old ones (a schema migration is an explicit change; see §9).

## 4. Comparators and diff classification

| Mode | Use for | Rule example |
|---|---|---|
| exact | status codes, error codes, schema fields, stdout | must be equal |
| normalized | timestamps, UUIDs, order, floats | mask both sides first; `rule` is required |
| invariant | uniqueness, totals, referential integrity | predicate holds |
| membership | allowed shapes | any 6-char base62 / any UUID |
| distributional | latency, sampling | p99 < 200ms |
| sequence | event order, idempotency | ordered / one side effect per repeated call |

**Comparator rules**

- Default to exact. Any normalized / invariant / membership / distributional /
  sequence comparator must provide a `rule`; any relaxation needs `reason` +
  `owner` (invariant 5).
- A path is a dotted pointer inside an observation, e.g.
  `response.body.order.id`, `stdout`, `effects.0.kind`.
- A clock-derived observable must satisfy both conditions: `clock: true`, and no
  exact comparison while `env.clock.mode` is not `fixed`.
- Comparison order is fixed: exit/status → primary output → diagnostic output.
  Report the diff first, then classify; comparators do not guess causes.

A diff is one of exactly four classes:

| Class | Judgment | Action |
|---|---|---|
| regression | the behavior is outside this change scope, or the difference does not match the declaration | block |
| declared change | the behavior is in scope and the difference is expected; an `accepted` scope authorizes the update, a `proposed` scope holds it and blocks by default | update pack / tests / corpus after acceptance |
| ambiguity | independent regenerations disagree | open a behavior question; update the pack after convergence |
| known deviation | an old bug deliberately kept | `ledger/known-deviations.yaml` + expiry review |

**The change scope is data** (`changes/CHG-1.yaml`):

```yaml
change: CHG-1
pack: specd/cli@1
boundary: specd@1
behaviors: [BEH-SPECD-011]     # only these behaviors may produce a declared change
reason: add an explicit risk label to digest --risks output
owner: yukun-wang
status: proposed               # proposed / accepted / rejected
declared_at: 2026-12-04
```

- Any diff outside `scope.behaviors` is a regression, even if it "looks like" the
  intended change.
- While a change is not `accepted`, in-scope diffs remain proposed and must not
  auto-update the corpus or tests. `bp check` exits 1 for a `hold` by default;
  `--allow-proposed` is an explicit preview switch, not a CI mode.
- Every diff run produces a machine-readable record (who ran it, which commit,
  each class) under `ledger/`.

**Fixed fields of a known deviation** (`ledger/known-deviations.yaml`, per entry):
`id`, `system`, `behaviors`, `symptom`, `repro`, `why_excluded`, `risk`, `owner`,
`review_by`, plus the lifecycle field `status` (open/closed). `behaviors` is a
non-empty list of `BEH-*` ids: a deviation without a behavior cannot classify a
diff. A missing field means the entry is not recorded and must not be cited.

Two optional fields narrow an entry so it cannot excuse the whole behavior:

```yaml
traces: [TR-0008, TR-0009]        # only these corpus traces
match:                            # and only differences that look like the symptom
  path: stderr                    # a declared boundary comparator
  contains: "Traceback (most recent call last)"
  # alternatives: regex: "...", equals: <JSON value>
```

Without `traces`/`match` the entry is behavior-wide. With `match`, every
difference on an excused trace must match the signature. `bp check` rejects an
entry whose behaviors/traces/comparator path is unknown, and blocks an open entry
whose `review_by` has passed. A known deviation is an explicit debt, not a
silent way to keep a broken observable.

**Policy:** keep old bugs by default, but never silently. A kept bug exists only
as an explicit ledger entry with a behavior, an owner, and a review date; a diff
that is not listed is a regression. The ledger is the only way to say "this old
behavior stays broken".

## 5. Frozen tests and the change protocol

A test record:

```json
{"test":"test_create_order_201","behavior":"BEH-ORDERS-001","pack":"orders/create@7",
 "suite":"tests/frozen/orders.create@7","oracle":"pack","generator":"agent-b",
 "change": null,"frozen_at":"2026-12-03T09:00:00Z"}
```

**Rules**

- Tests are generated from the pack; the generator **does not read the
  implementation**. Use a different agent/model to avoid self-confirmation.
- Tests are frozen per `pack@version` and checked in; do not generate them at
  runtime (otherwise expectations can be silently changed).
- A suite is self-contained: `requires` records every fixture copied into the
  suite (with a hash). A missing fixture or hash mismatch is a harness error, not
  a behavior diff. The runner materializes verified fixtures into an isolated
  temporary root and executes with that root as cwd. Boundary environment inputs
  are reconstructed there (`git: present` creates `.git`); runner metadata such
  as the legacy `.bp-root` marker is never exposed to the implementation. A
  historical suite without `requires` uses the project root explicitly.
- Changing a test must be authorized by a behavior-pack diff: the `change` field
  points at `changes/<id>.yaml`. Tests changing while behavior does not =
  weakening the oracle → block.
- The mutation score is advisory evidence of oracle strength, not a gate. When
  `runner.yaml` declares `mutants`, evidence binds a `mutation-check` with score,
  survivor IDs, and `review_required`; `bp metrics --mutants` remains available
  as a standalone report. A high score does not by itself authorize a test
  change, and a low score is a review question, not a numeric fail.
- Mutation targets are project-root-relative files; each mutant runs against an
  isolated copy of the implementation tree so multi-file relative imports stay
  resolvable and the checkout is never modified.
- The change class determines what old tests should do:

| Change | Old tests | New tests | Corpus |
|---|---|---|---|
| Refactor | 100% stay green | optional | zero diff |
| Increment | all green | cover the new behavior | zero diff on the old part |
| Behavior change | only in-scope behaviors may fail | update the matching tests | diff only inside the scope |
| Breaking | consumer contracts + migration | update | listed explicitly |

## 6. Regeneration and ambiguity

- The same `pack@version` is used by different agents/models to generate one
  implementation each.
- Run the diff over the corpus; a fork is a pack ambiguity, not "who is right".
- Ambiguity rate = diverging behaviors / declared behaviors.
- A regenerated implementation must support "delete it and rebuild from the
  pack"; otherwise it is not regenerable.

## 7. Versions and evidence chain

- `boundary@version`, `pack@version`, the frozen suite, and the corpus snapshot
  reference each other.
- Any pack change produces a new `pack@version` and a new frozen suite; old
  suites are kept for audit.
- Equivalence runs (who ran them, which commit, which corpus, the result) go to
  `ledger/` as evidence of "unchanged"; machine-readable diff records must be
  checked in, not only cited from a report.

## 8. Concierge validation (before writing the engine)

1. Pick one seam and fill a one-page boundary: three faces, `outcomes`, `state`,
   `env`, comparators, `unknowns: []`.
2. Record 20 traces covering every class in `outcomes` (not only happy paths).
3. Hand-write the comparator table: every observable has a mode + rule; every
   relaxation has a reason + owner; every clock observable is marked
   `clock: true`.
4. Define a change scope, run old vs. new, and classify by hand into the four
   classes.
5. Pass criteria: zero unexplained diff outside the scope; at least one
   `declared change` classified correctly; the whole exercise takes < 1 day.
6. Failure signals: downstream cannot be replayed, a store is unclassified, a
   consumer is unknown, or an `outcomes` class has no coverage → fix the
   declaration or the recording; do not write the engine.

## 9. v0 → v1 migration

| # | v0 problem | v1 fix | Status |
|---|---|---|---|
| 1 | faces were shaped like HTTP + browser | a face declares only `protocol` / `surface` / `observables` / `operations`; CLI uses `stdout, stderr, exit_code` | landed (`specd.boundary.yaml`) |
| 2 | state had only inside / outside / shared | add `read-only`: an input tree listed per trace, no reset | landed |
| 3 | clock was only `env.clock: fixed` | clock observables need `clock: true` + reason + owner; non-fixed clocks forbid exact | landed (C-04) |
| 4 | error classes were hard-coded as 4xx/5xx/timeout | each boundary declares its own `outcomes`; the corpus must cover every class | landed (success / blocked / usage-error) |
| 5 | examples pointed at separate YAML files and drifted from the corpus | `examples` are corpus trace ids; both directions are validated | landed |
| 6 | the four classes had no scope data structure | the `behaviors` list in `changes/<id>.yaml` is the classification input; an unaccepted change cannot update the corpus | landed (`engine/classify/`) |
| 7 | known deviations had no fixed location or fields | `ledger/known-deviations.yaml` + 9 required fields (including `behaviors`) | landed (KD-001, B-024) |

**Breaking changes**: the corpus now requires `outcome`; `state` may use the
`{"paths": [...]}` shape; `outbound.exit` is standardized as
`outbound.exit_code`; pack `examples` changed from file paths to trace ids. The
existing `specd/cli@1` and its 23 traces are migrated to v1 with zero behavior
change (see `ledger/2026-12-04-replay.md` and the post-migration replay record).
