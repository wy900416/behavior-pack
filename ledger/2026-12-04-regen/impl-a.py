#!/usr/bin/env python3
r"""specd -- a small spec-driven-development CLI.

Regenerated from the behavior pack (boundary `specd@1`).  The tool reads
`specs/**/*.slf` files (a line-oriented record format), validates them, and
exposes canonical hashes, context dumps, Markdown views, an index and a
digest manifest.

Records are lines of pipe separated fields:

    <kind>|field|field|...

Canonical serialization escapes backslash, pipe and semicolon as ``\\``,
``\|`` and ``\;``.  The ``ctx`` record's last field is a semicolon separated
list (list separators are not escaped).  Records are sorted before hashing.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

CMD_CHOICES = ("check", "hash", "ctx", "render", "index", "digest")

SPEC_SUFFIX = ".slf"
SPEC_RECORD = "spec"


# ---------------------------------------------------------------------------
# errors / output helpers
# ---------------------------------------------------------------------------


def out(line: str = "") -> None:
    sys.stdout.write(line + "\n")


def err(line: str) -> None:
    sys.stderr.write(line + "\n")


def fail(line: str) -> int:
    err(line)
    return 2


# ---------------------------------------------------------------------------
# record parsing and canonical serialization
# ---------------------------------------------------------------------------


def _split_unescaped(text: str, sep: str) -> list[str]:
    """Split on `sep`, but not when it is backslash escaped.

    Escapes are preserved in the returned chunks (they are decoded later).
    """
    parts: list[str] = []
    current: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            current.append(ch)
            current.append(text[i + 1])
            i += 2
            continue
        if ch == sep:
            parts.append("".join(current))
            current = []
            i += 1
            continue
        current.append(ch)
        i += 1
    parts.append("".join(current))
    return parts


_UNESCAPE_RE = re.compile(r"\\([\\|;])")


def unescape(text: str) -> str:
    return _UNESCAPE_RE.sub(r"\1", text)


def escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace(";", "\\;")


class Record:
    __slots__ = ("kind", "raw", "line_no")

    def __init__(self, kind: str, raw: list[str], line_no: int) -> None:
        self.kind = kind
        self.raw = raw
        self.line_no = line_no

    # -- decoded views ---------------------------------------------------
    def value(self, index: int) -> str:
        """Decoded scalar field (index counts fields after the record kind)."""
        if index < len(self.raw):
            return unescape(self.raw[index])
        return ""

    def values(self) -> list[str]:
        return [unescape(item) for item in self.raw]

    def list_value(self, index: int) -> list[str]:
        """Decoded semicolon separated list field."""
        if index >= len(self.raw):
            return []
        return [unescape(item) for item in _split_unescaped(self.raw[index], ";")]

    def canonical(self) -> str:
        if self.kind == "ctx":
            values = self.values()
            text = values[0] if values else ""
            items = self.list_value(1)
            return "ctx|" + escape(text) + "|" + ";".join(escape(item) for item in items)
        return "|".join([escape(self.kind)] + [escape(item) for item in self.values()])


def parse_records(text: str) -> list[Record]:
    records: list[Record] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        fields = _split_unescaped(line, "|")
        kind = unescape(fields[0])
        records.append(Record(kind, fields[1:], number))
    return records


def canonical_lines(records: list[Record]) -> list[str]:
    return sorted(record.canonical() for record in records if record.kind != "hash")


def spec_digest(records: list[Record]) -> str:
    body = "\n".join(canonical_lines(records))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# spec model
# ---------------------------------------------------------------------------

# Per-kind field names used only to build "missing `x`" messages.
RECORD_FIELDS = {
    "schema": ["schema"],
    "spec": ["id", "kind", "stage", "status", "slot", "owner", "updated", "title", "summary"],
    "src": ["date", "text"],
    "ctx": ["text", "non-goals"],
    "goal": ["id", "signal", "scenario", "expect", "req"],
    "req": ["id", "title", "priority", "source", "given", "when", "th", "notes"],
    "asm": ["id", "text", "basis", "risk", "confirmed", "revisit"],
    "dec": ["id", "question", "chosen", "why", "alternatives", "reversible", "revisit"],
    "val": ["at", "result", "checklist", "scores", "notes"],
    "hash": ["hash", "notes"],
}


class Spec:
    def __init__(self, path: str, records: list[Record]) -> None:
        self.path = path
        self.records = records
        self.spec_record = next((r for r in records if r.kind == "spec"), None)
        self.schema_record = next((r for r in records if r.kind == "schema"), None)
        self.src_record = next((r for r in records if r.kind == "src"), None)
        self.ctx_record = next((r for r in records if r.kind == "ctx"), None)
        self.goals = [r for r in records if r.kind == "goal"]
        self.reqs = [r for r in records if r.kind == "req"]
        self.asms = [r for r in records if r.kind == "asm"]
        self.decs = [r for r in records if r.kind == "dec"]

        if self.spec_record is not None:
            self.id = self.spec_record.value(0)
            self.kind = self.spec_record.value(1)
            self.stage = self.spec_record.value(2)
            self.status = self.spec_record.value(3)
            self.owner = self.spec_record.value(5)
            self.updated = self.spec_record.value(6)
            self.title = self.spec_record.value(7)
            self.summary = self.spec_record.value(8)
        else:
            self.id = ""
            self.kind = ""
            self.stage = ""
            self.status = ""
            self.owner = ""
            self.updated = ""
            self.title = ""
            self.summary = ""

        if self.src_record is not None:
            self.src_date = self.src_record.value(0)
            self.src_text = self.src_record.value(1)
        else:
            self.src_date = ""
            self.src_text = ""

        if self.ctx_record is not None:
            self.ctx_text = self.ctx_record.value(0)
            self.ctx_non_goals = self.ctx_record.list_value(1)
        else:
            self.ctx_text = ""
            self.ctx_non_goals = []

        self.hash = spec_digest(records)


def load_spec(path: Path) -> tuple[Spec | None, list[tuple[int, str]], list[str]]:
    """Load one spec file.

    Returns (spec, record_errors, file_errors).  `spec` is None when the file
    has no `spec` record at all (an orphan file).
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, [], [str(exc)]

    records = parse_records(text)

    if not any(record.kind == "spec" for record in records):
        return None, [], ["missing `spec` record"]

    record_errors: list[tuple[int, str]] = []
    # Validate the `req` record.  The upstream tool names the `then` field
    # "th" in its diagnostics (observed behaviour, kept for fidelity).
    for record in records:
        if record.kind != "req":
            continue
        names = RECORD_FIELDS["req"]
        values = record.values()
        for index, name in enumerate(names):
            if index >= len(values):
                record_errors.append((record.line_no, f"missing `{name}`"))
                break
            if not values[index] and name != "notes":
                record_errors.append((record.line_no, f"missing `{name}`"))
                break

    return Spec(str(path), records), record_errors, []


