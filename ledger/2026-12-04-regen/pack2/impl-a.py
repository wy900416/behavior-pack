#!/usr/bin/env python3
"""specd CLI — regenerated from boundary specd@1 and pack specd/cli@2.

Commands: check, hash, ctx, render, index, digest.
Single file, standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

# --------------------------------------------------------------------------
# record schema
# --------------------------------------------------------------------------

SCHEMA = {
    "schema": ["schema"],
    "spec": ["id", "kind", "stage", "status", "change", "owner", "date", "title", "summary"],
    "src": ["date", "text"],
    "ctx": ["text", "non_goals"],
    "goal": ["id", "signal", "scenario", "expect", "maps"],
    "req": ["id", "title", "p", "s", "g", "w", "th", "extra"],
    "asm": ["id", "text", "basis", "risk", "conf", "revisit"],
    "dec": ["id", "question", "chosen", "why", "alternatives", "reversible", "revisit"],
    "conf": ["id", "other", "conflict", "options", "resolution"],
    "link": ["rel", "target"],
    "val": ["at", "result", "checklist", "items", "notes"],
    "hash": ["sha"],
}

LIST_FIELDS = {
    "ctx": {"non_goals"},
    "goal": {"maps"},
    "dec": {"alternatives"},
    "conf": {"options"},
}

REQUIRED = {
    "schema": ["schema"],
    "spec": ["id", "kind", "stage", "status", "owner", "date", "title", "summary"],
    "src": ["date", "text"],
    "ctx": ["text"],
    "goal": ["id", "signal", "scenario", "expect", "maps"],
    "req": ["id", "title", "p", "s", "g", "w", "th"],
    "asm": ["id", "text", "basis", "risk", "conf", "revisit"],
    "dec": ["id", "question", "chosen", "why", "reversible", "revisit"],
    "conf": ["id", "other", "conflict", "resolution"],
    "link": ["rel", "target"],
    "val": ["at", "result", "checklist"],
    "hash": ["sha"],
}

# short labels used by check errors and by digest diffs
LABEL = {
    ("req", "p"): "p",
    ("req", "s"): "s",
    ("req", "g"): "g",
    ("req", "w"): "w",
    ("req", "th"): "th",
    ("dec", "question"): "q",
    ("dec", "chosen"): "chose",
    ("dec", "alternatives"): "alt",
    ("dec", "reversible"): "rev",
}

# fields that carry the one-line "summary" of a record (used by digest diffs)
SUMMARY_FIELD = {
    "spec": "summary",
    "src": "text",
    "ctx": "text",
    "goal": "signal",
    "req": "title",
    "asm": "text",
    "dec": "question",
    "conf": "conflict",
    "link": "rel",
    "schema": "schema",
    "val": "result",
}

RECORD_ORDER = ["spec", "ctx", "goal", "req", "asm", "dec", "conf", "link"]


# --------------------------------------------------------------------------
# SLF text helpers
# --------------------------------------------------------------------------

def split_unescaped(text, sep):
    """Split on `sep`, keeping backslash escapes attached to their char."""
    parts = []
    buf = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            buf.append(text[i:i + 2])
            i += 2
            continue
        if ch == sep:
            parts.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return parts


def unescape(text):
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            out.append(text[i + 1])
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def escape(text):
    return text.replace("\\", "\\\\").replace("|", "\\|").replace(";", "\\;")


class Record:
    """One SLF record: a type plus positional fields."""

    __slots__ = ("rtype", "fields", "lineno")

    def __init__(self, rtype, fields, lineno=0):
        self.rtype = rtype
        self.fields = fields
        self.lineno = lineno

    def names(self):
        return SCHEMA.get(self.rtype) or []

    def name_at(self, index):
        names = self.names()
        if index < len(names):
            return names[index]
        return "f%d" % index

    def index_of(self, name):
        names = self.names()
        if name in names:
            return names.index(name)
        return None

    def raw(self, name):
        index = self.index_of(name)
        if index is None or index >= len(self.fields):
            return ""
        return self.fields[index]

    def value(self, name):
        return unescape(self.raw(name))

    def items(self, name):
        index = self.index_of(name)
        if index is None or index >= len(self.fields):
            return []
        return [unescape(part) for part in split_unescaped(self.fields[index], ";")]

    def rid(self):
        return self.value("id")


def parse_slf(text):
    records = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if line.startswith("#"):
            continue
        parts = split_unescaped(line, "|")
        rtype = unescape(parts[0])
        records.append(Record(rtype, parts[1:], lineno))
    return records


def canonical(record):
    names = SCHEMA.get(record.rtype) or []
    parts = [escape(record.rtype)]
    for index, raw in enumerate(record.fields):
        name = names[index] if index < len(names) else None
        if name is not None and name in LIST_FIELDS.get(record.rtype, ()):
            items = [unescape(part) for part in split_unescaped(raw, ";")]
            parts.append(";".join(escape(item) for item in items))
        else:
            parts.append(escape(unescape(raw)))
    return "|".join(parts)


def canonical_lines(records):
    """Canonical record lines, sorted, with `hash` records excluded."""
    return sorted(canonical(record) for record in records if record.rtype != "hash")


def records_hash(records):
    body = "\n".join(canonical_lines(records))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def hash_records(records):
    return [record for record in records if record.rtype == "hash"]


def find(records, rtype):
    return [record for record in records if record.rtype == rtype]


def one(records, rtype):
    found = find(records, rtype)
    return found[0] if found else None


# --------------------------------------------------------------------------
# file helpers
# --------------------------------------------------------------------------

def read_text(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def display_path(path, root):
    try:
        return os.path.relpath(path, root)
    except ValueError:
        return path


def walk_specs(spec_root):
    found = []
    for base, _dirs, files in os.walk(spec_root):
        for name in files:
            if name.endswith(".slf"):
                found.append(os.path.join(base, name))
    return sorted(found)


def actions_in(root, subdir, pattern=".md"):
    base = os.path.join(root, subdir)
    found = []
    for current, _dirs, files in os.walk(base):
        for name in files:
            if name.endswith(pattern):
                found.append(os.path.join(current, name))
    return sorted(found)


def provenance(records, path, root):
    spec = one(records, "spec")
    digest = records_hash(records)
    spec_id = spec.value("id") if spec else ""
    status = "%s/%s" % (spec.value("stage"), spec.value("status")) if spec else ""
    return digest, spec_id, status, display_path(path, root)


# --------------------------------------------------------------------------
# render (markdown)
# --------------------------------------------------------------------------

def render_markdown(records, source):
    spec = one(records, "spec")
    ctx = one(records, "ctx")
    src = one(records, "src")
    digest = records_hash(records)
    spec_id = spec.value("id") if spec else ""
    status = "%s/%s" % (spec.value("stage"), spec.value("status")) if spec else ""

    out = []
    out.append(
        "> specd-view sha256:%s spec=%s status=%s source=%s"
        % (digest, spec_id, status, source)
    )
    out.append("")
    if spec:
        out.append("# %s" % spec.value("title"))
        out.append("")
        out.append("> %s" % spec.value("summary"))
        out.append("")
    if src:
        out.append("## Source")
        out.append("")
        out.append("> %s (%s)" % (src.value("text"), src.value("date")))
        out.append("")
    if ctx:
        out.append("## Context")
        out.append("")
        out.append(ctx.value("text"))
        out.append("")
        non_goals = ctx.items("non_goals")
        if non_goals:
            out.append("Non-goals: %s" % ", ".join(non_goals))
            out.append("")
    goals = find(records, "goal")
    if goals:
        out.append("## Acceptance")
        out.append("")
        out.append("| Goal | Signal | Scenario | Expected | Maps to |")
        out.append("|---|---|---|---|---|")
        for goal in goals:
            out.append(
                "| `%s` | %s | %s | %s | %s |"
                % (
                    goal.value("id"),
                    goal.value("signal"),
                    goal.value("scenario"),
                    goal.value("expect"),
                    ", ".join(goal.items("maps")),
                )
            )
        out.append("")
    reqs = find(records, "req")
    if reqs:
        out.append("## Requirements")
        out.append("")
        for req in reqs:
            out.append("### %s: %s" % (req.value("id"), req.value("title")))
            out.append("")
            out.append("- **Priority:** %s" % req.value("p"))
            out.append("- **Source:** %s" % req.value("s"))
            out.append("- **Given:** %s" % req.value("g"))
            out.append("- **When:** %s" % req.value("w"))
            out.append("- **Then:** %s" % req.value("th"))
            out.append("")
    asms = find(records, "asm")
    if asms:
        out.append("## Assumptions")
        out.append("")
        out.append("| # | Assumption | Basis | Risk | Confirmed | Revisit |")
        out.append("|---|---|---|---|---|---|")
        for asm in asms:
            out.append(
                "| %s | %s | %s | %s | %s | %s |"
                % (
                    asm.value("id"),
                    asm.value("text"),
                    asm.value("basis"),
                    asm.value("risk"),
                    asm.value("conf"),
                    asm.value("revisit"),
                )
            )
        out.append("")
    decs = find(records, "dec")
    if decs:
        out.append("## Agent Decisions")
        out.append("")
        out.append("| # | Question | Chosen | Why | Alternatives | Reversible | Revisit |")
        out.append("|---|---|---|---|---|---|---|")
        for dec in decs:
            out.append(
                "| %s | %s | %s | %s | %s | %s | %s |"
                % (
                    dec.value("id"),
                    dec.value("question"),
                    dec.value("chosen"),
                    dec.value("why"),
                    ", ".join(dec.items("alternatives")),
                    dec.value("reversible"),
                    dec.value("revisit"),
                )
            )
        out.append("")
    confs = find(records, "conf")
    if confs:
        out.append("## Conflicts")
        out.append("")
        out.append("| # | Other | Conflict | Options | Resolution |")
        out.append("|---|---|---|---|---|")
        for conf in confs:
            out.append(
                "| %s | %s | %s | %s | %s |"
                % (
                    conf.value("id"),
                    conf.value("other"),
                    conf.value("conflict"),
                    ", ".join(conf.items("options")),
                    conf.value("resolution"),
                )
            )
        out.append("")
    links = find(records, "link")
    if links:
        out.append("## Links")
        out.append("")
        for link in links:
            out.append("- `%s` -> `%s`" % (link.value("rel"), link.value("target")))
        out.append("")
    text = "\n".join(out)
    if not text.endswith("\n"):
        text += "\n"
    return text


# --------------------------------------------------------------------------
# ctx (slf + card views)
# --------------------------------------------------------------------------

def select_records(records, req_id=None):
    """Return the selected records in view order."""
    spec = one(records, "spec")
    ctx = one(records, "ctx")
    goals = find(records, "goal")
    reqs = find(records, "req")
    asms = find(records, "asm")
    decs = find(records, "dec")
    confs = find(records, "conf")
    links = find(records, "link")

    selected = []
    if spec:
        selected.append(spec)
    if ctx:
        selected.append(ctx)
    if req_id:
        matched = [req for req in reqs if req.value("id") == req_id]
        mapped = [
            goal for goal in goals
            if req_id in goal.items("maps")
        ]
        selected.extend(matched)
        selected.extend(mapped)
        return selected
    selected.extend(goals)
    selected.extend(reqs)
    selected.extend(asms)
    selected.extend(decs)
    selected.extend(confs)
    selected.extend(links)
    return selected


def ctx_slf(records, path, root, req_id=None):
    digest, spec_id, status, source = provenance(records, path, root)
    lines = [
        "# specd-view sha256:%s spec=%s status=%s source=%s"
        % (digest, spec_id, status, source)
    ]
    for record in select_records(records, req_id):
        lines.append(canonical(record))
    return "\n".join(lines) + "\n"


def card_line(record):
    rtype = record.rtype
    if rtype == "spec":
        return "spec %s | %s | %s | %s | %s" % (
            record.value("id"), record.value("stage"), record.value("status"),
            record.value("owner"), record.value("summary"),
        )
    if rtype == "ctx":
        line = "ctx | %s" % record.value("text")
        non_goals = record.items("non_goals")
        if non_goals:
            line += " | non-goals: %s" % "; ".join(non_goals)
        return line
    if rtype == "goal":
        return "goal %s | %s | %s | %s | %s" % (
            record.value("id"), record.value("signal"), record.value("scenario"),
            record.value("expect"), ", ".join(record.items("maps")),
        )
    if rtype == "req":
        return "req %s | %s | %s | G:%s | W:%s | T:%s" % (
            record.value("id"), record.value("p"), record.value("s"),
            record.value("g"), record.value("w"), record.value("th"),
        )
    if rtype == "asm":
        return "asm %s | %s | %s | %s" % (
            record.value("id"), record.value("risk"), record.value("conf"),
            record.value("text"),
        )
    if rtype == "dec":
        return "dec %s | q:%s | chose:%s | why:%s | alt:%s | rev:%s | revisit:%s" % (
            record.value("id"), record.value("question"), record.value("chosen"),
            record.value("why"), "; ".join(record.items("alternatives")),
            record.value("reversible"), record.value("revisit"),
        )
    if rtype == "conf":
        return "conf %s | other:%s | %s | options:%s | resolution:%s" % (
            record.value("id"), record.value("other"), record.value("conflict"),
            "; ".join(record.items("options")), record.value("resolution"),
        )
    if rtype == "link":
        return "link %s -> %s" % (record.value("rel"), record.value("target"))
    return canonical(record)


def ctx_card(records, path, root, req_id=None):
    digest, spec_id, status, source = provenance(records, path, root)
    lines = [
        "specd-view sha:%s spec=%s status=%s source=%s sha256:%s"
        % (digest[:12], spec_id, status, source, digest)
    ]
    for record in select_records(records, req_id):
        lines.append(card_line(record))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------

def missing_field_blocks(record):
    """Return (label) for the first empty required field of a record."""
    for name in REQUIRED.get(record.rtype, ()):
        index = record.index_of(name)
        if index is None:
            continue
        if index >= len(record.fields) or record.fields[index] == "":
            return LABEL.get((record.rtype, name), name)
    return None


def req_prefix(spec_id):
    return "REQ-%s-" % spec_id.upper()


def validate_spec_file(path, rel):
    """Validate one .slf file. Returns (blocks, spec_record_or_None)."""
    blocks = []
    try:
        text = read_text(path)
    except OSError as exc:
        return ["%s: %s" % (rel, exc)], None

    records = parse_slf(text)
    spec = one(records, "spec")
    if spec is None:
        blocks.append("%s: missing `spec` record" % rel)
        return blocks, None

    for record in records:
        label = missing_field_blocks(record)
        if label is not None:
            blocks.append("%s:%d: missing `%s`" % (rel, record.lineno, label))

    spec_id = spec.value("id")
    prefix = req_prefix(spec_id)
    for req in find(records, "req"):
        req_id = req.value("id")
        if req_id and not req_id.startswith(prefix):
            blocks.append(
                "%s:%d: requirement id '%s' does not start with '%s'"
                % (rel, req.lineno, req_id, prefix)
            )

    recorded = hash_records(records)
    if recorded:
        actual = records_hash(records)
        for record in recorded:
            if record.value("sha") != actual:
                blocks.append(
                    "%s:%d: hash record sha256:%s does not match canonical sha256:%s"
                    % (rel, record.lineno, record.value("sha"), actual)
                )
    return blocks, spec


def cmd_check(args):
    path = args.path
    root = args.root or "."

    if not os.path.exists(path):
        sys.stderr.write("error: %s: not a directory\n" % path)
        return 2

    if os.path.isdir(path):
        spec_root = os.path.join(path, "specs")
        files = walk_specs(spec_root)
        if not files and args.allow_empty:
            sys.stdout.write("note: no spec found (allowed by --allow-empty)\n")
            return 0
        if not files:
            sys.stderr.write(
                "error: %s: no specs found under %s; nothing to check\n"
                % (path, spec_root)
            )
            return 2
        plans = actions_in(path, "plans")
        changes = actions_in(path, "changes")
    else:
        files = [path]
        plans = []
        changes = []

    blocks = []
    seen_ids = {}
    specs = 0
    for full in files:
        rel = display_path(full, root)
        file_blocks, spec = validate_spec_file(full, rel)
        if spec is not None:
            spec_id = spec.value("id")
            if spec_id in seen_ids:
                file_blocks.append("%s: duplicate spec id '%s'" % (rel, spec_id))
            else:
                seen_ids[spec_id] = rel
                specs += 1
        blocks.extend(file_blocks)

    if os.path.isdir(path):
        summary = "checked %d spec(s), %d plan(s), %d change(s): %d block(s), %d warning(s)" % (
            specs, len(plans), len(changes), len(blocks), 0,
        )
    else:
        summary = "checked %d spec(s): %d block(s), %d warning(s)" % (specs, len(blocks), 0)

    for block in blocks:
        sys.stderr.write("block: %s\n" % block)
    sys.stdout.write(summary + "\n")
    return 1 if blocks else 0


# --------------------------------------------------------------------------
# hash
# --------------------------------------------------------------------------

def cmd_hash(args):
    records = parse_slf(read_text(args.path))
    sys.stdout.write(records_hash(records) + "\n")
    return 0


# --------------------------------------------------------------------------
# ctx
# --------------------------------------------------------------------------

def cmd_ctx(args):
    records = parse_slf(read_text(args.path))
    root = args.root or "."
    if args.format == "card":
        text = ctx_card(records, args.path, root, args.req)
    else:
        text = ctx_slf(records, args.path, root, args.req)
    sys.stdout.write(text)
    return 0


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------

MARKER = "> specd-view "


def parse_marker(line):
    """Return (digest, source) from a provenance marker line, or None."""
    if not line.startswith(MARKER):
        return None
    body = line[len(MARKER):].strip()
    digest = None
    source = None
    for token in body.split(" "):
        if token.startswith("sha256:"):
            digest = token[len("sha256:"):]
        elif token.startswith("source="):
            source = token[len("source="):]
    if digest is None or source is None:
        return None
    return digest, source


def cmd_render(args):
    if not args.check:
        records = parse_slf(read_text(args.path))
        sys.stdout.write(render_markdown(records, args.path))
        return 0

    view = args.path
    try:
        text = read_text(view)
    except OSError as exc:
        sys.stderr.write("error: %s: %s\n" % (view, exc))
        return 2

    lines = text.splitlines()
    first = lines[0] if lines else ""
    marker = parse_marker(first)
    if marker is None:
        sys.stderr.write(
            "error: %s: first line is not a specd-view provenance marker\n" % view
        )
        return 2

    recorded, source = marker
    if not os.path.isfile(source):
        sys.stderr.write("error: %s: marker source %s not found\n" % (view, source))
        return 2

    source_text = read_text(source)
    records = parse_slf(source_text)
    actual = records_hash(records)
    if recorded != actual:
        sys.stderr.write(
            "stale: %s: view records sha256:%s, but %s is now sha256:%s\n"
            % (view, recorded, source, actual)
        )
        return 1

    fresh = render_markdown(records, source)
    fresh_body = fresh.split("\n", 1)[1] if "\n" in fresh else ""
    view_body = text.split("\n", 1)[1] if "\n" in text else ""
    if fresh_body != view_body:
        sys.stderr.write(
            "block: %s: view body does not match a fresh render of %s\n" % (view, source)
        )
        return 1

    sys.stdout.write("ok: %s: matches %s sha256:%s\n" % (view, source, actual))
    return 0


# --------------------------------------------------------------------------
# index
# --------------------------------------------------------------------------

def index_rows(records):
    spec = one(records, "spec")
    digest = records_hash(records)
    open_conflicts = 0
    for conf in find(records, "conf"):
        if not conf.value("resolution"):
            open_conflicts += 1
    return {
        "hash": digest[:12],
        "id": spec.value("id") if spec else "",
        "open_conflicts": open_conflicts,
        "owner": spec.value("owner") if spec else "",
        "reqs": len(find(records, "req")),
        "stage": spec.value("stage") if spec else "",
        "status": spec.value("status") if spec else "",
    }


def cmd_index(args):
    path = args.path
    if not os.path.exists(path):
        sys.stderr.write("error: %s: not a directory\n" % path)
        return 2
    if os.path.isdir(path):
        files = walk_specs(os.path.join(path, "specs"))
    else:
        files = [path]

    rows = []
    for full in files:
        records = parse_slf(read_text(full))
        if one(records, "spec") is None:
            continue
        rows.append(index_rows(records))
    rows.sort(key=lambda row: row["id"])

    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sys.stdout.write(json.dumps({"generated_at": generated, "spec_count": len(rows)}, sort_keys=True) + "\n")
    for row in rows:
        sys.stdout.write(json.dumps(row, sort_keys=True) + "\n")
    return 0


# --------------------------------------------------------------------------
# digest
# --------------------------------------------------------------------------

def manifest_lines(files, root):
    """Return (rows, lines) for the digest manifest."""
    rows = []
    lines = []
    for full in files:
        records = parse_slf(read_text(full))
        spec = one(records, "spec")
        if spec is None:
            continue
        spec_id = spec.value("id")
        for line in canonical_lines(records):
            rows.append((spec_id, line))
            lines.append("%s\t%s" % (spec_id, line))
    lines.sort()
    return rows, lines


def cmd_digest(args):
    path = args.path
    if not os.path.exists(path):
        sys.stderr.write("error: %s: not a directory\n" % path)
        return 2
    if os.path.isdir(path):
        files = walk_specs(os.path.join(path, "specs"))
        if not files:
            sys.stderr.write("error: %s: no specs found under %s; nothing to check\n"
                             % (path, os.path.join(path, "specs")))
            return 2
    else:
        files = [path]

    rows, lines = manifest_lines(files, args.root or ".")
    specs = len({row[0] for row in rows})

    if args.baseline:
        return digest_diff(rows, lines, args.baseline)

    if args.risks:
        return digest_risks(rows)

    aggregate = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    sys.stdout.write("digest/2 sha256:%s specs:%d\n" % (aggregate, specs))
    for line in lines:
        sys.stdout.write(line + "\n")
    return 0


def parse_manifest_line(line):
    spec, _sep, record_text = line.partition("\t")
    parts = split_unescaped(record_text, "|")
    return spec, Record(unescape(parts[0]), parts[1:])


def manifest_index(lines):
    index = {}
    for line in lines:
        spec, record = parse_manifest_line(line)
        key = (spec, record.rtype, record.rid())
        index[key] = record
    return index


def diff_labels(record, old, new):
    """Yield (label, old_value, new_value) for each changed field."""
    count = max(len(old.fields), len(new.fields))
    for index in range(count):
        old_raw = old.fields[index] if index < len(old.fields) else ""
        new_raw = new.fields[index] if index < len(new.fields) else ""
        if old_raw == new_raw:
            continue
        name = old.name_at(index)
        label = LABEL.get((record.rtype, name), name)
        yield label, unescape(old_raw), unescape(new_raw)


def digest_diff(rows, lines, baseline):
    try:
        base_text = read_text(baseline)
    except OSError as exc:
        sys.stderr.write("error: %s: %s\n" % (baseline, exc))
        return 2

    base_lines = [line for line in base_text.splitlines() if line.strip()]
    if base_lines and base_lines[0].startswith("digest/2"):
        base_lines = base_lines[1:]

    old_index = manifest_index(base_lines)
    new_index = manifest_index(lines)

    old_specs = {key[0] for key in old_index}
    new_specs = {key[0] for key in new_index}
    new_count = len(new_specs)

    out = []
    for spec in sorted(new_specs - old_specs):
        out.append("+ spec %s (new file)" % spec)
    for spec in sorted(old_specs - new_specs):
        out.append("- spec %s (deleted)" % spec)

    for key in sorted(set(old_index) & set(new_index)):
        spec, rtype, rid = key
        old = old_index[key]
        new = new_index[key]
        if canonical(old) == canonical(new):
            continue
        if rtype == "val":
            out.append("~ val (revalidated)  [%s]" % spec)
            continue
        for label, old_value, new_value in diff_labels(old, old, new):
            out.append(
                '~ %s %s  %s: "%s" -> "%s"' % (rtype, rid, label, old_value, new_value)
            )

    for key in sorted(set(new_index) - set(old_index)):
        spec, rtype, rid = key
        record = new_index[key]
        summary = record.value(SUMMARY_FIELD.get(rtype, ""))
        out.append("+ %s %s  %s" % (rtype, rid, summary))

    for key in sorted(set(old_index) - set(new_index)):
        spec, rtype, rid = key
        record = old_index[key]
        summary = record.value(SUMMARY_FIELD.get(rtype, ""))
        out.append("- %s %s  %s" % (rtype, rid, summary))

    if not out:
        sys.stdout.write("unchanged: %d spec(s) match %s\n" % (new_count, baseline))
        return 0
    for line in out:
        sys.stdout.write(line + "\n")
    return 1


def parse_record_text(text):
    parts = split_unescaped(text, "|")
    return Record(unescape(parts[0]), parts[1:])


def digest_risks(rows):
    hits = []
    for spec, line in rows:
        record = parse_record_text(line)
        if record.rtype != "asm":
            continue
        risk = record.value("risk")
        conf = record.value("conf")
        if risk != "high" and not conf.startswith("agent"):
            continue
        hits.append((0 if risk == "high" else 1, spec, record))
    hits.sort(key=lambda item: (item[0], item[1], item[2].value("id")))
    if not hits:
        sys.stdout.write("no risky assumptions\n")
        return 0
    for _rank, spec, record in hits:
        confirmed = record.value("conf").split(" ")[0]
        sys.stdout.write(
            "%s  %s %s  %s  (%s, reopen: %s)  [%s]\n"
            % (
                record.value("risk"),
                record.rtype,
                record.value("id"),
                record.value("text"),
                confirmed,
                record.value("revisit"),
                spec,
            )
        )
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

FLAG_COMMAND = {
    "check": "--check",
    "req": "--req",
    "format": "--format",
    "allow_empty": "--allow-empty",
    "baseline": "--baseline",
    "risks": "--risks",
}

# which command each flag may be used with
FLAG_OWNER = {
    "--check": "render",
    "--req": "ctx",
    "--format": "ctx",
    "--allow-empty": "check",
    "--baseline": "digest",
    "--risks": "digest",
    "--root": None,
}


def build_parser():
    parser = argparse.ArgumentParser(prog="specd", add_help=True)
    parser.add_argument("cmd", choices=["check", "hash", "ctx", "render", "index", "digest"])
    parser.add_argument("path", nargs="?", default=None)
    parser.add_argument("--root", default=None)
    parser.add_argument("--allow-empty", dest="allow_empty", action="store_true")
    parser.add_argument("--req", default=None)
    parser.add_argument("--format", default=None, choices=["slf", "card"])
    parser.add_argument("--check", dest="check", action="store_true")
    parser.add_argument("--baseline", default=None)
    parser.add_argument("--risks", action="store_true")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.path is None:
        parser.error("a path argument is required")

    if args.check and args.cmd != "render":
        sys.stderr.write("--check is only valid with render\n")
        return 2
    if args.req and args.cmd != "ctx":
        sys.stderr.write("--req is only valid with ctx\n")
        return 2
    if args.format and args.cmd != "ctx":
        sys.stderr.write("--format is only valid with ctx\n")
        return 2
    if args.allow_empty and args.cmd != "check":
        sys.stderr.write("--allow-empty is only valid with check\n")
        return 2
    if args.baseline and args.cmd != "digest":
        sys.stderr.write("--baseline is only valid with digest\n")
        return 2
    if args.risks and args.cmd != "digest":
        sys.stderr.write("--risks is only valid with digest\n")
        return 2

    handlers = {
        "check": cmd_check,
        "hash": cmd_hash,
        "ctx": cmd_ctx,
        "render": cmd_render,
        "index": cmd_index,
        "digest": cmd_digest,
    }
    return handlers[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
