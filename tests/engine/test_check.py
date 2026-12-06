import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine.check import main
from engine.corpus import load_corpus
from engine.validate import load_yaml


class CheckCommandTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.boundary = self.repo / "specs/systems/specd.boundary.yaml"
        self.pack = self.repo / "specs/002-specd-seam/behaviors.yaml"
        self.corpus = self.repo / "specs/002-specd-seam/corpus.jsonl"
        self.source = self.repo / "legacy/specd/specd.py"
        self.traces = load_corpus(
            self.corpus,
            boundary=load_yaml(self.boundary), pack=load_yaml(self.pack),
            check_paths=True, root=self.repo,
        )

    def run_main(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([
                str(self.boundary), str(self.pack), str(self.corpus), *extra,
            ])
        return code, out.getvalue(), err.getvalue()

    def write_actuals(self, mutate=None):
        rows = []
        for trace in self.traces:
            actual = dict(trace.outbound)
            if mutate:
                mutate(trace.id, actual)
            rows.append({"id": trace.id, "actual": actual})
        tmp = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
        with tmp:
            for row in rows:
                tmp.write(json.dumps(row) + "\n")
        return tmp.name

    def test_end_to_end_against_specd(self):
        code, out, err = self.run_main("--source", str(self.source))
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["summary"]["clean"], 24)
        self.assertEqual(report["exit_code"], 0)

    def test_regression_via_recorded_actuals(self):
        def mutate(trace_id, actual):
            if trace_id == "TR-0021":
                actual["stdout"] = actual["stdout"].replace("high  asm", "risk=high asm")

        path = self.write_actuals(mutate)
        try:
            code, out, _ = self.run_main("--actuals", path)
        finally:
            Path(path).unlink()
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertEqual(report["summary"]["regression"], 1)

    def test_known_deviation_from_ledger(self):
        def mutate(trace_id, actual):
            if trace_id == "TR-0008":
                actual["stdout"] = "bogus\n"

        path = self.write_actuals(mutate)
        try:
            code, out, _ = self.run_main(
                "--actuals", path,
                "--known-deviations", str(self.repo / "ledger/known-deviations.yaml"),
            )
        finally:
            Path(path).unlink()
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["summary"]["known deviation"], 1)
        result = next(r for r in report["results"] if r["trace"] == "TR-0008")
        self.assertEqual(result["known_deviation"], "KD-001")

    def test_declared_change_holds_for_proposed_scope(self):
        def mutate(trace_id, actual):
            if trace_id == "TR-0021":
                actual["stdout"] = actual["stdout"].replace("high  asm", "risk=high asm")

        path = self.write_actuals(mutate)
        try:
            code, out, _ = self.run_main(
                "--actuals", path, "--change", str(self.repo / "changes/CHG-1.yaml"),
            )
        finally:
            Path(path).unlink()
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["summary"]["declared change"], 1)
        result = next(r for r in report["results"] if r["trace"] == "TR-0021")
        self.assertEqual(result["action"], "hold")

    def test_markdown_output(self):
        path = self.write_actuals()
        try:
            code, out, _ = self.run_main("--actuals", path, "--format", "markdown")
        finally:
            Path(path).unlink()
        self.assertEqual(code, 0)
        self.assertIn("# Diff report", out)
        self.assertIn("clean", out)

    def test_validation_error_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.yaml"
            bad.write_text("unknowns: [x]\n", encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = main([str(bad), str(self.pack), str(self.corpus)])
        self.assertEqual(code, 2)
        self.assertIn("validation failed", out.getvalue())

    def test_needs_source_or_actuals(self):
        code, _, err = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("--source or --actuals", err)


if __name__ == "__main__":
    unittest.main()
