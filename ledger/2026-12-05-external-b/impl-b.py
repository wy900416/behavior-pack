#!/usr/bin/env python3
"""specd — an implementation regenerated from the specd/cli behavior pack.

Single file, standard library only. The command surface is:

    check [FILE|DIR] --root DIR --allow-empty
    hash FILE
    ctx FILE --req ID --format slf|card
    render FILE --check
    index DIR
    digest [FILE|DIR] --root DIR --baseline FILE --risks

Outcomes: 0 success, 1 blocked, 2 usage-error.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone

# --------------------------------------------------------------------------
# SLF records
# --------------------------------------------------------------------------

# Fields that hold a `;`-separated list. Every other field is scalar text.
LIST_FIELDS = frozenset({
    ("ctx", 2),     # non-goals
    ("dec", 5),     # alternatives
    ("conf", 4),    # options
})

_ESCAPABLE = "\\|;"


def _unescape(text: str) -> str:
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text) and text[i + 1] in _ESCAPABLE:
            out.append(text[i + 1])
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _escape(text: str) -> str:
    out = []
    for ch in text:
        if ch in _ESCAPABLE:
            out.append("\\")
        out.append(ch)
    return "".join(out)


def _split_escaped(line: str, sep: str) -> list[str]:
    """Split on `sep`, honouring backslash escapes (kept verbatim)."""
    parts: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line) and line[i + 1] in _ESCAPABLE:
            cur.append(line[i:i + 2])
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


class Record:
    """One SLF record: `type|field|field…` with scalar or list fields."""

    __slots__ = ("type", "fields", "lineno")

    def __init__(self, rtype: str, fields: list, lineno: int):
        self.type = rtype
        self.fields = fields
        self.lineno = lineno

    # -- access -----------------------------------------------------------
    def text(self, index: int, default: str = "") -> str:
        """Scalar view: list fields are joined with ';'."""
        if index >= len(self.fields):
            return default
        value = self.fields[index]
        if isinstance(value, list):
            return ";".join(value)
        return value

    def items(self, index: int) -> list[str]:
        if index >= len(self.fields):
            return []
        value = self.fields[index]
        if isinstance(value, list):
            return list(value)
        return [value] if value else []

    # -- emission ---------------------------------------------------------
    def canonical(self) -> str:
        out = [self.type]
        for index, value in enumerate(self.fields[1:], start=1):
            if (self.type, index) in LIST_FIELDS:
                items = value if isinstance(value, list) else ([value] if value else [])
                out.append(";".join(_escape(item) for item in items))
            else:
                out.append(_escape(value if isinstance(value, str) else ";".join(value)))
        return "|".join(out)


def parse_records(text: str) -> list[Record]:
    records: list[Record] = []
    for lineno, line in enumerate(text.split("\n"), start=1):
        if line == "":
            continue
        parts = _split_escaped(line, "|")
        rtype = _unescape(parts[0])
        fields: list = [rtype]
        for index, raw in enumerate(parts[1:], start=1):
            if (rtype, index) in LIST_FIELDS:
                items = _split_escaped(raw, ";") if raw != "" else []
                fields.append([_unescape(item) for item in items])
            else:
                fields.append(_unescape(raw))
        records.append(Record(rtype, fields, lineno))
    return records


def read_spec(path: str) -> list[Record]:
    with open(path, "r", encoding="utf-8") as handle:
        return parse_records(handle.read())


def first(records: list[Record], rtype: str) -> Record | None:
    for record in records:
        if record.type == rtype:
            return record
    return None


def all_of(records: list[Record], rtype: str) -> list[Record]:
    return [record for record in records if record.type == rtype]


def canonical_hash(records: list[Record]) -> str:
    """sha256 over the sorted canonical records, excluding `hash` records."""
    lines = sorted(r.canonical() for r in records if r.type != "hash")
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def out(text: str) -> None:
    sys.stdout.write(text)


def err(text: str) -> None:
    sys.stderr.write(text)


def fail_usage(message: str) -> int:
    err(message + "\n")
    return 2


def fail_block(message: str) -> int:
    err(message + "\n")
    return 1


class Usage(Exception):
    """Raised with an exit-2 message."""


def _fs_path(path: str, root: str) -> str:
    return path if os.path.isabs(path) else os.path.join(root, path)


def _repo_relative(path: str, root: str) -> str:
    if os.path.isabs(path):
        return os.path.relpath(path, root)
    return path


def _slug_spec(records: list[Record]) -> tuple[str, str, str]:
    """(id, stage, status) from the `spec` record."""
    spec = first(records, "spec")
    if spec is None:
        return "", "", ""
    return spec.text(1), spec.text(3), spec.text(4)


# --------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------

REQ_FIELDS = ((3, "p"), (4, "s"), (5, "g"), (6, "w"), (7, "th"))


def _spec_files(specs_dir: str) -> list[str]:
    found: list[str] = []
    for base, _dirs, names in os.walk(specs_dir):
        for name in names:
            if name.endswith(".slf"):
                found.append(os.path.join(base, name))
    return sorted(found)


def _doc_files(directory: str) -> list[str]:
    found: list[str] = []
    for base, _dirs, names in os.walk(directory):
        for name in names:
            if name.endswith(".md"):
                found.append(os.path.join(base, name))
    return sorted(found)


def _check_spec(display: str, records: list[Record]) -> list[str]:
    """Validation blocks for one spec file, as stderr payloads."""
    blocks: list[str] = []
    if first(records, "spec") is None:
        blocks.append("block: %s: missing `spec` record" % display)
        return blocks
    for record in records:
        if record.type != "req":
            continue
        for index, label in REQ_FIELDS:
            if record.text(index) == "":
                blocks.append(
                    "block: %s:%d: missing `%s`" % (display, record.lineno, label)
                )
    return blocks


def cmd_check(argv: list[str], root: str) -> int:
    allow_empty = False
    target = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--allow-empty":
            allow_empty = True
        elif arg == "--root":
            i += 1
            if i >= len(argv):
                raise Usage("error: --root needs a directory")
            root = argv[i]
        elif arg == "--check":
            raise Usage("--check is only valid with render")
        elif arg.startswith("--"):
            raise Usage("error: unknown option %s" % arg)
        elif target is None:
            target = arg
        else:
            raise Usage("error: unexpected argument %s" % arg)
        i += 1

    if target is None:
        raise Usage("error: check needs a FILE or DIR")

    fs = _fs_path(target, root)
    if os.path.isdir(fs):
        return _check_dir(target, fs, root, allow_empty)
    if os.path.isfile(fs):
        return _check_file(target, fs)
    raise Usage("error: %s: not a directory" % target)


def _check_dir(display: str, fs: str, root: str, allow_empty: bool) -> int:
    specs_dir_fs = os.path.join(fs, "specs")
    specs_dir_disp = os.path.join(display, "specs")
    files = _spec_files(specs_dir_fs) if os.path.isdir(specs_dir_fs) else []
    if not files:
        if allow_empty:
            out("note: no spec found (allowed by --allow-empty)\n")
            return 0
        raise Usage(
            "error: %s: no specs found under %s; nothing to check"
            % (display, specs_dir_disp)
        )

    plans = _doc_files(os.path.join(fs, "plans"))
    changes = _doc_files(os.path.join(fs, "changes"))

    blocks: list[str] = []
    seen: dict[str, str] = {}
    spec_count = 0
    for path in files:
        rel = os.path.relpath(path, fs)
        file_display = os.path.join(display, rel)
        try:
            records = read_spec(path)
        except OSError as exc:
            blocks.append("block: %s: %s" % (file_display, exc.strerror or exc))
            continue
        spec = first(records, "spec")
        if spec is not None:
            spec_id = spec.text(1)
            if spec_id in seen:
                blocks.append(
                    "block: %s: duplicate spec id '%s'" % (file_display, spec_id)
                )
                continue
            seen[spec_id] = file_display
            spec_count += 1
        blocks.extend(_check_spec(file_display, records))

    out(
        "checked %d spec(s), %d plan(s), %d change(s): %d block(s), 0 warning(s)\n"
        % (spec_count, len(plans), len(changes), len(blocks))
    )
    for block in blocks:
        err(block + "\n")
    return 1 if blocks else 0


def _check_file(display: str, fs: str) -> int:
    records = read_spec(fs)
    blocks = _check_spec(display, records)
    spec_count = 1 if first(records, "spec") is not None else 0
    out("checked %d spec(s): %d block(s), 0 warning(s)\n" % (spec_count, len(blocks)))
    for block in blocks:
        err(block + "\n")
    return 1 if blocks else 0


# --------------------------------------------------------------------------
# hash
# --------------------------------------------------------------------------

def cmd_hash(argv: list[str], root: str) -> int:
    if len(argv) != 1:
        raise Usage("error: hash needs exactly one FILE")
    records = read_spec(_fs_path(argv[0], root))
    out(canonical_hash(records) + "\n")
    return 0


# --------------------------------------------------------------------------
# ctx
# --------------------------------------------------------------------------

CTX_ORDER = ("spec", "ctx", "goal", "req", "asm", "dec", "conf", "link")


def _selected(records: list[Record], req: str | None) -> list[Record]:
    if req is None:
        chosen: list[Record] = []
        for rtype in CTX_ORDER:
            chosen.extend(all_of(records, rtype))
        return chosen
    chosen = []
    chosen.extend(all_of(records, "spec"))
    chosen.extend(all_of(records, "ctx"))
    chosen.extend(r for r in all_of(records, "req") if r.text(1) == req)
    chosen.extend(
        r for r in all_of(records, "goal") if req in r.items(5) or req == r.text(5)
    )
    return chosen


def _card_line(record: Record) -> str:
    t = record.type
    if t == "spec":
        return "spec %s | %s | %s | %s | %s" % (
            record.text(1), record.text(3), record.text(4),
            record.text(6), record.text(9),
        )
    if t == "ctx":
        line = "ctx | %s" % record.text(1)
        goals = record.items(2)
        if goals:
            line += " | non-goals: %s" % "; ".join(goals)
        return line
    if t == "goal":
        return "goal %s | %s | %s | %s | %s" % (
            record.text(1), record.text(2), record.text(3), record.text(4),
            ", ".join(record.items(5)),
        )
    if t == "req":
        return "req %s | %s | %s | G:%s | W:%s | T:%s" % (
            record.text(1), record.text(3), record.text(4),
            record.text(5), record.text(6), record.text(7),
        )
    if t == "asm":
        return "asm %s | %s | %s | %s" % (
            record.text(1), record.text(4), record.text(5), record.text(2),
        )
    if t == "dec":
        return "dec %s | q:%s | chose:%s | why:%s | alt:%s | rev:%s | revisit:%s" % (
            record.text(1), record.text(2), record.text(3), record.text(4),
            "; ".join(record.items(5)), record.text(6), record.text(7),
        )
    if t == "conf":
        return "conf %s | other:%s | %s | options:%s | resolution:%s" % (
            record.text(1), record.text(2), record.text(3),
            "; ".join(record.items(4)), record.text(5),
        )
    if t == "link":
        return "link %s -> %s" % (record.text(1), record.text(2))
    return record.canonical()


def cmd_ctx(argv: list[str], root: str) -> int:
    fmt = "slf"
    req = None
    target = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--req":
            i += 1
            if i >= len(argv):
                raise Usage("error: --req needs an ID")
            req = argv[i]
        elif arg == "--format":
            i += 1
            if i >= len(argv):
                raise Usage("error: --format needs slf or card")
            fmt = argv[i]
            if fmt not in ("slf", "card"):
                raise Usage("error: --format must be slf or card")
        elif arg.startswith("--"):
            raise Usage("error: unknown option %s" % arg)
        elif target is None:
            target = arg
        else:
            raise Usage("error: unexpected argument %s" % arg)
        i += 1
    if target is None:
        raise Usage("error: ctx needs a FILE")

    records = read_spec(_fs_path(target, root))
    if first(records, "spec") is None:
        raise Usage("error: %s: missing `spec` record" % target)

    spec_id, stage, status = _slug_spec(records)
    digest = canonical_hash(records)
    source = _repo_relative(target, root)
    selected = _selected(records, req)

    if fmt == "slf":
        out(
            "# specd-view sha256:%s spec=%s status=%s/%s source=%s\n"
            % (digest, spec_id, stage, status, source)
        )
        for record in selected:
            out(record.canonical() + "\n")
        return 0

    out(
        "specd-view sha:%s spec=%s status=%s/%s source=%s sha256:%s\n"
        % (digest[:12], spec_id, stage, status, source, digest)
    )
    for record in selected:
        out(_card_line(record) + "\n")
    return 0


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------

def _goal_row(record: Record) -> str:
    return "| `%s` | %s | %s | %s | %s |" % (
        record.text(1), record.text(2), record.text(3), record.text(4),
        ", ".join(record.items(5)),
    )


def _req_block(record: Record) -> str:
    return (
        "### %s: %s\n\n"
        "- **Priority:** %s\n"
        "- **Source:** %s\n"
        "- **Given:** %s\n"
        "- **When:** %s\n"
        "- **Then:** %s"
        % (
            record.text(1), record.text(2), record.text(3), record.text(4),
            record.text(5), record.text(6), record.text(7),
        )
    )


def _asm_row(record: Record) -> str:
    return "| %s | %s | %s | %s | %s | %s |" % (
        record.text(1), record.text(2), record.text(3), record.text(4),
        record.text(5), record.text(6),
    )


def _dec_row(record: Record) -> str:
    return "| %s | %s | %s | %s | %s | %s | %s |" % (
        record.text(1), record.text(2), record.text(3), record.text(4),
        "; ".join(record.items(5)), record.text(6), record.text(7),
    )


def render_body(records: list[Record]) -> str:
    spec = first(records, "spec")
    if spec is None:
        raise Usage("error: missing `spec` record")
    blocks: list[str] = []
    blocks.append("# %s" % spec.text(8))
    summary = spec.text(9)
    if summary:
        blocks.append("> %s" % summary)

    src = first(records, "src")
    if src is not None:
        blocks.append("## Source\n\n> %s (%s)" % (src.text(2), src.text(1)))

    ctx = first(records, "ctx")
    if ctx is not None:
        text = "## Context\n\n%s" % ctx.text(1)
        non_goals = ctx.items(2)
        if non_goals:
            text += "\n\nNon-goals: %s" % ", ".join(non_goals)
        blocks.append(text)

    goals = all_of(records, "goal")
    if goals:
        table = [
            "## Acceptance\n",
            "| Goal | Signal | Scenario | Expected | Maps to |",
            "|---|---|---|---|---|",
        ]
        table.extend(_goal_row(record) for record in goals)
        blocks.append("\n".join(table))

    reqs = all_of(records, "req")
    if reqs:
        blocks.append(
            "## Requirements\n\n" + "\n\n".join(_req_block(r) for r in reqs)
        )

    asms = all_of(records, "asm")
    if asms:
        table = [
            "## Assumptions\n",
            "| # | Assumption | Basis | Risk | Confirmed | Revisit |",
            "|---|---|---|---|---|---|",
        ]
        table.extend(_asm_row(record) for record in asms)
        blocks.append("\n".join(table))

    decs = all_of(records, "dec")
    if decs:
        table = [
            "## Agent Decisions\n",
            "| # | Question | Chosen | Why | Alternatives | Reversible | Revisit |",
            "|---|---|---|---|---|---|---|",
        ]
        table.extend(_dec_row(record) for record in decs)
        blocks.append("\n".join(table))

    return "\n\n".join(blocks) + "\n"


MARKER_PREFIX = "specd-view"


def _parse_marker(line: str) -> dict | None:
    """Pull sha256 / spec / status / source out of a provenance marker line."""
    stripped = line.lstrip("># ").strip()
    if not stripped.startswith(MARKER_PREFIX):
        return None
    tokens = stripped.split()
    found: dict[str, str] = {}
    for token in tokens[1:]:
        if token.startswith("sha256:"):
            found["sha256"] = token.split(":", 1)[1]
        elif "=" in token:
            key, _, value = token.partition("=")
            found[key] = value
    if "sha256" not in found or "source" not in found:
        return None
    return found


def cmd_render(argv: list[str], root: str) -> int:
    check = False
    target = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--check":
            check = True
        elif arg.startswith("--"):
            raise Usage("error: unknown option %s" % arg)
        elif target is None:
            target = arg
        else:
            raise Usage("error: unexpected argument %s" % arg)
        i += 1
    if target is None:
        raise Usage("error: render needs a FILE")

    if not check:
        records = read_spec(_fs_path(target, root))
        spec_id, stage, status = _slug_spec(records)
        digest = canonical_hash(records)
        source = _repo_relative(target, root)
        out(
            "> specd-view sha256:%s spec=%s status=%s/%s source=%s\n\n"
            % (digest, spec_id, stage, status, source)
        )
        out(render_body(records))
        return 0

    return _render_check(target, root)


def _render_check(display: str, root: str) -> int:
    fs = _fs_path(display, root)
    try:
        with open(fs, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        return fail_usage("error: %s: %s" % (display, exc.strerror or exc))

    first_line, sep, body = text.partition("\n")
    marker = _parse_marker(first_line)
    if marker is None:
        return fail_usage(
            "error: %s: first line is not a specd-view provenance marker" % display
        )

    source_raw = marker["source"]
    source_fs = _fs_path(source_raw, root)
    if not os.path.isfile(source_fs):
        return fail_usage(
            "error: %s: marker source %s not found" % (display, source_raw)
        )

    records = read_spec(source_fs)
    actual = canonical_hash(records)
    recorded = marker["sha256"]

    if recorded != actual:
        return fail_block(
            "stale: %s: view records sha256:%s, but %s is now sha256:%s"
            % (display, recorded, source_raw, actual)
        )

    spec_id, stage, status = _slug_spec(records)
    fresh_body = "\n" + render_body(records)
    view_body = body if sep else ""
    if view_body != fresh_body:
        return fail_block(
            "block: %s: view body does not match a fresh render of %s"
            % (display, source_raw)
        )

    out("ok: %s: matches %s sha256:%s\n" % (display, source_raw, actual))
    return 0


# --------------------------------------------------------------------------
# index
# --------------------------------------------------------------------------

def _spec_paths(target: str, root: str) -> list[tuple[str, str]]:
    """[(display, fs)] for a FILE or DIR target."""
    fs = _fs_path(target, root)
    if os.path.isdir(fs):
        specs_dir = os.path.join(fs, "specs")
        files = _spec_files(specs_dir) if os.path.isdir(specs_dir) else []
        return [
            (os.path.join(target, os.path.relpath(path, fs)), path) for path in files
        ]
    return [(target, fs)]


def _open_conflicts(records: list[Record]) -> int:
    return sum(1 for r in all_of(records, "conf") if r.text(5) == "")


def cmd_index(argv: list[str], root: str) -> int:
    target = None
    for arg in argv:
        if arg.startswith("--"):
            raise Usage("error: unknown option %s" % arg)
        if target is None:
            target = arg
        else:
            raise Usage("error: unexpected argument %s" % arg)
    if target is None:
        raise Usage("error: index needs a DIR")

    entries = []
    for _display, path in _spec_paths(target, root):
        records = read_spec(path)
        spec = first(records, "spec")
        if spec is None:
            continue
        entries.append({
            "hash": canonical_hash(records)[:12],
            "id": spec.text(1),
            "open_conflicts": _open_conflicts(records),
            "owner": spec.text(6),
            "reqs": len(all_of(records, "req")),
            "stage": spec.text(3),
            "status": spec.text(4),
        })
    entries.sort(key=lambda row: row["id"])

    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    out(json.dumps({"generated_at": stamp, "spec_count": len(entries)}, sort_keys=True) + "\n")
    for row in entries:
        out(json.dumps(row, sort_keys=True) + "\n")
    return 0


# --------------------------------------------------------------------------
# digest
# --------------------------------------------------------------------------

# Labels declared by the pack, plus `t` for a req title: the pack spells `then` as
# `th`, which only makes sense if `t` is already taken by title.
FIELD_LABELS = {
    ("req", 2): "t",
    ("req", 3): "p",
    ("req", 4): "s",
    ("req", 5): "g",
    ("req", 6): "w",
    ("req", 7): "th",
    ("dec", 2): "q",
    ("dec", 5): "alt",
    ("dec", 6): "rev",
    ("ctx", 2): "non_goals",
}


def _summary_of(record: Record) -> str:
    t = record.type
    if t == "spec":
        return record.text(9)
    if t == "req":
        return record.text(2)
    if t == "goal":
        return record.text(2)
    if t == "asm":
        return record.text(2)
    if t == "dec":
        return record.text(3)
    if t == "ctx":
        return record.text(1)
    if t == "src":
        return record.text(2)
    if t == "val":
        return record.text(2)
    if t == "conf":
        return record.text(3)
    if t == "link":
        return record.text(2)
    return record.text(1)


def _manifest(entries: list[tuple[str, list[Record]]]) -> tuple[str, list[str]]:
    """(aggregate hash, body lines) for digest/2."""
    rows: list[str] = []
    for spec_id, records in entries:
        for record in records:
            if record.type == "hash":
                continue
            rows.append("%s\t%s" % (spec_id, record.canonical()))
    rows.sort()
    aggregate = hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()
    return aggregate, rows


def _parse_baseline(path: str) -> dict[str, dict[tuple[str, str], Record]]:
    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.read().split("\n")
    specs: dict[str, dict[tuple[str, str], Record]] = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        spec_id, sep, rest = line.partition("\t")
        if not sep:
            continue
        records = parse_records(rest)
        row = records[0] if records else None
        if row is None:
            continue
        specs.setdefault(spec_id, {})[(row.type, row.text(1))] = row
    return specs


def _diff(old: dict[str, dict], new: dict[str, dict]) -> list[str]:
    lines: list[str] = []
    for spec_id in sorted(set(old) | set(new)):
        if spec_id not in old:
            lines.append("+ spec %s (new file)" % spec_id)
            continue
        if spec_id not in new:
            lines.append("- spec %s (deleted)" % spec_id)
            continue
        old_records = old[spec_id]
        new_records = new[spec_id]
        revalidated = False
        for key in sorted(set(old_records) | set(new_records)):
            before = old_records.get(key)
            after = new_records.get(key)
            rtype, rid = key
            if before is None:
                lines.append("+ %s %s  %s" % (rtype, rid, _summary_of(after)))
                continue
            if after is None:
                lines.append("- %s %s  %s" % (rtype, rid, _summary_of(before)))
                continue
            if before.fields == after.fields:
                continue
            if rtype == "val":
                if not revalidated:
                    lines.append("~ val (revalidated)  [%s]" % spec_id)
                    revalidated = True
                continue
            for index in range(max(len(before.fields), len(after.fields))):
                old_value = before.text(index)
                new_value = after.text(index)
                if old_value == new_value:
                    continue
                label = FIELD_LABELS.get((rtype, index))
                if label is None:
                    continue
                lines.append(
                    '~ %s %s  %s: "%s" -> "%s"' % (rtype, rid, label, old_value, new_value)
                )
    return lines


def _risks(entries: list[tuple[str, list[Record]]]) -> list[str]:
    high: list[str] = []
    confirmed: list[str] = []
    for spec_id, records in entries:
        for record in all_of(records, "asm"):
            risk = record.text(4)
            conf = record.text(5)
            who = conf.split("(")[0].strip()
            line = "%s  asm %s  %s  (%s, reopen: %s)  [%s]" % (
                risk, record.text(1), record.text(2), who, record.text(6), spec_id,
            )
            if risk == "high":
                high.append(line)
            elif who.startswith("agent"):
                confirmed.append(line)
    return high + confirmed


def cmd_digest(argv: list[str], root: str) -> int:
    target = None
    baseline = None
    want_risks = False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--baseline":
            i += 1
            if i >= len(argv):
                raise Usage("error: --baseline needs a FILE")
            baseline = argv[i]
        elif arg == "--risks":
            want_risks = True
        elif arg == "--root":
            i += 1
            if i >= len(argv):
                raise Usage("error: --root needs a directory")
            root = argv[i]
        elif arg.startswith("--"):
            raise Usage("error: unknown option %s" % arg)
        elif target is None:
            target = arg
        else:
            raise Usage("error: unexpected argument %s" % arg)
        i += 1
    if target is None:
        raise Usage("error: digest needs a FILE or DIR")

    entries: list[tuple[str, list[Record]]] = []
    for _display, path in _spec_paths(target, root):
        records = read_spec(path)
        spec = first(records, "spec")
        if spec is None:
            raise Usage("error: %s: missing `spec` record" % _display)
        entries.append((spec.text(1), records))

    if want_risks:
        lines = _risks(entries)
        if lines:
            for line in lines:
                out(line + "\n")
        else:
            out("no risky assumptions\n")
        return 0

    aggregate, rows = _manifest(entries)

    if baseline is None:
        out("digest/2 sha256:%s specs:%d\n" % (aggregate, len(entries)))
        for row in rows:
            out(row + "\n")
        return 0

    try:
        old = _parse_baseline(_fs_path(baseline, root))
    except OSError as exc:
        raise Usage("error: %s: %s" % (baseline, exc.strerror or exc))

    new = {
        spec_id: {(r.type, r.text(1)): r for r in records if r.type != "hash"}
        for spec_id, records in entries
    }
    old_body = {
        spec_id: {key: rec for key, rec in records.items() if key[0] != "hash"}
        for spec_id, records in old.items()
    }

    def _signature(mapping):
        return {
            spec_id: {key: record.canonical() for key, record in records.items()}
            for spec_id, records in mapping.items()
        }

    if _signature(old_body) == _signature(new):
        out("unchanged: %d spec(s) match %s\n" % (len(entries), baseline))
        return 0

    lines = _diff(old_body, new)
    for line in lines:
        out(line + "\n")
    return 1


# --------------------------------------------------------------------------
# dispatch
# --------------------------------------------------------------------------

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
        return fail_usage("error: a command is required")
    command = argv[0]
    handler = COMMANDS.get(command)
    if handler is None:
        return fail_usage("error: unknown command %s" % command)
    root = os.getcwd()
    try:
        return handler(argv[1:], root)
    except Usage as exc:
        return fail_usage(str(exc))
    except OSError as exc:
        return fail_usage("error: %s" % (exc.strerror or exc))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
