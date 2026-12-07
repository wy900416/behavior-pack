#!/usr/bin/env python3
"""specd: SLF spec store and checks.

A spec is `specs/system/<id>.slf`: one record per line, `|`-separated fields,
`\\` escapes `\\ | ; newline`, `;` separates list items, field positions follow
the schema below.

    schema|specd/1
    spec|url-shortener|system|poc|validated||internal-tools|2026-12-02|URL Shortener|Short links for a small internal team.
    req|REQ-URL-SHORTENER-001|Create a short code|must|user|an absolute http or https URL|the team member shortens it|the response contains a short code|

Commands:
    specd.py check [--root DIR | FILE] [--allow-empty]
                                         specs, plans, changes
    specd.py hash FILE                   canonical SLF hash
    specd.py ctx FILE [--req ID] [--format slf|card]
    specd.py render [--check] FILE       Markdown view for audit
    specd.py digest [--root DIR | FILE] [--baseline FILE | --risks]
                                         record-level change manifest
    specd.py index DIR                   one summary line per spec

Views (`ctx` and `render`) start with a `specd-view` provenance line that
carries the canonical hash and a repo-relative source path. `render --check`
reads that line and returns 0 when the view is current, 1 when it is stale or
tampered, and 2 when the view or its source cannot be read.

`digest` exits 1 when a baseline differs; that is a result, not an error. 2 is
reserved for an unusable baseline, a malformed store, or a missing root.

Exit codes: 0 no blocks/changes, 1 at least one block/change,
2 usage, parse, missing view, or empty root (unless --allow-empty).
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import re
import sys
from pathlib import Path

SCHEMA = {
    "schema": ["v"],
    "spec": ["id", "kind", "stage", "status", "version", "owner", "updated", "title", "summary"],
    "src": ["at", "text"],
    "ctx": ["text", "non_goals"],
    "goal": ["id", "signal", "scenario", "expect", "maps"],
    "req": ["id", "title", "p", "s", "g", "w", "th", "tests"],
    "asm": ["id", "text", "basis", "risk", "conf", "revisit"],
    "dec": ["id", "q", "chosen", "why", "alt", "rev", "revisit"],
    "conf": ["id", "other", "conflict", "options", "resolution"],
    "link": ["rel", "target"],
    "val": ["at", "result", "checklist", "checks", "findings"],
    "hash": ["validated", "approved"],
    "approval": ["role", "name", "at", "scope", "echo"],
    "notif": ["consumer", "name", "at", "channel"],
}
LISTS = {"non_goals", "maps", "tests", "alt", "options", "findings"}
CONFIRMED = re.compile(r"^(agent \(POC\)|user, \d{4}-\d{2}-\d{2}|needs-human|no)$")
LINKS = {"depends-on", "relates-to", "supersedes", "superseded-by"}

# One explicit card per record type. There is deliberately no fallback to the
# raw SLF line: adding a type to SCHEMA without adding it here is a programming
# error, not a record that silently leaks onto a human-facing card.
CARD_FORMATS = {
    "schema": lambda r: f"schema {r.get('v', '')}",
    "spec": lambda r: (f"spec {r.get('id', '')} | {r.get('stage', '')} | "
                       f"{r.get('status', '')} | {r.get('owner', '')} | "
                       f"{r.get('summary', '')}"),
    "src": lambda r: f"src {r.get('at', '')} | {r.get('text', '')}",
    "ctx": lambda r: (f"ctx | {r.get('text', '')}" +
                      (f" | non-goals: {'; '.join(r.get('non_goals', []))}"
                       if r.get("non_goals") else "")),
    "goal": lambda r: (f"goal {r.get('id', '')} | {r.get('signal', '')} | "
                       f"{r.get('scenario', '')} | {r.get('expect', '')} | "
                       f"{','.join(r.get('maps', []))}"),
    "req": lambda r: (f"req {r.get('id', '')} | {r.get('p', '')} | "
                      f"{r.get('s', '')} | G:{r.get('g', '')} | "
                      f"W:{r.get('w', '')} | T:{r.get('th', '')}"),
    "asm": lambda r: (f"asm {r.get('id', '')} | {r.get('risk', '')} | "
                      f"{r.get('conf', '')} | {r.get('text', '')}"),
    "dec": lambda r: (f"dec {r.get('id', '')} | q:{r.get('q', '')} | "
                      f"chose:{r.get('chosen', '')} | why:{r.get('why', '')} | "
                      f"alt:{'; '.join(r.get('alt', []))} | rev:{r.get('rev', '')} | "
                      f"revisit:{r.get('revisit', '')}"),
    "conf": lambda r: (f"conf {r.get('id', '')} | other:{r.get('other', '')} | "
                       f"{r.get('conflict', '')} | "
                       f"options:{'; '.join(r.get('options', []))} | "
                       f"resolution:{r.get('resolution', '')}"),
    "link": lambda r: f"link {r.get('rel', '')} -> {r.get('target', '')}",
    "val": lambda r: (f"val {r.get('at', '')} | {r.get('result', '')} | "
                      f"checklist:{r.get('checklist', '')} | "
                      f"checks:{r.get('checks', '')} | "
                      f"findings:{'; '.join(r.get('findings', []))}"),
    "hash": lambda r: (f"hash | validated:{r.get('validated', '')} | "
                       f"approved:{r.get('approved', '')}"),
    "approval": lambda r: (f"approval {r.get('role', '')}/{r.get('name', '')} | "
                           f"{r.get('at', '')} | scope:{r.get('scope', '')} | "
                           f"echo:{r.get('echo', '')}"),
    "notif": lambda r: (f"notif {r.get('consumer', '')}/{r.get('name', '')} | "
                        f"{r.get('at', '')} | {r.get('channel', '')}"),
}
_CARD_MISSING = sorted(set(SCHEMA) - set(CARD_FORMATS))
if _CARD_MISSING:
    raise SystemExit("specd: no card format for record type(s): "
                     + ", ".join(_CARD_MISSING))

VIEW_RE = re.compile(
    r"^(?:>|#)\s+specd-view\s+sha256:(?P<hash>[0-9a-f]{64})"
    r"\s+spec=(?P<spec>\S*)"
    r"\s+status=(?P<status>\S*)"
    r"\s+source=(?P<source>.+?)\s*$")

V1_HEADER_RE = re.compile(r"^digest sha256:[0-9a-f]{64} specs:\d+$")
V1_RECORD_RE = re.compile(r"^\S+ sha256:[0-9a-f]{64}(?:\s|$)")
V2_HEADER_RE = re.compile(r"^digest/2 sha256:([0-9a-f]{64}) specs:(\d+)$")


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(2)


def esc(value):
    if value is None:
        return ""
    return (str(value).replace("\\", "\\\\").replace("|", "\\|")
            .replace(";", "\\;").replace("\n", "\\n"))


def unesc(text):
    out, i = [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            n = text[i + 1]
            out.append({"n": "\n", "|": "|", ";": ";", "\\": "\\"}.get(n, "\\" + n))
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def split_escaped(text, sep="|"):
    parts, buf, i = [], [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            buf.append(text[i:i + 2]); i += 2; continue
        if text[i] == sep:
            parts.append("".join(buf)); buf = []; i += 1; continue
        buf.append(text[i]); i += 1
    parts.append("".join(buf))
    return parts


def split_list(text):
    parts, i, start = [], 0, 0
    while i < len(text):
        if text[i] == "\\":
            i += 2; continue
        if text[i] == ";":
            parts.append(text[start:i]); start = i + 1
        i += 1
    parts.append(text[start:])
    return [unesc(p) for p in parts if p != ""]


def parse(text, src="<text>"):
    recs = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        fields = split_escaped(line)
        t = unesc(fields[0])
        if t not in SCHEMA:
            die(f"{src}:{n}: unknown record type {t!r}")
        names = SCHEMA[t]
        if len(fields) - 1 > len(names):
            die(f"{src}:{n}: too many fields for {t} ({len(fields) - 1} > {len(names)})")
        rec = {"t": t, "_line": n}
        for i, name in enumerate(names):
            raw = fields[i + 1] if i + 1 < len(fields) else ""
            rec[name] = split_list(raw) if name in LISTS else unesc(raw)
        if t == "spec" and rec.get("version") == "":
            rec["version"] = None
        recs.append(rec)
    return recs


def dump(recs):
    lines = []
    for rec in recs:
        names = SCHEMA[rec["t"]]
        vals = []
        for name in names:
            value = rec.get(name, "")
            vals.append(";".join(esc(x) for x in value) if name in LISTS else esc(value))
        lines.append("|".join([rec["t"]] + vals))
    return "\n".join(lines) + "\n"


def rec_line(r):
    return "|".join([r["t"]] + [
        (";".join(esc(x) for x in r.get(n, "")) if n in LISTS else esc(r.get(n, "")))
        for n in SCHEMA[r["t"]]])


def canon(recs):
    body = [r for r in recs if r["t"] != "hash"]
    body.sort(key=lambda r: (r["t"], str(r.get("id", "")), rec_line(r)))
    return "\n".join(rec_line(r) for r in body)


def digest(recs):
    return hashlib.sha256(canon(recs).encode("utf-8")).hexdigest()


def one(recs, t):
    return next((r for r in recs if r["t"] == t), None)


def load(path):
    text = Path(path).read_text(encoding="utf-8")
    return parse(text, posix(path))


def check_spec(recs, rel="<spec>", proposal=False):
    errors, warnings = [], []

    def err(rec, msg):
        errors.append(f"{rel}:{rec.get('_line', '?')}: {msg}")

    for r in recs:
        if r["t"] not in SCHEMA:
            err(r, f"unknown record type {r['t']!r}")
    schema = one(recs, "schema")
    if recs and recs[0]["t"] != "schema":
        errors.append(f"{rel}: the first record must be `schema`")
    if schema is None:
        errors.append(f"{rel}: missing `schema` record")
    elif schema.get("v") != "specd/1":
        err(schema, "schema version must be specd/1")
    for t in ("spec", "src", "ctx", "val", "hash"):
        if sum(1 for r in recs if r["t"] == t) > 1:
            errors.append(f"{rel}: more than one `{t}` record")
    spec = one(recs, "spec")
    if spec is None:
        return [f"{rel}: missing `spec` record"], warnings, ""
    spec_id = spec.get("id", "")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", spec_id):
        err(spec, "id must be lower-kebab-case")
    if spec.get("kind") != "system":
        err(spec, "kind must be `system`")
    stage = spec.get("stage", "poc")
    status = spec.get("status", "")
    version = spec.get("version")
    if not proposal:
        if stage not in {"poc", "mature"}:
            err(spec, "stage must be poc or mature")
        allowed = {"poc": {"draft", "validated", "deprecated"},
                   "mature": {"draft", "validated", "approved", "deprecated"}}[stage]
        if status not in allowed:
            err(spec, f"status {status!r} not allowed in {stage}")
        if stage == "poc" and version not in (None, ""):
            err(spec, "poc must not carry a version")
        if stage == "mature" and not re.fullmatch(r"\d+\.\d+\.\d+", str(version or "")):
            err(spec, "mature requires a semver version")
    if one(recs, "src") is None:
        errors.append(f"{rel}: missing `src` record")
    if one(recs, "ctx") is None:
        errors.append(f"{rel}: missing `ctx` record")

    reqs = [r for r in recs if r["t"] == "req"]
    if not reqs:
        errors.append(f"{rel}: at least one `req` record is required")
    seen = {}
    for r in reqs:
        rid = r.get("id", "")
        prefix = f"REQ-{spec_id.upper()}-"
        if not re.fullmatch(re.escape(prefix) + r"\d{3,}", rid):
            err(r, f"id must be {prefix}NNN")
        if rid in seen:
            err(r, f"duplicate id {rid}")
        seen[rid] = r
        for field in ("p", "s", "g", "w", "th"):
            if not r.get(field):
                err(r, f"missing `{field}`")
        if r.get("p") not in {"must", "should", "may"}:
            err(r, "p must be must, should, or may")
        if r.get("s") not in {"user", "repo", "global-skill", "agent (POC)"}:
            err(r, "s must be user, repo, global-skill, or agent (POC)")

    goals = [r for r in recs if r["t"] == "goal"]
    if not goals:
        errors.append(f"{rel}: system spec needs at least one `goal` record")
    covered = set()
    for r in goals:
        if not r.get("id"):
            err(r, "missing goal id")
        for target in r.get("maps", []):
            if target not in seen:
                err(r, f"maps to unknown {target}")
            covered.add(target)
    for rid in seen:
        if rid not in covered:
            warnings.append(f"{rel}: req {rid} is not covered by a goal")

    for r in recs:
        if r["t"] == "asm":
            if not r.get("basis"):
                err(r, "missing basis")
            if r.get("risk") not in {"low", "medium", "high"}:
                err(r, "risk must be low, medium, or high")
            if not CONFIRMED.fullmatch(str(r.get("conf", ""))):
                err(r, "conf must be agent (POC), user <date>, needs-human, or no")
            if not r.get("revisit"):
                err(r, "missing revisit")
            if r.get("risk") == "high" and not (
                    str(r.get("conf")).startswith("user, ") or r.get("conf") in {"agent (POC)", "needs-human"}):
                err(r, "high-risk fact needs a fence or a user confirmation")
        if r["t"] == "conf" and r.get("resolution") == "open":
            err(r, "open conflict")
        if r["t"] == "link":
            if r.get("rel") not in LINKS:
                err(r, "unknown rel")
            if not r.get("target"):
                err(r, "missing target")
        if r["t"] == "val":
            if r.get("result") not in {"pass", "blocked"}:
                err(r, "result must be pass or blocked")
            if not r.get("at"):
                err(r, "missing at")
            if not r.get("checklist"):
                err(r, "missing checklist")
            if not r.get("checks"):
                err(r, "missing checks")

    computed = digest(recs)
    h = one(recs, "hash") or {}
    if proposal:
        return errors, warnings, computed
    approvals = [r for r in recs if r["t"] == "approval"]
    if status != "approved" and approvals:
        errors.append(f"{rel}: approval records on a spec that is not approved")
    if status == "approved" and any(r["t"] == "val" for r in recs):
        errors.append(f"{rel}: approved spec must not carry a val record")
    if status != "approved" and h.get("approved"):
        errors.append(f"{rel}: hash.approved on a spec that is not approved")
    if status != "validated" and h.get("validated"):
        errors.append(f"{rel}: hash.validated on a spec that is not validated")
    if status not in {"validated", "approved"} and any(r["t"] == "val" for r in recs):
        errors.append(f"{rel}: val record on a spec that is not validated")
    if stage == "mature" and version:
        major = str(version).split(".")[0]
        if status == "approved" and not major.isdigit():
            err(spec, "approved version must be at least 1.0.0")
        if status == "approved" and major == "0":
            err(spec, "approved version must be at least 1.0.0")
        if status in {"draft", "validated"} and not str(version).startswith("0."):
            err(spec, "a mature candidate is 0.x")
    if status == "validated":
        val = one(recs, "val")
        if not val:
            errors.append(f"{rel}: validated spec needs a `val` record")
        elif val.get("result") != "pass":
            err(val, "validated spec needs Result: pass")
        if h.get("validated") != computed:
            errors.append(f"{rel}: hash.validated does not match the canonical hash")
    if status == "approved":
        if h.get("approved") != computed:
            errors.append(f"{rel}: hash.approved does not match the canonical hash")
        if not [r for r in recs if r["t"] == "approval"]:
            errors.append(f"{rel}: approved spec needs at least one `approval` record")
    return errors, warnings, computed


def scan_specs(root):
    found, dups = {}, []
    for path in sorted(Path(root).glob("specs/**/*.slf")):
        recs = load(path)
        spec = one(recs, "spec")
        if spec:
            sid = spec.get("id")
            if sid in found:
                dups.append((sid, path))
            else:
                found[sid] = {"path": path, "recs": recs,
                              "hash": digest(recs), "spec": spec}
    return found, dups


def front_matter(path):
    text = Path(path).read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    head = text[3:end]
    meta = {}
    for line in head.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"')
    return meta, text[end + 4:]


def check_plan(path, specs):
    rel = posix(path)
    meta, _ = front_matter(path)
    errors = []
    for key in ("plan", "spec", "spec_sha", "status", "updated"):
        if not meta.get(key):
            errors.append(f"{rel}: missing `{key}`")
    if meta.get("status") not in {"draft", "ready", "done", "stale"}:
        errors.append(f"{rel}: status must be draft, ready, done, or stale")
    spec = specs.get(meta.get("spec"))
    if not spec:
        errors.append(f"{rel}: plan target {meta.get('spec')!r} does not exist")
        return errors
    if spec["spec"].get("status") not in {"validated", "approved"}:
        errors.append(f"{rel}: plan target is not validated or approved")
    if meta.get("status") in {"ready", "done"} and meta.get("spec_sha") != spec["hash"]:
        errors.append(f"{rel}: spec_sha does not match the spec's hash")
    return errors


def proposal_block(path):
    text = Path(path).read_text(encoding="utf-8")
    begin = text.find("<!-- BEGIN PROPOSED BODY -->")
    end = text.find("<!-- END PROPOSED BODY -->")
    if begin < 0 or end < 0 or end < begin:
        return None
    return text[begin + len("<!-- BEGIN PROPOSED BODY -->"):end].strip() + "\n"


def check_chg(path, specs):
    rel = posix(path)
    meta, _ = front_matter(path)
    errors = []
    for key in ("id", "kind", "title", "target", "base_version", "base_sha",
                "bump", "risk", "compatibility", "result_status", "status",
                "owner", "consumers", "approvals", "notified", "proposal_sha"):
        if meta.get(key) is None or meta.get(key) == "":
            errors.append(f"{rel}: missing `{key}`")
    if meta.get("kind") != "change":
        errors.append(f"{rel}: kind must be change")
    if meta.get("bump") not in {"patch", "minor", "major"}:
        errors.append(f"{rel}: bump must be patch, minor, or major")
    if meta.get("risk") not in {"low", "medium", "high"}:
        errors.append(f"{rel}: risk must be low, medium, or high")
    if meta.get("compatibility") not in {"backward", "additive", "breaking"}:
        errors.append(f"{rel}: compatibility must be backward, additive, or breaking")
    if meta.get("result_status") not in {"approved", "deprecated"}:
        errors.append(f"{rel}: result_status must be approved or deprecated")
    text = Path(path).read_text(encoding="utf-8")
    if text.count("<!-- BEGIN PROPOSED BODY -->") != 1 or text.count("<!-- END PROPOSED BODY -->") != 1:
        errors.append(f"{rel}: need exactly one proposed-body marker pair")
    if not re.fullmatch(r"CHG-\d{8}-[0-9a-f]{8}-.+", meta.get("id", "")):
        errors.append(f"{rel}: id must be CHG-<YYYYMMDD>-<8hex>-<target>")
    if meta.get("status") not in {"proposed", "released"}:
        errors.append(f"{rel}: status must be proposed or released")
    body = proposal_block(path)
    if body is None:
        errors.append(f"{rel}: missing proposed-body markers")
        return errors
    try:
        precs = parse(body, rel)
    except SystemExit:
        return errors + [f"{rel}: proposal is not valid SLF"]
    perr, _, phash = check_spec(precs, rel, proposal=True)
    errors += perr
    if meta.get("proposal_sha") != phash:
        errors.append(f"{rel}: proposal_sha does not match the proposal's canonical hash")
    if meta.get("status") == "proposed":
        target = specs.get(meta.get("target"))
        if not target:
            errors.append(f"{rel}: target {meta.get('target')!r} does not exist")
            return errors
        if target["spec"].get("status") != "approved":
            errors.append(f"{rel}: target is not an approved baseline")
        if meta.get("base_sha") != target["hash"]:
            errors.append(f"{rel}: base_sha does not match the target's hash")
        if meta.get("base_version") != str(target["spec"].get("version")):
            errors.append(f"{rel}: base_version does not match the target's version")
    if meta.get("status") == "released":
        text = Path(path).read_text(encoding="utf-8")
        if not re.search(r"sha256:[0-9a-f]{12}", text):
            errors.append(f"{rel}: released change has no approval echo")
    return errors


def check_root(root, allow_empty=False):
    root_path = Path(root)
    if not root_path.is_dir():
        print(f"error: {posix(root)}: not a directory", file=sys.stderr)
        return 2
    specs, dups = scan_specs(root)
    spec_files = sorted(root_path.glob("specs/**/*.slf"))
    accounted = {info["path"] for info in specs.values()} | {path for _, path in dups}
    orphans = [path for path in spec_files if path not in accounted]
    if not specs and not orphans:
        if allow_empty:
            print("note: no spec found (allowed by --allow-empty)")
            return 0
        print(f"error: {posix(root)}: no specs found under {posix(root_path / 'specs')}; "
              "nothing to check", file=sys.stderr)
        return 2
    errors, warnings = [], []
    for path in orphans:
        errors.append(f"{posix(path)}: missing `spec` record")
    for sid, path in dups:
        errors.append(f"{posix(path)}: duplicate spec id {sid!r}")
    for sid, info in specs.items():
        e, w, _ = check_spec(info["recs"], posix(info["path"]))
        errors += e; warnings += w
        for r in info["recs"]:
            if r["t"] == "link" and not str(r.get("target", "")).startswith(("http://", "https://")):
                if r.get("target") == sid:
                    errors.append(f"{posix(info['path'])}:{r['_line']}: spec links to itself")
                elif r.get("target") not in specs:
                    errors.append(f"{posix(info['path'])}:{r['_line']}: link target {r.get('target')!r} does not exist")

    plans = list(Path(root).glob("plans/*.md"))
    for path in plans:
        errors += check_plan(path, specs)
    changes = list(Path(root).glob("changes/*.md")) + list(Path(root).glob("changes/archive/*.md"))
    for path in changes:
        errors += check_chg(path, specs)
    for e in errors:
        print(f"block: {e}", file=sys.stderr)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    print(f"checked {len(specs)} spec(s), {len(plans)} plan(s), {len(changes)} change(s): "
          f"{len(errors)} block(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


def card(rec):
    fmt = CARD_FORMATS.get(rec["t"])
    if fmt is None:
        die(f"no card format for record type {rec['t']!r}")
    return fmt(rec)


def ctx(recs, req_id=None):
    spec, base = one(recs, "spec"), one(recs, "ctx")
    if spec is None or base is None:
        die("ctx needs `spec` and `ctx` records")
    out = [spec, base]
    if req_id:
        sel = [r for r in recs if r["t"] == "req" and r.get("id") == req_id]
        if not sel:
            die(f"no requirement {req_id}")
        ids = {req_id}
        out += sel
        out += [r for r in recs if r["t"] == "goal" and ids & set(r.get("maps", []))]
        return out
    out += [r for r in recs if r["t"] in {"goal", "req", "asm", "dec", "conf", "link"}]
    return out


def repo_root(path):
    resolved = Path(path).resolve()
    start = resolved.parent if resolved.is_file() else resolved
    for base in (start, *start.parents):
        if (base / ".git").exists() or (base / ".bp-root").exists():
            return base
    for base in (start, *start.parents):
        if (base / "specs").is_dir():
            return base
    return None


def posix(path):
    """Render a path with `/`, independent of the host path separator."""
    return Path(path).as_posix()


def source_label(path):
    resolved = Path(path).resolve()
    root = repo_root(resolved)
    if root is not None:
        try:
            return resolved.relative_to(root).as_posix()
        except ValueError:
            pass
    print(f"warning: {posix(path)}: no repository root (.git or specs/) found; "
          "storing an absolute source path", file=sys.stderr)
    return resolved.as_posix()


def provenance(recs, path, style):
    spec = one(recs, "spec") or {}
    h = digest(recs)
    stage = str(spec.get("stage") or "")
    status = str(spec.get("status") or "")
    state = f"{stage}/{status}".strip("/") or "-"
    sid = spec.get("id") or "-"
    source = source_label(path)
    if style == "card":
        return (f"specd-view sha:{h[:12]} spec={sid} status={state} "
                f"source={source} sha256:{h}")
    prefix = ">" if style == "render" else "#"
    return (f"{prefix} specd-view sha256:{h} spec={sid} status={state} "
            f"source={source}")


def resolve_source(raw, view_path):
    source = Path(raw)
    if source.is_absolute():
        return source if source.is_file() else None
    root = repo_root(view_path)
    if root is not None:
        candidate = (root / source).resolve()
        if candidate.is_file():
            return candidate
    for base in (Path.cwd(), Path(view_path).resolve().parent):
        candidate = (base / source).resolve()
        if candidate.is_file():
            return candidate
    return None


def check_view(view_path):
    view_path = Path(view_path)
    view = posix(view_path)
    try:
        text = view_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: {view}: {exc}", file=sys.stderr)
        return 2
    lines = text.splitlines()
    marker = VIEW_RE.match(lines[0]) if lines else None
    if marker is None:
        print(f"error: {view}: first line is not a specd-view provenance marker",
              file=sys.stderr)
        return 2
    expected = marker.group("hash")
    source_raw = marker.group("source").strip()
    source = resolve_source(source_raw, view_path)
    if source is None:
        print(f"error: {view}: marker source {source_raw!r} not found", file=sys.stderr)
        return 2
    try:
        recs = load(source)
    except SystemExit:
        return 2
    except OSError as exc:
        print(f"error: {posix(source)}: {exc}", file=sys.stderr)
        return 2
    actual = digest(recs)
    if actual != expected:
        print(f"stale: {view}: view records sha256:{expected}, "
              f"but {source_raw} is now sha256:{actual}", file=sys.stderr)
        return 1
    if text != render(recs, posix(source)):
        print(f"block: {view}: view body does not match a fresh render "
              f"of {source_raw}", file=sys.stderr)
        return 1
    print(f"ok: {view}: matches {source_raw} sha256:{actual}")
    return 0


def render(recs, path="<spec>"):
    spec = one(recs, "spec") or {}
    ctx_rec = one(recs, "ctx") or {}
    src = one(recs, "src") or {}
    lines = [provenance(recs, path, "render"), "", f"# {spec.get('title') or spec.get('id', '')}", ""]
    if spec.get("summary"):
        lines += [f"> {spec['summary']}", ""]
    lines += ["## Source", "", f"> {src.get('text', '')} ({src.get('at', '')})", ""]
    lines += ["## Context", "", ctx_rec.get("text", "")]
    if ctx_rec.get("non_goals"):
        lines += ["", "Non-goals: " + ", ".join(ctx_rec["non_goals"])]
    goals = [r for r in recs if r["t"] == "goal"]
    if goals:
        lines += ["", "## Acceptance", "",
                  "| Goal | Signal | Scenario | Expected | Maps to |", "|---|---|---|---|---|"]
        for g in goals:
            lines.append(f"| `{g.get('id')}` | {g.get('signal')} | {g.get('scenario')} | "
                         f"{g.get('expect')} | {', '.join(g.get('maps', []))} |")
    reqs = [r for r in recs if r["t"] == "req"]
    if reqs:
        lines += ["", "## Requirements"]
        for r in reqs:
            lines += ["", f"### {r.get('id')}: {r.get('title', '')}", "",
                      f"- **Priority:** {r.get('p')}", f"- **Source:** {r.get('s')}",
                      f"- **Given:** {r.get('g')}", f"- **When:** {r.get('w')}",
                      f"- **Then:** {r.get('th')}"]
    asms = [r for r in recs if r["t"] == "asm"]
    if asms:
        lines += ["", "## Assumptions", "",
                  "| # | Assumption | Basis | Risk | Confirmed | Revisit |", "|---|---|---|---|---|---|"]
        for r in asms:
            lines.append(f"| {r.get('id')} | {r.get('text')} | {r.get('basis')} | "
                         f"{r.get('risk')} | {r.get('conf')} | {r.get('revisit')} |")
    decs = [r for r in recs if r["t"] == "dec"]
    if decs:
        lines += ["", "## Agent Decisions", "",
                  "| # | Question | Chosen | Why | Alternatives | Reversible | Revisit |",
                  "|---|---|---|---|---|---|---|"]
        for r in decs:
            lines.append(f"| {r.get('id')} | {r.get('q')} | {r.get('chosen')} | {r.get('why')} | "
                         f"{', '.join(r.get('alt', []))} | {r.get('rev')} | {r.get('revisit')} |")
    return "\n".join(lines) + "\n"


def index(directory):
    rows = []
    for path in sorted(Path(directory).glob("specs/**/*.slf")):
        recs = load(path)
        spec = one(recs, "spec")
        if not spec:
            continue
        rows.append({
            "id": spec.get("id"), "stage": spec.get("stage"),
            "status": spec.get("status"), "owner": spec.get("owner"),
            "reqs": sum(1 for r in recs if r["t"] == "req"),
            "open_conflicts": sum(1 for r in recs if r["t"] == "conf" and r.get("resolution") == "open"),
            "hash": digest(recs)[:12],
        })
    print(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "spec_count": len(rows)}, sort_keys=True))
    for row in rows:
        print(json.dumps(row, sort_keys=True, ensure_ascii=False))


FIELD_LABELS = {
    "p": "priority", "s": "source", "g": "given", "w": "when", "th": "then",
    "q": "question", "alt": "alternatives", "rev": "reversible",
    "non_goals": "non-goals",
}


def spec_manifest(target):
    path = Path(target)
    if path.is_file():
        try:
            recs = load(path)
        except OSError as exc:
            print(f"error: {posix(path)}: {exc}", file=sys.stderr)
            return None
        spec = one(recs, "spec")
        if spec is None:
            print(f"error: {posix(path)}: missing `spec` record", file=sys.stderr)
            return None
        if not spec.get("id"):
            print(f"error: {posix(path)}: missing spec id", file=sys.stderr)
            return None
        return [{"id": spec["id"], "recs": recs}]
    if not path.is_dir():
        print(f"error: {posix(target)}: not a file or directory", file=sys.stderr)
        return None
    specs, dups = scan_specs(path)
    spec_files = sorted(path.glob("specs/**/*.slf"))
    accounted = {info["path"] for info in specs.values()} | {p for _, p in dups}
    orphans = [p for p in spec_files if p not in accounted]
    if dups:
        for sid, dup_path in dups:
            print(f"error: {posix(dup_path)}: duplicate spec id {sid!r}", file=sys.stderr)
        return None
    if orphans:
        for orphan in orphans:
            print(f"error: {posix(orphan)}: missing `spec` record", file=sys.stderr)
        return None
    if not specs:
        print(f"error: {posix(target)}: no specs found under {posix(path / 'specs')}; "
              "nothing to digest", file=sys.stderr)
        return None
    if any(not sid for sid in specs):
        print(f"error: {posix(target)}: a spec record is missing its id", file=sys.stderr)
        return None
    return [{"id": sid, "recs": info["recs"]}
            for sid, info in sorted(specs.items())]


def record_key(sid, rec):
    return (sid, rec["t"], str(rec.get("id", "")))


def record_ref(rec):
    rid = str(rec.get("id", ""))
    return f"{rec['t']} {rid}".rstrip()


def record_summary(rec):
    t = rec["t"]
    if t == "req":
        value = rec.get("title", "")
    elif t == "asm":
        value = rec.get("text", "")
    elif t == "goal":
        value = rec.get("signal", "")
    elif t == "dec":
        value = rec.get("q", "")
    elif t == "conf":
        value = rec.get("conflict", "")
    elif t == "link":
        value = f"{rec.get('rel', '')} -> {rec.get('target', '')}"
    elif t in {"ctx", "src"}:
        value = rec.get("text", "")
    elif t == "schema":
        value = rec.get("v", "")
    elif t == "spec":
        value = rec.get("title") or rec.get("summary", "")
    elif t == "approval":
        value = f"{rec.get('role', '')}/{rec.get('name', '')}"
    elif t == "notif":
        value = f"{rec.get('consumer', '')}/{rec.get('name', '')}"
    else:
        value = ""
    return " ".join(str(value).splitlines()).strip()


def field_diff(old, new):
    for field in SCHEMA[old["t"]]:
        before, after = old.get(field, ""), new.get(field, "")
        if before == after:
            continue
        if isinstance(before, list):
            before = ";".join(before)
        if isinstance(after, list):
            after = ";".join(after)
        label = FIELD_LABELS.get(field, field)
        yield (f"{label}: {json.dumps(str(before), ensure_ascii=False)} -> "
               f"{json.dumps(str(after), ensure_ascii=False)}")


def load_baseline(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: {posix(path)}: {exc}", file=sys.stderr)
        return None
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        print(f"error: {posix(path)}: empty digest baseline", file=sys.stderr)
        return None
    header = V2_HEADER_RE.fullmatch(lines[0])
    if header is None:
        if V1_HEADER_RE.fullmatch(lines[0]) or V1_RECORD_RE.match(lines[0]):
            print(f"error: {posix(path)}: this is an old digest/1 baseline; "
                  "regenerate it with `python3 tools/specd.py digest ...`",
                  file=sys.stderr)
        else:
            print(f"error: {posix(path)}: not a digest/2 baseline; regenerate it",
                  file=sys.stderr)
        return None
    records = {}
    canonical = []
    for n, line in enumerate(lines[1:], 2):
        if "\t" not in line:
            print(f"error: {posix(path)}:{n}: not a digest/2 record line; "
                  "regenerate the baseline", file=sys.stderr)
            return None
        sid, raw = line.split("\t", 1)
        try:
            parsed = parse(raw, f"{posix(path)}:{n}")
        except SystemExit:
            return None
        if len(parsed) != 1:
            print(f"error: {posix(path)}:{n}: expected one record per baseline line",
                  file=sys.stderr)
            return None
        rec = parsed[0]
        if rec["t"] == "hash":
            continue
        line_text = rec_line(rec)
        if line_text != raw:
            print(f"error: {posix(path)}:{n}: record line is not canonical; "
                  "regenerate the baseline", file=sys.stderr)
            return None
        canonical.append(f"{sid}\t{line_text}")
        records.setdefault(sid, []).append(rec)
    aggregate = hashlib.sha256("\n".join(sorted(canonical)).encode("utf-8")).hexdigest()
    if aggregate != header.group(1):
        print(f"error: {posix(path)}: aggregate does not match the record lines; "
              "regenerate the baseline", file=sys.stderr)
        return None
    if len(records) != int(header.group(2)):
        print(f"error: {posix(path)}: header says {header.group(2)} spec(s), "
              f"body has {len(records)}", file=sys.stderr)
        return None
    return records


def diff_specs(current, baseline):
    current_ids, old_ids = set(current), set(baseline)
    changed = False
    for sid in sorted(current_ids - old_ids):
        print(f"+ spec {sid} (new file)")
        changed = True
    for sid in sorted(old_ids - current_ids):
        print(f"- spec {sid} (deleted)")
        changed = True
    common = sorted(current_ids & old_ids)
    current_groups, old_groups = {}, {}
    for sid in common:
        for rec in current[sid]:
            if rec["t"] != "hash":
                current_groups.setdefault(record_key(sid, rec), []).append(rec)
        for rec in baseline[sid]:
            if rec["t"] != "hash":
                old_groups.setdefault(record_key(sid, rec), []).append(rec)
    for key in sorted(set(current_groups) | set(old_groups)):
        sid, t, _ = key
        if sid not in common:
            continue
        before = [rec_line(r) for r in old_groups.get(key, [])]
        after = [rec_line(r) for r in current_groups.get(key, [])]
        if sorted(before) == sorted(after):
            continue
        if t == "val":
            print(f"~ val (revalidated)  [{sid}]")
            changed = True
            continue
        before_only = list((Counter(before) - Counter(after)).elements())
        after_only = list((Counter(after) - Counter(before)).elements())
        before_only.sort()
        after_only.sort()
        if len(before_only) == 1 and len(after_only) == 1:
            old = parse(before_only[0])[0]
            new = parse(after_only[0])[0]
            ref = record_ref(new)
            for detail in field_diff(old, new):
                print(f"~ {ref}  {detail}")
            changed = True
            continue
        for line in before_only:
            rec = parse(line)[0]
            summary = record_summary(rec)
            print(f"- {record_ref(rec)}" + (f"  {summary}" if summary else ""))
            changed = True
        for line in after_only:
            rec = parse(line)[0]
            summary = record_summary(rec)
            print(f"+ {record_ref(rec)}" + (f"  {summary}" if summary else ""))
            changed = True
    return changed


def risks_cmd(rows):
    matches = []
    for row in rows:
        for rec in row["recs"]:
            if rec["t"] != "asm":
                continue
            risk = str(rec.get("risk", ""))
            conf = str(rec.get("conf", ""))
            if risk == "high":
                category = "high"
            elif conf.startswith("agent"):
                category = "agent"
            else:
                continue
            matches.append((0 if category == "high" else 1,
                            row["id"], str(rec.get("id", "")), category, rec))
    if not matches:
        print("no high-risk or unconfirmed assumptions")
        return 0
    matches.sort(key=lambda item: (item[0], item[1], item[2], rec_line(item[4])))
    for _, sid, _, category, rec in matches:
        conf = str(rec.get("conf", ""))
        conf_short = "agent" if conf.startswith("agent") else conf
        text = " ".join(str(rec.get("text", "")).splitlines()).strip()
        revisit = str(rec.get("revisit", "") or "-")
        print(f"{category:<6}asm {rec.get('id', '')}  {text}  "
              f"({conf_short}, reopen: {revisit})  [{sid}]")
    return 0


def digest_cmd(target, baseline=None, risks=False):
    rows = spec_manifest(target)
    if rows is None:
        return 2
    if risks:
        return risks_cmd(rows)
    current = {row["id"]: row["recs"] for row in rows}
    if baseline is None:
        lines = []
        for sid, recs in current.items():
            for rec in recs:
                if rec["t"] != "hash":
                    lines.append(f"{sid}\t{rec_line(rec)}")
        lines.sort()
        aggregate = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
        print(f"digest/2 sha256:{aggregate} specs:{len(current)}")
        for line in lines:
            print(line)
        return 0
    old = load_baseline(baseline)
    if old is None:
        return 2
    if not diff_specs(current, old):
        print(f"unchanged: {len(current)} spec(s) match {baseline}")
        return 0
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["check", "hash", "ctx", "render", "index", "digest"])
    ap.add_argument("path", nargs="?", default=".")
    ap.add_argument("--root", default=None)
    ap.add_argument("--req", default=None)
    ap.add_argument("--format", choices=["slf", "card"], default="slf")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--baseline", default=None)
    ap.add_argument("--risks", action="store_true")
    ap.add_argument("--allow-empty", action="store_true")
    args = ap.parse_args()
    if args.check and args.cmd != "render":
        die("--check is only valid with render")
    if args.baseline is not None and args.cmd != "digest":
        die("--baseline is only valid with digest")
    if args.risks and args.cmd != "digest":
        die("--risks is only valid with digest")
    if args.risks and args.baseline is not None:
        die("--risks does not take --baseline")
    if args.allow_empty and args.cmd != "check":
        die("--allow-empty is only valid with check")
    if args.cmd == "check":
        target = Path(args.root or args.path)
        if target.is_file():
            recs = load(target)
            errors, warnings, _ = check_spec(recs, posix(target))
            for e in errors:
                print(f"block: {e}", file=sys.stderr)
            for w in warnings:
                print(f"warning: {w}", file=sys.stderr)
            print(f"checked 1 spec(s): {len(errors)} block(s), {len(warnings)} warning(s)")
            return 1 if errors else 0
        return check_root(posix(target), args.allow_empty)
    if args.cmd == "index":
        index(args.path); return 0
    if args.cmd == "digest":
        return digest_cmd(args.root or args.path, args.baseline, args.risks)
    if args.cmd == "render" and args.check:
        return check_view(args.path)
    recs = load(args.path)
    if args.cmd == "hash":
        print(digest(recs)); return 0
    if args.cmd == "ctx":
        selected = ctx(recs, args.req)
        print(provenance(recs, args.path, "card" if args.format == "card" else "slf"))
        for r in selected:
            print(card(r) if args.format == "card" else dump([r]).strip())
        return 0
    if args.cmd == "render":
        sys.stdout.write(render(recs, args.path)); return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
