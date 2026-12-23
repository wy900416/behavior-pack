"""Scaffolding for the SDD workflow: `init`, `new`, and status transitions."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from sdd.model import (
    FEATURE_DIR_RE,
    FRONT_MATTER_RE,
    STATUSES,
    ArtifactError,
    discover_features,
    read_text,
    split_front_matter,
)

TEMPLATES = Path(__file__).resolve().parent / "templates"


class ScaffoldError(RuntimeError):
    """The requested scaffold cannot be created safely."""


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug or "feature"


def _render(name: str, values: dict[str, str]) -> str:
    path = TEMPLATES / name
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:  # pragma: no cover - packaging fault
        raise ScaffoldError(f"template missing: {path} ({exc})") from exc
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def _write(path: Path, text: str, force: bool) -> None:
    if path.exists() and not force:
        raise ScaffoldError(f"{path} already exists (use --force to overwrite)")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def init(root: Path, force: bool = False) -> list[Path]:
    """Create `specs/constitution.md` and `specs/roadmap.md`."""
    root = root.resolve()
    specs = root / "specs"
    if specs.exists() and not force:
        raise ScaffoldError(f"{specs} already exists (use --force to overwrite its templates)")
    (specs / "systems").mkdir(parents=True, exist_ok=True)
    values = {"DATE": date.today().isoformat()}
    created = []
    for name, target in (
        ("constitution.md", specs / "constitution.md"),
        ("roadmap.md", specs / "roadmap.md"),
    ):
        path = target
        _write(path, _render(name, values), force=force)
        created.append(path)
    print(f"initialized {specs}")
    print("next: bp spec new \"Your first feature\"")
    return created


def _next_number(root: Path) -> int:
    numbers = [
        int(FEATURE_DIR_RE.match(path.name).group(1))
        for path in discover_features(root)
    ]
    return max(numbers, default=0) + 1


def _roadmap_append(root: Path, feature_id: str, phase: int) -> None:
    path = root / "specs" / "roadmap.md"
    if not path.is_file():
        return
    lines = path.read_text(encoding="utf-8").splitlines()
    header_index = None
    for index, line in enumerate(lines):
        if line.strip().startswith("|") and "feature" in line.casefold() and "phase" in line.casefold():
            header_index = index
            break
    row = f"| {phase} | {feature_id} | draft |"
    if header_index is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines += [
            "## Features",
            "",
            "| Phase | Feature | Status |",
            "|---|---|---|",
            row,
        ]
    else:
        end = header_index
        while end + 1 < len(lines) and lines[end + 1].strip().startswith("|"):
            end += 1
        lines.insert(end + 1, row)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def new(
    root: Path,
    title: str,
    slug: str | None = None,
    phase: int = 1,
    owner: str = "unassigned",
    force: bool = False,
) -> Path:
    root = root.resolve()
    if not (root / "specs" / "constitution.md").is_file():
        raise ScaffoldError(f"{root}/specs/constitution.md is missing (run `bp spec init`)")
    if re.match(r"^\s*\d+\s*[-_:.]\s*", title) or re.fullmatch(r"\s*\d+\s*", title):
        raise ScaffoldError(
            "title must not start with a feature number; "
            "use e.g. 'demo', not '003-demo'"
        )
    number = _next_number(root)
    if number > 999:
        raise ScaffoldError("feature numbers are limited to three digits (999)")
    slug = slugify(slug or title)
    if re.match(r"^\d+[-_]", slug):
        raise ScaffoldError(
            "slug must not start with a feature number; "
            "the tool allocates the numeric prefix"
        )
    feature_id = f"{number:03d}-{slug}"
    directory = root / "specs" / feature_id
    if directory.exists() and not force:
        raise ScaffoldError(f"{directory} already exists")
    values = {
        "FEATURE_ID": feature_id,
        "TITLE": title,
        "SLUG": slug,
        "OWNER": owner,
        "DATE": date.today().isoformat(),
        "PHASE": str(phase),
    }
    for name in ("spec.md", "plan.md", "tasks.md", "validation.md"):
        _write(directory / name, _render(name, values), force=force)
    _roadmap_append(root, feature_id, phase)
    print(f"created {directory}")
    print(f"next: bp spec prompt specify {feature_id}")
    return directory


def _set_spec_status(text: str, status: str) -> str:
    match = FRONT_MATTER_RE.match(text)
    if not match:
        raise ArtifactError("spec.md: missing front matter")
    block = match.group(1)
    if re.search(r"^status\s*:.*$", block, re.M):
        block = re.sub(r"^status\s*:.*$", f"status: {status}", block, count=1, flags=re.M)
    else:
        block = block.rstrip() + f"\nstatus: {status}"
    block = re.sub(
        r"^updated\s*:.*$",
        f"updated: {date.today().isoformat()}",
        block,
        count=1,
        flags=re.M,
    )
    return text[: match.start(1)] + block + text[match.end(1):]


def _set_roadmap_status(root: Path, feature_id: str, status: str) -> bool:
    path = root / "specs" / "roadmap.md"
    if not path.is_file():
        return False
    lines = path.read_text(encoding="utf-8").splitlines()
    pattern = re.compile(
        r"^(\|\s*[^|]*\|\s*`?" + re.escape(feature_id) + r"`?\s*\|\s*)([^|]*)(\|\s*)$"
    )
    changed = False
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            lines[index] = match.group(1) + status + " " + match.group(3)
            changed = True
            break
    if changed:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return changed


STATUS_ORDER = ("draft", "specified", "planned", "tasked", "implemented", "accepted")


def _accepted_errors(report) -> list[str]:
    messages = [issue.message for issue in report.features[0].issues if issue.level == "error"]
    for group in (report.constitution_issues, report.roadmap_issues):
        messages += [issue.message for issue in group if issue.level == "error"]
    return messages


def set_status(
    root: Path,
    feature_id: str,
    status: str,
    force: bool = False,
    evidence_path: str | Path | None = None,
    exceptions_path: str | Path | None = None,
    today: date | None = None,
    acceptance_evaluator=None,
) -> Path:
    root = root.resolve()
    status = status.casefold()
    if status not in STATUSES:
        raise ScaffoldError(f"status must be one of {', '.join(STATUSES)}")
    feature_id = feature_id.rstrip("/")
    directory = root / "specs" / feature_id
    if not directory.is_dir():
        candidates = [
            path for path in discover_features(root) if path.name.startswith(feature_id + "-")
        ]
        if len(candidates) != 1:
            raise ScaffoldError(f"{feature_id}: no unique feature under {root / 'specs'}")
        directory = candidates[0]
    spec = directory / "spec.md"
    if not spec.is_file():
        raise ScaffoldError(f"{spec} is missing")
    text = read_text(spec)
    meta, _ = split_front_matter(text, where=str(spec))
    current = str(meta.get("status") or "")
    if current in STATUS_ORDER and status in STATUS_ORDER:
        if STATUS_ORDER.index(status) < STATUS_ORDER.index(current) and not force:
            raise ScaffoldError(
                f"refusing to move {current} -> {status} backwards; pass --force"
            )

    roadmap = root / "specs" / "roadmap.md"
    roadmap_text = roadmap.read_text(encoding="utf-8") if roadmap.is_file() else None
    spec.write_text(_set_spec_status(text, status), encoding="utf-8", newline="\n")
    _set_roadmap_status(root, directory.name, status)

    if status == "accepted":
        from sdd.check import CheckError, check_root

        try:
            report = check_root(root, [directory.name])
        except CheckError as exc:
            spec.write_text(text, encoding="utf-8", newline="\n")
            if roadmap_text is not None:
                roadmap.write_text(roadmap_text, encoding="utf-8", newline="\n")
            raise ScaffoldError(f"refusing accepted: {exc}") from exc
        if report.errors:
            messages = _accepted_errors(report)
            if not force:
                spec.write_text(text, encoding="utf-8", newline="\n")
                if roadmap_text is not None:
                    roadmap.write_text(roadmap_text, encoding="utf-8", newline="\n")
                first = messages[0] if messages else "see `bp spec check`"
                raise ScaffoldError(
                    f"refusing accepted: {report.errors} error(s); first: {first}"
                )
            print(f"forced: accepted with {report.errors} error(s)")
        elif acceptance_evaluator is None:
            if not force:
                spec.write_text(text, encoding="utf-8", newline="\n")
                if roadmap_text is not None:
                    roadmap.write_text(roadmap_text, encoding="utf-8", newline="\n")
                raise ScaffoldError(
                    "refusing accepted: no acceptance evaluator configured; "
                    "pass acceptance_evaluator or run `bp spec status`"
                )
            print(
                "forced: accepted without acceptance evaluator; "
                "local override only, not trusted acceptance"
            )
        else:
            decision = acceptance_evaluator(
                root,
                directory.name,
                evidence_path=evidence_path,
                exceptions_path=exceptions_path,
                today=today,
            )
            if not decision.ok:
                if not force:
                    spec.write_text(text, encoding="utf-8", newline="\n")
                    if roadmap_text is not None:
                        roadmap.write_text(roadmap_text, encoding="utf-8", newline="\n")
                    first = decision.errors[0] if decision.errors else "acceptance gate failed"
                    raise ScaffoldError(
                        f"refusing accepted: {len(decision.errors)} acceptance error(s); "
                        f"first: {first}"
                    )
                print(
                    f"forced: accepted with {len(decision.errors)} acceptance error(s); "
                    "local override only, not trusted acceptance"
                )
            elif decision.ordinary:
                print(
                    f"accepted: ordinary verification pass "
                    f"(evidence {decision.evidence_id})"
                )
            else:
                ids = ", ".join(
                    str(item.get("id") or "?") for item in decision.exceptions
                ) or "authorized waiver"
                print(
                    f"accepted with exceptions: {ids} "
                    f"(evidence {decision.evidence_id}; not an ordinary pass)"
                )
    print(f"{directory.name}: status -> {status}")
    return directory