# ---------------------------------------------------------------------------
# filesystem helpers
# ---------------------------------------------------------------------------


def rel_source(path: str) -> str:
    """Repository-relative rendering of a source path.

    The corpus always pins cwd to the repository root, so a cwd-relative path
    is the repo-relative path.  Absolute paths are made relative to the cwd.
    """
    try:
        return os.path.relpath(os.path.abspath(path), os.getcwd()).replace(os.sep, "/")
    except (OSError, ValueError):
        return path


def collect_spec_files(root: Path) -> list[Path]:
    specs_dir = root / "specs"
    if not specs_dir.is_dir():
        return []
    return sorted((p for p in specs_dir.rglob("*" + SPEC_SUFFIX) if p.is_file()), key=str)


def collect_plan_files(root: Path) -> list[Path]:
    plans_dir = root / "plans"
    if not plans_dir.is_dir():
        return []
    return sorted((p for p in plans_dir.glob("*.md") if p.is_file()), key=str)


def collect_change_files(root: Path) -> list[Path]:
    changes_dir = root / "changes"
    if not changes_dir.is_dir():
        return []
    return sorted((p for p in changes_dir.rglob("*.md") if p.is_file()), key=str)


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------


def _front_matter(path: Path) -> dict[str, str] | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    data: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return data
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        data[key.strip()] = value
    return None


