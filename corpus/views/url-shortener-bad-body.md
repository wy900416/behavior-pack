> specd-view sha256:39dd12290543cc2e2158b94e608d0d8334bcf2858a6db2289f6a58fc1b0fa2fd spec=url-shortener status=poc/validated source=corpus/fixtures/url-shortener/specs/system/url-shortener.slf

# URL Shortener (edited)

> Short links for a small internal team.

## Source

> Build a small URL shortener for our internal team: paste a long link, get a short code, and open the short link to reach the original page. (2026-12-02)

## Context

The internal team shares long links in chat and docs. A short code is easier to paste and read. The POC covers one team and one deployment.

Non-goals: custom domains, analytics, public signup, link editing, link expiry

## Acceptance

| Goal | Signal | Scenario | Expected | Maps to |
|---|---|---|---|---|
| `GOAL-001` | a teammate can turn a long link into a short one | A teammate pastes a valid URL and shortens it. | The result contains a short code. | REQ-URL-SHORTENER-001 |
| `GOAL-002` | a short link opens the original page | A teammate opens a short link in a browser. | The original page opens. | REQ-URL-SHORTENER-002 |

## Requirements

### REQ-URL-SHORTENER-001: Create a short code

- **Priority:** must
- **Source:** user
- **Given:** an absolute http or https URL
- **When:** the team member shortens it
- **Then:** the response contains a short code

### REQ-URL-SHORTENER-002: Resolve a short code

- **Priority:** must
- **Source:** user
- **Given:** an existing short code
- **When:** someone opens it
- **Then:** the browser reaches the original URL

## Assumptions

| # | Assumption | Basis | Risk | Confirmed | Revisit |
|---|---|---|---|---|---|
| ASM-001 | Links live in memory and are lost on restart | POC simplification; the cheapest store | low | no | before production |
| ASM-002 | Only http and https URLs are accepted | The source says link; these are the common cases | low | no | first user feedback |
| ASM-003 | Any team member may create a short link | The source names an internal team, not roles | high | agent (POC) | before production |

## Agent Decisions

| # | Question | Chosen | Why | Alternatives | Reversible | Revisit |
|---|---|---|---|---|---|---|
| DEC-001 | How to generate a short code | random base62, six characters | simple and enough space for the POC | hash of the URL | true | 10k links |
| DEC-002 | What to do with a duplicate URL | create a new code every time | keeps the create path stateless | reuse the existing code | true | first user feedback |
