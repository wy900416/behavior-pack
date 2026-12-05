"""Agent prompts for each SDD stage.

This module is the Spec Kit "command" analogue: instead of slash commands, it
emits a self-contained prompt that works with any coding agent.  It never calls
a model; it only assembles the constitution, the relevant artifacts, and the
rules for the stage.
"""

from __future__ import annotations

from pathlib import Path

from sdd.model import ArtifactError, load_feature, read_text

STAGES = ["specify", "clarify", "plan", "tasks", "implement", "validate", "accept"]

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
    "plan": ["spec.md"],
    "tasks": ["spec.md", "plan.md"],
    "implement": ["spec.md", "plan.md", "tasks.md"],
    "validate": ["spec.md", "tasks.md", "validation.md"],
    "accept": ["spec.md", "plan.md", "tasks.md", "validation.md"],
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

Do not add requirements here; if the plan exposes a missing requirement, update
`spec.md` first.""",
    "tasks": """\
Write `tasks.md` for this feature. Produce an ordered checklist of small tasks.
Each task cites the requirements it advances and the exact file path(es) it
touches. Parallel tasks are marked `[P]`. Cover every requirement, but do not
invent work outside the spec. The list is the implementation contract.""",
    "implement": """\
Implement the tasks in order. Before each task, re-read the cited requirement.
Mark `[x]` only after the change is verified. Tests are derived from the
specification (and, when present, the frozen behavior suite) — never from the
implementation they judge. Do not edit frozen suites or the corpus to make a
test pass; that requires a declared change scope.

Run the project checks after each meaningful step, and stop if a requirement is
ambiguous rather than inventing an interpretation.""",
    "validate": """\
Write `validation.md`. Map every requirement to its behavior id, corpus trace,
and the exact evidence (command + result). Map every success criterion to
evidence. If the feature does not touch an executable behavior (for example a
documentation-only change), write `n/a` and the evidence that justifies it.

Evidence must be re-runnable: a command, an exit code, and the expected output.
Do not accept a feature with unresolved questions, unfinished tasks, or failed
checks.""",
    "accept": """\
Run the acceptance gate and record the result. Do not change the specification
or the code to make the gate pass during this stage; if it fails, return to the
failing stage.

Gate:

1. `python3 -m sdd check <feature>` reports 0 errors.
2. The project test suite passes.
3. If the feature touches a behavior pack, the frozen suite and `engine.check`
   are clean (or the diff is inside an accepted change scope).

Only then accept the feature.""",
}

FINISH = {
    "specify": ["python3 -m sdd status {id} specified", "python3 -m sdd check {id}"],
    "clarify": ["python3 -m sdd check {id}"],
    "plan": ["python3 -m sdd status {id} planned", "python3 -m sdd check {id}"],
    "tasks": ["python3 -m sdd status {id} tasked", "python3 -m sdd check {id}"],
    "implement": [
        "python3 -m sdd status {id} implemented",
        "python3 -m sdd check {id}",
        "python3 -m unittest discover -s tests -t .",
    ],
    "validate": ["python3 -m sdd check {id}", "python3 -m sdd trace {id}"],
    "accept": ["python3 -m sdd status {id} accepted", "python3 -m sdd check {id}"],
}

HARD_RULES = """\
- The specification is the source of truth. Do not invent requirements outside
  `spec.md`; if something is missing, update the spec first.
- Stable ids: never renumber FR/SC/US/T ids. Add new ids at the end.
- Do not weaken a check to pass it. Fix the artifact or record a real exception.
- Evidence is a command and a result, not an adjective.
- Do not edit frozen suites, the corpus, or the known-deviation ledger to make a
  feature pass; behavior changes go through `changes/<id>.yaml`.
- Keep every artifact in the feature directory; no scratch notes that only the
  agent can interpret.
"""


def _find_feature(root: Path, value: str) -> Path:
    specs = root / "specs"
    if not specs.is_dir():
        raise ArtifactError(f"{root}: no specs/ directory (run `python3 -m sdd init`)")
    value = Path(value.rstrip("/")).name
    matches = [
        path for path in specs.iterdir()
        if path.is_dir() and (path.name == value or path.name.startswith(value + "-"))
    ]
    if not matches:
        raise ArtifactError(f"{value}: no such feature under {specs}")
    if len(matches) > 1:
        raise ArtifactError(f"{value}: ambiguous feature under {specs}")
    return matches[0]


def _read_if_present(path: Path) -> str | None:
    if not path.is_file():
        return None
    return read_text(path)


def build_prompt(root: Path, feature_value: str, stage: str) -> str:
    stage = stage.casefold()
    if stage not in STAGES:
        raise ArtifactError(f"stage must be one of {', '.join(STAGES)}")
    root = root.resolve()
    directory = _find_feature(root, feature_value)
    feature = load_feature(directory)
    if not feature.spec_body:
        raise ArtifactError(f"{directory}/spec.md is missing or unreadable")
    constitution = _read_if_present(root / "specs" / "constitution.md")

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


def next_stage(feature) -> str | None:
    return STAGE_FOR_STATUS.get(feature.status)
