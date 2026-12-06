"""Traceability matrix: requirement -> story / tasks / behavior / trace.

Behavior and trace links are derived from `specs/<feature>/behaviors.yaml`; the
validation record only carries evidence rows. There is no separate FR -> BEH
mapping table to maintain.
"""

from __future__ import annotations

from pathlib import Path

from sdd.model import (
    FEATURE_DIR_RE,
    ArtifactError,
    Feature,
    declared_criteria,
    declared_requirements,
    load_feature,
    parse_criteria_evidence,
    parse_requirement_evidence,
    parse_tasks,
)
from sdd.workspace import Contract, load_contract, resolve_feature


def trace_feature(feature: Feature, contract: Contract | None = None) -> dict:
    requirements = declared_requirements(feature.spec_body)
    criteria = declared_criteria(feature.spec_body)
    tasks = parse_tasks(feature.tasks_body)
    evidence = {
        row["requirement"]: row["evidence"]
        for row in parse_requirement_evidence(feature.validation_body)
    }
    criteria_evidence = {
        row["criterion"]: row["evidence"]
        for row in parse_criteria_evidence(feature.validation_body)
    }

    rows = []
    for requirement in requirements:
        rid = requirement["id"]
        task_ids = [task["id"] for task in tasks if rid in task["requirements"]]
        behaviors = contract.behaviors_for_requirement(rid) if contract else []
        traces = sorted({
            str(trace)
            for behavior_id in behaviors
            for trace in (contract.behaviors[behavior_id].get("examples") or [])
        })
        row_evidence = evidence.get(rid, "")
        rows.append({
            "requirement": rid,
            "text": requirement["requirement"],
            "priority": requirement["priority"],
            "story": requirement["story"],
            "tasks": task_ids,
            "behaviors": behaviors,
            "traces": traces,
            "evidence": row_evidence,
            "validated": bool(row_evidence.strip()),
        })

    executable = bool(contract and contract.behaviors)
    for row in rows:
        row["complete"] = bool(row["tasks"]) and row["validated"] and (
            (bool(row["behaviors"]) and bool(row["traces"])) if executable else True
        )

    criterion_rows = [
        {
            "criterion": criterion["id"],
            "text": criterion["criterion"],
            "evidence": criteria_evidence.get(criterion["id"], ""),
            "covered": bool(criteria_evidence.get(criterion["id"], "").strip()),
        }
        for criterion in criteria
    ]

    total = len(rows)
    return {
        "feature": feature.feature_id,
        "title": feature.title,
        "status": feature.status or None,
        "contract": contract.to_dict() if contract else None,
        "requirements": rows,
        "criteria": criterion_rows,
        "coverage": {
            "requirements": total,
            "with_tasks": sum(1 for row in rows if row["tasks"]),
            "with_evidence": sum(1 for row in rows if row["validated"]),
            "with_behavior": sum(1 for row in rows if row["behaviors"]),
            "with_trace": sum(1 for row in rows if row["traces"]),
            "criteria": len(criterion_rows),
            "criteria_with_evidence": sum(1 for row in criterion_rows if row["covered"]),
            "complete": sum(1 for row in rows if row["complete"]),
        },
        "gaps": [
            {"requirement": row["requirement"], "missing": missing}
            for row in rows
            if (missing := [name for name, ok in (
                ("task", bool(row["tasks"])),
                ("evidence", row["validated"]),
                *([("behavior", bool(row["behaviors"])), ("trace", bool(row["traces"]))] if executable else []),
            ) if not ok])
        ],
    }


def trace_root(root: Path, selected: list[str] | None = None) -> dict:
    root = root.resolve()
    specs = root / "specs"
    if not specs.is_dir():
        raise ArtifactError(f"{root}: no specs/ directory (run `bp spec init`)")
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
            wanted.add(resolve_feature(root, value).feature_id)
        directories = [path for path in directories if path.name in wanted]
    features = []
    for directory in directories:
        feature = load_feature(directory)
        if not feature.spec_body:
            continue
        contract = load_contract(root, feature)
        features.append(trace_feature(feature, contract))
    summary = {
        "features": len(features),
        "executable_features": sum(1 for item in features if item["contract"] and item["contract"]["behaviors"]),
        "requirements": sum(item["coverage"]["requirements"] for item in features),
        "complete": sum(item["coverage"]["complete"] for item in features),
        "criteria": sum(item["coverage"]["criteria"] for item in features),
        "criteria_with_evidence": sum(
            item["coverage"]["criteria_with_evidence"] for item in features
        ),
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
        f"(task + evidence; executable features also need behavior + trace); "
        f"{summary['criteria_with_evidence']}/{summary['criteria']} criteria have evidence"
    )
    return "\n".join(lines)
