"""Agent prompts for each SDD stage.

This module is the Spec Kit "command" analogue: instead of slash commands, it
emits a stage prompt that works with any coding agent. It never calls a model.
The default prompt is brief and points at the feature artifacts so an agent can
read only what it needs; ``mode="full"`` embeds the constitution and every
artifact body for a standalone, self-contained prompt.
"""

from __future__ import annotations

import re
from pathlib import Path

from sdd.model import (
    ArtifactError,
    Feature,
    declared_criteria,
    declared_principles,
    declared_requirements,
    find_section,
    load_feature,
    mentions_placeholder,
    parse_criteria_evidence,
    parse_requirement_evidence,
    parse_tasks,
    read_text,
)
from sdd.workspace import resolve_feature

STAGES = ["specify", "clarify", "plan", "tasks", "implement", "validate", "accept"]
PROMPT_MODES = ("brief", "full")

STAGE_FOR_STATUS = {
    "draft": "specify",
    "specified": "plan",
    "planned": "tasks",
    "tasked": "implement",
    "implemented": "validate",
}

STAGE_INPUTS = {
    "specify": ["spec.md"],
    "clarify": ["spec.md"],
    "plan": ["spec.md", "behaviors.yaml"],
    "tasks": ["spec.md", "plan.md", "behaviors.yaml"],
    "implement": ["spec.md", "plan.md", "tasks.md", "behaviors.yaml"],
    "validate": ["spec.md", "tasks.md", "validation.md", "behaviors.yaml"],
    "accept": ["spec.md", "plan.md", "tasks.md", "validation.md", "behaviors.yaml"],
}

STAGE_TARGETS = {
    "specify": ["spec.md"],
    "clarify": ["spec.md"],
    "plan": ["plan.md", "behaviors.yaml"],
    "tasks": ["tasks.md"],
    "implement": ["tasks.md"],
    "validate": ["validation.md"],
    "accept": [],
}

STAGE_INSTRUCTIONS = {
    "specify": """\
Write `spec.md` for this feature. Keep the front matter header and replace every
TODO. Requirements must be observable and testable, each tied to a user story;
success criteria must be measurable and name how they are verified. List what is
out of scope. Put genuine unknowns under Open questions instead of guessing.

Do not write implementation code in this stage.""",
    "clarify": """\
Resolve the Open questions in `spec.md` with the human. Ask only questions whose
answers change a requirement or a success criterion. Record each answer by
editing the spec (and remove the question). If a question cannot be resolved,
leave it checked and stop; an ambiguous spec is not ready for planning.""",
    "plan": """\
Write `plan.md` for this feature. Describe the approach, the technical context,
the seams touched, and the decisions with rejected alternatives. Fill the
Constitution check table: every principle from the constitution must appear with
PASS, EXCEPTION, or N/A. An EXCEPTION needs concrete evidence and a reason.

If the feature is executable, also create or update `behaviors.yaml` in this
feature directory. Each behavior names its `requirements: [FR-...]`, its
examples, comparators, and invariants; the shared boundary stays in
`specs/systems/`. Do not add requirements here; if the plan exposes a missing
requirement, update `spec.md` first.""",
    "tasks": """\
Write `tasks.md` for this feature. Produce an ordered checklist of small tasks.
Each task cites the requirements it advances and the exact file path(es) it
touches. Parallel tasks are marked `[P]`. Cover every requirement, but do not
invent work outside the spec. If the feature is executable, include the
`behaviors.yaml` and `corpus.jsonl` work here. The list is the implementation
contract.""",
    "implement": """\
Implement the tasks in order. Before each task, re-read the cited requirement.
Mark `[x]` only after the change is verified. Tests are derived from the
specification (and, when present, the frozen behavior suite) — never from the
implementation they judge. Do not edit frozen suites or the corpus to make a
test pass; that requires a declared change scope.

Run the project checks after each meaningful step, and stop if a requirement is
ambiguous rather than inventing an interpretation.""",
    "validate": """\
Write `validation.md`. The `Evidence` table has one row per requirement and the
exact evidence (command + result); behavior and trace are derived from
`behaviors.yaml`, so do not repeat them. Map every success criterion to
evidence. For a feature with no `behaviors.yaml`, evidence can be a test
reference or a command; for an executable feature, prefer the engine command.

Evidence must be re-runnable: a command, an exit code, and the expected output.
Do not accept a feature with unresolved questions, unfinished tasks, or failed
checks.""",
    "accept": """\
Run the acceptance gate and record the result. Do not change the specification
or the code to make the gate pass during this stage; if it fails, return to the
failing stage.

Gate:

1. `bp spec check <feature>` reports 0 errors.
2. `bp spec gate <feature>` evaluates the feature-kind policy.
3. If the feature is executable, record fresh evidence with
   `bp evidence record --feature <feature>`; it must cover the full corpus and
   frozen suite and reconcile requirement coverage with the oracle.
4. Docs-only features follow their structural/coverage policy and do not run
   commands copied from Markdown validation prose.
5. `--force`, proposed-scope previews, known deviations, and waivers are not
   ordinary passes. Never edit a suite, change scope, or approval record to
   self-approve.

Only then accept the feature. A local `status: accepted` field is not merge or
release authorization; host review and CI must enforce that.""",
}