def cmd_check(target: str, allow_empty: bool) -> int:
    path = Path(target)
    is_dir = path.is_dir()
    is_file = path.is_file()
    if not is_dir and not is_file:
        return fail(f"error: {target}: not a directory")

    file_mode = is_file
    if file_mode:
        spec_files = [path]
    else:
        spec_files = collect_spec_files(path)

    if not spec_files:
        if allow_empty:
            out("note: no spec found (allowed by --allow-empty)")
            return 0
        specs_path = os.path.join(target, "specs")
        return fail(
            f"error: {target}: no specs found under {specs_path}; nothing to check"
        )

    blocks: list[str] = []
    warnings: list[str] = []
    specs: list[Spec] = []
    seen: dict[str, Spec] = {}

    for spec_file in spec_files:
        spec, record_errors, file_errors = load_spec(spec_file)
        shown = str(spec_file)
        if spec is None:
            for message in file_errors:
                blocks.append(f"block: {shown}: {message}")
            continue
        if spec.id in seen:
            blocks.append(f"block: {shown}: duplicate spec id '{spec.id}'")
            continue
        seen[spec.id] = spec
        specs.append(spec)
        for line_no, message in record_errors:
            blocks.append(f"block: {shown}:{line_no}: {message}")

    plan_files: list[Path] = []
    change_files: list[Path] = []
    if not file_mode:
        plan_files = collect_plan_files(path)
        change_files = collect_change_files(path)
        for plan_file in plan_files:
            data = _front_matter(plan_file)
            if data is None:
                blocks.append(f"block: {plan_file}: missing front matter")
                continue
            spec_id = data.get("spec", "")
            bound = seen.get(spec_id)
            if bound is None:
                blocks.append(f"block: {plan_file}: unknown spec '{spec_id}'")
                continue
            want = data.get("spec_sha", "")
            if want and want != bound.hash:
                warnings.append(
                    f"warning: {plan_file}: stale plan for spec '{spec_id}' "
                    f"(plan records sha256:{want}, now sha256:{bound.hash})"
                )

    for block in blocks:
        err(block)
    for warning in warnings:
        err(warning)

    parts = [f"checked {len(specs)} spec(s)"]
    if not file_mode:
        parts.append(f"{len(plan_files)} plan(s)")
        parts.append(f"{len(change_files)} change(s)")
    summary = ", ".join(parts) + f": {len(blocks)} block(s), {len(warnings)} warning(s)"
    out(summary)

    return 1 if blocks else 0


# ---------------------------------------------------------------------------
# hash
# ---------------------------------------------------------------------------


def cmd_hash(target: str) -> int:
    path = Path(target)
    if not path.is_file():
        return fail(f"error: {target}: not a file")
    spec, _record_errors, file_errors = load_spec(path)
    if spec is None:
        for message in file_errors:
            err(f"error: {target}: {message}")
        return 2
    out(spec.hash)
    return 0


# ---------------------------------------------------------------------------
# ctx
# ---------------------------------------------------------------------------


def _selection(spec: Spec, req_id: str | None) -> list[Record]:
    core: list[Record] = []
    if spec.spec_record is not None:
        core.append(spec.spec_record)
    if spec.ctx_record is not None:
        core.append(spec.ctx_record)

    if req_id is not None:
        matching = [r for r in spec.reqs if r.value(0) == req_id]
        if not matching:
            raise KeyError(req_id)
        goals = [r for r in spec.goals if r.value(4) == req_id]
        return core + matching + goals

    return core + spec.goals + spec.reqs + spec.asms + spec.decs


def _ctx_card(spec: Spec, records: list[Record]) -> list[str]:
    lines: list[str] = []
    lines.append(f"## {spec.title}")
    lines.append("")
    lines.append(f"- **Spec:** `{spec.id}` ({spec.stage}/{spec.status})")
    if spec.owner:
        lines.append(f"- **Owner:** {spec.owner}")
    if spec.updated:
        lines.append(f"- **Updated:** {spec.updated}")
    if spec.summary:
        lines.append(f"- **Summary:** {spec.summary}")
    lines.append("")
    for record in records:
        if record.kind == "goal":
            lines.append(
                f"- **Goal** `{record.value(0)}`: {record.value(1)} "
                f"({record.value(4)})"
            )
        elif record.kind == "req":
            lines.append(
                f"- **Requirement** `{record.value(0)}` [{record.value(2)}]: "
                f"{record.value(1)}"
            )
        elif record.kind == "asm":
            lines.append(
                f"- **Assumption** `{record.value(0)}` [{record.value(3)}]: "
                f"{record.value(1)}"
            )
        elif record.kind == "dec":
            lines.append(
                f"- **Decision** `{record.value(0)}`: {record.value(1)} -> "
                f"{record.value(2)}"
            )
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def cmd_ctx(target: str, req_id: str | None, fmt: str) -> int:
    path = Path(target)
    if not path.is_file():
        return fail(f"error: {target}: not a file")
    spec, _record_errors, file_errors = load_spec(path)
    if spec is None:
        for message in file_errors:
            err(f"error: {target}: {message}")
        return 2

    try:
        records = _selection(spec, req_id)
    except KeyError:
        return fail(f"error: {target}: unknown requirement '{req_id}'")

    provenance = (
        f"# specd-view sha256:{spec.hash} spec={spec.id} "
        f"status={spec.stage}/{spec.status} source={rel_source(target)}"
    )
    out(provenance)

    if fmt == "card":
        for line in _ctx_card(spec, records):
            out(line)
        return 0

    for record in records:
        out(record.canonical())
    return 0


