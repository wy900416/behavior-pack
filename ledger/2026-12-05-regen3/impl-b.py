#!/usr/bin/env python3
"""A standalone implementation of the `specd` CLI (behavior pack specd@1).

Reads specd/1 SLF spec files, plans and change notes, and prints the
observable surface described by the pack: check, hash, ctx, render, index and
digest.  Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_ID = "specd/1"

# Field layout for each SLF record type, after the record-type field.
FIELD_NAMES = {
    "schema": ["schema"],
    "spec": ["id", "kind", "stage", "status", "slot", "owner", "updated",
             "title", "summary"],
    "src": ["date", "text"],
    "ctx": ["text", "non_goals"],
    "goal": ["id", "signal", "scenario", "expect", "maps"],
    "req": ["id", "title", "priority", "source", "given", "when", "then", "notes"],
    "asm": ["id", "text", "basis", "risk", "confirmed", "revisit"],
    "dec": ["id", "question", "chosen", "why", "alternatives", "reversible",
            "revisit"],
    "conf": ["id", "other", "conflict", "options", "resolution"],
    "link": ["rel", "target"],
    "val": ["at", "result", "checklist", "items", "notes"],
    "hash": ["hash"],
}

# Fields that hold a `;`-separated list rather than a scalar.
LIST_FIELDS = {
    ("ctx", "non_goals"),
    ("goal", "maps"),
    ("dec", "alternatives"),
    ("conf", "options"),
}

# Short labels used by validation and by the digest diff.
FIELD_LABELS = {
    "priority": "p",
    "source": "s",
    "given": "g",
    "when": "w",
    "then": "th",
    "question": "q",
    "alternatives": "alt",
    "reversible": "rev",
    "non_goals": "non_goals",
    "title": "title",
}

# Required non-empty fields per record type.
REQUIRED_FIELDS = {
    "schema": ["schema"],
    "spec": ["id", "kind", "stage", "status", "owner", "updated", "title",
             "summary"],
    "src": ["date", "text"],
    "ctx": ["text"],
    "goal": ["id", "signal", "scenario", "expect"],
    "req": ["id", "title", "priority", "source", "given", "when", "then"],
    "asm": ["id", "text", "basis", "risk", "confirmed"],
    "dec": ["id", "question", "chosen", "why", "reversible"],
    "conf": ["id", "other", "conflict", "resolution"],
    "link": ["rel", "target"],
    "val": ["at", "result"],
}

CTX_ORDER = ["spec", "ctx", "goal", "req", "asm", "dec", "conf", "link"]


# ---------------------------------------------------------------------------
# SLF parsing / canonicalisation
# ---------------------------------------------------------------------------

class Record:
    __slots__ = ("type", "lineno", "raw")

    def __init__(self, type_, lineno, raw):
        self.type = type_
        self.lineno = lineno
        self.raw = raw

    def index(self, name):
        try:
            return FIELD_NAMES[self.type].index(name)
        except (KeyError, ValueError):
            return -1

    def is_empty(self, name):
        i = self.index(name)
        if i < 0 or i >= len(self.raw):
            return True
        return self.raw[i] == ""

    def value(self, name):
        i = self.index(name)
        if i < 0 or i >= len(self.raw):
            return ""
        return unescape(self.raw[i])

    def values(self, name):
        i = self.index(name)
        if i < 0 or i >= len(self.raw):
            return []
        if (self.type, name) in LIST_FIELDS:
            return [unescape(x) for x in split_list(self.raw[i])]
        return [unescape(self.raw[i])]

    def items(self, name):
        i = self.index(name)
        if i < 0 or i >= len(self.raw):
            return []
        if (self.type, name) in LIST_FIELDS:
            return [unescape(x) for x in split_list(self.raw[i])]
        return []

    def key(self):
        """Identity of a record inside one spec file."""
        if self.type in ("link",):
            return self.value("rel")
        if self.type in ("goal", "req", "asm", "dec", "conf", "spec"):
            return self.value("id")
        return ""

    def summary(self):
        for name in ("title", "text", "signal", "question", "conflict",
                     "target", "summary", "result", "schema", "hash"):
            if self.index(name) >= 0:
                return self.value(name)
        return ""


def unescape(s):
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s) and s[i + 1] in (";", "\\", "|"):
            out.append(s[i + 1])
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def escape(s):
    return s.replace(";", "\\;")


def split_list(s):
    if s == "":
        return []
    items = []
    cur = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            cur.append(s[i:i + 2])
            i += 2
        elif c == ";":
            items.append("".join(cur))
            cur = []
            i += 1
        else:
            cur.append(c)
            i += 1
    items.append("".join(cur))
    return items


def parse_text(text):
    records = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split("|")
        records.append(Record(parts[0], lineno, parts[1:]))
    return records


def read_text(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def parse_file(path):
    return parse_text(read_text(path))


def canonical(record):
    values = []
    names = FIELD_NAMES.get(record.type, [])
    for index, raw in enumerate(record.raw):
        name = names[index] if index < len(names) else None
        if name is not None and (record.type, name) in LIST_FIELDS:
            items = split_list(raw)
            values.append(";".join(escape(unescape(item)) for item in items))
        else:
            values.append(escape(unescape(raw)))
    return "|".join([record.type] + values)


def canonical_lines(records, skip_hash=True):
    lines = []
    for record in records:
        if skip_hash and record.type == "hash":
            continue
        lines.append(canonical(record))
    return lines


def spec_hash(path):
    lines = canonical_lines(parse_file(path))
    lines.sort()
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def first_record(records, type_):
    for record in records:
        if record.type == type_:
            return record
    return None


def all_records(records, type_):
    return [record for record in records if record.type == type_]


def spec_identity(records):
    record = first_record(records, "spec")
    if record is None:
        return None
    return record.value("id")


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def repo_root_for(path, override=None):
    if override:
        return Path(override).resolve()
    probe = Path(path).resolve()
    if probe.is_file() or not probe.is_dir():
        probe = probe.parent
    for candidate in [probe, *probe.parents]:
        if (candidate / ".git").exists():
            return candidate
    return Path.cwd().resolve()


def display_path(path, root):
    try:
        absolute = Path(path).resolve()
        relative = absolute.relative_to(Path(root).resolve())
        text = relative.as_posix()
        return text if text else "."
    except (ValueError, OSError):
        return str(path)


def display_of(path, root):
    return display_path(path, root)


# ---------------------------------------------------------------------------
# Record selection / views
# ---------------------------------------------------------------------------

def provenance_slf(spec_id, stage, status, source, digest):
    return ("# specd-view sha256:%s spec=%s status=%s/%s source=%s"
            % (digest, spec_id, stage, status, source))


def provenance_card(spec_id, stage, status, source, digest):
    return ("specd-view sha:%s spec=%s status=%s/%s source=%s sha256:%s"
            % (digest[:12], spec_id, stage, status, source, digest))


def provenance_render(spec_id, stage, status, source, digest):
    return ("> specd-view sha256:%s spec=%s status=%s/%s source=%s"
            % (digest, spec_id, stage, status, source))


def spec_fields(records):
    record = first_record(records, "spec")
    if record is None:
        return {"id": "", "stage": "draft", "status": "draft", "owner": "",
                "updated": "", "title": "", "summary": ""}
    return {
        "id": record.value("id"),
        "kind": record.value("kind"),
        "stage": record.value("stage"),
        "status": record.value("status"),
        "owner": record.value("owner"),
        "updated": record.value("updated"),
        "title": record.value("title"),
        "summary": record.value("summary"),
    }


def select_records(records, req=None):
    """Records a ctx view shows, in view order."""
    if req is not None:
        selected = []
        spec = first_record(records, "spec")
        if spec is not None:
            selected.append(spec)
        selected.extend(all_records(records, "ctx"))
        for record in all_records(records, "req"):
            if record.value("id") == req:
                selected.append(record)
        for record in all_records(records, "goal"):
            if req in record.items("maps"):
                selected.append(record)
        return selected

    selected = []
    for type_ in CTX_ORDER:
        selected.extend(all_records(records, type_))
    return selected


def card_line(record):
    if record.type == "spec":
        return "spec %s | %s | %s | %s | %s" % (
            record.value("id"), record.value("stage"), record.value("status"),
            record.value("owner"), record.value("summary"))
    if record.type == "ctx":
        line = "ctx | " + record.value("text")
        non_goals = record.items("non_goals")
        if non_goals:
            line += " | non-goals: " + "; ".join(non_goals)
        return line
    if record.type == "goal":
        return "goal %s | %s | %s | %s | %s" % (
            record.value("id"), record.value("signal"),
            record.value("scenario"), record.value("expect"),
            ",".join(record.items("maps")))
    if record.type == "req":
        return "req %s | %s | %s | G:%s | W:%s | T:%s" % (
            record.value("id"), record.value("priority"),
            record.value("source"), record.value("given"),
            record.value("when"), record.value("then"))
    if record.type == "asm":
        return "asm %s | %s | %s | %s" % (
            record.value("id"), record.value("risk"),
            record.value("confirmed"), record.value("text"))
    if record.type == "dec":
        return ("dec %s | q:%s | chose:%s | why:%s | alt:%s | rev:%s | revisit:%s"
                % (record.value("id"), record.value("question"),
                   record.value("chosen"), record.value("why"),
                   "; ".join(record.items("alternatives")),
                   record.value("reversible"), record.value("revisit")))
    if record.type == "conf":
        return ("conf %s | other:%s | %s | options:%s | resolution:%s"
                % (record.value("id"), record.value("other"),
                   record.value("conflict"),
                   "; ".join(record.items("options")),
                   record.value("resolution")))
    if record.type == "link":
        return "link %s -> %s" % (record.value("rel"), record.value("target"))
    return canonical(record)


def render_document(records, source, digest):
    fields = spec_fields(records)
    blocks = []
    blocks.append([provenance_render(fields["id"], fields["stage"],
                                     fields["status"], source, digest)])
    blocks.append(["# " + fields["title"]])
    blocks.append(["> " + fields["summary"]])

    src = first_record(records, "src")
    if src is not None:
        date = src.value("date")
        text = src.value("text")
        quote = "> " + text + (" (%s)" % date if date else "")
        blocks.append(["## Source", "", quote])

    ctx = first_record(records, "ctx")
    if ctx is not None:
        block = ["## Context", "", ctx.value("text")]
        non_goals = ctx.items("non_goals")
        if non_goals:
            block.append("")
            block.append("Non-goals: " + ", ".join(non_goals))
        blocks.append(block)

    goals = all_records(records, "goal")
    if goals:
        block = ["## Acceptance", "",
                 "| Goal | Signal | Scenario | Expected | Maps to |",
                 "|---|---|---|---|---|"]
        for goal in goals:
            block.append("| `%s` | %s | %s | %s | %s |" % (
                goal.value("id"), goal.value("signal"), goal.value("scenario"),
                goal.value("expect"), ", ".join(goal.items("maps"))))
        blocks.append(block)

    reqs = all_records(records, "req")
    if reqs:
        blocks.append(["## Requirements"])
        for req in reqs:
            blocks.append([
                "### %s: %s" % (req.value("id"), req.value("title")),
                "",
                "- **Priority:** " + req.value("priority"),
                "- **Source:** " + req.value("source"),
                "- **Given:** " + req.value("given"),
                "- **When:** " + req.value("when"),
                "- **Then:** " + req.value("then"),
            ])

    asms = all_records(records, "asm")
    if asms:
        block = ["## Assumptions", "",
                 "| # | Assumption | Basis | Risk | Confirmed | Revisit |",
                 "|---|---|---|---|---|---|"]
        for asm in asms:
            block.append("| %s | %s | %s | %s | %s | %s |" % (
                asm.value("id"), asm.value("text"), asm.value("basis"),
                asm.value("risk"), asm.value("confirmed"),
                asm.value("revisit")))
        blocks.append(block)

    decs = all_records(records, "dec")
    if decs:
        block = ["## Agent Decisions", "",
                 "| # | Question | Chosen | Why | Alternatives | Reversible | Revisit |",
                 "|---|---|---|---|---|---|---|"]
        for dec in decs:
            block.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                dec.value("id"), dec.value("question"), dec.value("chosen"),
                dec.value("why"), "; ".join(dec.items("alternatives")),
                dec.value("reversible"), dec.value("revisit")))
        blocks.append(block)

    confs = all_records(records, "conf")
    if confs:
        block = ["## Conflicts", "",
                 "| # | Other | Conflict | Options | Resolution |",
                 "|---|---|---|---|---|"]
        for conf in confs:
            block.append("| %s | %s | %s | %s | %s |" % (
                conf.value("id"), conf.value("other"),
                conf.value("conflict"), "; ".join(conf.items("options")),
                conf.value("resolution")))
        blocks.append(block)

    links = all_records(records, "link")
    if links:
        block = ["## Links", ""]
        for link in links:
            block.append("- %s -> %s" % (link.value("rel"),
                                         link.value("target")))
        blocks.append(block)

    lines = []
    for block in blocks:
        if lines:
            lines.append("")
        lines.extend(block)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Loaders / validation
# ---------------------------------------------------------------------------

def spec_files_under(directory):
    specs = Path(directory) / "specs"
    if not specs.is_dir():
        return []
    return sorted(path for path in specs.rglob("*.slf") if path.is_file())


def plan_files_under(directory):
    plans = Path(directory) / "plans"
    if not plans.is_dir():
        return []
    return sorted(path for path in plans.rglob("*.md") if path.is_file())


def change_files_under(directory):
    changes = Path(directory) / "changes"
    if not changes.is_dir():
        return []
    return sorted(path for path in changes.rglob("*.md") if path.is_file())


def validate_records(records, display):
    problems = []
    if first_record(records, "spec") is None:
        problems.append((None, "missing `spec` record"))
    schema = first_record(records, "schema")
    if schema is None:
        problems.append((None, "missing `schema` record"))
    elif schema.value("schema") != SCHEMA_ID:
        problems.append((schema.lineno,
                         "unsupported schema `%s`" % schema.value("schema")))
    for record in records:
        required = REQUIRED_FIELDS.get(record.type)
        if not required:
            continue
        for name in required:
            if record.is_empty(name):
                label = FIELD_LABELS.get(name, name)
                problems.append((record.lineno, "missing `%s`" % label))
    return problems


def parse_plan(path):
    try:
        text = read_text(path)
    except OSError:
        return {}
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        fields[key.strip()] = value
    return fields


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def resolve_target(target, root):
    path = Path(target)
    if path.exists():
        return path
    candidate = Path(root) / target
    if candidate.exists():
        return candidate
    return path


def cmd_check(opts, positionals):
    target = positionals[0] if positionals else opts.get("--root", ".")
    root = repo_root_for(target, opts.get("--root"))
    path = resolve_target(target, root)
    if not path.exists() or not (path.is_file() or path.is_dir()):
        sys.stderr.write("error: %s: not a directory\n" % target)
        return 2

    allow_empty = opts.get("--allow-empty", False)

    if path.is_file():
        records = parse_file(path)
        display = display_of(path, root)
        blocks = []
        warnings = []
        spec_id = spec_identity(records)
        count = 0
        if spec_id is None:
            blocks.append("%s: missing `spec` record" % display)
        else:
            count = 1
            for lineno, message in validate_records(records, display):
                if lineno is None:
                    blocks.append("%s: %s" % (display, message))
                else:
                    blocks.append("%s:%d: %s" % (display, lineno, message))
        return _finish_check(count, None, None, blocks, warnings)

    spec_files = spec_files_under(path)
    if not spec_files:
        specs_display = display_of(path / "specs", root)
        if allow_empty:
            sys.stdout.write("note: no spec found (allowed by --allow-empty)\n")
            return 0
        sys.stderr.write(
            "error: %s: no specs found under %s; nothing to check\n"
            % (display_of(path, root), specs_display))
        return 2

    blocks = []
    warnings = []
    seen_ids = set()
    count = 0
    duplicate_specs = {}
    for spec_path in spec_files:
        records = parse_file(spec_path)
        display = display_of(spec_path, root)
        spec_id = spec_identity(records)
        if spec_id is None:
            blocks.append("%s: missing `spec` record" % display)
            continue
        if spec_id in seen_ids:
            blocks.append("%s: duplicate spec id '%s'" % (display, spec_id))
            continue
        seen_ids.add(spec_id)
        count += 1
        duplicate_specs[spec_id] = spec_hash(spec_path)
        for lineno, message in validate_records(records, display):
            if lineno is None:
                blocks.append("%s: %s" % (display, message))
            else:
                blocks.append("%s:%d: %s" % (display, lineno, message))

    plans = plan_files_under(path)
    changes = change_files_under(path)
    for plan in plans:
        fields = parse_plan(plan)
        plan_display = display_of(plan, root)
        spec_id = fields.get("spec", "")
        spec_sha = fields.get("spec_sha", "")
        if spec_id and spec_id not in duplicate_specs:
            warnings.append("%s: plan targets unknown spec '%s'"
                            % (plan_display, spec_id))
        elif spec_id and spec_sha and spec_sha != duplicate_specs[spec_id]:
            warnings.append(
                "%s: plan is stale: spec %s is now sha256:%s"
                % (plan_display, spec_id, duplicate_specs[spec_id]))

    return _finish_check(count, len(plans), len(changes), blocks, warnings)


def _finish_check(spec_count, plan_count, change_count, blocks, warnings):
    for block in blocks:
        sys.stderr.write("block: %s\n" % block)
    for warning in warnings:
        sys.stderr.write("warning: %s\n" % warning)
    if plan_count is None:
        summary = ("checked %d spec(s): %d block(s), %d warning(s)\n"
                   % (spec_count, len(blocks), len(warnings)))
    else:
        summary = ("checked %d spec(s), %d plan(s), %d change(s): "
                   "%d block(s), %d warning(s)\n"
                   % (spec_count, plan_count, change_count,
                      len(blocks), len(warnings)))
    sys.stdout.write(summary)
    return 1 if blocks else 0


def cmd_hash(target, root):
    sys.stdout.write(spec_hash(target) + "\n")
    return 0


def cmd_ctx(target, root, req=None, fmt="slf"):
    records = parse_file(target)
    fields = spec_fields(records)
    digest = spec_hash(target)
    source = display_of(target, root)
    out = []
    if fmt == "card":
        out.append(provenance_card(fields["id"], fields["stage"],
                                   fields["status"], source, digest))
        for record in select_records(records, req):
            out.append(card_line(record))
    else:
        out.append(provenance_slf(fields["id"], fields["stage"],
                                  fields["status"], source, digest))
        for record in select_records(records, req):
            out.append(canonical(record))
    sys.stdout.write("\n".join(out) + "\n")
    return 0


MARKER_RE = re.compile(
    r"^\s*(?:>\s*)?(?:#\s*)?specd-view\s+sha256:([0-9a-fA-F]{64})"
    r"\s+spec=(\S+)\s+status=(\S+)\s+source=(.*?)\s*$")


def cmd_render(target, root, check):
    if not check:
        records = parse_file(target)
        digest = spec_hash(target)
        source = display_of(target, root)
        sys.stdout.write(render_document(records, source, digest))
        return 0

    view_display = display_of(target, root)
    try:
        view_text = read_text(target)
    except OSError as exc:
        sys.stderr.write("error: %s: %s\n" % (view_display, exc))
        return 2
    lines = view_text.split("\n", 1)
    first = lines[0]
    match = MARKER_RE.match(first)
    if match is None:
        sys.stderr.write(
            "error: %s: first line is not a specd-view provenance marker\n"
            % view_display)
        return 2
    expected, _spec_id, _status, raw_source = match.groups()
    source = resolve_source(raw_source, target, root)
    if source is None:
        sys.stderr.write("error: %s: marker source %s not found\n"
                         % (view_display, raw_source))
        return 2
    actual = spec_hash(source)
    if expected.lower() != actual:
        sys.stderr.write(
            "stale: %s: view records sha256:%s, but %s is now sha256:%s\n"
            % (view_display, expected.lower(), raw_source, actual))
        return 1
    try:
        fresh = render_document(parse_file(source),
                                display_of(source, root), actual)
    except OSError as exc:
        sys.stderr.write("error: %s: %s\n" % (view_display, exc))
        return 2
    fresh_lines = fresh.split("\n", 1)
    view_body = lines[1] if len(lines) > 1 else ""
    fresh_body = fresh_lines[1] if len(fresh_lines) > 1 else ""
    if view_body != fresh_body:
        sys.stderr.write(
            "block: %s: view body does not match a fresh render of %s\n"
            % (view_display, raw_source))
        return 1
    sys.stdout.write("ok: %s: matches %s sha256:%s\n"
                     % (view_display, raw_source, actual))
    return 0


def resolve_source(raw, view, root):
    candidates = [Path(raw)]
    parent = Path(view).parent
    candidates.append(parent / raw)
    candidates.append(Path(root) / raw)
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def cmd_index(target, root):
    path = Path(target)
    if not path.is_dir():
        sys.stderr.write("error: %s: not a directory\n" % target)
        return 2
    rows = []
    seen = set()
    for spec_path in spec_files_under(target):
        try:
            records = parse_file(spec_path)
        except OSError:
            continue
        spec_id = spec_identity(records)
        if spec_id is None or spec_id in seen:
            continue
        seen.add(spec_id)
        fields = spec_fields(records)
        digest = spec_hash(spec_path)
        open_conflicts = 0
        for conf in all_records(records, "conf"):
            if conf.value("resolution") == "":
                open_conflicts += 1
        rows.append({
            "hash": digest[:12],
            "id": fields["id"],
            "open_conflicts": open_conflicts,
            "owner": fields["owner"],
            "reqs": len(all_records(records, "req")),
            "stage": fields["stage"],
            "status": fields["status"],
        })
    rows.sort(key=lambda row: row["id"])
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    header = {"generated_at": now, "spec_count": len(rows)}
    sys.stdout.write(json.dumps(header, sort_keys=True) + "\n")
    for row in rows:
        sys.stdout.write(json.dumps(row, sort_keys=True) + "\n")
    return 0


def collect_specs(target, root):
    path = Path(target)
    if path.is_file():
        records = parse_file(path)
        spec_id = spec_identity(records)
        return [(spec_id, path, records)]
    result = []
    seen = set()
    for spec_path in spec_files_under(target):
        try:
            records = parse_file(spec_path)
        except OSError:
            continue
        spec_id = spec_identity(records)
        if spec_id is None or spec_id in seen:
            continue
        seen.add(spec_id)
        result.append((spec_id, spec_path, records))
    return result


def manifest_lines(specs):
    lines = []
    for spec_id, _path, records in specs:
        for record in records:
            if record.type == "hash":
                continue
            lines.append("%s\t%s" % (spec_id, canonical(record)))
    lines.sort()
    return lines


def cmd_digest(target, root, baseline=None, risks=False):
    specs = collect_specs(target, root)
    if risks:
        return _digest_risks(specs)
    lines = manifest_lines(specs)
    aggregate = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    if baseline is None:
        sys.stdout.write("digest/2 sha256:%s specs:%d\n"
                         % (aggregate, len(specs)))
        for line in lines:
            sys.stdout.write(line + "\n")
        return 0

    try:
        baseline_text = read_text(baseline)
    except OSError as exc:
        sys.stderr.write("error: %s: %s\n" % (baseline, exc))
        return 2
    old = parse_manifest(baseline_text)
    new = {}
    for spec_id, _path, records in specs:
        index = {}
        for record in records:
            if record.type == "hash":
                continue
            index[(record.type, record.key())] = record
        new[spec_id] = index
    differences = diff_manifests(old, new)
    if not differences:
        sys.stdout.write("unchanged: %d spec(s) match %s\n"
                         % (len(specs), baseline))
        return 0
    for line in differences:
        sys.stdout.write(line + "\n")
    return 1


def parse_manifest(text):
    result = {}
    for line in text.splitlines():
        if not line or line.startswith("digest/2 "):
            continue
        if "\t" not in line:
            continue
        spec_id, record_line = line.split("\t", 1)
        record = Record(*_parse_canonical_line(record_line))
        result.setdefault(spec_id, {})[(record.type, record.key())] = record
    return result


def _parse_canonical_line(line):
    parts = line.split("|")
    return (parts[0], 0, parts[1:])


def diff_manifests(old, new):
    output = []
    for spec_id in sorted(set(old) | set(new)):
        if spec_id not in old:
            output.append("+ spec %s (new file)" % spec_id)
            continue
        if spec_id not in new:
            output.append("- spec %s (deleted)" % spec_id)
            continue
        old_records = old[spec_id]
        new_records = new[spec_id]
        keys = sorted(set(old_records) | set(new_records),
                      key=lambda key: (key[0], key[1]))
        for key in keys:
            old_record = old_records.get(key)
            new_record = new_records.get(key)
            type_ = key[0]
            rid = key[1]
            if old_record is None:
                output.append("+ %s %s  %s" % (type_, rid,
                                               new_record.summary()))
                continue
            if new_record is None:
                output.append("- %s %s  %s" % (type_, rid,
                                               old_record.summary()))
                continue
            if canonical(old_record) == canonical(new_record):
                continue
            if type_ == "val":
                output.append("~ val (revalidated)  [%s]" % spec_id)
                continue
            for label, old_value, new_value in field_changes(old_record,
                                                             new_record):
                output.append('~ %s %s  %s: "%s" -> "%s"'
                              % (type_, rid, label, old_value, new_value))
    return output


def field_changes(old_record, new_record):
    names = FIELD_NAMES.get(old_record.type, [])
    count = max(len(old_record.raw), len(new_record.raw))
    changes = []
    for index in range(count):
        name = names[index] if index < len(names) else str(index)
        is_list = (old_record.type, name) in LIST_FIELDS
        if is_list:
            old_value = ";".join(old_record.items(name))
            new_value = ";".join(new_record.items(name))
        else:
            old_value = old_record.value(name)
            new_value = new_record.value(name)
        if old_value != new_value:
            changes.append((FIELD_LABELS.get(name, name), old_value, new_value))
    return changes


def _digest_risks(specs):
    high = []
    agent = []
    for spec_id, _path, records in specs:
        for asm in all_records(records, "asm"):
            risk = asm.value("risk")
            confirmed = asm.value("confirmed")
            revisit = asm.value("revisit")
            text = asm.value("text")
            asm_id = asm.value("id")
            summary = confirmed
            for prefix in ("agent", "user"):
                if confirmed.lower().startswith(prefix):
                    summary = prefix
                    break
            if not confirmed:
                summary = "unconfirmed"
            if risk == "high":
                high.append((spec_id, asm_id, risk, text, summary, revisit))
            elif confirmed.lower().startswith("agent"):
                agent.append((spec_id, asm_id, "agent", text, summary,
                              revisit))
    lines = []
    for spec_id, asm_id, tag, text, summary, revisit in high + agent:
        parenthetical = "(%s, reopen: %s)" % (summary, revisit)
        lines.append("%sasm %s  %s  %s  [%s]"
                     % (tag.ljust(6), asm_id, text, parenthetical, spec_id))
    if not lines:
        sys.stdout.write("no risky assumptions\n")
    else:
        for line in lines:
            sys.stdout.write(line + "\n")
    return 0


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

VALUE_FLAGS = {"--root", "--req", "--format", "--baseline"}
BOOL_FLAGS = {"--allow-empty", "--check", "--risks"}
FLAG_OWNER = {
    "--check": "render",
    "--req": "ctx",
    "--format": "ctx",
    "--allow-empty": "check",
    "--baseline": "digest",
    "--risks": "digest",
    "--root": "check or digest",
}


def parse_argv(argv):
    if not argv:
        return None, None, None, "usage: impl.py <command> [args...]"
    command = argv[0]
    opts = {}
    positionals = []
    index = 1
    while index < len(argv):
        arg = argv[index]
        if arg in VALUE_FLAGS:
            if index + 1 >= len(argv):
                return command, opts, positionals, "%s needs a value" % arg
            opts[arg] = argv[index + 1]
            index += 2
            continue
        if arg in BOOL_FLAGS:
            opts[arg] = True
            index += 1
            continue
        if arg.startswith("--"):
            name, sep, value = arg.partition("=")
            if sep and name in VALUE_FLAGS:
                opts[name] = value
                index += 1
                continue
            return command, opts, positionals, "unrecognized argument: %s" % arg
        positionals.append(arg)
        index += 1
    return command, opts, positionals, None


def usage_error(message):
    sys.stderr.write(message + "\n")
    return 2


def main(argv):
    command, opts, positionals, error = parse_argv(argv)
    if error is not None:
        return usage_error(error)
    if command not in ("check", "hash", "ctx", "render", "index", "digest"):
        return usage_error("unknown command: %s" % command)

    for flag in opts:
        owner = FLAG_OWNER.get(flag)
        if owner is None:
            continue
        if owner == "check or digest":
            if command not in ("check", "digest"):
                return usage_error("%s is only valid with check or digest"
                                   % flag)
        elif owner != command:
            return usage_error("%s is only valid with %s" % (flag, owner))

    fmt = opts.get("--format", "slf")
    if fmt not in ("slf", "card"):
        return usage_error("--format must be slf or card")

    if command in ("hash", "ctx", "render", "index"):
        if len(positionals) != 1:
            return usage_error("%s requires exactly one path" % command)
        target = positionals[0]
        root = repo_root_for(target, opts.get("--root"))
        if command == "hash":
            return cmd_hash(target, root)
        if command == "ctx":
            return cmd_ctx(target, root, opts.get("--req"), fmt)
        if command == "render":
            return cmd_render(target, root, bool(opts.get("--check")))
        return cmd_index(target, root)

    if command == "check":
        if len(positionals) > 1:
            return usage_error("check accepts at most one path")
        return cmd_check(opts, positionals)

    if command == "digest":
        if len(positionals) > 1:
            return usage_error("digest accepts at most one path")
        target = positionals[0] if positionals else opts.get("--root", ".")
        root = repo_root_for(target, opts.get("--root"))
        return cmd_digest(resolve_target(target, root), root,
                          opts.get("--baseline"),
                          bool(opts.get("--risks")))

    return usage_error("unknown command: %s" % command)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
