"""Parsing model for SDD artifacts (spec / plan / tasks / validation).

The format is deliberately plain Markdown with a small YAML front matter and
tables.  Everything here is deterministic and side-effect free; the validators
in `sdd.check` decide what a violation means.

Artifact layout:

    specs/
      constitution.md
      roadmap.md
      systems/
        <system>.boundary.yaml      # shared boundary
      001-feature-slug/
        spec.md                     # FR/SC
        plan.md
        tasks.md
        validation.md               # evidence only; FR -> BEH is via behaviors
        behaviors.yaml              # optional executable contract
        corpus.jsonl                # optional traces
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def safe_load_yaml(text: str):
    """Parse YAML using libyaml's CSafeLoader when available."""
    return yaml.load(text, Loader=_YAML_LOADER)

STATUSES = [
    "draft",
    "specified",
    "planned",
    "tasked",
    "implemented",
    "accepted",
    "rejected",
]

# Higher index means further through the workflow.  `rejected` is terminal and
# deliberately not comparable with the ladder.
LADDER = {
    name: index
    for index, name in enumerate(status for status in STATUSES if status != "rejected")
}

FEATURE_DIR_RE = re.compile(r"^(\d{3})-([a-z0-9][a-z0-9-]*)$")
FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
SECTION_RE = re.compile(r"^##\s+(.+?)\s*$")
FR_ID_RE = re.compile(r"\bFR-(\d{3,})\b")
SC_ID_RE = re.compile(r"\bSC-(\d{3,})\b")
US_ID_RE = re.compile(r"\bUS-(\d{3,})\b")
PRINCIPLE_RE = re.compile(r"^###\s+(P\d{1,2})\b(?:[ \t]*[—:-])?[ \t]*(.*?)\s*$", re.M)
QUALITY_GATE_RE = re.compile(r"^\s*[-*]\s+(QG-\d{1,3})\s*[:—-]\s*(.+?)\s*$", re.M)
STORY_RE = re.compile(r"^###\s+(US-\d{3,})\b[^\n]*$", re.M)
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|FIXME|NEEDS CLARIFICATION)\b")

SPEC_SECTIONS = [
    "Why",
    "Users",
    "User stories",
    "Requirements",
    "Success criteria",
    "Non-goals",
    "Open questions",
]
PLAN_SECTIONS = ["Summary", "Technical context", "Constitution check"]
TASKS_SECTIONS = ["Tasks"]
VALIDATION_SECTIONS = ["Strategy", "Evidence", "Success criteria evidence", "Commands"]
CONSTITUTION_SECTIONS = ["Mission", "Principles", "Quality gates", "Non-goals"]


class ArtifactError(ValueError):
    """An artifact cannot be read or parsed at all."""


def split_front_matter(text: str, where: str = "<text>") -> tuple[dict, str]:
    """Return (front matter mapping, body).  Missing front matter is an error."""
    match = FRONT_MATTER_RE.match(text)
    if not match:
        raise ArtifactError(f"{where}: missing YAML front matter (`---` block)")
    try:
        data = safe_load_yaml(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise ArtifactError(f"{where}: invalid front matter ({exc})") from exc
    if not isinstance(data, dict):
        raise ArtifactError(f"{where}: front matter must be a mapping")
    body = text[match.end():]
    if not body.strip():
        raise ArtifactError(f"{where}: empty body")
    return data, body


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ArtifactError(f"{path}: {exc}") from exc


def heading(body: str) -> str | None:
    for line in body.splitlines():
        match = re.match(r"^#\s+(.+?)\s*$", line)
        if match:
            return match.group(1)
    return None


def split_sections(body: str) -> list[tuple[str, str]]:
    """Split a body on level-2 headings.

    A `##` that appears before any heading is ignored.  Duplicate headings are
    preserved so the caller can flag them.
    """
    sections: list[tuple[str, list[str]]] = []
    for line in body.splitlines():
        match = SECTION_RE.match(line)
        if match:
            sections.append((match.group(1).strip(), []))
        elif sections:
            sections[-1][1].append(line)
    return [(title, "\n".join(lines).strip()) for title, lines in sections]


def find_section(body: str, title: str) -> str | None:
    wanted = title.casefold()
    for name, text in split_sections(body):
        if name.casefold() == wanted:
            return text
    return None


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def parse_tables(text: str) -> list[dict]:
    """Parse Markdown pipe tables into a list of {header: cell} mappings.

    The first row is the header, the second row is expected to be a separator.
    Tables with fewer than two rows or mismatched widths are skipped.
    """
    tables: list[dict] = []
    block: list[list[str]] = []

    def flush() -> None:
        if len(block) >= 2 and all(
            len(row) == len(block[0]) for row in block
        ):
            header = [_normalize_header(cell) for cell in block[0]]
            rows = [
                dict(zip(header, row))
                for row in block[2:]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in row)
            ]
            tables.append({"header": header, "rows": rows})
        block.clear()

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            block.append(_cells(stripped))
        else:
            flush()
    flush()
    return tables