# ---------------------------------------------------------------------------
# render
# ---------------------------------------------------------------------------


def _md_cell(text: str) -> str:
    return text.replace("|", "\\|")


def render_view(spec: Spec) -> str:
    lines: list[str] = []
    lines.append(
        f"> specd-view sha256:{spec.hash} spec={spec.id} "
        f"status={spec.stage}/{spec.status} source={rel_source(spec.path)}"
    )
    lines.append("")
    lines.append(f"# {spec.title}")
    lines.append("")
    lines.append(f"> {spec.summary}")
    lines.append("")
    if spec.src_record is not None:
        lines.append("## Source")
        lines.append("")
        lines.append(f"> {spec.src_text} ({spec.src_date})")
        lines.append("")
    if spec.ctx_record is not None:
        lines.append("## Context")
        lines.append("")
        lines.append(spec.ctx_text)
        lines.append("")
        if spec.ctx_non_goals:
            lines.append("Non-goals: " + ", ".join(spec.ctx_non_goals))
            lines.append("")
    if spec.goals:
        lines.append("## Acceptance")
        lines.append("")
        lines.append("| Goal | Signal | Scenario | Expected | Maps to |")
        lines.append("|---|---|---|---|---|")
        for goal in spec.goals:
            lines.append(
                "| `{0}` | {1} | {2} | {3} | {4} |".format(
                    goal.value(0),
                    _md_cell(goal.value(1)),
                    _md_cell(goal.value(2)),
                    _md_cell(goal.value(3)),
                    _md_cell(goal.value(4)),
                )
            )
        lines.append("")
    if spec.reqs:
        lines.append("## Requirements")
        lines.append("")
        for req in spec.reqs:
            lines.append(f"### {req.value(0)}: {req.value(1)}")
            lines.append("")
            lines.append(f"- **Priority:** {req.value(2)}")
            lines.append(f"- **Source:** {req.value(3)}")
            lines.append(f"- **Given:** {req.value(4)}")
            lines.append(f"- **When:** {req.value(5)}")
            lines.append(f"- **Then:** {req.value(6)}")
            lines.append("")
    if spec.asms:
        lines.append("## Assumptions")
        lines.append("")
        lines.append("| # | Assumption | Basis | Risk | Confirmed | Revisit |")
        lines.append("|---|---|---|---|---|---|")
        for asm in spec.asms:
            lines.append(
                "| {0} | {1} | {2} | {3} | {4} | {5} |".format(
                    asm.value(0),
                    _md_cell(asm.value(1)),
                    _md_cell(asm.value(2)),
                    asm.value(3),
                    _md_cell(asm.value(4)),
                    asm.value(5),
                )
            )
        lines.append("")
    if spec.decs:
        lines.append("## Agent Decisions")
        lines.append("")
        lines.append("| # | Question | Chosen | Why | Alternatives | Reversible | Revisit |")
        lines.append("|---|---|---|---|---|---|---|")
        for dec in spec.decs:
            lines.append(
                "| {0} | {1} | {2} | {3} | {4} | {5} | {6} |".format(
                    dec.value(0),
                    _md_cell(dec.value(1)),
                    _md_cell(dec.value(2)),
                    _md_cell(dec.value(3)),
                    _md_cell(dec.value(4)),
                    dec.value(5),
                    dec.value(6),
                )
            )
        lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"


