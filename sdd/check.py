"""Mechanical validation for SDD artifacts.

`check` never judges whether a specification is *good*; it checks that the
artifacts are structurally complete, internally consistent, and traceable to the
behavior pack.  Design judgement is a review, not a validator.

Exit semantics live in the `bp spec` command: 0 clean, 1 violations, 2 unusable root.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sdd.model import (
    CONSTITUTION_SECTIONS,
    LADDER,
    PLAN_SECTIONS,
    SPEC_SECTIONS,
    STATUSES,
    TASKS_SECTIONS,
    VALIDATION_SECTIONS,
    ArtifactError,
    Feature,
    declared_criteria,
    declared_principles,
    declared_quality_gates,
    declared_requirements,
    declared_stories,
    discover_features,
    extract_open_questions,
    find_section,
    heading,
    human_list,
    load_feature,
    mentions_placeholder,
    parse_constitution_check,
    parse_criteria_evidence,
    parse_requirement_evidence,
    parse_tasks,
    parse_unverified_reason,
    read_text,
    split_front_matter,
    split_sections,
    parse_tables,
)
from sdd.workspace import Contract, load_contract, requirements as behavior_requirements

PRIORITIES = {"must", "should", "could", "wont", "won't"}
CHECK_STATUSES = {"PASS", "EXCEPTION", "N/A", "NA", "WAIVED"}


class CheckError(RuntimeError):
    """The root cannot be checked (missing specs/ or unusable pack)."""


@dataclass
class Issue:
    level: str
    code: str
    message: str

    def to_dict(self) -> dict:
        return {"level": self.level, "code": self.code, "message": self.message}


@dataclass
class FeatureCheck:
    feature: Feature
    issues: list[Issue] = field(default_factory=list)
    coverage: dict = field(default_factory=dict)
    contract: Contract | None = None
    open_questions: list[dict] = field(default_factory=list)

    def add(self, level: str, code: str, message: str) -> None:
        self.issues.append(Issue(level, code, message))

    @property
    def errors(self) -> int:
        return sum(1 for issue in self.issues if issue.level == "error")

    @property
    def warnings(self) -> int:
        return sum(1 for issue in self.issues if issue.level == "warning")

    def to_dict(self) -> dict:
        return {
            "feature": self.feature.feature_id,
            "title": self.feature.title,
            "status": self.feature.status or None,
            "phase": self.feature.phase,
            "coverage": self.coverage,
            "contract": self.contract.to_dict() if self.contract else None,
            "open_questions": list(self.open_questions),
            "issues": [issue.to_dict() for issue in self.issues],
            "errors": self.errors,
            "warnings": self.warnings,
        }


@dataclass
class CheckReport:
    root: Path
    constitution_issues: list[Issue] = field(default_factory=list)
    roadmap_issues: list[Issue] = field(default_factory=list)
    features: list[FeatureCheck] = field(default_factory=list)

    @property
    def errors(self) -> int:
        return (
            sum(1 for issue in self.constitution_issues if issue.level == "error")
            + sum(1 for issue in self.roadmap_issues if issue.level == "error")
            + sum(feature.errors for feature in self.features)
        )

    @property
    def warnings(self) -> int:
        return (
            sum(1 for issue in self.constitution_issues if issue.level == "warning")
            + sum(1 for issue in self.roadmap_issues if issue.level == "warning")
            + sum(feature.warnings for feature in self.features)
        )

    @property
    def verified_requirements(self) -> int:
        return sum(int(feature.coverage.get("verified_requirements", 0)) for feature in self.features)

    @property
    def unverified_requirements(self) -> int:
        return sum(int(feature.coverage.get("unverified_requirements", 0)) for feature in self.features)

    def summary_text(self) -> str:
        return (
            f"summary: {len(self.features)} feature(s), "
            f"{self.errors} error(s), {self.warnings} warning(s), "
            f"{self.verified_requirements} verified / "
            f"{self.unverified_requirements} unverified must FR(s)"
        )

    @property
    def open_questions(self) -> list[dict]:
        combined: list[dict] = []
        for feature in self.features:
            for item in feature.open_questions:
                combined.append({
                    "feature": feature.feature.feature_id,
                    **item,
                })
        return combined

    def to_dict(self) -> dict:
        return {
            "root": str(self.root),
            "constitution": {
                "issues": [issue.to_dict() for issue in self.constitution_issues],
            },
            "roadmap": {
                "issues": [issue.to_dict() for issue in self.roadmap_issues],
            },
            "features": [feature.to_dict() for feature in self.features],
            "open_questions": self.open_questions,
            "summary": {
                "features": len(self.features),
                "errors": self.errors,
                "warnings": self.warnings,
                "open_questions": len(self.open_questions),
                "verified_requirements": self.verified_requirements,
                "unverified_requirements": self.unverified_requirements,
            },
        }


def _issues_from_exceptions(level: str, code: str, exc: ArtifactError) -> list[Issue]:
    return [Issue(level, code, message) for message in str(exc).split("; ")]


def _issue(issues: list[Issue], level: str, code: str, message: str) -> None:
    issues.append(Issue(level, code, message))


def _check_sections(
    where: str,
    body: str,
    required: list[str],
    issues: list[Issue],
    code: str,
) -> None:
    sections = split_sections(body)
    names = [name.casefold() for name, _ in sections]
    for name in required:
        if name.casefold() not in names:
            _issue(issues, "error", code, f"{where}: missing `## {name}` section")
    for name in sorted({n for n in names if names.count(n) > 1}):
        _issue(issues, "error", code, f"{where}: duplicate `## {name}` section")


def _check_placeholders(
    where: str, text: str, issues: list[Issue], code: str
) -> None:
    found = mentions_placeholder(text)
    if found:
        _issue(
            issues,
            "error",
            code,
            f"{where}: unresolved placeholder(s): {human_list(found)}",
        )


def _check_front_matter(
    where: str, meta: dict, issues: list[Issue], code: str
) -> None:
    if not meta:
        return
    if not meta.get("feature"):
        _issue(issues, "error", code, f"{where}: front matter needs `feature`")


def check_constitution(root: Path) -> tuple[list[Issue], list[dict], list[dict], dict]:
    issues: list[Issue] = []
    path = root / "specs" / "constitution.md"
    if not path.is_file():
        _issue(issues, "error", "sdd.constitution.missing", f"missing {path}")
        return issues, [], [], {}
    try:
        meta, body = split_front_matter(read_text(path), where=str(path))
    except ArtifactError as exc:
        return _issues_from_exceptions("error", "sdd.constitution.parse", exc), [], [], {}
    if not meta.get("version"):
        _issue(issues, "error", "sdd.constitution.version", f"{path}: missing `version`")
    if not meta.get("ratified"):
        _issue(issues, "error", "sdd.constitution.ratified", f"{path}: missing `ratified`")
    _check_sections(str(path), body, CONSTITUTION_SECTIONS, issues, "sdd.constitution.sections")
    principles = declared_principles(body)
    gates = declared_quality_gates(body)
    if not principles:
        _issue(issues, "error", "sdd.constitution.principles", f"{path}: no `P<n>` principles")
    ids = [principle["id"] for principle in principles]
    for duplicate in sorted({value for value in ids if ids.count(value) > 1}):
        _issue(issues, "error", "sdd.constitution.duplicate", f"{path}: duplicate principle {duplicate}")
    if not gates:
        _issue(issues, "error", "sdd.constitution.gates", f"{path}: no `QG-<n>` quality gates")
    top = heading(body)
    if not top or not top.casefold().startswith("constitution"):
        _issue(issues, "error", "sdd.constitution.heading", f"{path}: first heading must be `# Constitution`")
    return issues, principles, gates, meta


def check_roadmap(root: Path, features: list[Feature]) -> list[Issue]:
    issues: list[Issue] = []
    path = root / "specs" / "roadmap.md"
    if not path.is_file():
        _issue(issues, "error", "sdd.roadmap.missing", f"missing {path}")
        return issues
    try:
        meta, body = split_front_matter(read_text(path), where=str(path))
    except ArtifactError as exc:
        return _issues_from_exceptions("error", "sdd.roadmap.parse", exc)
    del meta

    table = None
    for candidate in parse_tables(body):
        if {"phase", "feature", "status"} <= set(candidate["header"]):
            table = candidate
            break
    if table is None:
        _issue(issues, "error", "sdd.roadmap.table", f"{path}: needs a | Phase | Feature | Status | table")
        return issues

    seen: dict[str, dict] = {}
    for row in table["rows"]:
        feature_id = str(row.get("feature", "")).strip("`* ")
        if not feature_id:
            continue
        if feature_id in seen:
            _issue(issues, "error", "sdd.roadmap.duplicate", f"{path}: duplicate feature {feature_id}")
            continue
        seen[feature_id] = row
        try:
            int(str(row.get("phase", "")).strip("`* "))
        except ValueError:
            _issue(issues, "warning", "sdd.roadmap.phase", f"{path}: {feature_id}: phase is not an integer")

    by_id = {feature.feature_id: feature for feature in features}
    for feature in features:
        if feature.feature_id not in seen:
            _issue(
                issues,
                "error",
                "sdd.roadmap.unlisted",
                f"{path}: feature {feature.feature_id} is not on the roadmap",
            )
            continue
        roadmap_status = str(seen[feature.feature_id].get("status", "")).strip("`* ").casefold()
        if roadmap_status and feature.status and roadmap_status != feature.status:
            _issue(
                issues,
                "error",
                "sdd.roadmap.status",
                f"{path}: {feature.feature_id} is {feature.status!r} in spec.md "
                f"but {roadmap_status!r} on the roadmap",
            )
    for feature_id in seen:
        if feature_id not in by_id:
            _issue(
                issues,
                "error",
                "sdd.roadmap.unknown",
                f"{path}: roadmap lists {feature_id}, which has no specs/ directory",
            )
    return issues


def _check_spec(feature: Feature, check: FeatureCheck) -> None:
    path = feature.directory / "spec.md"
    where = str(path)
    body = feature.spec_body
    if not body:
        return
    if _at_least(feature, "specified"):
        _check_placeholders(where, body, check.issues, "sdd.spec.placeholder")
    _check_sections(where, body, SPEC_SECTIONS, check.issues, "sdd.spec.sections")
    first = heading(body)
    if not first or not first.casefold().startswith("feature"):
        check.add("warning", "sdd.spec.heading", f"{where}: first heading should start with `# Feature:`")

    meta = feature.spec_meta
    if str(meta.get("feature", "")) != feature.feature_id:
        check.add(
            "error",
            "sdd.spec.feature",
            f"{where}: front matter feature {meta.get('feature')!r} does not match the directory",
        )
    if not meta.get("title"):
        check.add("error", "sdd.spec.title", f"{where}: front matter needs `title`")
    status = feature.status
    if status not in STATUSES:
        check.add("error", "sdd.spec.status", f"{where}: status {status!r} is not one of {human_list(STATUSES)}")
    phase = feature.phase
    if phase < 1:
        check.add("error", "sdd.spec.phase", f"{where}: phase must be >= 1")

    requirements = declared_requirements(body)
    stories = declared_stories(body)
    criteria = declared_criteria(body)
    seen: set[str] = set()
    for row in requirements:
        rid = row["id"]
        if rid in seen:
            check.add("error", "sdd.spec.duplicate_requirement", f"{where}: duplicate requirement {rid}")
        seen.add(rid)
        if not row["requirement"]:
            check.add("error", "sdd.spec.empty_requirement", f"{where}: {rid} has no text")
        if row["priority"].casefold() not in PRIORITIES:
            check.add(
                "error",
                "sdd.spec.priority",
                f"{where}: {rid} priority {row['priority']!r} is not must/should/could/wont",
            )
    if not requirements:
        check.add("error", "sdd.spec.requirements", f"{where}: Requirements table has no FR rows")
    story_ids = [row["story"] for row in requirements]
    if _at_least(feature, "specified"):
        for story in stories:
            if story_ids.count(story) == 0:
                check.add("warning", "sdd.spec.empty_story", f"{where}: {story} has no requirement")
        for story in sorted({story for story in story_ids if story and story not in stories}):
            check.add("error", "sdd.spec.story_undefined", f"{where}: requirement story {story!r} is not defined")

    if not criteria:
        if _at_least(feature, "specified"):
            check.add("error", "sdd.spec.criteria", f"{where}: Success criteria table has no SC rows")
    for row in criteria:
        if not row["criterion"]:
            check.add("error", "sdd.spec.empty_criterion", f"{where}: {row['id']} has no criterion")
    ids = [row["id"] for row in criteria]
    for duplicate in sorted({value for value in ids if ids.count(value) > 1}):
        check.add("error", "sdd.spec.duplicate_criterion", f"{where}: duplicate criterion {duplicate}")

    behaviors_path = feature.directory / "behaviors.yaml"
    behaviors_text = ""
    if behaviors_path.is_file():
        try:
            behaviors_text = behaviors_path.read_text(encoding="utf-8")
        except OSError:
            behaviors_text = ""
    check.open_questions = extract_open_questions(
        body,
        behaviors_text=behaviors_text,
        spec_file=f"specs/{feature.feature_id}/spec.md",
        behaviors_file=f"specs/{feature.feature_id}/behaviors.yaml",
    )

    if feature.status in ("accepted",) and not str(meta.get("owner", "")).strip():
        check.add("error", "sdd.spec.owner", f"{where}: accepted features need an owner")
    if feature.status == "accepted":
        for oq in check.open_questions:
            check.add(
                "error",
                "sdd.spec.open_question",
                f"{oq['location']}: accepted with unresolved open question ({oq['id']}): {oq['question']}",
            )

    check.coverage.update({
        "requirements": len(requirements),
        "stories": len(stories),
        "criteria": len(criteria),
    })


def _check_plan(feature: Feature, check: FeatureCheck, principles: list[dict]) -> None:
    path = feature.directory / "plan.md"
    where = str(path)
    body = feature.plan_body
    if not body:
        return
    _check_sections(where, body, PLAN_SECTIONS, check.issues, "sdd.plan.sections")
    if _at_least(feature, "planned"):
        _check_placeholders(where, body, check.issues, "sdd.plan.placeholder")
        reference = str(feature.plan_meta.get("spec", "")).strip()
        if reference != "spec.md":
            check.add("error", "sdd.plan.spec", f"{where}: front matter should pin `spec: spec.md`")
        rows = parse_constitution_check(body)
        if not rows:
            check.add("error", "sdd.plan.constitution", f"{where}: Constitution check table has no rows")
            return
        principle_ids = [principle["id"] for principle in principles]
        named = [row["principle"] for row in rows]
        for principle in principle_ids:
            if principle not in named:
                check.add(
                    "error",
                    "sdd.plan.constitution_missing",
                    f"{where}: principle {principle} is not checked",
                )
        for row in rows:
            if row["principle"] not in principle_ids:
                check.add(
                    "error",
                    "sdd.plan.constitution_unknown",
                    f"{where}: unknown principle {row['principle']!r}",
                )
            if row["status"] not in CHECK_STATUSES:
                check.add(
                    "error",
                    "sdd.plan.constitution_status",
                    f"{where}: {row['principle']} status {row['status']!r} is not "
                    "PASS/EXCEPTION/N-A",
                )
            if row["status"] in {"EXCEPTION", "WAIVED"} and not row["evidence"]:
                check.add(
                    "error",
                    "sdd.plan.constitution_evidence",
                    f"{where}: {row['principle']} is an exception without evidence",
                )


def _check_tasks(feature: Feature, check: FeatureCheck) -> None:
    path = feature.directory / "tasks.md"
    where = str(path)
    body = feature.tasks_body
    if not body:
        return
    _check_sections(where, body, TASKS_SECTIONS, check.issues, "sdd.tasks.sections")
    tasks = parse_tasks(body)
    check.coverage["tasks"] = len(tasks)
    if not _at_least(feature, "tasked"):
        return
    _check_placeholders(where, body, check.issues, "sdd.tasks.placeholder")
    if not tasks:
        check.add("error", "sdd.tasks.empty", f"{where}: no `- [ ] T001 ...` tasks")
    ids = [task["id"] for task in tasks]
    for duplicate in sorted({value for value in ids if ids.count(value) > 1}):
        check.add("error", "sdd.tasks.duplicate", f"{where}: duplicate task {duplicate}")
    requirements = {row["id"] for row in declared_requirements(feature.spec_body)}
    covered: set[str] = set()
    for task in tasks:
        found = set(task["requirements"])
        if not found:
            check.add("error", "sdd.tasks.requirement", f"{where}: {task['id']} cites no requirement")
        for rid in sorted(found - requirements):
            check.add("error", "sdd.tasks.unknown_requirement", f"{where}: {task['id']} cites unknown {rid}")
        covered |= found & requirements
        if not re.search(
            r"`[^`]+[/.][^`]*`|[\w./-]+\.(?:py|md|ya?ml|jsonl?|tsx?|js|toml|txt)\b",
            task["text"],
        ):
            check.add(
                "warning",
                "sdd.tasks.path",
                f"{where}: {task['id']} does not name a file path",
            )
    if _at_least(feature, "tasked"):
        for rid in sorted(requirements - covered):
            check.add("error", "sdd.tasks.uncovered", f"{where}: {rid} has no task")
    if _at_least(feature, "implemented"):
        unfinished = [task["id"] for task in tasks if not task["done"]]
        if unfinished:
            level = "error" if feature.status == "accepted" else "warning"
            check.add(level, "sdd.tasks.open", f"{where}: unfinished task(s): {human_list(unfinished)}")


TEST_REF_RE = re.compile(
    r"([A-Za-z0-9_./-]+\.py)::([A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*)"
)


def _test_references(text: str) -> list[str]:
    return [f"{match.group(1)}::{match.group(2)}" for match in TEST_REF_RE.finditer(text)]


def _resolve_test_reference(
    root: Path,
    reference: str,
    ast_cache: dict[Path, ast.Module | str] | None = None,
) -> str | None:
    path_part, _, selector = reference.partition("::")
    candidate = (root / path_part).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return f"{reference}: path escapes the project root"
    if not candidate.is_file():
        return f"{reference}: file not found"
    cached = ast_cache.get(candidate) if ast_cache is not None else None
    if isinstance(cached, str):
        return f"{reference}: {cached}"
    if cached is not None:
        tree = cached
    else:
        try:
            tree = ast.parse(candidate.read_text(encoding="utf-8"))
        except (OSError, SyntaxError) as exc:
            error = f"cannot parse ({exc})"
            if ast_cache is not None:
                ast_cache[candidate] = error
            return f"{reference}: {error}"
        if ast_cache is not None:
            ast_cache[candidate] = tree

    parts = selector.split("::")
    body = tree.body
    node = None
    for index, part in enumerate(parts):
        node = next(
            (
                item for item in body
                if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and item.name == part
            ),
            None,
        )
        if node is None:
            return f"{reference}: no {part!r}"
        if index < len(parts) - 1:
            if not isinstance(node, ast.ClassDef):
                return f"{reference}: {part!r} is not a class"
            body = node.body
    if isinstance(node, ast.ClassDef):
        if not any(
            isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test")
            for item in node.body
        ):
            return f"{reference}: class has no test method"
    elif node is not None and not node.name.startswith("test"):
        return f"{reference}: function is not a test"
    return None


def _check_evidence(
    root: Path,
    where: str,
    evidence: str,
    check: FeatureCheck,
    ast_cache: dict[Path, ast.Module | str] | None = None,
) -> None:
    for reference in _test_references(evidence):
        problem = _resolve_test_reference(root, reference, ast_cache=ast_cache)
        if problem:
            check.add("error", "sdd.validation.evidence_unresolved", f"{where}: {problem}")


def _requirement_traces(contract: Contract | None, rid: str) -> list[str]:
    if contract is None:
        return []
    traces = {
        str(trace)
        for behavior_id in contract.behaviors_for_requirement(rid)
        for trace in (contract.behaviors[behavior_id].get("examples") or [])
        if str(trace) in contract.corpus
    }
    return sorted(traces)


def _frozen_suite_traces(root: Path, contract: Contract | None) -> tuple[set[str] | None, str | None]:
    if contract is None:
        return None, "no behaviors.yaml"
    suite_path = contract.suite_path(root)
    if suite_path is None:
        return None, "no suite name declared"
    if not suite_path.is_dir():
        return None, f"frozen suite not found at {suite_path}"
    from engine.frozen.suite import SuiteError, load_suite

    try:
        suite = load_suite(suite_path)
    except (SuiteError, OSError, ValueError) as exc:
        return None, f"cannot load frozen suite {suite_path}: {exc}"
    trace_ids = {t.id for t in suite.traces}
    case_ids = {case.trace for case in suite.cases}
    return trace_ids & case_ids, None


def _as_date(value):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _check_contract(feature: Feature, check: FeatureCheck, contract: Contract | None) -> None:
    """Validate the feature's behavior contract and its FR links."""
    if contract is None:
        return
    for error in contract.errors:
        check.add("error", "sdd.contract", error)
    for warning in contract.warnings:
        check.add("warning", "sdd.contract", warning)
    requirements = {row["id"] for row in declared_requirements(feature.spec_body)}
    linked: set[str] = set()
    for behavior_id, behavior in contract.behaviors.items():
        for requirement in behavior_requirements(behavior):
            if requirement not in requirements:
                check.add(
                    "error",
                    "sdd.contract.unknown_requirement",
                    f"{contract.path}: {behavior_id} links unknown requirement {requirement!r}",
                )
            else:
                linked.add(requirement)
        for trace in behavior.get("examples") or []:
            trace = str(trace)
            if trace not in contract.corpus:
                check.add(
                    "error",
                    "sdd.contract.unknown_trace",
                    f"{contract.path}: {behavior_id} example {trace} is not in {contract.corpus_path}",
                )
                continue
            corpus_behavior = contract.corpus[trace].get("behavior")
            if corpus_behavior and str(corpus_behavior) != behavior_id:
                check.add(
                    "error",
                    "sdd.contract.trace_behavior",
                    f"{contract.path}: {trace} belongs to {corpus_behavior}, not {behavior_id}",
                )
    if contract.behaviors:
        requirement_priorities = {
            row["id"]: row["priority"].casefold()
            for row in declared_requirements(feature.spec_body)
        }
        unverified_reqs = {
            row["requirement"]
            for row in parse_requirement_evidence(feature.validation_body)
            if parse_unverified_reason(row["evidence"])
        }
        enforced = _at_least(feature, "implemented")
        for requirement in sorted(requirements - linked):
            if requirement in unverified_reqs:
                continue
            if enforced and requirement_priorities.get(requirement) == "must":
                continue
            check.add(
                "warning",
                "sdd.contract.requirement_unmapped",
                f"{contract.path}: {requirement} has no behavior; add it to a behavior's requirements",
            )
    check.coverage.update({
        "behaviors": len(contract.behaviors),
        "traces": len(contract.corpus),
    })
    # Advisory boundary outcome coverage (does not add errors/warnings for existing packs).
    declared_outcomes = sorted((contract.boundary or {}).get("outcomes") or {})
    missing_boundary_cases: list[dict] = []
    for behavior_id, behavior in sorted(contract.behaviors.items()):
        outcomes_seen = sorted({
            str(contract.corpus[str(tid)].get("outcome") or "")
            for tid in (behavior.get("examples") or [])
            if str(tid) in contract.corpus
        })
        has_error = any(
            any(tok in oc.casefold() for tok in ("error", "fail", "invalid", "4xx", "5xx", "not-found", "denied", "reject"))
            for oc in outcomes_seen
        )
        has_edge = any(
            any(tok in oc.casefold() for tok in ("empty", "edge", "bound", "zero", "limit"))
            for oc in outcomes_seen
        )
        if not has_error and not has_edge:
            missing_boundary_cases.append({
                "behavior": behavior_id,
                "outcomes": outcomes_seen,
                "hint": "consider adding an error, empty-input, or boundary case",
            })
    check.coverage["boundary_coverage"] = {
        "declared_outcomes": declared_outcomes,
        "missing_boundary_cases": missing_boundary_cases,
    }


