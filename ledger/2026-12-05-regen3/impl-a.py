#!/usr/bin/env python3
r"""specd@1 clone: canonical spec records, views, digests, and index.

Subcommands: check, hash, ctx, render, index, digest.

The on-disk SLF format is line oriented: each line is `type|field|field...`.
The canonical form of a record escapes `;` and `\` inside scalar fields; list
fields (ctx non-goals, goal maps, dec alternatives, conf options) are split on
unescaped `;` and re-joined with `;`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

# --------------------------------------------------------------------------
# Record schema
# --------------------------------------------------------------------------

# name -> (fields[(name, kind)], required[list of names])
# kind is "s" (scalar) or "list" (semicolon separated).
FIELD_SPECS: dict[str, list[tuple[str, str]]] = {
    "schema": [("schema", "s")],
    "spec": [
        ("id", "s"), ("kind", "s"), ("stage", "s"), ("status", "s"),
        ("change", "s"), ("owner", "s"), ("updated", "s"), ("title", "s"),
        ("summary", "s"),
    ],
    "src": [("date", "s"), ("text", "s")],
    "ctx": [("text", "s"), ("non_goals", "list")],
    "goal": [
        ("id", "s"), ("signal", "s"), ("scenario", "s"), ("expect", "s"),
        ("maps", "list"),
    ],
    "req": [
        ("id", "s"), ("title", "s"), ("p", "s"), ("s", "s"), ("g", "s"),
        ("w", "s"), ("th", "s"), ("notes", "s"),
    ],
    "asm": [
        ("id", "s"), ("text", "s"), ("basis", "s"), ("risk", "s"),
        ("conf", "s"), ("revisit", "s"),
    ],
    "dec": [
        ("id", "s"), ("q", "s"), ("chosen", "s"), ("why", "s"),
        ("alt", "list"), ("rev", "s"), ("revisit", "s"),
    ],
    "conf": [
        ("id", "s"), ("other", "s"), ("conflict", "s"), ("options", "list"),
        ("resolution", "s"),
    ],
    "link": [("rel", "s"), ("target", "s")],
    "val": [
        ("at", "s"), ("result", "s"), ("checklist", "s"), ("items", "s"),
        ("notes", "s"),
    ],
    "hash": [("value", "s")],
}

# Fields that must be non-empty for a record to be valid.
REQUIRED: dict[str, list[str]] = {
    "schema": ["schema"],
    "spec": ["id", "kind", "stage", "status", "owner", "updated", "title", "summary"],
    "src": ["date", "text"],
    "ctx": ["text"],
    "goal": ["id", "signal", "scenario", "expect", "maps"],
    "req": ["id", "title", "p", "s", "g", "w", "th"],
    "asm": ["id", "text", "basis", "risk", "conf", "revisit"],
    "dec": ["id", "q", "chosen", "why", "rev", "revisit"],
    "conf": ["id", "other", "conflict", "resolution"],
    "link": ["rel", "target"],
    "val": ["at", "result", "checklist"],
}

# Records that carry an identity used for baseline matching.
ID_TYPES = {"spec", "goal", "req", "asm", "dec", "conf", "link"}

# Friendly field labels used by digest --baseline.
FIELD_LABELS = {
    "p": "priority",
    "s": "source",
    "g": "given",
    "w": "when",
    "th": "then",
    "q": "question",
    "alt": "alternatives",
    "rev": "reversible",
    "non_goals": "non-goals",
    "title": "title",
}

# Order in which ctx emits record types.
CTX_ORDER = ["spec", "ctx", "goal", "req", "asm", "dec", "conf", "link"]


# --------------------------------------------------------------------------
# SLF parsing / canonicalisation
# --------------------------------------------------------------------------

def unescape(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text) and text[i + 1] in ";\\":
            out.append(text[i + 1])
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;")


def split_list(text: str) -> list[str]:
    """Split a list field on unescaped semicolons, unescaping each item."""
    if text == "":
        return []
    items: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            cur.append(text[i])
            cur.append(text[i + 1])
            i += 2
            continue
        if ch == ";":
            items.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    items.append("".join(cur))
    return [unescape(item) for item in items]


class Record:
    __slots__ = ("type", "fields", "lineno")

    def __init__(self, rtype: str, fields: list[str], lineno: int):
        self.type = rtype
        self.fields = fields
        self.lineno = lineno

    def spec_kind(self, index: int) -> str:
        spec = FIELD_SPECS.get(self.type)
        if spec is None or index >= len(spec):
            return "s"
        return spec[index][1]

    def raw(self, index: int) -> str:
        if index < len(self.fields):
            return self.fields[index]
        return ""

    def get(self, name: str, default: str = "") -> str:
        spec = FIELD_SPECS.get(self.type)
        if spec is None:
            return default
        for index, (field_name, kind) in enumerate(spec):
            if field_name == name:
                if kind == "list":
                    return ";".join(self.list(name))
                return unescape(self.raw(index))
        return default

    def list(self, name: str) -> list[str]:
        spec = FIELD_SPECS.get(self.type)
        if spec is None:
            return []
        for index, (field_name, kind) in enumerate(spec):
            if field_name == name:
                if kind != "list":
                    value = unescape(self.raw(index))
                    return [value] if value else []
                return split_list(self.raw(index))
        return []

    def canonical(self) -> str:
        parts = [self.type]
        for index, raw in enumerate(self.fields):
            if self.spec_kind(index) == "list":
                parts.append(";".join(escape(item) for item in split_list(raw)))
            else:
                parts.append(escape(unescape(raw)))
        return "|".join(parts)

    def ident(self) -> str:
        if self.type in ID_TYPES:
            return unescape(self.raw(0))
        return ""


def parse_records(text: str) -> list[Record]:
    records: list[Record] = []
    for lineno, line in enumerate(text.split("\n"), 1):
        if line == "":
            continue
        if line.endswith("\r"):
            line = line[:-1]
        if line.lstrip().startswith("#"):
            continue
        parts = line.split("|")
        records.append(Record(parts[0], parts[1:], lineno))
    return records


class Spec:
    def __init__(self, path: str, text: str):
        self.path = path
        self.text = text
        self.records = parse_records(text)
        self.by_type: dict[str, list[Record]] = {}
        for record in self.records:
            self.by_type.setdefault(record.type, []).append(record)

    def first(self, rtype: str) -> Record | None:
        found = self.by_type.get(rtype)
        return found[0] if found else None

    def canonical_records(self) -> list[str]:
        return [r.canonical() for r in self.records if r.type != "hash"]

    def canonical_hash(self) -> str:
        body = "\n".join(sorted(self.canonical_records()))
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def spec_id(self) -> str:
        record = self.first("spec")
        return record.get("id") if record else ""

    def stage(self) -> str:
        record = self.first("spec")
        return record.get("stage") if record else ""

    def status(self) -> str:
        record = self.first("spec")
        return record.get("status") if record else ""


# --------------------------------------------------------------------------
# Paths and display
# --------------------------------------------------------------------------

def find_repo_root(path: Path, explicit: str | None) -> Path:
    if explicit is not None:
        return Path(explicit).resolve()
    resolved = path.resolve()
    for candidate in [resolved.parent, *resolved.parents]:
        if (candidate / ".git").exists():
            return candidate
    return Path.cwd().resolve()


def repo_relative(path: Path, explicit_root: str | None = None) -> str:
    root = find_repo_root(path, explicit_root)
    try:
        rel = os.path.relpath(path.resolve(), root)
    except ValueError:  # different drive, unlikely
        rel = str(path)
    return rel.replace(os.sep, "/")


def display_join(target: str, child: str) -> str:
    if target.endswith("/"):
        return target + child
    return target + "/" + child


def read_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# Spec discovery
# --------------------------------------------------------------------------

def spec_files_for(target: str) -> list[Path] | None:
    """Return spec files under target, or None when target is neither file nor dir."""
    path = Path(target)
    if path.is_file():
        return [path]
    if not path.is_dir():
        return None
    specs_dir = path / "specs"
    if not specs_dir.is_dir():
        return []
    return sorted(p for p in specs_dir.rglob("*.slf") if p.is_file())


def plan_files_for(target: Path) -> list[Path]:
    plans = target / "plans"
    if not plans.is_dir():
        return []
    return sorted(p for p in plans.glob("*.md") if p.is_file())


def change_files_for(target: Path) -> list[Path]:
    changes = target / "changes"
    if not changes.is_dir():
        return []
    return sorted(p for p in changes.rglob("*.md") if p.is_file())


def load_specs(paths: list[Path]) -> list[Spec]:
    """Load specs in order, dropping files without a spec record and duplicate ids."""
    specs: list[Spec] = []
    seen: set[str] = set()
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        spec = Spec(str(path), text)
        if spec.first("spec") is None:
            continue
        spec_id = spec.spec_id()
        if spec_id in seen:
            continue
        seen.add(spec_id)
        specs.append(spec)
    return specs


# --------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------

def validate_spec(spec: Spec) -> list[tuple[int | None, str]]:
    problems: list[tuple[int | None, str]] = []
    if spec.first("schema") is None:
        problems.append((None, "missing `schema` record"))
    if spec.first("spec") is None:
        problems.append((None, "missing `spec` record"))
    for record in spec.records:
        required = REQUIRED.get(record.type)
        if required is None:
            continue
        schema = FIELD_SPECS[record.type]
        for index, (field_name, kind) in enumerate(schema):
            if field_name not in required:
                continue
            if kind == "list":
                if not record.list(field_name):
                    problems.append((record.lineno, f"missing `{field_name}`"))
            else:
                if unescape(record.raw(index)).strip() == "":
                    problems.append((record.lineno, f"missing `{field_name}`"))
    return problems


def cmd_check(args: list[str]) -> int:
    options = {"root": None, "allow_empty": False}
    target = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--allow-empty":
            options["allow_empty"] = True
            i += 1
        elif arg == "--root":
            if i + 1 >= len(args):
                return usage_error("--root requires a value")
            options["root"] = args[i + 1]
            i += 2
        elif arg.startswith("--root="):
            options["root"] = arg.partition("=")[2]
            i += 1
        elif arg.startswith("-") and arg != "-":
            return usage_error(f"unrecognized argument: {arg}")
        else:
            if target is not None:
                return usage_error(f"unexpected argument: {arg}")
            target = arg
            i += 1
    if target is None:
        return usage_error("missing path")

    root_opt = options["root"]
    path = Path(target)
    is_dir = path.is_dir()
    files = spec_files_for(target)
    if files is None:
        return usage_error(f"{target}: not a directory")

    if is_dir and not files:
        if options["allow_empty"]:
            print("note: no spec found (allowed by --allow-empty)")
            return 0
        specs_display = display_join(target, "specs")
        print(
            f"error: {target}: no specs found under {specs_display}; nothing to check",
            file=sys.stderr,
        )
        return 2

    blocks: list[str] = []
    counted: list[Spec] = []
    seen: set[str] = set()
    for file_path in files:
        try:
            text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            blocks.append(f"block: {file_path}: {exc}")
            continue
        spec = Spec(str(file_path), text)
        if is_dir:
            child = os.path.relpath(str(file_path), str(path)).replace(os.sep, "/")
            display = display_join(target, child)
        else:
            display = target
        if root_opt is not None:
            display = repo_relative(file_path, root_opt)
        spec_record = spec.first("spec")
        duplicate = False
        if spec_record is not None:
            spec_id = spec_record.get("id")
            if spec_id in seen:
                duplicate = True
                blocks.append(f"block: {display}: duplicate spec id '{spec_id}'")
            else:
                seen.add(spec_id)
        for lineno, message in validate_spec(spec):
            if duplicate and message.startswith("missing `spec`"):
                continue
            if lineno is None:
                blocks.append(f"block: {display}: {message}")
            else:
                blocks.append(f"block: {display}:{lineno}: {message}")
        if not duplicate and spec_record is not None:
            counted.append(spec)

    for line in blocks:
        print(line, file=sys.stderr)

    warnings = 0
    if is_dir:
        plans = plan_files_for(path)
        changes = change_files_for(path)
        summary = (
            f"checked {len(counted)} spec(s), {len(plans)} plan(s), "
            f"{len(changes)} change(s): {len(blocks)} block(s), {warnings} warning(s)"
        )
    else:
        summary = f"checked {len(counted)} spec(s): {len(blocks)} block(s), {warnings} warning(s)"
    print(summary)
    return 1 if blocks else 0


# --------------------------------------------------------------------------
# hash
# --------------------------------------------------------------------------

def cmd_hash(args: list[str]) -> int:
    if len(args) != 1 or args[0].startswith("-"):
        return usage_error("hash takes exactly one FILE")
    path = args[0]
    try:
        spec = Spec(path, read_text(path))
    except OSError as exc:
        return usage_error(f"{path}: {exc}")
    print(spec.canonical_hash())
    return 0


# --------------------------------------------------------------------------
# ctx
# --------------------------------------------------------------------------

def provenance(spec: Spec, source: str, card: bool) -> str:
    digest = spec.canonical_hash()
    common = (
        f"spec={spec.spec_id()} status={spec.stage()}/{spec.status()} source={source}"
    )
    if card:
        return f"specd-view sha:{digest[:12]} {common} sha256:{digest}"
    return f"# specd-view sha256:{digest} {common}"


def select_records(spec: Spec, req: str | None) -> list[Record]:
    selected: list[Record] = []
    for rtype in CTX_ORDER:
        records = spec.by_type.get(rtype, [])
        if req is None:
            selected.extend(records)
            continue
        if rtype == "req":
            selected.extend(r for r in records if r.get("id") == req)
        elif rtype == "goal":
            selected.extend(r for r in records if req in r.list("maps"))
        elif rtype in ("spec", "ctx"):
            selected.extend(records)
    if req is not None:
        # --req prints the matching requirement before its goals; reorder that pair.
        head = [r for r in selected if r.type in ("spec", "ctx")]
        reqs = [r for r in selected if r.type == "req"]
        goals = [r for r in selected if r.type == "goal"]
        return head + reqs + goals
    return selected


def card_line(record: Record) -> str:
    rtype = record.type
    if rtype == "spec":
        return (
            f"spec {record.get('id')} | {record.get('stage')} | "
            f"{record.get('status')} | {record.get('owner')} | "
            f"{record.get('summary')}"
        )
    if rtype == "ctx":
        line = f"ctx | {record.get('text')}"
        non_goals = record.list("non_goals")
        if non_goals:
            line += " | non-goals: " + "; ".join(non_goals)
        return line
    if rtype == "goal":
        return (
            f"goal {record.get('id')} | {record.get('signal')} | "
            f"{record.get('scenario')} | {record.get('expect')} | "
            f"{','.join(record.list('maps'))}"
        )
    if rtype == "req":
        return (
            f"req {record.get('id')} | {record.get('p')} | {record.get('s')} | "
            f"G:{record.get('g')} | W:{record.get('w')} | T:{record.get('th')}"
        )
    if rtype == "asm":
        return (
            f"asm {record.get('id')} | {record.get('risk')} | "
            f"{record.get('conf')} | {record.get('text')}"
        )
    if rtype == "dec":
        return (
            f"dec {record.get('id')} | q:{record.get('q')} | "
            f"chose:{record.get('chosen')} | why:{record.get('why')} | "
            f"alt:{'; '.join(record.list('alt'))} | rev:{record.get('rev')} | "
            f"revisit:{record.get('revisit')}"
        )
    if rtype == "conf":
        return (
            f"conf {record.get('id')} | other:{record.get('other')} | "
            f"{record.get('conflict')} | "
            f"options:{'; '.join(record.list('options'))} | "
            f"resolution:{record.get('resolution')}"
        )
    if rtype == "link":
        return f"link {record.get('rel')} -> {record.get('target')}"
    return record.canonical()


def cmd_ctx(args: list[str]) -> int:
    options = {"req": None, "format": "slf", "root": None}
    target = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--req":
            if i + 1 >= len(args):
                return usage_error("--req requires a value")
            options["req"] = args[i + 1]
            i += 2
        elif arg.startswith("--req="):
            options["req"] = arg.partition("=")[2]
            i += 1
        elif arg == "--format":
            if i + 1 >= len(args):
                return usage_error("--format requires a value")
            options["format"] = args[i + 1]
            i += 2
        elif arg.startswith("--format="):
            options["format"] = arg.partition("=")[2]
            i += 1
        elif arg == "--root":
            if i + 1 >= len(args):
                return usage_error("--root requires a value")
            options["root"] = args[i + 1]
            i += 2
        elif arg.startswith("--root="):
            options["root"] = arg.partition("=")[2]
            i += 1
        elif arg.startswith("-") and arg != "-":
            return usage_error(f"unrecognized argument: {arg}")
        else:
            if target is not None:
                return usage_error(f"unexpected argument: {arg}")
            target = arg
            i += 1
    if target is None:
        return usage_error("missing FILE")
    if options["format"] not in ("slf", "card"):
        return usage_error("--format must be slf or card")
    try:
        spec = Spec(target, read_text(target))
    except OSError as exc:
        return usage_error(f"{target}: {exc}")
    if spec.first("spec") is None:
        return usage_error(f"{target}: missing `spec` record")

    source = repo_relative(Path(target), options["root"])
    selected = select_records(spec, options["req"])
    card = options["format"] == "card"
    lines = [provenance(spec, source, card)]
    for record in selected:
        lines.append(card_line(record) if card else record.canonical())
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------

def render_text(spec: Spec, source: str) -> str:
    slf_provenance = provenance(spec, source, False)
    lines = ["> " + slf_provenance[len("# "):], ""]
    spec_record = spec.first("spec")
    title = spec_record.get("title") if spec_record else ""
    summary = spec_record.get("summary") if spec_record else ""
    lines.append(f"# {title}")
    lines.append("")
    if summary:
        lines.append(f"> {summary}")
        lines.append("")

    src_record = spec.first("src")
    if src_record is not None:
        lines.append("## Source")
        lines.append("")
        lines.append(f"> {src_record.get('text')} ({src_record.get('date')})")
        lines.append("")

    ctx_record = spec.first("ctx")
    if ctx_record is not None:
        lines.append("## Context")
        lines.append("")
        lines.append(ctx_record.get("text"))
        lines.append("")
        non_goals = ctx_record.list("non_goals")
        if non_goals:
            lines.append("Non-goals: " + ", ".join(non_goals))
            lines.append("")

    goals = spec.by_type.get("goal", [])
    if goals:
        lines.append("## Acceptance")
        lines.append("")
        lines.append("| Goal | Signal | Scenario | Expected | Maps to |")
        lines.append("|---|---|---|---|---|")
        for goal in goals:
            lines.append(
                f"| `{goal.get('id')}` | {goal.get('signal')} | "
                f"{goal.get('scenario')} | {goal.get('expect')} | "
                f"{', '.join(goal.list('maps'))} |"
            )
        lines.append("")

    reqs = spec.by_type.get("req", [])
    if reqs:
        lines.append("## Requirements")
        lines.append("")
        for req in reqs:
            lines.append(f"### {req.get('id')}: {req.get('title')}")
            lines.append("")
            lines.append(f"- **Priority:** {req.get('p')}")
            lines.append(f"- **Source:** {req.get('s')}")
            lines.append(f"- **Given:** {req.get('g')}")
            lines.append(f"- **When:** {req.get('w')}")
            lines.append(f"- **Then:** {req.get('th')}")
            lines.append("")

    asms = spec.by_type.get("asm", [])
    if asms:
        lines.append("## Assumptions")
        lines.append("")
        lines.append("| # | Assumption | Basis | Risk | Confirmed | Revisit |")
        lines.append("|---|---|---|---|---|---|")
        for asm in asms:
            lines.append(
                f"| {asm.get('id')} | {asm.get('text')} | {asm.get('basis')} | "
                f"{asm.get('risk')} | {asm.get('conf')} | {asm.get('revisit')} |"
            )
        lines.append("")

    decs = spec.by_type.get("dec", [])
    if decs:
        lines.append("## Agent Decisions")
        lines.append("")
        lines.append("| # | Question | Chosen | Why | Alternatives | Reversible | Revisit |")
        lines.append("|---|---|---|---|---|---|---|")
        for dec in decs:
            lines.append(
                f"| {dec.get('id')} | {dec.get('q')} | {dec.get('chosen')} | "
                f"{dec.get('why')} | {'; '.join(dec.list('alt'))} | "
                f"{dec.get('rev')} | {dec.get('revisit')} |"
            )
        lines.append("")

    # A trailing empty string already yields the final newline.
    return "\n".join(lines)


MARKER_RE = re.compile(
    r"^> specd-view sha256:([0-9a-fA-F]{64}) spec=(\S+) status=(\S+) source=(.+)$"
)


def cmd_render(args: list[str]) -> int:
    check = False
    target = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--check":
            check = True
            i += 1
        elif arg.startswith("-") and arg != "-":
            return usage_error(f"unrecognized argument: {arg}")
        else:
            if target is not None:
                return usage_error(f"unexpected argument: {arg}")
            target = arg
            i += 1
    if target is None:
        return usage_error("missing FILE")

    if not check:
        try:
            spec = Spec(target, read_text(target))
        except OSError as exc:
            return usage_error(f"{target}: {exc}")
        if spec.first("spec") is None:
            return usage_error(f"{target}: missing `spec` record")
        source = repo_relative(Path(target))
        sys.stdout.write(render_text(spec, source))
        return 0

    # render --check
    try:
        view_text = read_text(target)
    except OSError as exc:
        print(f"error: {target}: {exc}", file=sys.stderr)
        return 2
    first_line = view_text.split("\n", 1)[0]
    match = MARKER_RE.match(first_line)
    if not match:
        print(
            f"error: {target}: first line is not a specd-view provenance marker",
            file=sys.stderr,
        )
        return 2
    expected_hash = match.group(1).lower()
    source_raw = match.group(4)
    source_path = Path(source_raw)
    if not source_path.exists():
        print(f"error: {target}: marker source {source_raw} not found", file=sys.stderr)
        return 2
    try:
        spec = Spec(source_raw, read_text(source_raw))
    except OSError as exc:
        print(f"error: {target}: {exc}", file=sys.stderr)
        return 2
    actual_hash = spec.canonical_hash()
    if expected_hash != actual_hash:
        print(
            f"stale: {target}: view records sha256:{expected_hash}, "
            f"but {source_raw} is now sha256:{actual_hash}",
            file=sys.stderr,
        )
        return 1
    fresh = render_text(spec, repo_relative(source_path))
    _, _, view_body = view_text.partition("\n")
    _, _, fresh_body = fresh.partition("\n")
    if view_body != fresh_body:
        print(
            f"block: {target}: view body does not match a fresh render of {source_raw}",
            file=sys.stderr,
        )
        return 1
    print(f"ok: {target}: matches {source_raw} sha256:{actual_hash}")
    return 0


# --------------------------------------------------------------------------
# index
# --------------------------------------------------------------------------

def cmd_index(args: list[str]) -> int:
    if len(args) != 1 or args[0].startswith("-"):
        return usage_error("index takes exactly one DIR")
    target = args[0]
    if not Path(target).is_dir():
        return usage_error(f"{target}: not a directory")
    files = spec_files_for(target) or []
    specs = load_specs(files)
    specs.sort(key=lambda s: s.spec_id())
    header = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "spec_count": len(specs),
    }
    print(json.dumps(header))
    for spec in specs:
        conflicts = spec.by_type.get("conf", [])
        open_conflicts = sum(1 for conf in conflicts if conf.get("resolution") == "")
        row = {
            "hash": spec.canonical_hash()[:12],
            "id": spec.spec_id(),
            "open_conflicts": open_conflicts,
            "owner": (spec.first("spec").get("owner") if spec.first("spec") else ""),
            "reqs": len(spec.by_type.get("req", [])),
            "stage": spec.stage(),
            "status": spec.status(),
        }
        print(json.dumps(row, sort_keys=True))
    return 0


# --------------------------------------------------------------------------
# digest
# --------------------------------------------------------------------------

def digest_entries(specs: list[Spec]) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for spec in specs:
        spec_id = spec.spec_id()
        for line in spec.canonical_records():
            entries.append((spec_id, line))
    entries.sort()
    return entries


def aggregate_hash(entries: list[tuple[str, str]]) -> str:
    body = "\n".join(f"{spec_id}\t{line}" for spec_id, line in entries)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def parse_baseline(text: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for line in text.split("\n")[1:]:
        if not line:
            continue
        spec_id, sep, record = line.partition("\t")
        if not sep:
            continue
        entries.append((spec_id, record))
    return entries


def field_values(record_line: str) -> tuple[str, list[str]]:
    parts = record_line.split("|")
    rtype = parts[0]
    spec = FIELD_SPECS.get(rtype, [])
    values: list[str] = []
    for index, raw in enumerate(parts[1:]):
        kind = spec[index][1] if index < len(spec) else "s"
        if kind == "list":
            values.append(";".join(split_list(raw)))
        else:
            values.append(unescape(raw))
    return rtype, values


def record_ident(record_line: str) -> str:
    rtype = record_line.split("|", 1)[0]
    if rtype in ID_TYPES:
        parts = record_line.split("|")
        return unescape(parts[1]) if len(parts) > 1 else ""
    return ""


def record_summary(record_line: str) -> str:
    rtype, values = field_values(record_line)
    spec = FIELD_SPECS.get(rtype, [])
    names = [name for name, _ in spec]
    preferences = {
        "spec": ["title", "summary"],
        "req": ["title"],
        "goal": ["signal"],
        "asm": ["text"],
        "dec": ["q"],
        "conf": ["conflict"],
        "link": ["target"],
        "ctx": ["text"],
        "src": ["text"],
        "schema": ["schema"],
        "val": ["result"],
    }
    for name in preferences.get(rtype, []):
        if name in names:
            index = names.index(name)
            if index < len(values) and values[index]:
                return values[index]
    return ""


def group_entries(entries: list[tuple[str, str]]) -> dict[str, dict[tuple[str, str], str]]:
    grouped: dict[str, dict[tuple[str, str], str]] = {}
    for spec_id, record in entries:
        rtype = record.split("|", 1)[0]
        key = (rtype, record_ident(record))
        grouped.setdefault(spec_id, {})[key] = record
    return grouped


def diff_entries(
    baseline: list[tuple[str, str]], current: list[tuple[str, str]], baseline_path: str
) -> tuple[bool, list[str]]:
    if sorted(baseline) == sorted(current):
        count = len({spec_id for spec_id, _ in current})
        return True, [f"unchanged: {count} spec(s) match {baseline_path}"]

    before = group_entries(baseline)
    after = group_entries(current)
    lines: list[str] = []
    all_specs = sorted(set(before) | set(after))
    for spec_id in all_specs:
        old = before.get(spec_id)
        new = after.get(spec_id)
        if old is None and new is not None:
            lines.append(f"+ spec {spec_id} (new file)")
            continue
        if new is None and old is not None:
            lines.append(f"- spec {spec_id} (deleted)")
            continue
        assert old is not None and new is not None
        for key in sorted(set(old) | set(new)):
            rtype, ident = key
            old_line = old.get(key)
            new_line = new.get(key)
            if old_line is None and new_line is not None:
                lines.append(f"+ {rtype} {ident}  {record_summary(new_line)}")
                continue
            if new_line is None and old_line is not None:
                lines.append(f"- {rtype} {ident}  {record_summary(old_line)}")
                continue
            if old_line == new_line:
                continue
            if rtype == "val":
                lines.append(f"~ val (revalidated)  [{spec_id}]")
                continue
            _, old_values = field_values(old_line)
            _, new_values = field_values(new_line)
            names = [name for name, _ in FIELD_SPECS.get(rtype, [])]
            for index in range(max(len(old_values), len(new_values))):
                old_value = old_values[index] if index < len(old_values) else ""
                new_value = new_values[index] if index < len(new_values) else ""
                if old_value == new_value:
                    continue
                field = names[index] if index < len(names) else f"field{index}"
                label = FIELD_LABELS.get(field, field)
                lines.append(
                    f'~ {rtype} {ident}  {label}: "{old_value}" -> "{new_value}"'
                )
    return False, lines


def risk_lines(specs: list[Spec]) -> list[str]:
    high: list[str] = []
    agent: list[str] = []
    for spec in specs:
        spec_id = spec.spec_id()
        for asm in spec.by_type.get("asm", []):
            risk = asm.get("risk")
            conf = asm.get("conf")
            is_high = risk.strip().lower() == "high"
            is_agent = "agent" in conf.lower()
            if not is_high and not is_agent:
                continue
            kind = conf.split("(", 1)[0].strip() or conf.strip()
            line = (
                f"{risk:<5} asm {asm.get('id')}  {asm.get('text')}  "
                f"({kind}, reopen: {asm.get('revisit')})  [{spec_id}]"
            )
            if is_high:
                high.append(line)
            else:
                agent.append(line)
    if not high and not agent:
        return ["no risky assumptions found"]
    return high + agent


def cmd_digest(args: list[str]) -> int:
    options = {"root": None, "baseline": None, "risks": False}
    target = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--risks":
            options["risks"] = True
            i += 1
        elif arg == "--baseline":
            if i + 1 >= len(args):
                return usage_error("--baseline requires a value")
            options["baseline"] = args[i + 1]
            i += 2
        elif arg.startswith("--baseline="):
            options["baseline"] = arg.partition("=")[2]
            i += 1
        elif arg == "--root":
            if i + 1 >= len(args):
                return usage_error("--root requires a value")
            options["root"] = args[i + 1]
            i += 2
        elif arg.startswith("--root="):
            options["root"] = arg.partition("=")[2]
            i += 1
        elif arg.startswith("-") and arg != "-":
            return usage_error(f"unrecognized argument: {arg}")
        else:
            if target is not None:
                return usage_error(f"unexpected argument: {arg}")
            target = arg
            i += 1
    if target is None:
        return usage_error("missing path")
    if options["risks"] and options["baseline"] is not None:
        return usage_error("--risks cannot be combined with --baseline")

    files = spec_files_for(target)
    if files is None:
        return usage_error(f"{target}: not a directory")
    specs = load_specs(files)
    specs.sort(key=lambda s: s.spec_id())

    if options["risks"]:
        for line in risk_lines(specs):
            print(line)
        return 0

    entries = digest_entries(specs)
    if options["baseline"] is None:
        print(f"digest/2 sha256:{aggregate_hash(entries)} specs:{len(specs)}")
        for spec_id, record in entries:
            print(f"{spec_id}\t{record}")
        return 0

    baseline_path = options["baseline"]
    try:
        baseline_text = read_text(baseline_path)
    except OSError as exc:
        return usage_error(f"{baseline_path}: {exc}")
    baseline_entries = parse_baseline(baseline_text)
    unchanged, lines = diff_entries(baseline_entries, entries, baseline_path)
    for line in lines:
        print(line)
    return 0 if unchanged else 1


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def usage_error(message: str) -> int:
    print(message if message.startswith("error:") else f"error: {message}", file=sys.stderr)
    return 2


def main(argv: list[str]) -> int:
    if not argv:
        return usage_error("missing command")
    command = argv[0]
    args = argv[1:]
    if command not in {"check", "hash", "ctx", "render", "index", "digest"}:
        return usage_error(f"unknown command: {command}")
    if "--check" in args and command != "render":
        print("--check is only valid with render", file=sys.stderr)
        return 2
    if command == "check":
        return cmd_check(args)
    if command == "hash":
        return cmd_hash(args)
    if command == "ctx":
        return cmd_ctx(args)
    if command == "render":
        return cmd_render(args)
    if command == "index":
        return cmd_index(args)
    return cmd_digest(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
