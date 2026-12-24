import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.frozen import generate
from engine.validate import load_yaml
from sdd.model import ArtifactError
from sdd.workspace import default_feature
from tests.trust_helpers import commit_all, executable_project, git, init_git, write

REPO = Path(__file__).resolve().parents[2]


def run_bp(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp_main(list(argv))
    return code, out.getvalue(), err.getvalue()


def _add_second_executable_feature(root: Path, *, slug: str = "002-extra", pack_name: str = "extra/cli"):
    directory = root / "specs" / slug
    directory.mkdir(parents=True, exist_ok=True)
    write(directory / "spec.md", f"""\
---
feature: {slug}
title: Extra demo
status: accepted
phase: 1
owner: tester
created: 2026-01-01
updated: 2026-01-01
---
# Feature: Extra demo

## Why
Test multi-feature gate discovery.

## Users
Maintainers.

## User stories
### US-001 — Extra run
As a user, I want extra run, so that it passes.

## Requirements
| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | extra prints ok | must | US-001 |

## Success criteria
| ID | Criterion | How verified |
|---|---|---|
| SC-001 | check passes | `bp check --feature {slug}` |

## Non-goals
- None.

## Open questions
None.
""")
    write(directory / "plan.md", f"""\
---
feature: {slug}
spec: spec.md
updated: 2026-01-01
---
# Plan: Extra demo

## Summary
Extra seam.

## Technical context
CLI seam.

## Constitution check
| Principle | Status | Evidence |
|---|---|---|
| P1 | PASS | spec.md |
| P2 | PASS | spec.md |

## Decisions
- Use demo CLI.
""")
    write(directory / "tasks.md", f"""\
---
feature: {slug}
spec: spec.md
updated: 2026-01-01
---
# Tasks: Extra demo

## Tasks
- [x] T001 Implement `legacy/extra.py` (FR-001)
""")
    write(directory / "validation.md", f"""\
---
feature: {slug}
updated: 2026-01-01
---
# Validation: Extra demo

## Strategy
Behavior check.

## Evidence
| Requirement | Evidence |
|---|---|
| FR-001 | `bp check --feature {slug}`; `tests/test_demo.py::DemoTest::test_demo` |

## Success criteria evidence
| Criterion | Evidence |
|---|---|
| SC-001 | `bp check --feature {slug}` |

## Commands
```bash
bp check --feature {slug}
```
""")
    write(root / "specs/systems/extra.boundary.yaml", """\
system: extra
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
comparators:
  - path: exit_code
    mode: exact
  - path: stdout
    mode: exact
  - path: stderr
    mode: exact
unknowns: []
""")
    write(directory / "behaviors.yaml", f"""\
pack: {pack_name}
version: 1
boundary: extra@1
owner: tester
updated_at: 2026-01-01
behaviors:
  - id: BEH-EXTRA-001
    requirements: [FR-001]
    title: extra reports success
    given: an input
    when: run is invoked
    then: exits 0 and prints ok
    examples: [TR-0001]
    invariants: []
    comparators: [exit_code, stdout, stderr]
    since: 1
""")
    write(
        directory / "corpus.jsonl",
        '{"id": "TR-0001", "behavior": "BEH-EXTRA-001", "boundary": "extra@1", '
        '"outcome": "success", "inbound": {"argv": ["run", "corpus/fixtures/input.txt"]}, '
        '"state": {"paths": ["corpus/fixtures/input.txt"]}, "env": {"clock": "real"}, '
        '"outbound": {"exit_code": 0, "stdout": "ok\\n", "stderr": ""}, '
        '"source": "hand", "sanitized": true}\n',
    )
    write(root / "legacy/extra.py", (root / "legacy/demo.py").read_text(encoding="utf-8"))
    write(directory / "runner.yaml", "source: legacy/extra.py\nroot: .\n")
    roadmap = root / "specs/roadmap.md"
    roadmap.write_text(
        roadmap.read_text(encoding="utf-8").rstrip() + f"\n| 1 | {slug} | accepted |\n",
        encoding="utf-8",
        newline="\n",
    )
    generate(
        load_yaml(root / "specs/systems/extra.boundary.yaml"),
        load_yaml(directory / "behaviors.yaml"),
        directory / "corpus.jsonl",
        root / f"tests/frozen/{pack_name.replace('/', '.')}@1",
        root=root,
        created_at="2026-01-01T00:00:00+00:00",
    )


class FactoryGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        feature_dir = executable_project(self.root, status="accepted")
        # Keep the fixture strictly clean (no warnings from missing ## Tasks or stale validation).
        write(feature_dir / "tasks.md", """\
---
feature: 001-demo
spec: spec.md
updated: 2026-01-01
---
# Tasks: Demo

## Tasks
- [x] T001 Implement `legacy/demo.py` (FR-001)
""")
        write(feature_dir / "validation.md", """\
---
feature: 001-demo
updated: 2026-01-01
---
# Validation: Demo

## Strategy
Behavior check.

## Evidence
| Requirement | Evidence |
|---|---|
| FR-001 | `bp check --feature 001-demo`; `tests/test_demo.py::DemoTest::test_demo` |

## Success criteria evidence
| Criterion | Evidence |
|---|---|
| SC-001 | `bp check --feature 001-demo` |

## Commands
```bash
bp check --feature 001-demo
```
""")
        write(self.root / "specs/roadmap.md", """\
---
updated: 2026-01-01
---
# Roadmap

| Phase | Feature | Status |
|---|---|---|
| 1 | 001-demo | accepted |
""")
        _add_second_executable_feature(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_gate_discovers_multiple_accepted_features_and_passes(self):
        code, out, err = run_bp("gate", "--root", str(self.root), "--format", "json")
        self.assertEqual(code, 0, err + out)
        report = json.loads(out)
        self.assertTrue(report["ok"])
        self.assertEqual(report["features"], ["001-demo", "002-extra"])
        names = {item["name"] for item in report["checks"]}
        self.assertIn("frozen:demo.cli@1", names)
        self.assertIn("frozen:extra.cli@1", names)

    def test_gate_fails_on_frozen_suite_regression(self):
        extra = self.root / "legacy/extra.py"
        extra.write_text(
            extra.read_text(encoding="utf-8").replace('print("ok")', 'print("regressed")'),
            encoding="utf-8",
        )
        code, out, _ = run_bp("gate", "--root", str(self.root), "--format", "json")
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertFalse(report["ok"])
        by_name = {item["name"]: item for item in report["checks"]}
        self.assertFalse(by_name["frozen:extra.cli@1"]["ok"])
        self.assertTrue(by_name["frozen:demo.cli@1"]["ok"])

    def test_gate_fails_when_protect_detects_tampering(self):
        init_git(self.root)
        base = git(self.root, "rev-parse", "HEAD")
        write(self.root / "ledger/acceptance/self-approved.json", '{"decision":"accepted"}\n')
        commit_all(self.root, "tamper acceptance")
        code, out, _ = run_bp(
            "gate", "--root", str(self.root), "--base", base, "--head", "HEAD", "--format", "json",
        )
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertFalse(report["ok"])
        by_name = {item["name"]: item for item in report["checks"]}
        self.assertFalse(by_name["protect"]["ok"])

    def test_default_feature_falls_back_to_002_specd_seam_only_when_present(self):
        # Without 002-specd-seam, multiple executable features remain ambiguous.
        with self.assertRaises(ArtifactError) as ctx:
            default_feature(self.root)
        self.assertIn("multiple executable features", str(ctx.exception))

        # On the real repo (which contains both 002-specd-seam and 015-factory-gate-and-seam2),
        # default_feature() returns 002-specd-seam.
        self.assertEqual(default_feature(REPO).feature_id, "002-specd-seam")

    def test_gate_coverage_thresholds(self):
        code, out, err = run_bp(
            "gate", "--root", str(REPO), "--max-unverified", "34", "--min-verified-ratio", "0.25", "--format", "json",
        )
        self.assertEqual(code, 0, err + out)
        code, out, _ = run_bp(
            "gate", "--root", str(REPO), "--max-unverified", "10", "--format", "json",
        )
        self.assertEqual(code, 1)
        report = json.loads(out)
        by_name = {item["name"]: item for item in report["checks"]}
        self.assertFalse(by_name["coverage:max-unverified"]["ok"])

        code, out, _ = run_bp(
            "gate", "--root", str(REPO), "--min-verified-ratio", "0.5", "--format", "json",
        )
        self.assertEqual(code, 1)
        report = json.loads(out)
        by_name = {item["name"]: item for item in report["checks"]}
        self.assertFalse(by_name["coverage:min-verified-ratio"]["ok"])

        code, _, _ = run_bp("gate", "--root", str(REPO), "--min-verified-ratio", "1.5")
        self.assertEqual(code, 2)

    def test_repository_gate_verifies_both_specd_and_taskhub(self):
        code, out, err = run_bp("gate", "--root", str(REPO), "--format", "json")
        self.assertEqual(code, 0, err + out)
        report = json.loads(out)
        self.assertTrue(report["ok"], report)
        self.assertIn("002-specd-seam", report["features"])
        self.assertIn("015-factory-gate-and-seam2", report["features"])
        names = {item["name"] for item in report["checks"]}
        self.assertIn("frozen:specd.cli@6", names)
        self.assertIn("frozen:taskhub.http@1", names)


if __name__ == "__main__":
    unittest.main()