def _check_validation(
    feature: Feature,
    check: FeatureCheck,
    contract: Contract | None,
    root: Path,
    ast_cache: dict[Path, ast.Module | str] | None = None,
) -> None:
    path = feature.directory / "validation.md"
    where = str(path)
    body = feature.validation_body
    if not body:
        return
    _check_sections(where, body, VALIDATION_SECTIONS, check.issues, "sdd.validation.sections")
    if not _at_least(feature, "implemented"):
        return
    _check_placeholders(where, body, check.issues, "sdd.validation.placeholder")
    requirement_priorities = {
        row["id"]: row["priority"].casefold()
        for row in declared_requirements(feature.spec_body)
    }
    requirements = set(requirement_priorities)
    criteria = {row["id"] for row in declared_criteria(feature.spec_body)}
    rows = parse_requirement_evidence(body)
    seen_rows: set[str] = set()
    mapped: set[str] = set()
    behaviors: set[str] = set()
    traces: set[str] = set()
    must_total = sum(1 for priority in requirement_priorities.values() if priority == "must")
    verified_must = 0
    unverified_must = 0
    unverified_ids: list[str] = []
    require_frozen = feature.status == "accepted"
    frozen_loaded = False
    frozen_traces: set[str] | None = None
    frozen_error: str | None = None
    for row in rows:
        rid = row["requirement"]
        if rid not in requirements:
            check.add("error", "sdd.validation.unknown_requirement", f"{where}: unknown requirement {rid!r}")
            continue
        if rid in seen_rows:
            check.add("error", "sdd.validation.duplicate_row", f"{where}: duplicate validation row for {rid}")
            continue
        seen_rows.add(rid)
        mapped.add(rid)
        if not row["evidence"]:
            check.add("error", "sdd.validation.evidence", f"{where}: {rid} has no evidence")
        else:
            _check_evidence(root, where, row["evidence"], check, ast_cache=ast_cache)
            if requirement_priorities[rid] == "must":
                unverified_reason = parse_unverified_reason(row["evidence"])
                if unverified_reason:
                    unverified_must += 1
                    unverified_ids.append(rid)
                else:
                    corpus_traces = _requirement_traces(contract, rid)
                    if not corpus_traces:
                        check.add(
                            "error",
                            "sdd.validation.unanchored_requirement",
                            f"{where}: {rid} must map to >= 1 TR in behaviors.yaml/corpus.jsonl "
                            "or be explicitly marked `unverified: <reason>`",
                        )
                    elif require_frozen:
                        if not frozen_loaded:
                            frozen_traces, frozen_error = _frozen_suite_traces(root, contract)
                            frozen_loaded = True
                        if frozen_traces is None:
                            check.add(
                                "error",
                                "sdd.validation.missing_frozen_trace",
                                f"{where}: {rid} requires frozen suite "
                                f"{contract.suite_name if contract and contract.suite_name else '<none>'} "
                                f"({frozen_error})",
                            )
                        elif not any(trace_id in frozen_traces for trace_id in corpus_traces):
                            check.add(
                                "error",
                                "sdd.validation.missing_frozen_trace",
                                f"{where}: {rid} TR(s) ({human_list(corpus_traces)}) not found in "
                                f"frozen suite {contract.suite_name}",
                            )
                        else:
                            verified_must += 1
                    else:
                        verified_must += 1
        if contract:
            for behavior_id in contract.behaviors_for_requirement(rid):
                behaviors.add(behavior_id)
                for trace in contract.behaviors[behavior_id].get("examples") or []:
                    traces.add(str(trace))

    for rid in sorted(requirements - mapped):
        check.add("error", "sdd.validation.unmapped", f"{where}: {rid} has no evidence row")

    validation_date = _as_date(feature.validation_meta.get("updated"))
    spec_date = _as_date(feature.spec_meta.get("updated"))
    if validation_date and spec_date and validation_date < spec_date:
        check.add(
            "warning", "sdd.validation.stale",
            f"{where}: updated {validation_date} is older than spec.md ({spec_date})",
        )

    evidence = parse_criteria_evidence(body)
    evidenced: set[str] = set()
    for row in evidence:
        cid = row["criterion"]
        if cid not in criteria:
            check.add("error", "sdd.validation.unknown_criterion", f"{where}: unknown criterion {cid!r}")
            continue
        evidenced.add(cid)
        if not row["evidence"]:
            check.add("error", "sdd.validation.criterion_evidence", f"{where}: {cid} has no evidence")
        else:
            _check_evidence(root, where, row["evidence"], check, ast_cache=ast_cache)
    for cid in sorted(criteria - evidenced):
        check.add("error", "sdd.validation.criterion_unmapped", f"{where}: {cid} has no evidence row")

    check.coverage.update({
        "mapped_requirements": len(mapped),
        "mapped_criteria": len(evidenced),
        "mapped_behaviors": len(behaviors),
        "mapped_traces": len(traces),
        "must_requirements": must_total,
        "verified_requirements": verified_must,
        "unverified_requirements": unverified_must,
        "unverified_requirement_ids": unverified_ids,
    })


