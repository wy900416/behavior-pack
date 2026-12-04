#!/usr/bin/env python3
"""specd CLI — standalone reimplementation of the specd@1 command surface.

Commands: check, hash, ctx, render, index, digest.
Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

MARKER_PREFIX = "specd-view"
MARKER_RE = re.compile(
    r"^> specd-view sha256:([0-9a-f]{64}) spec=(\S+) status=(\S+) source=(\S+)\s*$"
)

# Tag order used by `ctx` when selecting the default record set.
CTX_TAGS = ("spec", "ctx", "goal", "req", "asm", "dec")

# Required (non-empty) fields per record tag, as (index, human name).
REQUIRED_FIELDS = {
    "spec": [(0, "id"), (1, "area"), (2, "stage"), (3, "status"),
             (5, "owner"), (6, "date"), (7, "title"), (8, "summary")],
    "src": [(0, "date"), (1, "text")],
    "ctx": [(0, "text")],
    "goal": [(0, "id"), (1, "signal"), (2, "scenario"), (3, "expect"), (4, "req")],
    "req": [(0, "id"), (1, "title"), (2, "priority"), (3, "source"),
            (4, "given"), (5, "when"), (6, "th")],
    "asm": [(0, "id"), (1, "statement"), (2, "basis"), (3, "risk"),
            (4, "confirmed"), (5, "revisit")],
    "dec": [(0, "id"), (1, "question"), (2, "chosen"), (3, "why"),
            (4, "alternatives"), (5, "reversible"), (6, "revisit")],
    "val": [(0, "timestamp"), (1, "result"), (2, "checklist"), (3, "items")],
}


# ---------------------------------------------------------------------------
# .slf record codec
# ---------------------------------------------------------------------------

def split_unescaped(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            cur.append(ch)
            cur.append(text[i + 1])
            i += 2
            continue
        if ch == sep:
            parts.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return parts


_ESCAPES = {"\\": "\\", "|": "|", ";": ";"}


def unescape(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text) and text[i + 1] in _ESCAPES:
            out.append(_ESCAPES[text[i + 1]])
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def escape_field(text: str) -> str:
    return (text.replace("\\", "\\\\")
                .replace("|", "\\|")
                .replace(";", "\\;"))


class Record:
    __slots__ = ("line", "tag", "fields")

    def __init__(self, line: int, tag: str, fields: list[str]):
        self.line = line
        self.tag = tag
        self.fields = fields

    def field(self, index: int, default: str = "") -> str:
        return self.fields[index] if index < len(self.fields) else default


def parse_records(text: str) -> list[Record]:
    records: list[Record] = []
    for number, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        if raw.lstrip().startswith("#"):
            continue
        parts = split_unescaped(raw, "|")
        tag = unescape(parts[0]).strip()
        fields = [unescape(part) for part in parts[1:]]
        records.append(Record(number, tag, fields))
    return records


def canonical_record(record: Record) -> str:
    """Canonical .slf serialization of one record.

    `ctx` non-goals are stored as a ';'-joined list and are emitted raw;
    every other field is escaped for backslash, pipe and semicolon.
    """
    parts = [record.tag]
    for index, value in enumerate(record.fields):
        if record.tag == "ctx" and index == 1:
            parts.append(value)
        else:
            parts.append(escape_field(value))
    return "|".join(parts)


def spec_hash(records: list[Record]) -> str:
    lines = sorted(canonical_record(r) for r in records if r.tag != "hash")
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def non_goals(record: Record) -> list[str]:
    raw = record.field(1)
    return [item for item in raw.split(";") if item]


# ---------------------------------------------------------------------------
# Filesystem helpers
# ---------------------------------------------------------------------------

def find_repo_root() -> str:
    here = os.getcwd()
    cur = here
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return here
        cur = parent


def repo_relative(path: str) -> str:
    absolute = os.path.abspath(path)
    root = find_repo_root()
    try:
        rel = os.path.relpath(absolute, root)
    except ValueError:  # pragma: no cover - different drives
        rel = absolute
    return rel.replace(os.sep, "/")


def display_path(target: str, path: str) -> str:
    rel = os.path.relpath(path, target)
    return os.path.normpath(os.path.join(target, rel)).replace(os.sep, "/")


def read_text(path: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def read_records(path: str) -> list[Record] | None:
    text = read_text(path)
    if text is None:
        return None
    return parse_records(text)


def load_spec(path: str) -> tuple[Record, list[Record]] | None:
    records = read_records(path)
    if records is None:
        return None
    spec = next((r for r in records if r.tag == "spec"), None)
    if spec is None:
        return None
    return spec, records


def spec_files_under(target: str) -> list[str]:
    specs_dir = os.path.join(target, "specs")
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(specs_dir):
        dirnames.sort()
        for name in sorted(filenames):
            if name.endswith(".slf"):
                found.append(os.path.join(dirpath, name))
    found.sort()
    return found


def plan_files_under(target: str) -> list[str]:
    plans_dir = os.path.join(target, "plans")
    if not os.path.isdir(plans_dir):
        return []
    return sorted(os.path.join(plans_dir, name)
                  for name in os.listdir(plans_dir)
                  if name.endswith(".md"))


def change_files_under(target: str) -> list[str]:
    changes_dir = os.path.join(target, "changes")
    found: list[str] = []
    if not os.path.isdir(changes_dir):
        return found
    for dirpath, dirnames, filenames in os.walk(changes_dir):
        dirnames.sort()
        for name in sorted(filenames):
            if name.endswith(".md"):
                found.append(os.path.join(dirpath, name))
    found.sort()
    return found


def frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    data: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        data[key.strip()] = value
    return data


# ---------------------------------------------------------------------------
# Rendering (shared by `render` and `ctx --format card`)
# ---------------------------------------------------------------------------

def provenance(kind: str, spec: Record, source: str, digest: str) -> str:
    sid = spec.field(0)
    stage = spec.field(2)
    status = spec.field(3)
    if kind == "view":
        return (f"> specd-view sha256:{digest} spec={sid} "
                f"status={stage}/{status} source={source}")
    return (f"# specd-view sha256:{digest} spec={sid} "
            f"status={stage}/{status} source={source}")


def render_document(records: list[Record], source: str, digest: str) -> str:
    by_tag: dict[str, list[Record]] = {}
    for record in records:
        by_tag.setdefault(record.tag, []).append(record)
    spec = by_tag["spec"][0]

    lines: list[str] = [provenance("view", spec, source, digest), "", f"# {spec.field(7)}", ""]
    lines.append(f"> {spec.field(8)}")
    lines.append("")

    src = by_tag.get("src")
    if src:
        record = src[0]
        lines += ["## Source", "", f"> {record.field(1)} ({record.field(0)})", ""]

    ctx = by_tag.get("ctx")
    if ctx:
        record = ctx[0]
        lines += ["## Context", "", record.field(0), ""]
        goals = non_goals(record)
        lines.append("Non-goals: " + (", ".join(goals) if goals else "none"))
        lines.append("")

    goals = by_tag.get("goal", [])
    if goals:
        lines += ["## Acceptance", "",
                  "| Goal | Signal | Scenario | Expected | Maps to |",
                  "|---|---|---|---|---|"]
        for record in goals:
            lines.append(
                f"| `{record.field(0)}` | {record.field(1)} | {record.field(2)} "
                f"| {record.field(3)} | {record.field(4)} |")
        lines.append("")

    reqs = by_tag.get("req", [])
    if reqs:
        lines += ["## Requirements", ""]
        for record in reqs:
            lines += [f"### {record.field(0)}: {record.field(1)}", ""]
            lines.append(f"- **Priority:** {record.field(2)}")
            lines.append(f"- **Source:** {record.field(3)}")
            lines.append(f"- **Given:** {record.field(4)}")
            lines.append(f"- **When:** {record.field(5)}")
            lines.append(f"- **Then:** {record.field(6)}")
            lines.append("")

    asms = by_tag.get("asm", [])
    if asms:
        lines += ["## Assumptions", "",
                  "| # | Assumption | Basis | Risk | Confirmed | Revisit |",
                  "|---|---|---|---|---|---|"]
        for record in asms:
            lines.append(
                f"| {record.field(0)} | {record.field(1)} | {record.field(2)} "
                f"| {record.field(3)} | {record.field(4)} | {record.field(5)} |")
        lines.append("")

    decs = by_tag.get("dec", [])
    if decs:
        lines += ["## Agent Decisions", "",
                  "| # | Question | Chosen | Why | Alternatives | Reversible | Revisit |",
                  "|---|---|---|---|---|---|---|"]
        for record in decs:
            lines.append(
                f"| {record.field(0)} | {record.field(1)} | {record.field(2)} "
                f"| {record.field(3)} | {record.field(4)} | {record.field(5)} "
                f"| {record.field(6)} |")
        lines.append("")

    return "\n".join(lines)


def card_document(records: list[Record], source: str, digest: str) -> str:
    by_tag: dict[str, list[Record]] = {}
    for record in records:
        by_tag.setdefault(record.tag, []).append(record)
    spec = by_tag["spec"][0]
    src = by_tag.get("src")
    lines: list[str] = [provenance("ctx", spec, source, digest), ""]
    lines += [f"# {spec.field(7)}", "", f"> {spec.field(8)}", ""]
    lines.append(f"- stage: {spec.field(2)}")
    lines.append(f"- status: {spec.field(3)}")
    lines.append(f"- owner: {spec.field(5)}")
    if src:
        lines.append(f"- source: {src[0].field(0)}")
    lines.append(f"- goals: {len(by_tag.get('goal', []))}")
    lines.append(f"- requirements: {len(by_tag.get('req', []))}")
    lines.append(f"- assumptions: {len(by_tag.get('asm', []))}")
    lines.append(f"- decisions: {len(by_tag.get('dec', []))}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Command line parsing
# ---------------------------------------------------------------------------

VALUE_FLAGS = {"--req": "req", "--format": "format", "--root": "root",
               "--baseline": "baseline"}
BOOL_FLAGS = {"--check": "check", "--allow-empty": "allow_empty", "--risks": "risks"}


class Options:
    def __init__(self) -> None:
        self.check = False
        self.allow_empty = False
        self.risks = False
        self.req: str | None = None
        self.format: str | None = None
        self.root: str = "."
        self.root_given = False
        self.baseline: str | None = None
        self.positional: list[str] = []


def parse_options(argv: list[str]) -> tuple[Options | None, str | None]:
    opts = Options()
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in BOOL_FLAGS:
            setattr(opts, BOOL_FLAGS[arg], True)
        elif arg in VALUE_FLAGS:
            if i + 1 >= len(argv):
                return None, f"error: argument {arg}: expected one argument"
            value = argv[i + 1]
            setattr(opts, VALUE_FLAGS[arg], value)
            if arg == "--root":
                opts.root_given = True
            i += 1
        elif arg.startswith("--") and "=" in arg:
            name, _, value = arg.partition("=")
            if name in VALUE_FLAGS:
                setattr(opts, VALUE_FLAGS[name], value)
                if name == "--root":
                    opts.root_given = True
            else:
                return None, f"error: unrecognized argument: {name}"
        elif arg.startswith("-") and arg != "-":
            return None, f"error: unrecognized argument: {arg}"
        else:
            opts.positional.append(arg)
        i += 1
    return opts, None


def usage_error(message: str) -> int:
    print(message, file=sys.stderr)
    return 2


def validate_flags(command: str, opts: Options) -> str | None:
    errors: list[str] = []
    if opts.check and command != "render":
        errors.append("--check is only valid with render")
    if opts.allow_empty and command != "check":
        errors.append("--allow-empty is only valid with check")
    if opts.req is not None and command != "ctx":
        errors.append("--req is only valid with ctx")
    if opts.format is not None and command != "ctx":
        errors.append("--format is only valid with ctx")
    if opts.baseline is not None and command != "digest":
        errors.append("--baseline is only valid with digest")
    if opts.risks and command != "digest":
        errors.append("--risks is only valid with digest")
    if opts.root_given and command not in ("check", "digest"):
        errors.append("--root is only valid with check or digest")
    if opts.format is not None and opts.format not in ("slf", "card"):
        errors.append("--format must be one of: slf, card")
    if errors:
        return "\n".join(errors)
    return None


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------

def spec_field_blocks(display: str, records: list[Record]) -> list[str]:
    blocks: list[str] = []
    for record in records:
        if record.tag == "hash":
            continue
        required = REQUIRED_FIELDS.get(record.tag)
        if required is None:
            continue
        for index, name in required:
            value = record.field(index, "")
            if value == "":
                blocks.append(f"{display}:{record.line}: missing `{name}`")
    return blocks


def plan_records(target: str, known: dict[str, str]) -> tuple[list[str], list[str]]:
    blocks: list[str] = []
    warnings: list[str] = []
    for path in plan_files_under(target):
        display = display_path(target, path)
        text = read_text(path)
        if text is None:
            continue
        meta = frontmatter(text)
        spec_id = meta.get("spec", "")
        spec_sha = meta.get("spec_sha", "")
        if spec_id and spec_id not in known:
            blocks.append(f"{display}: unknown spec '{spec_id}'")
            continue
        if spec_id and spec_sha and spec_sha != known[spec_id]:
            warnings.append(
                f"warn: {display}: plan is stale for spec '{spec_id}' "
                f"(spec_sha {spec_sha[:12]}, spec is now sha256:{known[spec_id]})")
    return blocks, warnings


def cmd_check(opts: Options) -> int:
    target = opts.positional[0] if opts.positional else opts.root

    if os.path.isdir(target):
        mode = "dir"
    elif os.path.isfile(target):
        mode = "file"
    else:
        return usage_error(f"error: {target}: not a directory")

    if mode == "dir":
        files = spec_files_under(target)
        plans = plan_files_under(target)
        changes = change_files_under(target)
    else:
        files = [target]
        plans = []
        changes = []

    if not files:
        if opts.allow_empty:
            print("note: no spec found (allowed by --allow-empty)")
            return 0
        specs_dir = os.path.join(target, "specs")
        return usage_error(
            f"error: {target}: no specs found under {specs_dir}; nothing to check")

    blocks: list[str] = []
    warnings: list[str] = []
    seen: dict[str, str] = {}
    hashes: dict[str, str] = {}
    count = 0

    for path in files:
        display = display_path(target, path)
        records = read_records(path)
        if records is None:
            blocks.append(f"{display}: cannot read file")
            continue
        spec = next((r for r in records if r.tag == "spec"), None)
        if spec is None:
            blocks.append(f"{display}: missing `spec` record")
            continue
        spec_id = spec.field(0)
        if spec_id in seen:
            blocks.append(f"{display}: duplicate spec id '{spec_id}'")
            continue
        seen[spec_id] = display
        hashes[spec_id] = spec_hash(records)
        count += 1
        blocks.extend(spec_field_blocks(display, records))

    plan_blocks, plan_warnings = plan_records(target, hashes) if mode == "dir" else ([], [])
    blocks.extend(plan_blocks)
    warnings.extend(plan_warnings)

    for block in blocks:
        print(f"block: {block}", file=sys.stderr)
    for warning in warnings:
        print(warning, file=sys.stderr)

    if mode == "dir":
        print(f"checked {count} spec(s), {len(plans)} plan(s), "
              f"{len(changes)} change(s): {len(blocks)} block(s), "
              f"{len(warnings)} warning(s)")
    else:
        print(f"checked {count} spec(s): {len(blocks)} block(s), "
              f"{len(warnings)} warning(s)")
    return 1 if blocks else 0


# ---------------------------------------------------------------------------
# hash
# ---------------------------------------------------------------------------

def cmd_hash(opts: Options) -> int:
    if len(opts.positional) != 1:
        return usage_error("error: hash requires exactly one FILE")
    path = opts.positional[0]
    records = read_records(path)
    if records is None:
        return usage_error(f"error: {path}: not a file")
    print(spec_hash(records))
    return 0


# ---------------------------------------------------------------------------
# ctx
# ---------------------------------------------------------------------------

def cmd_ctx(opts: Options) -> int:
    if len(opts.positional) != 1:
        return usage_error("error: ctx requires exactly one FILE")
    path = opts.positional[0]
    records = read_records(path)
    if records is None:
        return usage_error(f"error: {path}: not a file")
    spec = next((r for r in records if r.tag == "spec"), None)
    if spec is None:
        return usage_error(f"error: {path}: missing `spec` record")

    digest = spec_hash(records)
    source = repo_relative(path)

    if opts.format == "card":
        sys.stdout.write(card_document(records, source, digest))
        return 0

    print(provenance("ctx", spec, source, digest))
    selected: list[Record] = [spec]
    ctx = next((r for r in records if r.tag == "ctx"), None)
    if ctx is not None:
        selected.append(ctx)
    if opts.req:
        reqs = [r for r in records
                if r.tag == "req" and r.field(0) == opts.req]
        goals = [r for r in records
                 if r.tag == "goal" and r.field(4) == opts.req]
        selected.extend(reqs)
        selected.extend(goals)
    else:
        for tag in CTX_TAGS[2:]:
            selected.extend(r for r in records if r.tag == tag)
    for record in selected:
        print(canonical_record(record))
    return 0


# ---------------------------------------------------------------------------
# render
# ---------------------------------------------------------------------------

def cmd_render(opts: Options) -> int:
    if len(opts.positional) != 1:
        return usage_error("error: render requires exactly one FILE")
    path = opts.positional[0]

    if not opts.check:
        loaded = load_spec(path)
        if loaded is None:
            return usage_error(f"error: {path}: not a spec file")
        spec, records = loaded
        digest = spec_hash(records)
        sys.stdout.write(render_document(records, repo_relative(path), digest))
        return 0

    text = read_text(path)
    if text is None:
        return usage_error(f"error: {path}: not a file")
    first, sep, body = text.partition("\n")
    match = MARKER_RE.match(first)
    if not match:
        return usage_error(f"unusable: {path}: missing {MARKER_PREFIX} marker")
    recorded, spec_id, status, source = match.groups()

    loaded = load_spec(source)
    if loaded is None:
        return usage_error(f"error: {path}: source {source} is not a spec file")
    spec, records = loaded
    digest = spec_hash(records)

    if recorded != digest:
        print(f"stale: {path}: view records sha256:{recorded}, "
              f"but {source} is now sha256:{digest}", file=sys.stderr)
        return 1

    fresh = render_document(records, source, digest)
    fresh_body = fresh.partition("\n")[2]
    if fresh_body != body:
        print(f"block: {path}: view body does not match a fresh render of {source}",
              file=sys.stderr)
        return 1

    print(f"ok: {path}: matches {source} sha256:{digest}")
    return 0


# ---------------------------------------------------------------------------
# index
# ---------------------------------------------------------------------------

def cmd_index(opts: Options) -> int:
    if len(opts.positional) != 1:
        return usage_error("error: index requires exactly one DIR")
    target = opts.positional[0]
    if not os.path.isdir(target):
        return usage_error(f"error: {target}: not a directory")

    rows: list[dict] = []
    for path in spec_files_under(target):
        loaded = load_spec(path)
        if loaded is None:
            continue
        spec, records = loaded
        digest = spec_hash(records)
        reqs = sum(1 for r in records if r.tag == "req")
        rows.append({
            "hash": digest[:12],
            "id": spec.field(0),
            "open_conflicts": 0,
            "owner": spec.field(5),
            "reqs": reqs,
            "stage": spec.field(2),
            "status": spec.field(3),
        })
    rows.sort(key=lambda row: row["id"])

    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(json.dumps({"generated_at": generated_at, "spec_count": len(rows)},
                     sort_keys=True, ensure_ascii=False))
    for row in rows:
        print(json.dumps(row, sort_keys=True, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------------
# digest
# ---------------------------------------------------------------------------

def digest_lines(target: str) -> tuple[list[str], int]:
    if os.path.isdir(target):
        files = spec_files_under(target)
    elif os.path.isfile(target):
        files = [target]
    else:
        return None, 0  # type: ignore[return-value]
    lines: list[str] = []
    specs = 0
    for path in files:
        loaded = load_spec(path)
        if loaded is None:
            continue
        spec, records = loaded
        specs += 1
        spec_id = spec.field(0)
        for record in records:
            if record.tag == "hash":
                continue
            lines.append(f"{spec_id}\t{canonical_record(record)}")
    lines.sort()
    return lines, specs


def cmd_digest(opts: Options) -> int:
    target = opts.positional[0] if opts.positional else opts.root
    lines, specs = digest_lines(target)
    if lines is None:
        return usage_error(f"error: {target}: not a directory")

    if opts.risks:
        return digest_risks(target)

    if opts.baseline is not None:
        text = read_text(opts.baseline)
        if text is None:
            return usage_error(f"error: {opts.baseline}: not a file")
        base_lines = text.splitlines()
        if not base_lines or not base_lines[0].startswith("digest/2 "):
            return usage_error(
                f"error: {opts.baseline}: not a digest/2 manifest")
        base_body = base_lines[1:]
        if sorted(base_body) == sorted(lines):
            print(f"unchanged: {specs} spec(s) match {opts.baseline}")
            return 0
        removed = [line for line in base_body if line not in set(lines)]
        added = [line for line in lines if line not in set(base_body)]
        for line in removed:
            print(f"- {line}")
        for line in added:
            print(f"+ {line}")
        return 1

    digest = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    print(f"digest/2 sha256:{digest} specs:{specs}")
    sys.stdout.write("\n".join(lines) + ("\n" if lines else ""))
    return 0


def digest_risks(target: str) -> int:
    if os.path.isdir(target):
        files = spec_files_under(target)
    elif os.path.isfile(target):
        files = [target]
    else:
        return usage_error(f"error: {target}: not a directory")

    high: list[str] = []
    agent: list[str] = []
    for path in files:
        loaded = load_spec(path)
        if loaded is None:
            continue
        spec, records = loaded
        spec_id = spec.field(0)
        for record in records:
            if record.tag != "asm":
                continue
            risk = record.field(3)
            confirmed = record.field(4)
            if risk == "high":
                bucket = high
            elif confirmed.startswith("agent"):
                bucket = agent
            else:
                continue
            word = confirmed.split(" ")[0].split("(")[0] or confirmed
            bucket.append(
                f"{risk}  asm {record.field(0)}  {record.field(1)}  "
                f"({word}, reopen: {record.field(5)})  [{spec_id}]")

    if not high and not agent:
        print("none: no risky assumptions")
        return 0
    for line in high + agent:
        print(line)
    return 0


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

COMMANDS = {
    "check": cmd_check,
    "hash": cmd_hash,
    "ctx": cmd_ctx,
    "render": cmd_render,
    "index": cmd_index,
    "digest": cmd_digest,
}


def main(argv: list[str]) -> int:
    if not argv:
        print("error: a command is required", file=sys.stderr)
        return 2
    command = argv[0]
    handler = COMMANDS.get(command)
    if handler is None:
        print(f"error: unknown command: {command}", file=sys.stderr)
        return 2
    opts, error = parse_options(argv[1:])
    if opts is None:
        return usage_error(error or "error: bad arguments")
    error = validate_flags(command, opts)
    if error is not None:
        return usage_error(error)
    return handler(opts)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
