import copy
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine.corpus import Trace, load_corpus
from engine.reconcile import (
    declared_commands,
    main,
    reconcile,
    scan_cli_commands,
    scan_cli_commands_file,
)
from engine.validate import load_yaml


class ScanTest(unittest.TestCase):
    def test_scan_cli_commands(self):
        source = 'ap.add_argument("cmd", choices=["check", "hash", "index"])\n'
        self.assertEqual(scan_cli_commands(source), {"check", "hash", "index"})

    def test_scan_returns_empty_without_argparse_choices(self):
        self.assertEqual(scan_cli_commands("print('hello')\n"), set())

    def test_declared_commands(self):
        boundary = load_yaml("specs/systems/specd.boundary.yaml")
        self.assertEqual(
            declared_commands(boundary),
            {"check", "hash", "ctx", "render", "index", "digest"},
        )


class ReconcileTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.boundary = copy.deepcopy(load_yaml(self.repo / "specs/systems/specd.boundary.yaml"))
        self.pack = copy.deepcopy(load_yaml(self.repo / "specs/002-specd-seam/behaviors.yaml"))
        self.traces = load_corpus(
            self.repo / "specs/002-specd-seam/corpus.jsonl",
            boundary=self.boundary, pack=self.pack, check_paths=True, root=self.repo,
        )
        self.actual = scan_cli_commands_file(self.repo / "legacy/specd/specd.py")

    def test_live_seam_reconciles(self):
        result = reconcile(self.boundary, self.pack, self.traces, actual_commands=self.actual)
        self.assertEqual(result.errors, [])
        self.assertEqual(result.warnings, [])
        self.assertTrue(result.ok())

    def test_missing_implementation_command(self):
        actual = self.actual - {"hash"}
        result = reconcile(self.boundary, self.pack, self.traces, actual_commands=actual)
        self.assertTrue(any("'hash'" in error for error in result.errors), result.errors)

    def test_extra_implementation_command(self):
        actual = self.actual | {"import"}
        result = reconcile(self.boundary, self.pack, self.traces, actual_commands=actual)
        self.assertTrue(any("'import'" in error for error in result.errors), result.errors)

    def test_declared_outcome_without_trace(self):
        self.boundary["outcomes"]["timeout"] = "no response"
        result = reconcile(self.boundary, self.pack, self.traces, actual_commands=self.actual)
        self.assertTrue(any("'timeout'" in error for error in result.errors), result.errors)

    def test_behavior_without_trace(self):
        extra = copy.deepcopy(self.pack["behaviors"][0])
        extra["id"] = "BEH-SPECD-999"
        self.pack["behaviors"].append(extra)
        result = reconcile(self.boundary, self.pack, self.traces, actual_commands=self.actual)
        self.assertTrue(any("BEH-SPECD-999" in error for error in result.errors), result.errors)

    def test_undeclared_store(self):
        trace = Trace(
            id="TR-X", behavior="BEH-SPECD-001", boundary="specd@1", outcome="success",
            inbound={"argv": ["check", "."]}, state={"db": "snap"}, env={"clock": "real"},
            outbound={"exit_code": 0, "stdout": "", "stderr": ""}, source="hand",
        )
        result = reconcile(self.boundary, self.pack, [trace], actual_commands=self.actual)
        self.assertTrue(any("store 'db'" in error for error in result.errors), result.errors)

    def test_paths_need_a_read_only_store(self):
        self.boundary["state"]["repo-tree"] = {
            "mode": "inside", "snapshot": "dump", "reset": "truncate",
        }
        result = reconcile(self.boundary, self.pack, self.traces, actual_commands=self.actual)
        self.assertTrue(any("read-only" in error for error in result.errors), result.errors)

    def test_unused_store_is_a_warning(self):
        self.boundary["state"]["cache"] = {
            "mode": "inside", "snapshot": "dump", "reset": "truncate",
        }
        result = reconcile(self.boundary, self.pack, self.traces, actual_commands=self.actual)
        self.assertEqual(result.errors, [])
        self.assertTrue(any("'cache'" in warning for warning in result.warnings), result.warnings)

    def test_cli_returns_zero(self):
        repo = self.repo
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            code = main([
                str(repo / "specs/systems/specd.boundary.yaml"),
                str(repo / "specs/002-specd-seam/behaviors.yaml"),
                str(repo / "specs/002-specd-seam/corpus.jsonl"),
                "--source", str(repo / "legacy/specd/specd.py"),
            ])
        self.assertEqual(code, 0)
        self.assertIn("0 error(s)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
