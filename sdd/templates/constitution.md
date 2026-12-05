---
version: 1.0.0
ratified: {{DATE}}
owner: unassigned
---
# Constitution

> One page, versioned. A plan that violates an article is an exception with
> evidence, not a silent deviation.

## Mission

TODO: what this project is for, who it serves, and what success looks like.

## Principles

### P1 — The specification is the source of truth

Behavior and intent are declared before implementation. Code is replaceable;
the specification is not.

### P2 — Acceptance is executable

Every requirement has evidence that can be re-run. Prose alone is not
acceptance.

### P3 — Smallest change, explicit scope

No hidden scope. A change names the requirements it may touch; everything else
is expected to stay unchanged.

### P4 — Decisions are recorded

Ambiguity is resolved before implementation and written down with the
alternatives considered.

### P5 — Tests come from the specification

Tests are derived from the declared behavior, never from the implementation
being judged.

## Quality gates

- QG-01: `python3 -m sdd check` reports 0 errors for every accepted feature.
- QG-02: every requirement maps to at least one task and one validation row.
- QG-03: every success criterion has recorded evidence.
- QG-04: no accepted feature contains an open question.
- QG-05: the full test suite passes before a feature is accepted.

## Non-goals

TODO: what this project deliberately does not do.
