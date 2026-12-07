# Worked example: URL shortener

A small, complete specd mini-root: a validated `system` spec in SLF, its
validation record, and a plan bound to the spec's canonical hash.

```text
examples/url-shortener/
├── specs/system/url-shortener.slf   validated POC spec (records)
└── plans/url-shortener.md           draft plan, spec_sha bound to the hash
```

## Run the checker

From the repository root:

```bash
python3 tools/specd.py check --root examples/url-shortener
# checked 1 spec(s), 1 plan(s), 0 change(s): 0 block(s), 0 warning(s)
```

CI runs the same command on every push and pull request.

## Watch it catch an out-of-band edit

In real use the agent makes every edit. The mutation below simulates a hand edit
so you can see the detector: copy the example, break one requirement id, and run
the checker again.

```bash
tmp=$(mktemp -d)
cp -r examples/url-shortener "$tmp/"
sed -i 's/^req|REQ-URL-SHORTENER-001|/req|REQ-SYS-001|/' \
  "$tmp/url-shortener/specs/system/url-shortener.slf"
python3 tools/specd.py check --root "$tmp/url-shortener"
```

The checker reports the wrong `REQ` prefix and a hash mismatch: the validated
content changed, so the recorded `hash|...` no longer matches.

## What the record proves

The spec was validated in a separate context against `checklists/validate.md`;
the `val` record names the checklist hash and the `hash` record binds the result
to the canonical SLF hash. The authorization guess ("any team member may create a
short link") is a fenced high-risk fact: its `asm` record has `high` risk and
`conf: agent (POC)`, and must be confirmed before production.

This example is a format walkthrough, not a production system. The POC code and
acceptance run are not included yet.