FINISH = {
    "specify": ["bp spec status {id} specified", "bp spec check {id}"],
    "clarify": ["bp spec check {id}"],
    "plan": ["bp spec status {id} planned", "bp spec check {id}"],
    "tasks": ["bp spec status {id} tasked", "bp spec check {id}"],
    "implement": [
        "bp spec status {id} implemented",
        "bp spec check {id}",
        "python3 -m unittest discover -s tests -t .",
    ],
    "validate": ["bp spec check {id}", "bp spec trace {id}"],
    "accept": [
        "bp spec gate {id}",
        "bp spec status {id} accepted",
        "bp spec check {id}",
    ],
}

HARD_RULES = """\
- The specification is the source of truth. Do not invent requirements outside
  `spec.md`; if something is missing, update the spec first.
- Stable ids: never renumber FR/SC/US/T ids. Add new ids at the end.
- Do not weaken a check to pass it. Fix the artifact or record a real exception.
- Evidence is a command and a result, not an adjective.
- Acceptance is a policy decision over exact, fresh evidence, not a local
  `status: accepted` field. `--force` and proposed previews are not trusted
  acceptance.
- Do not edit a frozen suite or an accepted contract/corpus to make a feature
  pass; behavior changes go through `changes/<id>.yaml`.
- Behaviors link to requirements via `requirements: [FR-...]` in the feature's
  `behaviors.yaml`. Do not add a separate FR -> BEH mapping table.
- Keep every artifact in the feature directory; no scratch notes that only the
  agent can interpret.
"""

BRIEF_HARD_RULES = """\
- `spec.md` is the source of truth; do not invent requirements or renumber
  FR/SC/US/T ids.
- Never weaken a check, comparator, frozen suite, accepted contract/corpus, or
  the known-deviation ledger to make something pass.
- A behavior change needs an accepted `changes/CHG-*.yaml` scope.
- Evidence is a re-runnable command and a result.
- Stop and ask when a requirement or behavior is ambiguous.
"""


def _find_feature(root: Path, value: str) -> Path:
    return resolve_feature(root, value).directory


def _read_if_present(path: Path) -> str | None:
    if not path.is_file():
        return None
    return read_text(path)


def _artifact_names(stage: str, directory: Path) -> list[str]:
    names: list[str] = []
    for name in [*STAGE_INPUTS[stage], *STAGE_TARGETS[stage]]:
        if name not in names:
            names.append(name)
    for name in ("behaviors.yaml", "corpus.jsonl", "runner.yaml"):
        if name not in names and (directory / name).is_file():
            names.append(name)
    return names


def _artifact_index(directory: Path, feature_id: str, stage: str) -> list[str]:
    lines = []
    for name in _artifact_names(stage, directory):
        path = directory / name
        label = f"`specs/{feature_id}/{name}`"
        if not path.is_file():
            lines.append(f"- {label} — missing")
            continue
        try:
            size = path.stat().st_size
            with path.open("rb") as handle:
                line_count = sum(1 for _ in handle)
        except OSError:
            lines.append(f"- {label} — unreadable")
            continue
        lines.append(f"- {label} — {size} B, {line_count} lines")
    return lines


def _id_list(items: list[dict], key: str) -> str:
    values = [str(item.get(key) or "").strip() for item in items]
    values = [value for value in values if value]
    return ", ".join(values) if values else "_none declared_"


def _valid_evidence(value: str) -> bool:
    text = (value or "").strip()
    if not text or text in {"-", "—"}:
        return False
    return not mentions_placeholder(text)


