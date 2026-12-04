import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine.frozen import load_suite
from engine.regenerate import AmbiguityError, compare_implementations
from engine.regenerate.__main__ import main


class AmbiguityTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.suite = load_suite(self.repo / "tests/frozen/specd.cli@1")
        self.source = self.repo.parent / "specd/tools/specd.py"
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def mutant(self, name="risk"):
        source = self.source.read_text(encoding="utf-8")
        needle = 'print(f"{category:<6}asm'
        self.assertEqual(source.count(needle), 1)
        path = self.root / f"{name}.py"
        path.write_text(source.replace(needle, 'print(f"risk={category} asm'), encoding="utf-8")
        return path

    def test_identical_implementations_do_not_diverge(self):
        report = compare_implementations(
            self.suite, {"a": self.source, "b": self.source}, root=self.repo,
        )
        self.assertTrue(report.ok())
        self.assertEqual(report.divergences, ())
        self.assertEqual(report.rate, 0.0)

    def test_one_variant_diverges_on_one_behavior(self):
        report = compare_implementations(
            self.suite, {"old": self.source, "risk": self.mutant()}, root=self.repo,
        )
        self.assertEqual(len(report.divergences), 1)
        self.assertEqual(report.divergences[0].trace, "TR-0021")
        self.assertEqual(report.divergent_behaviors, {"BEH-SPECD-011"})
        self.assertAlmostEqual(report.rate, 1 / 12, places=4)

    def test_report_rendering(self):
        report = compare_implementations(
            self.suite, {"old": self.source, "risk": self.mutant()}, root=self.repo,
        )
        data = report.to_dict()
        self.assertEqual(data["divergent_cases"], 1)
        self.assertEqual(data["divergent_behaviors"], ["BEH-SPECD-011"])
        self.assertEqual(data["ambiguity_rate"], 0.0833)
        text = report.to_markdown()
        self.assertIn("# Ambiguity report", text)
        self.assertIn("TR-0021", text)

    def test_needs_at_least_two_implementations(self):
        with self.assertRaises(AmbiguityError):
            compare_implementations(self.suite, {"only": self.source}, root=self.repo)

    def test_cli_exits_with_divergence(self):
        three = {"old": str(self.source), "risk": str(self.mutant())}
        args = ["--suite", str(self.repo / "tests/frozen/specd.cli@1"), "--root", str(self.repo)]
        for name, path in three.items():
            args += ["--impl", f"{name}={path}"]
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            code = main(args)
        self.assertEqual(code, 1)
        report = json.loads(out.getvalue())
        self.assertEqual(report["divergent_cases"], 1)

    def test_cli_exits_zero_without_divergence(self):
        args = [
            "--suite", str(self.repo / "tests/frozen/specd.cli@1"),
            "--root", str(self.repo),
            "--impl", f"a={self.source}",
            "--impl", f"b={self.source}",
        ]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = main(args)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