def _normalize_header(cell: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", cell.strip().strip("`*_ ").casefold()).strip("_")


def find_table(text: str, *required: str) -> dict | None:
    wanted = {_normalize_header(name) for name in required}
    for table in parse_tables(text):
        if wanted <= set(table["header"]):
            return table
    return None


def _stringify(value) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value).strip()


def declared_requirements(spec_body: str) -> list[dict]:
    """Rows of the Requirements table, normalized to id/text/priority/story."""
    section = find_section(spec_body, "Requirements") or ""
    table = find_table(section, "id", "requirement", "priority", "story")
    if not table:
        return []
    rows = []
    for row in table["rows"]:
        rid = _stringify(row.get("id")).strip("`* ")
        if not FR_ID_RE.fullmatch(rid):
            continue
        rows.append({
            "id": rid,
            "requirement": _stringify(row.get("requirement")),
            "priority": _stringify(row.get("priority")) or "must",
            "story": _stringify(row.get("story")).strip("`* "),
        })
    return rows


def declared_criteria(spec_body: str) -> list[dict]:
    section = find_section(spec_body, "Success criteria") or ""
    table = find_table(section, "id", "criterion")
    if not table:
        return []
    rows = []
    for row in table["rows"]:
        cid = _stringify(row.get("id")).strip("`* ")
        if not SC_ID_RE.fullmatch(cid):
            continue
        rows.append({
            "id": cid,
            "criterion": _stringify(row.get("criterion")),
            "verification": _stringify(row.get("how_verified") or row.get("verification")),
        })
    return rows


def declared_stories(spec_body: str) -> list[str]:
    section = find_section(spec_body, "User stories") or ""
    return [m.group(1) for m in STORY_RE.finditer(section)]


def declared_principles(constitution_body: str) -> list[dict]:
    section = find_section(constitution_body, "Principles") or ""
    principles = []
    for match in PRINCIPLE_RE.finditer(section):
        principles.append({"id": match.group(1), "title": match.group(2).strip()})
    return principles


def declared_quality_gates(constitution_body: str) -> list[dict]:
    section = find_section(constitution_body, "Quality gates") or ""
    return [
        {"id": m.group(1), "text": m.group(2).strip()}
        for m in QUALITY_GATE_RE.finditer(section)
    ]


def parse_tasks(tasks_body: str) -> list[dict]:
    """Checklist tasks: `- [ ] T001 ...`.

    `T-001` and bold markers are accepted.  Every task keeps its raw line so a
    warning can quote it.
    """
    tasks = []
    for line in tasks_body.splitlines():
        match = re.match(
            r"^\s*[-*]\s+\[([ xX])\]\s+(?:\*\*|`)?T-?(\d{3,})(?:\*\*|`)?\s+(.+?)\s*$",
            line,
        )
        if not match:
            continue
        body = match.group(3)
        tasks.append({
            "id": f"T{match.group(2)}",
            "done": match.group(1).casefold() == "x",
            "text": body,
            "requirements": sorted({f"FR-{value}" for value in FR_ID_RE.findall(body)}),
            "line": line.strip(),
        })
    return tasks


def parse_constitution_check(plan_body: str) -> list[dict]:
    section = find_section(plan_body, "Constitution check") or ""
    table = find_table(section, "principle", "status", "evidence")
    if not table:
        return []
    return [
        {
            "principle": _stringify(row.get("principle")).strip("`* "),
            "status": _stringify(row.get("status")).strip("`* ").upper(),
            "evidence": _stringify(row.get("evidence")),
        }
        for row in table["rows"]
    ]


UNVERIFIED_RE = re.compile(
    r"(?:^|[;\n])\s*`?unverified\s*:\s*([^;\n`]+)`?",
    re.I,
)


def parse_unverified_reason(evidence: str) -> str | None:
    """Return the explicit reason if an evidence cell declares `unverified: <reason>`."""
    if not evidence:
        return None
    match = UNVERIFIED_RE.search(evidence)
    if not match:
        return None
    reason = match.group(1).strip()
    return reason or None


def parse_requirement_evidence(validation_body: str) -> list[dict]:
    """Rows of the Evidence table.

    Behavior and trace are derived from `behaviors.yaml`, not repeated here.
    """
    section = find_section(validation_body, "Evidence") or ""
    table = find_table(section, "requirement", "evidence")
    if not table:
        return []
    return [
        {
            "requirement": _stringify(row.get("requirement")).strip("`* "),
            "evidence": _stringify(row.get("evidence")),
        }
        for row in table["rows"]
    ]


def parse_criteria_evidence(validation_body: str) -> list[dict]:
    section = find_section(validation_body, "Success criteria evidence") or ""
    table = find_table(section, "criterion", "evidence")
    if not table:
        return []
    return [
        {
            "criterion": _stringify(row.get("criterion")).strip("`* "),
            "evidence": _stringify(row.get("evidence")),
        }
        for row in table["rows"]
    ]


def mentions_placeholder(text: str) -> list[str]:
    return sorted(set(m.group(0) for m in PLACEHOLDER_RE.finditer(text)))


_OPEN_Q_HEADING_RE = re.compile(r"^(#{1,6})\s+Open\s+Questions?\b.*$", re.I)
_ANY_HEADING_RE = re.compile(r"^(#{1,6})\s+")
_UNCHECKED_TASK_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\[\s\]\s+(.*\S)\s*$")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+(?!\[[xX]\])(.*\S)\s*$")
_OQ_PLACEHOLDER_RE = re.compile(r"(?:\b(?:TODO|TBD|FIXME|NEEDS CLARIFICATION)\b|\?\?\?)")
_NONE_LINE_RE = re.compile(r"^(?:\(?none\)?|n/?a|-|—|无|暂无)\.?$", re.I)