_VIEW_HEADER = re.compile(
    r"^> specd-view sha256:(?P<hash>[0-9a-f]{64}) "
    r"spec=(?P<spec>\S+) status=(?P<status>\S+) source=(?P<source>.+)$"
)


def cmd_render(target: str, check: bool) -> int:
    path = Path(target)
    if not path.is_file():
        return fail(f"error: {target}: not a file")

    if check:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return fail(f"error: {target}: cannot be read")
        lines = text.splitlines()
        first = lines[0] if lines else ""
        match = _VIEW_HEADER.match(first)
        if match is None:
            return fail(f"error: {target}: not a specd view")
        recorded = match.group("hash")
        source_text = match.group("source")
        source = Path(source_text)
        if not source.is_file():
            return fail(f"error: {target}: source {source_text} not found")
        spec, _record_errors, file_errors = load_spec(source)
        if spec is None:
            for message in file_errors:
                err(f"error: {source_text}: {message}")
            return 2
        if recorded != spec.hash:
            err(
                f"stale: {target}: view records sha256:{recorded}, but "
                f"{source_text} is now sha256:{spec.hash}"
            )
            return 1
        fresh = render_view(spec)
        if text != fresh:
            err(
                f"block: {target}: view body does not match a fresh render "
                f"of {source_text}"
            )
            return 1
        out(f"ok: {target}: matches {source_text} sha256:{spec.hash}")
        return 0

    spec, _record_errors, file_errors = load_spec(path)
    if spec is None:
        for message in file_errors:
            err(f"error: {target}: {message}")
        return 2
    sys.stdout.write(render_view(spec))
    return 0


# ---------------------------------------------------------------------------
# index
# ---------------------------------------------------------------------------


def _load_unique_specs(files: list[Path]) -> tuple[list[Spec], int]:
    specs: list[Spec] = []
    seen: dict[str, Spec] = {}
    duplicates = 0
    for spec_file in files:
        spec, _record_errors, _file_errors = load_spec(spec_file)
        if spec is None:
            continue
        if spec.id in seen:
            duplicates += 1
            continue
        seen[spec.id] = spec
        specs.append(spec)
    return specs, duplicates


def cmd_index(target: str) -> int:
    root = Path(target)
    if not root.is_dir():
        return fail(f"error: {target}: not a directory")
    specs, duplicates = _load_unique_specs(collect_spec_files(root))
    specs.sort(key=lambda spec: spec.id)

    out(json.dumps(
        {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "spec_count": len(specs),
        },
        sort_keys=True,
    ))
    for spec in specs:
        out(json.dumps(
            {
                "hash": spec.hash[:12],
                "id": spec.id,
                "open_conflicts": duplicates,
                "owner": spec.owner,
                "reqs": len(spec.reqs),
                "stage": spec.stage,
                "status": spec.status,
            },
            sort_keys=True,
        ))
    return 0


# ---------------------------------------------------------------------------
# digest
# ---------------------------------------------------------------------------


def _digest_rows(specs: list[Spec]) -> list[str]:
    rows: list[str] = []
    for spec in sorted(specs, key=lambda item: item.id):
        for line in canonical_lines(spec.records):
            rows.append(f"{spec.id}\t{line}")
    return rows


def _risk_lines(specs: list[Spec]) -> list[str]:
    high: list[tuple[str, int, Spec, Record]] = []
    agent: list[tuple[str, int, Spec, Record]] = []
    for spec in specs:
        for index, asm in enumerate(spec.asms):
            risk = asm.value(3)
            confirmed = asm.value(4)
            if risk == "high":
                high.append((spec.id, index, spec, asm))
            elif confirmed.startswith("agent"):
                agent.append((spec.id, index, spec, asm))
    lines: list[str] = []
    for bucket in (high, agent):
        for spec_id, _index, _spec, asm in sorted(bucket, key=lambda item: (item[0], item[1])):
            confirmed = re.sub(r"\s*\([^)]*\)\s*$", "", asm.value(4)).strip()
            lines.append(
                f"{asm.value(3)}  asm {asm.value(0)}  {asm.value(1)}  "
                f"({confirmed}, reopen: {asm.value(5)})  [{spec_id}]"
            )
    return lines


