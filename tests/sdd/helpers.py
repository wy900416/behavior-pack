"""Temporary-project fixtures for the SDD tests (merged feature layout)."""

from __future__ import annotations

from pathlib import Path

DATE = "2026-01-01"

BEHAVIORS = """\
pack: demo/cli
version: 1
boundary: demo@1
owner: tester
source: legacy/demo.py
updated_at: 2026-01-01

behaviors:
  - id: BEH-DEMO-001
    requirements: [FR-001]
    title: do the thing
    given: a request
    when: it is made
    then: it succeeds
    examples: [TR-0001]
    invariants: [one-thing]
    comparators: [exit_code]
    since: 1
"""

BOUNDARY = """\
system: demo
owner: tester
version: 1
declared_at: 2026-01-01
faces:
  upstream:
    - protocol: cli
      operations: ["run"]
      auth: none
  user:
    - surface: terminal
      observables: [stdout]
  downstream: []
outcomes:
  success: "exit 0"
exclude: []
state:
  repo-tree:
    mode: read-only
    paths: "per trace"
env:
  clock: real
comparators:
  - path: exit_code
    mode: exact
unknowns: []
"""


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def constitution(principles: tuple[str, ...] = ("P1", "P2")) -> str:
    titles = {"P1": "Spec first", "P2": "Evidence"}
    lines = [
        "---",
        "version: 1.0.0",
        "ratified: 2026-01-01",
        "owner: tester",
        "---",
        "# Constitution",
        "",
        "## Mission",
        "",
        "Test project.",
        "",
        "## Principles",
        "",
    ]
    for principle in principles:
        lines += [f"### {principle} — {titles.get(principle, 'Test')}", "", f"{principle} body.", ""]
    lines += [
        "## Quality gates",
        "",
        "- QG-01: tests pass",
        "",
        "## Non-goals",
        "",
        "- none",
        "",
    ]
    return "\n".join(lines)


def spec(status: str = "accepted", extra_question: str | None = None) -> str:
    question = extra_question if extra_question is not None else "None."
    return f"""\
---
feature: 001-demo
title: Demo feature
status: {status}
phase: 1
owner: tester
created: {DATE}
updated: {DATE}
---
# Feature: Demo feature

## Why

Because the test needs a feature.

## Users

Testers.

## User stories

### US-001 — Do the thing

As a tester, I want the thing.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | the thing works | must | US-001 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | the thing is proven | unit test |

## Non-goals

- everything else

## Open questions

{question}
"""


def plan() -> str:
    return f"""\
---
feature: 001-demo
spec: spec.md
updated: {DATE}
---
# Plan: Demo feature

## Summary

Small.

## Technical context

Python; shared boundary at `specs/systems/demo.boundary.yaml`.

## Constitution check

| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | spec.md |
| P2 | PASS | tests |
"""


def tasks(done: bool = True, cite: str = "FR-001", path: str = "`src/app.py`") -> str:
    mark = "x" if done else " "
    return f"""\
---
feature: 001-demo
updated: {DATE}
---
# Tasks: Demo feature

## Tasks

- [{mark}] T001 do the thing ({cite}) in {path}
"""


TEST_DEMO = """\
import unittest


class DemoTest(unittest.TestCase):
    def test_demo(self):
        self.assertEqual(1 + 1, 2)
"""


def validation(evidence: str = "unverified: unit test fixture; tests/test_demo.py::DemoTest::test_demo") -> str:
    return f"""\
---
feature: 001-demo
updated: {DATE}
---
# Validation: Demo feature

## Strategy

Unit tests.

## Evidence

| Requirement | Evidence |
|---|---|
| FR-001 | {evidence} |

## Success criteria evidence

| Criterion | Evidence |
|---|---|
| SC-001 | unit test |

## Commands

```bash
python3 -m unittest
```
"""


def roadmap(status: str = "accepted", feature: str = "001-demo") -> str:
    return f"""\
---
updated: {DATE}
---
# Roadmap

| Phase | Feature | Status |
|---|---|---|
| 1 | {feature} | {status} |
"""


def project(
    root: Path,
    *,
    status: str = "accepted",
    feature: str = "001-demo",
    with_feature: bool = True,
    principles: tuple[str, ...] = ("P1", "P2"),
    contract: bool = False,
) -> Path:
    """Create a valid project.  Mutate returned files to break one rule at a time."""
    specs = root / "specs"
    write(specs / "constitution.md", constitution(principles))
    write(specs / "roadmap.md", roadmap(status=status, feature=feature))
    if not with_feature:
        return specs
    directory = specs / feature
    write(directory / "spec.md", spec(status=status))
    write(directory / "plan.md", plan())
    write(directory / "tasks.md", tasks())
    write(directory / "validation.md", validation())
    write(root / "tests/test_demo.py", TEST_DEMO)
    if contract:
        write(root / "specs/systems/demo.boundary.yaml", BOUNDARY)
        write(directory / "behaviors.yaml", BEHAVIORS)
        write(
            directory / "corpus.jsonl",
            '{"id": "TR-0001", "behavior": "BEH-DEMO-001", "boundary": "demo@1", '
            '"outcome": "success", "inbound": {"argv": ["run"]}, '
            '"state": {"paths": []}, "env": {"clock": "real"}, '
            '"outbound": {"exit_code": 0, "stdout": ""}, '
            '"source": "hand", "sanitized": true}\n',
        )
        write(directory / "validation.md", validation(evidence="`bp check --feature 001-demo` -> TR-0001 clean"))
        from engine.frozen import generate
        from engine.validate import load_yaml

        generate(
            load_yaml(root / "specs/systems/demo.boundary.yaml"),
            load_yaml(directory / "behaviors.yaml"),
            directory / "corpus.jsonl",
            root / "tests/frozen/demo.cli@1",
            root=root,
            created_at="2026-01-01T00:00:00+00:00",
        )
    return directory
