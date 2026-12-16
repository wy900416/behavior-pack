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
        self.assertEqual(report["summary"]["clean"], 25)
        self.assertEqual(report["exit_code"], 0)

    def test_trace_filter_reports_selection(self):
        path = self.write_actuals()
        try:
            code, out, err = self.run_main("--actuals", path, "--trace", "TR-0021")
        finally:
            Path(path).unlink()
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["selection"], {"selected": 1, "total": 25})
        self.assertEqual(report["summary"]["clean"], 1)
        self.assertEqual([row["trace"] for row in report["results"]], ["TR-0021"])

    def test_filters_keep_full_change_validation(self):
        code, out, err = self.run_main(
            "--source", str(self.source),
            "--trace", "TR-0001",
            "--change", str(self.repo / "changes/CHG-1.yaml"),
        )
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["summary"]["clean"], 1)
        self.assertEqual(report["change"], "CHG-1")

    def test_behavior_and_limit_filters(self):
        code, out, err = self.run_main(
            "--source", str(self.source),
            "--behavior", "BEH-SPECD-005",
            "--limit", "1",
        )
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["summary"]["clean"], 1)
        self.assertEqual(report["results"][0]["behavior"], "BEH-SPECD-005")

    def test_unknown_trace_is_a_usage_error(self):
        code, _, err = self.run_main("--source", str(self.source), "--trace", "TR-NOPE")
        self.assertEqual(code, 2)
        self.assertIn("unknown trace(s): TR-NOPE", err)

    def test_limit_must_be_positive(self):
        code, _, err = self.run_main("--source", str(self.source), "--limit", "0")
        self.assertEqual(code, 2)
        self.assertIn("--limit must be a positive integer", err)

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

    def test_known_deviation_matches_the_recorded_symptom(self):
        def mutate(trace_id, actual):
            if trace_id == "TR-0008":
                actual["stderr"] = "Traceback (most recent call last):\n  ...\n"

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

    def test_known_deviation_does_not_excuse_an_unrelated_diff(self):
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
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertEqual(report["summary"]["known deviation"], 0)
        self.assertEqual(report["summary"]["regression"], 1)

    def test_expired_known_deviation_is_a_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.yaml"
            ledger.write_text(
                "- id: KD-OLD\n"
                "  system: specd@1\n"
                "  behaviors: [BEH-SPECD-004]\n"
                "  symptom: s\n"
                "  repro: r\n"
                "  why_excluded: w\n"
                "  risk: r\n"
                "  owner: o\n"
                "  review_by: 2020-01-01\n"
                "  status: open\n",
                encoding="utf-8",
            )
            path = self.write_actuals()
            try:
                code, _, err = self.run_main(
                    "--actuals", path, "--known-deviations", str(ledger),
                    "--today", "2026-12-07",
                )
            finally:
                Path(path).unlink()
        self.assertEqual(code, 2)
        self.assertIn("due for review", err)

    def test_declared_change_holds_for_proposed_scope(self):
        def mutate(trace_id, actual):
            if trace_id == "TR-0021":
                actual["stdout"] = actual["stdout"].replace("high  asm", "risk=high asm")

        path = self.write_actuals(mutate)
        try:
            code, out, _ = self.run_main(
                "--actuals", path, "--change", str(self.repo / "changes/CHG-1.yaml"),
            )
            allowed_code, allowed_out, _ = self.run_main(
                "--actuals", path, "--change", str(self.repo / "changes/CHG-1.yaml"),
                "--allow-proposed",
            )
        finally:
            Path(path).unlink()
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertEqual(report["summary"]["declared change"], 1)
        self.assertTrue(report["unapproved"])
        result = next(r for r in report["results"] if r["trace"] == "TR-0021")
        self.assertEqual(result["action"], "hold")
        self.assertEqual(allowed_code, 0)
        allowed_report = json.loads(allowed_out)
        self.assertTrue(allowed_report["unapproved"])
        self.assertFalse(allowed_report["require_accepted"])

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