def cmd_digest(
    target: str, root: str | None, baseline: str | None, risks: bool
) -> int:
    path = Path(target)
    if path.is_file():
        files = [path]
    elif path.is_dir():
        files = collect_spec_files(path)
    else:
        return fail(f"error: {target}: not a directory")

    specs, _duplicates = _load_unique_specs(files)

    if risks:
        lines = _risk_lines(specs)
        if not lines:
            out("no risky assumptions")
            return 0
        for line in lines:
            out(line)
        return 0

    rows = _digest_rows(specs)

    if baseline is not None:
        try:
            base_text = Path(baseline).read_text(encoding="utf-8")
        except OSError:
            return fail(f"error: {baseline}: cannot be read")
        base_rows = [
            line for line in base_text.splitlines()
            if line and not line.startswith("digest/2 ")
        ]
        if base_rows == rows:
            out(f"unchanged: {len(specs)} spec(s) match {baseline}")
            return 0
        old = set(base_rows)
        new = set(rows)
        for line in sorted(old - new):
            out(f"- {line}")
        for line in sorted(new - old):
            out(f"+ {line}")
        return 1

    header_hash = hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()
    out(f"digest/2 sha256:{header_hash} specs:{len(specs)}")
    for row in rows:
        out(row)
    return 0


# ---------------------------------------------------------------------------
# argument parsing
# ---------------------------------------------------------------------------


class Usage(Exception):
    pass


def parse_args(argv: list[str]) -> dict:
    if not argv:
        raise Usage("error: a command is required")
    command = argv[0]
    if command not in CMD_CHOICES:
        raise Usage(f"error: unknown command '{command}'")

    options = {
        "command": command,
        "target": None,
        "root": None,
        "allow_empty": False,
        "req": None,
        "format": "slf",
        "check": False,
        "baseline": None,
        "risks": False,
    }
    positionals: list[str] = []
    index = 1
    while index < len(argv):
        arg = argv[index]
        if arg == "--root":
            index += 1
            if index >= len(argv):
                raise Usage("error: --root needs a value")
            options["root"] = argv[index]
        elif arg == "--allow-empty":
            options["allow_empty"] = True
        elif arg == "--req":
            index += 1
            if index >= len(argv):
                raise Usage("error: --req needs a value")
            options["req"] = argv[index]
        elif arg == "--format":
            index += 1
            if index >= len(argv):
                raise Usage("error: --format needs a value")
            options["format"] = argv[index]
        elif arg == "--check":
            options["check"] = True
        elif arg == "--baseline":
            index += 1
            if index >= len(argv):
                raise Usage("error: --baseline needs a value")
            options["baseline"] = argv[index]
        elif arg == "--risks":
            options["risks"] = True
        elif arg.startswith("-") and arg != "-":
            raise Usage(f"error: unknown option '{arg}'")
        else:
            positionals.append(arg)
        index += 1

    if len(positionals) > 1:
        raise Usage(f"error: unexpected argument '{positionals[1]}'")
    options["target"] = positionals[0] if positionals else None
    return options


def validate_options(options: dict) -> None:
    command = options["command"]
    if options["check"] and command != "render":
        raise Usage("--check is only valid with render")
    if options["allow_empty"] and command != "check":
        raise Usage("--allow-empty is only valid with check")
    if options["req"] is not None and command != "ctx":
        raise Usage("--req is only valid with ctx")
    if options["format"] != "slf" and command != "ctx":
        raise Usage("--format is only valid with ctx")
    if options["format"] not in ("slf", "card"):
        raise Usage("--format must be slf or card")
    if options["baseline"] is not None and command != "digest":
        raise Usage("--baseline is only valid with digest")
    if options["risks"] and command != "digest":
        raise Usage("--risks is only valid with digest")
    if options["baseline"] is not None and options["risks"]:
        raise Usage("--risks cannot be combined with --baseline")
    if options["target"] is None:
        raise Usage(f"error: {command} needs a path")


def main(argv: list[str]) -> int:
    try:
        options = parse_args(argv)
        validate_options(options)
    except Usage as exc:
        return fail(str(exc))

    command = options["command"]
    target = options["target"]
    if command == "check":
        return cmd_check(target, options["allow_empty"])
    if command == "hash":
        return cmd_hash(target)
    if command == "ctx":
        return cmd_ctx(target, options["req"], options["format"])
    if command == "render":
        return cmd_render(target, options["check"])
    if command == "index":
        return cmd_index(target)
    if command == "digest":
        return cmd_digest(target, options["root"], options["baseline"], options["risks"])
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
