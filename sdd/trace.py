"""Traceability matrix: requirement -> story / tasks / validation / behavior."""

from __future__ import annotations

from pathlib import Path

from sdd.check import PackIndex, load_pack_index
from sdd.model import (
    BEH_ID_RE,
    FEATURE_DIR_RE,
    TRACE_ID_RE,
    Feature,
    declared_criteria,
    declared_requirements,
    load_feature,
    parse_criteria_evidence,
    parse_tasks,
    parse_validation_mapping,
)


def trace_feature(feature: Feature) -> dict:
    requirements = declared_requirements(feature.spec_body)
    criteria = declared_criteria(feature.spec_body)
    tasks = parse_tasks(feature.tasks_body)
    mapping = parse_validation_mapping(feature.validation_body)
    evidence = {row["criterion"]: row["evidence"] for row in parse_criteria_evidence(feature.validation_body)}

    rows = []
    for requirement in requirements:
        rid = requirement["id"]
        task_ids = [task["id"] for task in tasks if rid in task["requirements"]]
        validation = [row for row in mapping if row["requirement"] == rid]
        behaviors = sorted({b for row in validation for b in BEH_ID_RE.findall(row["behavior"])})
        traces = sorted({t for row in validation for t in TRACE_ID_RE.findall(row["trace"])})
        rows.append({
            "requirement": rid,
            "text": requirement["requirement"],
            "priority": requirement["priority"],
            "story": requirement["story"],
            "tasks": task_ids,
            "behaviors": behaviors,
            "traces": traces,
            "validated": bool(validation),
        })

    executable = any(row["behaviors"] for row in rows)
    for row in rows:
        row["complete"] = bool(row["tasks"]) and row["validated"] and (
            (bool(row["behaviors"]) and bool(row["traces"])) if executable else True
        )

    criterion_rows = [
        {
            "criterion": criterion["id"],
            "text": criterion["criterion"],
            "evidence": evidence.get(criterion["id"], ""),
            "covered": bool(evidence.get(criterion["id"], "").strip()),
        }
        for criterion in criteria
    ]

    total = len(rows)
    with_tasks = sum(1 for row in rows if row["tasks"])
    with_validation = sum(1 for row in rows if row["validated"])
    with_behavior = sum(1 for row in rows if row["behaviors"])
    with_trace = sum(1 for row in rows if row["traces"])
    return {
        "feature": feature.feature_id,
        "title": feature.title,
        "status": feature.status or None,
        "requirements": rows,
        "criteria": criterion_rows,
        "coverage": {
            "requirements": total,
            "with_tasks": with_tasks,
            "with_validation": with_validation,
            "with_behavior": with_behavior,
            "with_trace": with_trace,
            "criteria": len(criterion_rows),
            "criteria_with_evidence": sum(1 for row in criterion_rows if row["covered"]),
            "complete": sum(1 for row in rows if row["complete"]),
        },
        "gaps": [
            {"requirement": row["requirement"], "missing": missing}
            for row in rows
            if (missing := [name for name, ok in (
                ("task", bool(row["tasks"])),
                ("validation", row["validated"]),
                *([("behavior", bool(row["behaviors"])), ("trace", bool(row["traces"]))] if executable else []),
            ) if not ok])
        ],
    }


def trace_root(
    root: Path,
    selected: list[str] | None = None,
    pack_root: Path | None = None,
) -> dict:
    root = root.resolve()
    specs = root / "specs"
    if not specs.is_dir():
        raise ValueError(f"{root}: no specs/ directory (run `python3 -m sdd init`)")
    directories = sorted(
        (
            path for path in specs.iterdir()
            if path.is_dir() and FEATURE_DIR_RE.match(path.name)
        ),
        key=lambda path: path.name,
    )
    if selected:
        wanted = set()
        for value in selected:
            value = Path(value.rstrip("/")).name
            matches = [path for path in directories if path.name == value or path.name.startswith(value + "-")]
            if len(matches) != 1:
                raise ValueError(f"{value}: no unique feature under {root / 'specs'}")
            wanted.add(matches[0].name)
        directories = [path for path in directories if path.name in wanted]
    features = []
    for directory in directories:
        feature = load_feature(directory)
        if feature.spec_body:
            features.append(trace_feature(feature))
    pack: PackIndex = load_pack_index(root, pack_root)
    summary = {
        "features": len(features),
        "requirements": sum(item["coverage"]["requirements"] for item in features),
        "complete": sum(item["coverage"]["complete"] for item in features),
        "criteria": sum(item["coverage"]["criteria"] for item in features),
        "criteria_with_evidence": sum(
            item["coverage"]["criteria_with_evidence"] for item in features
        ),
        "pack": pack.to_dict(),
    }
    return {"root": str(root), "features": features, "summary": summary}


def format_text(report: dict) -> str:
    lines: list[str] = []
    for feature in report["features"]:
        lines.append(
            f"{feature['feature']} [{feature['status'] or '?'}] "
            f"{feature['coverage']['complete']}/{feature['coverage']['requirements']} "
            "requirements complete"
        )
        lines.append("")
        lines.append("| Requirement | Story | Tasks | Behaviors | Traces |")
        lines.append("|---|---|---|---|---|")
        for row in feature["requirements"]:
            lines.append(
                "| {req} | {story} | {tasks} | {behaviors} | {traces} |".format(
                    req=row["requirement"],
                    story=row["story"] or "-",
                    tasks=", ".join(row["tasks"]) or "-",
                    behaviors=", ".join(row["behaviors"]) or "-",
                    traces=", ".join(row["traces"]) or "-",
                )
            )
        if feature["gaps"]:
            lines.append("")
            for gap in feature["gaps"]:
                lines.append(f"gap: {gap['requirement']} missing {', '.join(gap['missing'])}")
        lines.append("")
    summary = report["summary"]
    lines.append(
        f"summary: {summary['complete']}/{summary['requirements']} requirements complete "
        f"(task + validation; executable features also need behavior + trace); "
        f"{summary['criteria_with_evidence']}/{summary['criteria']} criteria have evidence"
    )
    return "\n".join(lines)
