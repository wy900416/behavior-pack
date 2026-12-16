"""Fixtures for acceptance, evidence, and CI-protection tests."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from engine.frozen import generate
from engine.validate import load_yaml
from tests.sdd.helpers import project, write

CLI_SOURCE = """\
import argparse
import sys

parser = argparse.ArgumentParser()
sub = parser.add_subparsers(dest="cmd")
run = sub.add_parser("run")
run.add_argument("path")
args = parser.parse_args()
if args.cmd != "run":
    print("bad usage", file=sys.stderr)
    raise SystemExit(2)
if args.path == "fail":
    print("failed")
    raise SystemExit(1)
print("ok")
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
      observables: [stdout, stderr, exit_code]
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
  git: absent
comparators:
  - path: exit_code
    mode: exact
  - path: stdout
    mode: exact
  - path: stderr
    mode: exact
unknowns: []
"""

BEHAVIORS = """\
pack: demo/cli
version: 1
boundary: demo@1
owner: tester
updated_at: 2026-01-01
behaviors:
  - id: BEH-DEMO-001
    requirements: [FR-001]
    title: run reports success
    given: an existing input
    when: run is invoked
    then: it exits 0 and prints ok
    examples: [TR-0001]
    invariants: [exit-zero]
    comparators: [exit_code, stdout, stderr]
    since: 1
"""

CORPUS = """\
{"id": "TR-0001", "behavior": "BEH-DEMO-001", "boundary": "demo@1", "outcome": "success", "inbound": {"argv": ["run", "corpus/fixtures/input.txt"], "cwd": "."}, "state": {"paths": ["corpus/fixtures/input.txt"]}, "env": {"clock": "real", "git": "absent"}, "outbound": {"exit_code": 0, "stdout": "ok\\n", "stderr": ""}, "source": "hand", "sanitized": true, "captured_at": "2026-01-01T00:00:00Z", "downstream": [], "effects": []}
"""


def git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def init_git(root: Path) -> None:
    git(root, "init")
    git(root, "config", "user.email", "tester@example.invalid")
    git(root, "config", "user.name", "Tester")
    git(root, "add", ".")
    git(root, "commit", "-m", "baseline")


def commit_all(root: Path, message: str) -> str:
    git(root, "add", ".")
    git(root, "commit", "-m", message)
    return git(root, "rev-parse", "HEAD")


def executable_project(
    root: Path,
    *,
    status: str = "implemented",
    with_runner: bool = True,
    with_cli: bool = True,
) -> Path:
    """Create a complete one-behavior executable feature with a frozen suite."""
    directory = project(root, status=status)
    write(root / "specs/systems/demo.boundary.yaml", BOUNDARY)
    write(directory / "behaviors.yaml", BEHAVIORS)
    write(directory / "corpus.jsonl", CORPUS)
    write(root / "corpus/fixtures/input.txt", "input\n")
    if with_cli:
        write(root / "legacy/demo.py", CLI_SOURCE)
    if with_runner:
        write(
            directory / "runner.yaml",
            "source: legacy/demo.py\nroot: .\npython: \"3.13\"\n",
        )
    boundary = load_yaml(root / "specs/systems/demo.boundary.yaml")
    pack = load_yaml(directory / "behaviors.yaml")
    generate(
        boundary,
        pack,
        directory / "corpus.jsonl",
        root / "tests/frozen/demo.cli@1",
        root=root,
        created_at="2026-01-01T00:00:00+00:00",
    )
    return directory


def write_evidence(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
