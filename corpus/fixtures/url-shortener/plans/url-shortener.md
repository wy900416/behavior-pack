---
plan: "plan-url-shortener"
spec: "url-shortener"
spec_sha: "39dd12290543cc2e2158b94e608d0d8334bcf2858a6db2289f6a58fc1b0fa2fd"
change: ""
status: draft
updated: 2026-12-02
owner: "agent:builder"
---

# Implementation plan: URL Shortener

> A plan is not a spec. It coordinates implementation and test generation. It is
> bound to the spec's canonical hash: if the spec changes, this plan is `stale`.

## Scope

- Spec: `url-shortener` (validated)
- In scope: `REQ-URL-SHORTENER-001`, `REQ-URL-SHORTENER-002`
- Out of scope: custom domains, analytics, public signup, link expiry

## Decision

- Recommendation: build a slice
- Smallest slice that answers the product question: create and resolve a code in
  memory, with a browser redirect.
- Why now: the acceptance scenarios need a running demo.
- What would change the decision: users need persistence or access control before
  the demo.

## Architecture

- Shape: single module
- Components: HTTP handler -> in-memory code map
- Data flow: request -> handler -> store -> response/redirect
- Storage: in-memory map, seeded with nothing
- Interfaces: `POST /links`, `GET /:code`
- Rejected alternatives: a database (not needed for the POC)

## File Map

| Path | Action | Track | Depends on |
|---|---|---|---|
| `src/app.py` | create | T1 | |
| `tests/test_shorten.py` | create | V1 | T1 |

## Work Tracks

| Track | Agent | Files | Depends on | Done when |
|---|---|---|---|---|
| T1 | builder | `src/app.py` | | both requirements work in a local run |
| V1 | verifier | `tests/test_shorten.py` | T1 | every in-scope REQ has a passing test |

## Test Strategy

| REQ | Test file | Level | Owner |
|---|---|---|---|
| `REQ-URL-SHORTENER-001` | `tests/test_shorten.py` | integration | verifier |
| `REQ-URL-SHORTENER-002` | `tests/test_shorten.py` | integration | verifier |