def _evidence_gaps(feature: Feature) -> tuple[list[str], list[str], list[str]]:
    requirements = declared_requirements(feature.spec_body)
    criteria = declared_criteria(feature.spec_body)
    req_evidence = {
        str(row.get("requirement") or "").strip(): str(row.get("evidence") or "")
        for row in parse_requirement_evidence(feature.validation_body)
    }
    sc_evidence = {
        str(row.get("criterion") or "").strip(): str(row.get("evidence") or "")
        for row in parse_criteria_evidence(feature.validation_body)
    }
    missing_requirements = [
        item["id"]
        for item in requirements
        if not _valid_evidence(req_evidence.get(item["id"], ""))
    ]
    missing_criteria = [
        item["id"]
        for item in criteria
        if not _valid_evidence(sc_evidence.get(item["id"], ""))
    ]
    return missing_requirements, missing_criteria, mentions_placeholder(feature.validation_body)


def _missing_line(label: str, missing: list[str], total: int) -> str:
    if total == 0:
        return f"- {label}: _none declared_"
    if missing:
        return f"- {label}: {', '.join(missing)}"
    return f"- {label}: none"


def _open_questions(feature: Feature) -> str:
    section = find_section(feature.spec_body, "Open questions")
    if section is None:
        return "_not declared_"
    return section.strip() or "_empty_"


def _has_open_questions(feature: Feature) -> str:
    section = find_section(feature.spec_body, "Open questions")
    if section is None:
        return "not declared"
    if re.search(r"^\s*[-*]\s+\[ \]\s+", section, re.M):
        return "present"
    return "none"


def _stage_context(stage: str, feature: Feature) -> list[str]:
    context: list[str] = []
    if stage == "clarify":
        context += [
            "### Open questions",
            "",
            _open_questions(feature),
        ]
    elif stage == "plan":
        requirements = declared_requirements(feature.spec_body)
        criteria = declared_criteria(feature.spec_body)
        context += [
            "### Planning inputs",
            "",
            f"- Requirements: {_id_list(requirements, 'id')}",
            f"- Success criteria: {_id_list(criteria, 'id')}",
        ]
    elif stage == "tasks":
        requirements = declared_requirements(feature.spec_body)
        criteria = declared_criteria(feature.spec_body)
        context += [
            "### Task inputs",
            "",
            f"- Requirements: {_id_list(requirements, 'id')}",
            f"- Success criteria: {_id_list(criteria, 'id')}",
        ]
    elif stage == "implement":
        requirements = declared_requirements(feature.spec_body)
        tasks = parse_tasks(feature.tasks_body)
        done = sum(1 for task in tasks if task["done"])
        pending = [task for task in tasks if not task["done"]]
        if not feature.tasks_body:
            context += [
                "### Implementation inputs",
                "",
                "- Tasks: `tasks.md` is missing or unreadable.",
            ]
        else:
            context += [
                "### Implementation inputs",
                "",
                f"- Tasks: {done}/{len(tasks)} complete",
            ]
            if pending:
                context.append("- Unfinished tasks:")
                context.extend(f"  - {task['line']}" for task in pending)
            else:
                context.append("- Unfinished tasks: none")
        context.append(f"- Requirements: {_id_list(requirements, 'id')}")
    elif stage == "validate":
        requirements = declared_requirements(feature.spec_body)
        criteria = declared_criteria(feature.spec_body)
        missing_requirements, missing_criteria, placeholders = _evidence_gaps(feature)
        context += [
            "### Validation inputs",
            "",
            f"- Requirements: {_id_list(requirements, 'id')}",
            f"- Success criteria: {_id_list(criteria, 'id')}",
            _missing_line(
                "Missing requirement evidence",
                missing_requirements,
                len(requirements),
            ),
            _missing_line(
                "Missing success-criteria evidence",
                missing_criteria,
                len(criteria),
            ),
        ]
        if placeholders:
            context.append(f"- Validation placeholders: {', '.join(placeholders)}")
    elif stage == "accept":
        requirements = declared_requirements(feature.spec_body)
        criteria = declared_criteria(feature.spec_body)
        tasks = parse_tasks(feature.tasks_body)
        done = sum(1 for task in tasks if task["done"])
        missing_requirements, missing_criteria, _ = _evidence_gaps(feature)
        requirement_evidence = len(requirements) - len(missing_requirements)
        criteria_evidence = len(criteria) - len(missing_criteria)
        has_contract = (feature.directory / "behaviors.yaml").is_file()
        context += [
            "### Acceptance snapshot",
            "",
            f"- Tasks: {done}/{len(tasks)} complete",
            f"- Requirement evidence: {requirement_evidence}/{len(requirements)}",
            f"- Success-criteria evidence: {criteria_evidence}/{len(criteria)}",
            f"- Open questions: {_has_open_questions(feature)}",
            f"- Behavior contract: {'present' if has_contract else 'absent'}",
        ]
    return context


