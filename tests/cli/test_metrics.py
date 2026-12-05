import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main
from engine.frozen import load_suite
from engine.metrics import diff_noise, flaky_rate, human_minutes

REPO = Path(__file__).resolve().parents[2]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class MetricsUnitTest(unittest.TestCase):
    def test_diff_noise(self):
        report = {"results": [
            {"class": "clean", "differences": []},
            {"class": "regression", "differences": [{"path": "x"}]},
            {"class": "declared change", "differences": [{"path": "y"}]},
        ]}
        result = diff_noise(report)
        self.assertEqual(result["diffs"], 2)
        self.assertEqual(result["noise"], 1)
        self.assertEqual(result["diff_noise"], 0.5)

    def test_human_minutes(self):
        result = human_minutes([{"minutes": 5}, {"minutes": 15}, {"minutes": 10}])
        self.assertEqual(result["changes"], 3)
        self.assertEqual(result["median"], 10)
        self.assertEqual(result["total"], 30)

    def test_flaky_rate_detects_alternating_hash(self):
        suite = load_suite(REPO / "tests/frozen/specd.cli@4")
        source = REPO / "legacy/specd/specd.py"
        with tempfile.TemporaryDirectory() as tmp:
            wrapper = Path(tmp) / "flaky.py"
            wrapper.write_text(
                "import pathlib, subprocess, sys\n"
                f"real = {str(source)!r}\n"
                'counter = pathlib.Path(__file__).with_name("counter")\n'
                'if sys.argv[1:2] == ["hash"]:\n'
                '    n = int(counter.read_text()) if counter.exists() else 0\n'
                '    counter.write_text(str(n + 1))\n'
                '    if n % 2 == 1:\n'
                '        sys.stdout.write("wrong\\n")\n'
                '        sys.exit(0)\n'
                'proc = subprocess.run([sys.executable, real, *sys.argv[1:]], capture_output=True, text=True)\n'
                'sys.stdout.write(proc.stdout)\n'
                'sys.stderr.write(proc.stderr)\n'
                'sys.exit(proc.returncode)\n',
                encoding="utf-8",
            )
            result = flaky_rate(suite, wrapper, runs=2, root=REPO)
        self.assertEqual(result["unstable"], ["TR-0008"])
        self.assertAlmostEqual(result["flaky_rate"], round(1 / 24, 4))


class MetricsCliTest(unittest.TestCase):
    def test_runs_report_zero_flaky(self):
        code, out, err = run("metrics", "--runs", "2")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["flaky"]["flaky_rate"], 0.0)

    def test_no_inputs_is_usage_error(self):
        code, _, err = run("metrics")
        self.assertEqual(code, 2)
        self.assertIn("no metric inputs", err)

    def test_report_diff_noise(self):
        report = {"results": [
            {"class": "regression", "differences": [{"path": "x"}]},
            {"class": "declared change", "differences": [{"path": "y"}]},
        ]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            code, out, _ = run("metrics", "--report", str(path))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["diff_noise"]["diff_noise"], 0.5)

    def test_human_minutes_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "minutes.jsonl"
            path.write_text('{"minutes": 5}\n{"minutes": 15}\n', encoding="utf-8")
            code, out, _ = run("metrics", "--human-minutes", str(path))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["human_minutes"]["median"], 10)


if __name__ == "__main__":
    unittest.main()