def extract_open_questions(
    spec_body: str,
    *,
    behaviors_text: str = "",
    spec_file: str = "spec.md",
    behaviors_file: str = "behaviors.yaml",
) -> list[dict]:
    """Extract unresolved open questions, unchecked tasks, and placeholders.

    Detects:
      1. Any heading level matching `Open Question(s)`: unchecked task items
         (`- [ ]` / `1. [ ]`) and non-empty unresolved bullets/numbered items.
      2. Any unchecked task item (`- [ ]` / `1. [ ]`) anywhere in `spec.md`.
      3. `TBD` / `TODO` / `FIXME` / `NEEDS CLARIFICATION` / `???` in
         `Requirements` or `Open questions` sections, or in `behaviors.yaml`.
    """
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(location: str, question: str) -> None:
        cleaned = question.strip()
        if not cleaned:
            return
        key = (location, cleaned)
        if key not in seen:
            seen.add(key)
            found.append(key)

    lines = spec_body.splitlines()
    in_oq_level: int | None = None
    in_req_level: int | None = None
    in_fence = False

    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        hmatch = _ANY_HEADING_RE.match(line)
        if hmatch:
            level = len(hmatch.group(1))
            if in_oq_level is not None and level <= in_oq_level:
                in_oq_level = None
            if in_req_level is not None and level <= in_req_level:
                in_req_level = None
            if _OPEN_Q_HEADING_RE.match(line):
                in_oq_level = level
                continue
            if re.match(r"^#{1,6}\s+Requirements\b", line, re.I):
                in_req_level = level
                continue

        loc = f"{spec_file}:{lineno}"
        tmatch = _UNCHECKED_TASK_RE.match(line)
        if tmatch:
            add(loc, tmatch.group(1))
            continue

        if in_oq_level is not None:
            lmatch = _LIST_ITEM_RE.match(line)
            if lmatch:
                text = lmatch.group(1).strip()
                # Ignore markdown checked items already skipped, and "none" placeholders.
                if text and not _NONE_LINE_RE.match(text):
                    add(loc, text)
                continue
            if _OQ_PLACEHOLDER_RE.search(line):
                add(loc, stripped)
                continue
        elif in_req_level is not None and _OQ_PLACEHOLDER_RE.search(line):
            add(loc, stripped)
            continue

        # Catch explicit `???` anywhere outside fenced blocks in spec.md.
        if "???" in line:
            add(loc, stripped)

    if behaviors_text:
        for lineno, line in enumerate(behaviors_text.splitlines(), 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if _OQ_PLACEHOLDER_RE.search(line):
                add(f"{behaviors_file}:{lineno}", stripped)

    return [
        {"id": f"OQ-{idx:03d}", "location": loc, "question": q}
        for idx, (loc, q) in enumerate(found, 1)
    ]


def human_list(values) -> str:
    values = list(values)
    if not values:
        return "-"
    return ", ".join(values)


@dataclass
class Feature:
    """One `specs/NNN-slug/` feature record and the parsed artifacts."""

    directory: Path
    feature_id: str
    spec_path: Path
    plan_path: Path
    tasks_path: Path
    validation_path: Path
    errors: list[str] = field(default_factory=list)
    spec_meta: dict = field(default_factory=dict)
    spec_body: str = ""
    plan_meta: dict = field(default_factory=dict)
    plan_body: str = ""
    tasks_meta: dict = field(default_factory=dict)
    tasks_body: str = ""
    validation_meta: dict = field(default_factory=dict)
    validation_body: str = ""

    @property
    def status(self) -> str:
        return _stringify(self.spec_meta.get("status")).casefold()

    @property
    def title(self) -> str:
        return _stringify(self.spec_meta.get("title")) or self.feature_id

    @property
    def phase(self) -> int:
        try:
            return int(self.spec_meta.get("phase", 1))
        except (TypeError, ValueError):
            return 1

    def artifacts(self) -> dict[str, str]:
        return {
            "spec.md": self.spec_body,
            "plan.md": self.plan_body,
            "tasks.md": self.tasks_body,
            "validation.md": self.validation_body,
        }


def load_feature(directory: Path) -> Feature:
    feature = Feature(
        directory=directory,
        feature_id=directory.name,
        spec_path=directory / "spec.md",
        plan_path=directory / "plan.md",
        tasks_path=directory / "tasks.md",
        validation_path=directory / "validation.md",
    )
    for key, path, meta_attr, body_attr in (
        ("spec", feature.spec_path, "spec_meta", "spec_body"),
        ("plan", feature.plan_path, "plan_meta", "plan_body"),
        ("tasks", feature.tasks_path, "tasks_meta", "tasks_body"),
        ("validation", feature.validation_path, "validation_meta", "validation_body"),
    ):
        if not path.is_file():
            feature.errors.append(f"{feature.feature_id}: missing `{path.name}`")
            continue
        try:
            meta, body = split_front_matter(read_text(path), where=str(path))
        except ArtifactError as exc:
            feature.errors.append(str(exc))
            continue
        setattr(feature, meta_attr, meta)
        setattr(feature, body_attr, body)
    if feature.spec_body and not feature.spec_meta.get("feature"):
        feature.errors.append(
            f"{feature.spec_path}: front matter needs `feature: {feature.feature_id}`"
        )
    for name, meta in (
        ("plan.md", feature.plan_meta),
        ("tasks.md", feature.tasks_meta),
        ("validation.md", feature.validation_meta),
    ):
        if meta and not meta.get("feature"):
            feature.errors.append(f"{feature.directory / name}: front matter needs `feature`")
    return feature


def discover_features(root: Path) -> list[Path]:
    specs = root / "specs"
    if not specs.is_dir():
        return []
    return sorted(
        (path for path in specs.iterdir() if path.is_dir() and FEATURE_DIR_RE.match(path.name)),
        key=lambda path: path.name,
    )

