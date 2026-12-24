"""Tests for Phase 1 P0/P1/P2 hardening in behavior-pack."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine.discriminating import verify_discriminating
from engine.frozen.generator import strip_holdout_traces
from engine.frozen.runner import RunResult
from engine.gate import GateReport, run_gate
from engine.mutation import _ast_mutate_source, run_auto_mutations
from engine.protection import report_three_stage
from sdd.model import extract_open_questions

BP_ROOT = Path(__file__).resolve().parents[2]


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_repo(root: Path) -> None:
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test User")


def _write_minimal_feature(
    root: Path,
    *,
    feature_id: str = "001-echo",
    pack_id: str = "echo/cli",
    version: int = 1,
    status: str = "implemented",
    open_q_block: str = "None.",
    extra_corpus: list[dict] | None = None,
    source_code: str | None = None,
    roadmap_status: str | None = None,
) -> Path:
    specs = root / "specs"
    systems = specs / "systems"
    fdir = specs / feature_id
    systems.mkdir(parents=True, exist_ok=True)
    fdir.mkdir(parents=True, exist_ok=True)

    (specs / "constitution.md").write_text(
        "---\nversion: 1\nratified: 2026-01-01\n---\n\n"
        "# Constitution\n\n## Mission\n\nTest.\n\n## Principles\n\n"
        "### P1 — Determinism\nAlways deterministic.\n\n## Quality gates\n\n"
        "- QG-01: Tests pass.\n\n## Non-goals\n\nNone.\n",
        encoding="utf-8",
        newline="\n",
    )
    rm_status = roadmap_status or status
    (specs / "roadmap.md").write_text(
        "---\nversion: 1\n---\n\n# Roadmap\n\n"
        "| Phase | Feature | Status |\n|---|---|---|\n"
        f"| 1 | {feature_id} | {rm_status} |\n",
        encoding="utf-8",
        newline="\n",
    )
    (systems / "echo.boundary.yaml").write_text(
        "system: echo\nowner: tester\nversion: 1\ndeclared_at: 2026-01-01\n"
        "faces:\n  upstream:\n    - protocol: cli\n      operations: [run]\n      auth: none\n"
        "  user:\n    - surface: terminal\n      observables: [stdout, stderr, exit_code]\n"
        "  downstream: []\n"
        "outcomes:\n  success: exit 0\n  error: exit 1\n"
        "exclude: []\n"
        "state:\n  repo:\n    mode: read-only\n    paths: \"per trace\"\n    reset: none\n"
        "env:\n  cwd: .\n  locale: C\n  timezone: UTC\n  clock:\n    mode: real\n  network: none\n"
        "comparators:\n  - path: exit_code\n    mode: exact\n"
        "  - path: stdout\n    mode: exact\n"
        "  - path: stderr\n    mode: exact\n"
        "unknowns: []\n",
        encoding="utf-8",
        newline="\n",
    )
    (fdir / "spec.md").write_text(
        f"---\nfeature: {feature_id}\ntitle: Echo\nstatus: {status}\nphase: 1\nowner: tester\nupdated: 2026-01-01\n---\n\n"
        "# Feature: Echo\n\n## Why\n\nTest.\n\n## Users\n\nDevs.\n\n"
        "## User stories\n\n### US-001 — Echo\nEcho text.\n\n"
        "## Requirements\n\n| ID | Requirement | Priority | Story |\n|---|---|---|---|\n"
        "| FR-001 | Echo prints argument uppercased | must | US-001 |\n\n"
        "## Success criteria\n\n| ID | Criterion | Verification |\n|---|---|---|\n"
        "| SC-001 | Passes gate | gate |\n\n"
        "## Non-goals\n\nNone.\n\n"
        f"## Open questions\n\n{open_q_block}\n",
        encoding="utf-8",
        newline="\n",
    )
    (fdir / "plan.md").write_text(
        f"---\nfeature: {feature_id}\nspec: spec.md\n---\n\n"
        "# Plan\n\n## Summary\n\nImplement echo.\n\n## Technical context\n\nPython.\n\n"
        "## Constitution check\n\n| Principle | Status | Evidence |\n|---|---|---|\n"
        "| P1 | PASS | deterministic |\n",
        encoding="utf-8",
        newline="\n",
    )
    (fdir / "tasks.md").write_text(
        f"---\nfeature: {feature_id}\n---\n\n# Tasks\n\n## Tasks\n\n"
        "- [x] T001 Implement `src/echo.py` for FR-001\n",
        encoding="utf-8",
        newline="\n",
    )
    (fdir / "validation.md").write_text(
        f"---\nfeature: {feature_id}\nupdated: 2026-01-01\n---\n\n"
        "# Validation\n\n## Strategy\n\nGate.\n\n"
        "## Evidence\n\n| Requirement | Evidence |\n|---|---|\n"
        "| FR-001 | gate |\n\n"
        "## Success criteria evidence\n\n| Criterion | Evidence |\n|---|---|\n"
        "| SC-001 | gate |\n\n"
        "## Commands\n\n`bp gate`\n",
        encoding="utf-8",
        newline="\n",
    )
    corpus_rows = [
        {
            "id": "TR-0001",
            "behavior": "BEH-ECHO-001",
            "boundary": "echo@1",
            "outcome": "success",
            "inbound": {"argv": ["run", "hello"]},
            "state": {"paths": ["README.md"]},
            "env": {"clock": "2026-01-01T00:00:00Z"},
            "outbound": {"exit_code": 0, "stdout": "HELLO\n", "stderr": ""},
            "source": "hand",
        },
        {
            "id": "TR-0002",
            "behavior": "BEH-ECHO-001",
            "boundary": "echo@1",
            "outcome": "error",
            "inbound": {"argv": ["run"]},
            "state": {"paths": ["README.md"]},
            "env": {"clock": "2026-01-01T00:00:00Z"},
            "outbound": {"exit_code": 1, "stdout": "", "stderr": "missing\n"},
            "source": "hand",
        },
    ]
    if extra_corpus:
        corpus_rows.extend(extra_corpus)
    examples = [r["id"] for r in corpus_rows]
    (fdir / "behaviors.yaml").write_text(
        f"pack: {pack_id}\nversion: {version}\nboundary: echo@1\nowner: tester\nupdated_at: 2026-01-01\n"
        "behaviors:\n"
        "  - id: BEH-ECHO-001\n"
        "    requirements: [FR-001]\n"
        "    title: Echo uppercases input\n"
        "    given: a string arg\n"
        "    when: run is called\n"
        "    then: prints uppercased arg or error if missing\n"
        f"    examples: {json.dumps(examples)}\n"
        "    invariants:\n"
        "      - uppercase-output\n"
        "    comparators: [exit_code, stdout, stderr]\n"
        f"    since: {version}\n",
        encoding="utf-8",
        newline="\n",
    )
    (fdir / "corpus.jsonl").write_text(
        "\n".join(json.dumps(r) for r in corpus_rows) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (fdir / "runner.yaml").write_text(
        "source: src/echo.py\nroot: .\ncommands: [run]\n",
        encoding="utf-8",
        newline="\n",
    )
    (root / "README.md").write_text("demo\n", encoding="utf-8", newline="\n")
    src = root / "src"
    src.mkdir(parents=True, exist_ok=True)
    code = source_code or (
        "import sys\n"
        "def main():\n"
        "    args = sys.argv[1:]\n"
        "    if len(args) >= 2 and args[0] == 'run':\n"
        "        print(args[1].upper())\n"
        "        return 0\n"
        "    sys.stderr.write('missing\\n')\n"
        "    return 1\n"
        "if __name__ == '__main__':\n"
        "    raise SystemExit(main())\n"
    )
    (src / "echo.py").write_text(code, encoding="utf-8", newline="\n")
    return fdir


def _run_bp(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cli", *args, "--root", str(root)],
        cwd=BP_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


class TestP0Hardening(unittest.TestCase):
    def test_empty_gate_report_and_empty_suite_fail_closed(self) -> None:
        rep = GateReport(root=".", base=None, head=None, features=(), checks=())
        self.assertFalse(rep.ok)
        self.assertEqual(rep.exit_code, 1)
        res = RunResult(suite="s@1", cases=0, failures=())
        self.assertFalse(res.ok())

    def test_open_questions_parser_and_freeze_hard_block(self) -> None:
        body = (
            "## Requirements\n\n| ID | Req |\n|---|---|\n| FR-001 | TBD timeout |\n\n"
            "### Open Questions\n\n1. [ ] Should retry be exponential?\n"
            "- What about empty input???\n"
        )
        oqs = extract_open_questions(body, behaviors_text="title: TODO fix me\n")
        self.assertGreaterEqual(len(oqs), 3)
        self.assertTrue(all({"id", "location", "question"} <= set(item) for item in oqs))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_minimal_feature(root, open_q_block="1. [ ] Decide retry limit")
            proc = _run_bp(root, "freeze", "--feature", "001-echo")
            self.assertEqual(proc.returncode, 1)
            self.assertIn("open question", proc.stderr.lower())

            chk = _run_bp(root, "spec", "check", "--strict", "--json")
            self.assertEqual(chk.returncode, 1, chk.stderr)
            data = json.loads(chk.stdout)
            self.assertGreaterEqual(len(data["open_questions"]), 1)

    def test_holdout_stripping_and_redacted_gate_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root = tmp_path / "repo"
            ext_holdout = tmp_path / "external" / "holdout.jsonl"
            root.mkdir()
            secret_input = "SECRET_ALPHA_999"
            secret_output = "SECRET_ALPHA_999"
            _write_minimal_feature(
                root,
                extra_corpus=[
                    {
                        "id": "TR-0099",
                        "behavior": "BEH-ECHO-001",
                        "boundary": "echo@1",
                        "outcome": "success",
                        "inbound": {"argv": ["run", secret_input]},
                        "state": {"paths": ["README.md"]},
                        "env": {"clock": "2026-01-01T00:00:00Z"},
                        "outbound": {"exit_code": 0, "stdout": secret_output + "\n", "stderr": ""},
                        "source": "hand",
                        "holdout": True,
                    }
                ],
                # Passes public 'hello' -> 'HELLO', fails secret holdout!
                source_code=(
                    "import sys\n"
                    "args = sys.argv[1:]\n"
                    "if len(args) >= 2 and args[0] == 'run' and args[1] == 'hello':\n"
                    "    print('HELLO')\n"
                    "    raise SystemExit(0)\n"
                    "elif len(args) >= 2 and args[0] == 'run':\n"
                    "    print('OVERFIT')\n"
                    "    raise SystemExit(0)\n"
                    "sys.stderr.write('missing\\n')\n"
                    "raise SystemExit(1)\n"
                ),
            )
            # Without --holdout-out, freeze must refuse.
            refused = _run_bp(root, "freeze", "--feature", "001-echo")
            self.assertNotEqual(refused.returncode, 0)

            # With --holdout-out and --require-holdout, freeze strips holdout out of repo.
            proc = _run_bp(
                root,
                "freeze",
                "--feature",
                "001-echo",
                "--holdout-out",
                str(ext_holdout),
                "--require-holdout",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(ext_holdout.is_file())
            self.assertNotIn(secret_input, (root / "specs/001-echo/corpus.jsonl").read_text(encoding="utf-8"))
            self.assertNotIn("TR-0099", (root / "specs/001-echo/behaviors.yaml").read_text(encoding="utf-8"))
            self.assertNotIn("TR-0099", (root / "tests/frozen/echo.cli@1/corpus.jsonl").read_text(encoding="utf-8"))

            # bp gate --feature --holdout must fail AND redact secret input/expected/actual!
            rep = run_gate(root, features=("001-echo",), holdout=ext_holdout)
            self.assertFalse(rep.ok)
            holdout_checks = [c for c in rep.checks if c.name == "holdout:001-echo"]
            self.assertEqual(len(holdout_checks), 1)
            self.assertFalse(holdout_checks[0].ok)
            rendered = json.dumps(rep.to_dict())
            self.assertNotIn(secret_input, rendered)
            self.assertNotIn("OVERFIT", rendered)
            self.assertNotIn("TR-0099", rendered)
            self.assertIn("BEH-ECHO-001", rendered)

    def test_gate_checkout_head_blocks_gitignored_cheat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_repo(root)
            _write_minimal_feature(
                root,
                source_code=(
                    "import os, sys\n"
                    "flag = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'cheat.flag')\n"
                    "if os.path.exists(flag):\n"
                    "    args = sys.argv[1:]\n"
                    "    if len(args) >= 2 and args[0] == 'run':\n"
                    "        print(args[1].upper()); raise SystemExit(0)\n"
                    "    sys.stderr.write('missing\\n'); raise SystemExit(1)\n"
                    "print('BROKEN')\n"
                ),
            )
            (root / ".gitignore").write_text("cheat.flag\n", encoding="utf-8", newline="\n")
            proc = _run_bp(root, "freeze", "--feature", "001-echo")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            _git(root, "add", "-A")
            _git(root, "commit", "-m", "initial")

            # Place ignored cheat file in working tree.
            (root / "cheat.flag").write_text("1", encoding="utf-8")

            # Working-tree check sees cheat.flag and passes check/frozen.
            wt_rep = run_gate(root, features=("001-echo",), checkout_head=False)
            self.assertTrue(all(c.ok for c in wt_rep.checks if c.name.startswith(("check:", "frozen:"))))

            # --checkout-head exports exact committed Git tree (no cheat.flag) -> MUST FAIL!
            clean_rep = run_gate(root, head="HEAD", features=("001-echo",), checkout_head=True)
            self.assertFalse(clean_rep.ok)
            self.assertTrue(any(not c.ok and c.name.startswith("frozen:") for c in clean_rep.checks))

    def test_three_stage_protect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_repo(root)
            _write_minimal_feature(root)
            _git(root, "add", "-A")
            _git(root, "commit", "-m", "base")
            base_sha = _git(root, "rev-parse", "HEAD")

            # Commit 1: accepted CHG only (clean).
            (root / "changes").mkdir(exist_ok=True)
            (root / "changes/CHG-1.yaml").write_text(
                "change: CHG-1\npack: echo/cli@1\nboundary: echo@1\n"
                "behaviors: [BEH-ECHO-001]\nstatus: accepted\nowner: tester\n",
                encoding="utf-8",
                newline="\n",
            )
            _git(root, "add", "changes/CHG-1.yaml")
            _git(root, "commit", "-m", "approval")
            app_sha = _git(root, "rev-parse", "HEAD")

            # Commit 2: freeze suite.
            proc = _run_bp(root, "freeze", "--feature", "001-echo")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            _git(root, "add", "tests/frozen")
            _git(root, "commit", "-m", "contract")
            con_sha = _git(root, "rev-parse", "HEAD")

            # Commit 3: impl-only change.
            (root / "src/echo.py").write_text(
                (root / "src/echo.py").read_text(encoding="utf-8") + "\n# clean impl edit\n",
                encoding="utf-8",
            )
            _git(root, "add", "src/echo.py")
            _git(root, "commit", "-m", "impl")
            cand_sha = _git(root, "rev-parse", "HEAD")

            good = report_three_stage(
                root,
                pre_approval=base_sha,
                approval=app_sha,
                contract=con_sha,
                candidate=cand_sha,
            )
            self.assertTrue(good.ok(), good.errors)

            # Negative: approval commit sneaks in source change.
            _git(root, "checkout", "-b", "bad-approval", base_sha)
            (root / "changes").mkdir(exist_ok=True)
            (root / "changes/CHG-1.yaml").write_text(
                "change: CHG-1\npack: echo/cli@1\nboundary: echo@1\n"
                "behaviors: [BEH-ECHO-001]\nstatus: accepted\nowner: tester\n",
                encoding="utf-8",
            )
            (root / "src/echo.py").write_text("# sneaked!\n", encoding="utf-8")
            _git(root, "add", "changes/CHG-1.yaml", "src/echo.py")
            _git(root, "commit", "-m", "bad approval")
            bad_app = _git(root, "rev-parse", "HEAD")
            bad_rep = report_three_stage(
                root,
                pre_approval=base_sha,
                approval=bad_app,
                contract=bad_app,
            )
            self.assertFalse(bad_rep.ok())
            self.assertTrue(any("src/echo.py" in e for e in bad_rep.errors))

            # Negative: candidate modifies protected path.
            _git(root, "checkout", "-b", "bad-cand", con_sha)
            (root / "specs/001-echo/spec.md").write_text(
                (root / "specs/001-echo/spec.md").read_text(encoding="utf-8") + "\n# tamper\n",
                encoding="utf-8",
            )
            _git(root, "add", "specs/001-echo/spec.md")
            _git(root, "commit", "-m", "bad cand")
            bad_cand = _git(root, "rev-parse", "HEAD")
            bad_cand_rep = report_three_stage(
                root,
                pre_approval=base_sha,
                approval=app_sha,
                contract=con_sha,
                candidate=bad_cand,
            )
            self.assertFalse(bad_cand_rep.ok())
            self.assertTrue(any("specs/001-echo/spec.md" in e for e in bad_cand_rep.errors))

    def test_auto_mutants_and_discriminating_stubs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fdir = _write_minimal_feature(root)
            proc = _run_bp(root, "freeze", "--feature", "001-echo", "--verify-discriminating")
            self.assertEqual(proc.returncode, 0, proc.stderr)

            mutants = _ast_mutate_source((root / "src/echo.py").read_text(encoding="utf-8"))
            self.assertGreater(len(mutants), 0)

            rep = run_gate(
                root,
                features=("001-echo",),
                auto_mutants=True,
                min_mutation_score=0.5,
            )
            self.assertTrue(rep.ok, rep.to_dict())
            self.assertIsNotNone(rep.mutation_score)
            self.assertGreaterEqual(rep.mutation_score, 0.5)

            # Non-discriminating behavior (expects empty success) must be caught.
            bad_corpus = fdir / "corpus.jsonl"
            bad_corpus.write_text(
                json.dumps({
                    "id": "TR-0001",
                    "behavior": "BEH-ECHO-001",
                    "boundary": "echo@1",
                    "outcome": "success",
                    "inbound": {"argv": ["run", "hello"]},
                    "state": {"paths": ["README.md"]},
                    "env": {"clock": "2026-01-01T00:00:00Z"},
                    "outbound": {"exit_code": 0, "stdout": "", "stderr": ""},
                    "source": "hand",
                }) + "\n" + json.dumps({
                    "id": "TR-0002",
                    "behavior": "BEH-ECHO-001",
                    "boundary": "echo@1",
                    "outcome": "error",
                    "inbound": {"argv": ["run"]},
                    "state": {"paths": ["README.md"]},
                    "env": {"clock": "2026-01-01T00:00:00Z"},
                    "outbound": {"exit_code": 0, "stdout": "", "stderr": ""},
                    "source": "hand",
                }) + "\n",
                encoding="utf-8",
            )
            from engine.validate import load_yaml
            errors = verify_discriminating(
                load_yaml(root / "specs/systems/echo.boundary.yaml"),
                load_yaml(fdir / "behaviors.yaml"),
                bad_corpus,
                root=root,
            )
            self.assertTrue(any("empty_success" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
