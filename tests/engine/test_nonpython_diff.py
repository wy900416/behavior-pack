import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.frozen import load_suite
from engine.regenerate import compare_implementations
from engine.regenerate.__main__ import main as regen_main
from tests.trust_helpers import executable_project, write

REPO = Path(__file__).resolve().parents[2]

OK_TOOL = """\
import sys
if len(sys.argv) < 2 or sys.argv[1] != "run":
    print("bad usage", file=sys.stderr)
    raise SystemExit(2)
print("ok")
"""

DIFF_TOOL = """\
import sys
if len(sys.argv) < 2 or sys.argv[1] != "run":
    print("bad usage", file=sys.stderr)
    raise SystemExit(2)
print("different")
"""


def run_bp(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp_main(list(argv))
    return code, out.getvalue(), err.getvalue()


class NonPythonDiffParityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.feature_dir = executable_project(self.root, status="accepted")
        write(self.root / "legacy/a.tool", OK_TOOL)
        write(self.root / "legacy/b.tool", OK_TOOL)
        write(self.root / "legacy/diff.tool", DIFF_TOOL)
        (self.feature_dir / "runner.yaml").write_text(
            "source: legacy/a.tool\n"
            "root: .\n"
            f"interpreter: [{json.dumps(sys.executable)}]\n"
            "commands: [run]\n",
            encoding="utf-8",
        )
        self.suite = load_suite(self.root / "tests/frozen/demo.cli@1")

    def tearDown(self):
        self.tmp.cleanup()

    def test_compare_implementations_with_configured_interpreter_zero_and_nonzero_divergence(self):
        same = compare_implementations(
            self.suite,
            {"a": self.root / "legacy/a.tool", "b": self.root / "legacy/b.tool"},
            interpreter=[sys.executable],
        )
        self.assertTrue(same.ok())
        self.assertEqual(same.rate, 0.0)

        diverged = compare_implementations(
            self.suite,
            {"a": self.root / "legacy/a.tool", "b": self.root / "legacy/diff.tool"},
            interpreter=[sys.executable],
        )
        self.assertFalse(diverged.ok())
        self.assertEqual(len(diverged.divergences), 1)
        self.assertEqual(diverged.rate, 1.0)

        sh = shutil.which("sh")
        if sh:
            sh_ok = self.root / "legacy/ok.sh"
            sh_diff = self.root / "legacy/diff.sh"
            write(sh_ok, 'printf "ok\\n"\n')
            write(sh_diff, 'printf "nope\\n"\n')
            sh_same = compare_implementations(
                self.suite, {"a": sh_ok, "b": sh_ok}, interpreter=[sh],
            )
            self.assertTrue(sh_same.ok())
            sh_div = compare_implementations(
                self.suite, {"a": sh_ok, "b": sh_diff}, interpreter=[sh],
            )
            self.assertEqual(len(sh_div.divergences), 1)

    def test_compare_implementations_per_impl_interpreters_mapping(self):
        write(self.root / "legacy/py_diff.py", DIFF_TOOL)
        report = compare_implementations(
            self.suite,
            {"tool": self.root / "legacy/a.tool", "py": self.root / "legacy/py_diff.py"},
            interpreter=None,
            interpreters={"tool": [sys.executable], "py": None},
        )
        self.assertEqual(len(report.divergences), 1)
        self.assertEqual(report.divergences[0].behavior, "BEH-DEMO-001")

    def test_bp_diff_uses_feature_runner_interpreter_and_standalone_override(self):
        code, out, err = run_bp(
            "diff", "--root", str(self.root), "--feature", "001-demo",
            "--impl", "a=legacy/a.tool",
            "--impl", "b=legacy/b.tool",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["divergent_cases"], 0)

        code, out, err = run_bp(
            "diff", "--root", str(self.root), "--feature", "001-demo",
            "--impl", "a=legacy/a.tool",
            "--impl", "b=legacy/diff.tool",
        )
        self.assertEqual(code, 1, err)
        self.assertEqual(json.loads(out)["divergent_cases"], 1)

        code, out, err = run_bp(
            "diff",
            "--suite", str(self.root / "tests/frozen/demo.cli@1"),
            "--interpreter-json", json.dumps([sys.executable]),
            "--impl", f"a={self.root / 'legacy/a.tool'}",
            "--impl", f"b={self.root / 'legacy/diff.tool'}",
        )
        self.assertEqual(code, 1, err)
        self.assertEqual(json.loads(out)["ambiguity_rate"], 1.0)

        code, _, err = run_bp(
            "diff",
            "--suite", str(self.root / "tests/frozen/demo.cli@1"),
            "--interpreter-json", "not-json",
            "--impl", f"a={self.root / 'legacy/a.tool'}",
            "--impl", f"b={self.root / 'legacy/b.tool'}",
        )
        self.assertEqual(code, 2)
        self.assertIn("--interpreter-json", err)

        with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()):
            code = regen_main([
                "--suite", str(self.root / "tests/frozen/demo.cli@1"),
                "--interpreter-json", json.dumps([sys.executable]),
                "--impl", f"a={self.root / 'legacy/a.tool'}",
                "--impl", f"b={self.root / 'legacy/diff.tool'}",
            ])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout.getvalue())["divergent_cases"], 1)

    def test_bp_metrics_impl_uses_configured_interpreter(self):
        code, out, err = run_bp(
            "metrics", "--root", str(self.root), "--feature", "001-demo",
            "--impl", "a=legacy/a.tool",
            "--impl", "b=legacy/diff.tool",
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["ambiguity"]["divergent_cases"], 1)
        self.assertEqual(data["ambiguity"]["ambiguity_rate"], 1.0)

        code, out, err = run_bp(
            "metrics",
            "--suite", str(self.root / "tests/frozen/demo.cli@1"),
            "--interpreter-json", json.dumps([sys.executable]),
            "--impl", f"a={self.root / 'legacy/a.tool'}",
            "--impl", f"b={self.root / 'legacy/b.tool'}",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["ambiguity"]["divergent_cases"], 0)

        code, out, err = run_bp(
            "metrics", "--root", str(self.root), "--feature", "001-demo",
            "--runs", "2",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["flaky"]["flaky_rate"], 0.0)

    def test_default_python_behavior_preserved_when_interpreter_unset(self):
        write(self.root / "legacy/ok.py", OK_TOOL)
        report = compare_implementations(
            self.suite,
            {"a": self.root / "legacy/demo.py", "b": self.root / "legacy/ok.py"},
        )
        self.assertTrue(report.ok())
        self.assertEqual(report.divergences, ())

    def test_v1_docs_archived_and_active_docs_clean(self):
        for name in ("ACCEPTANCE.md", "GITHUB_PROTECTION.md"):
            self.assertFalse((REPO / "docs" / name).exists())
            archived = REPO / "docs" / "archive" / name
            self.assertTrue(archived.is_file())
            self.assertIn("Archived", archived.read_text(encoding="utf-8")[:500])
        banned = ("bp evidence", "bp spec gate", "bp hostcheck", "docs/ACCEPTANCE.md", "docs/GITHUB_PROTECTION.md")
        for rel in ("README.md", "specs/constitution.md", "docs/WORKFLOW.md", ".github/CODEOWNERS"):
            text = (REPO / rel).read_text(encoding="utf-8")
            for term in banned:
                self.assertNotIn(term, text, f"{rel} still references {term!r}")


if __name__ == "__main__":
    unittest.main()