def _at_least(feature: Feature, stage: str) -> bool:
    if feature.status in ("draft", "rejected"):
        return feature.status == stage == "draft"
    return LADDER.get(feature.status, -1) >= LADDER[stage]


def _check_feature(
    feature: Feature,
    principles: list[dict],
    contract: Contract | None,
    root: Path,
    ast_cache: dict[Path, ast.Module | str] | None = None,
) -> FeatureCheck:
    check = FeatureCheck(feature=feature, contract=contract)
    for error in feature.errors:
        check.add("error", "sdd.artifact", error)
    for name, meta in (
        ("plan.md", feature.plan_meta),
        ("tasks.md", feature.tasks_meta),
        ("validation.md", feature.validation_meta),
    ):
        _check_front_matter(str(feature.directory / name), meta, check.issues, "sdd.front_matter")
    _check_spec(feature, check)
    _check_plan(feature, check, principles)
    _check_tasks(feature, check)
    _check_contract(feature, check, contract)
    _check_validation(feature, check, contract, root, ast_cache=ast_cache)
    return check


def check_root(root: Path, selected: list[str] | None = None) -> CheckReport:
    root = root.resolve()
    specs = root / "specs"
    if not specs.is_dir():
        raise CheckError(f"{root}: no specs/ directory (run `bp spec init`)")
    all_directories = discover_features(root)
    wanted: set[str] | None = None
    if selected:
        wanted = set()
        for value in selected:
            value = value.rstrip("/")
            value = Path(value).name if "/" in value else value
            matches = [path for path in all_directories if path.name == value]
            if not matches:
                matches = [path for path in all_directories if path.name.startswith(value + "-")]
            if not matches:
                raise CheckError(f"{value}: no such feature under {specs}")
            if len(matches) > 1:
                raise CheckError(f"{value}: ambiguous feature (matches {len(matches)})")
            wanted.add(matches[0].name)
    all_features = [load_feature(path) for path in all_directories]
    features = (
        [feature for feature in all_features if feature.directory.name in wanted]
        if wanted is not None
        else list(all_features)
    )

    constitution_issues, principles, _gates, _meta = check_constitution(root)
    report = CheckReport(root=root)
    report.constitution_issues = constitution_issues
    report.roadmap_issues = check_roadmap(root, all_features)
    ast_cache: dict[Path, ast.Module | str] = {}
    for feature in features:
        contract = load_contract(root, feature)
        report.features.append(_check_feature(feature, principles, contract, root, ast_cache=ast_cache))
    return report


def format_text(report: CheckReport) -> str:
    lines: list[str] = []
    if report.constitution_issues:
        lines.append("constitution:")
        for issue in report.constitution_issues:
            lines.append(f"  {issue.level}: {issue.message}")
    else:
        lines.append("constitution: ok")
    if report.roadmap_issues:
        lines.append("roadmap:")
        for issue in report.roadmap_issues:
            lines.append(f"  {issue.level}: {issue.message}")
    else:
        lines.append("roadmap: ok")
    for feature in report.features:
        status = feature.feature.status or "?"
        coverage = feature.coverage
        contract = feature.contract
        contract_text = ""
        if contract and contract.pack_id:
            contract_text = (
                f", {len(contract.behaviors)} BEH / {len(contract.corpus)} TR"
            )
        lines.append(
            f"{feature.feature.feature_id}: {status} "
            f"[{coverage.get('requirements', 0)} FR, "
            f"{coverage.get('mapped_requirements', 0)} validated, "
            f"{coverage.get('tasks', 0)} tasks{contract_text}]"
        )
        for issue in feature.issues:
            lines.append(f"  {issue.level}: {issue.message}")
    lines.append(report.summary_text())
    return "\n".join(lines)