def _build_full_prompt(
    root: Path,
    feature: Feature,
    directory: Path,
    stage: str,
    constitution: str | None,
) -> str:
    lines = [
        f"# SDD {stage}: {feature.feature_id} — {feature.title}",
        "",
        f"You are working in `{root}` on feature `{feature.feature_id}`.",
        f"Current status: `{feature.status or 'unknown'}`.",
        "",
        "## Stage",
        "",
        STAGE_INSTRUCTIONS[stage],
        "",
        "## Hard rules",
        "",
        HARD_RULES,
    ]
    if constitution:
        lines += [
            "",
            f"## Constitution (`specs/constitution.md`)",
            "",
            constitution.strip(),
        ]
    lines += ["", "## Feature artifacts", ""]
    for name in ["spec.md", *[item for item in STAGE_INPUTS[stage] if item != "spec.md"]]:
        text = _read_if_present(directory / name)
        if text is None:
            lines += [f"### {name}", "", f"_{name} does not exist yet._", ""]
            continue
        lines += [f"### `specs/{feature.feature_id}/{name}`", "", text.strip(), ""]
    lines += ["", "## Finish", ""]
    for command in FINISH[stage]:
        lines.append(f"- `{command.format(id=feature.feature_id)}`")
    lines.append("")
    return "\n".join(lines)


def _build_brief_prompt(
    root: Path,
    feature: Feature,
    directory: Path,
    stage: str,
    constitution: str | None,
) -> str:
    principles = declared_principles(constitution) if constitution else []
    principle_lines = [
        f"- {item['id']} — {item['title']}" for item in principles
    ] or ["- _none declared_"]
    constitution_lines = ["## Constitution", ""]
    if constitution:
        constitution_lines += [
            "Read `specs/constitution.md` only if you need the full text. "
            "Principles:",
            "",
            *principle_lines,
        ]
    else:
        constitution_lines.append("`specs/constitution.md` is missing.")
    lines = [
        f"# SDD {stage}: {feature.feature_id} — {feature.title}",
        "",
        f"You are working in `{root}` on feature `{feature.feature_id}`.",
        f"Current status: `{feature.status or 'unknown'}`.",
        "Prompt mode: `brief` (full artifact bodies and constitution text are "
        "omitted).",
        "",
        "## Stage",
        "",
        STAGE_INSTRUCTIONS[stage],
        "",
        "## Hard rules",
        "",
        BRIEF_HARD_RULES.rstrip(),
        "",
        *constitution_lines,
        "",
        "## Artifact index",
        "",
        *_artifact_index(directory, feature.feature_id, stage),
        "",
        "Read only the files needed for this stage. For a standalone prompt, run",
        f"`bp spec prompt {stage} {feature.feature_id} --full`.",
    ]
    context = _stage_context(stage, feature)
    if context:
        lines += ["", "## Stage context", "", *context]
    lines += ["", "## Finish", ""]
    for command in FINISH[stage]:
        lines.append(f"- `{command.format(id=feature.feature_id)}`")
    lines.append("")
    return "\n".join(lines)


def build_prompt(
    root: Path,
    feature_value: str,
    stage: str,
    *,
    mode: str = "brief",
) -> str:
    stage = stage.casefold()
    if stage not in STAGES:
        raise ArtifactError(f"stage must be one of {', '.join(STAGES)}")
    mode = mode.casefold()
    if mode not in PROMPT_MODES:
        raise ArtifactError(f"mode must be one of {', '.join(PROMPT_MODES)}")
    root = root.resolve()
    directory = _find_feature(root, feature_value)
    feature = load_feature(directory)
    if not feature.spec_body:
        raise ArtifactError(f"{directory}/spec.md is missing or unreadable")
    constitution = _read_if_present(root / "specs" / "constitution.md")
    if mode == "full":
        return _build_full_prompt(root, feature, directory, stage, constitution)
    return _build_brief_prompt(root, feature, directory, stage, constitution)


def next_stage(feature) -> str | None:
    return STAGE_FOR_STATUS.get(feature.status)
