import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from sdd.discover import build_prompt, main
from sdd.scaffold import init, new


class DiscoverPromptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        with redirect_stdout(io.StringIO()):
            init(self.root)
            self.feature = new(self.root, "Existing checkout", owner="team")
        self.source = self.root / "app.py"
        self.source.write_text("print('ok')\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_prompt_describes_brownfield_discovery_and_gates(self):
        prompt = build_prompt(self.root, self.feature.name, "app.py")

        self.assertIn("# Brownfield behavior discovery", prompt)
        self.assertIn("Existing implementation or adapter: `app.py`", prompt)
        self.assertIn("at least 20 complete traces", prompt)
        self.assertIn("Repair the owning artifact", prompt)
        self.assertIn("bp check --feature", prompt)
        self.assertIn("bp freeze --feature", prompt)
        self.assertIn("Set each status milestone", prompt)
        self.assertIn("bp spec status", prompt)
        self.assertIn("plan.md", prompt)
        self.assertIn("validation.md", prompt)
        self.assertIn("Do not mark the feature `accepted`", prompt)
        self.assertIn("`boundary.exclude`", prompt)
        self.assertIn("warning rather than error", prompt)
        self.assertIn("Discrimination rule", prompt)
        self.assertIn("plausible naive implementation", prompt)
        self.assertIn("discriminating example", prompt)
        self.assertIn("interpreter", prompt)
        self.assertIn("commands", prompt)
        self.assertIn("protocol: http", prompt)
        self.assertIn("serve_args", prompt)
        self.assertIn("health_path", prompt)
        self.assertIn("routes", prompt)
        self.assertIn("mode: inside", prompt)
        self.assertIn("kind: sqlite", prompt)
        self.assertIn("base_url_env", prompt)
        self.assertIn("bp gate --root .", prompt)
        self.assertNotIn("If the real seam is HTTP", prompt)
        self.assertIn("print('ok')", (self.root / "app.py").read_text())
        self.assertNotIn("print('ok')", prompt)

    def test_source_defaults_to_runner_yaml(self):
        (self.feature / "runner.yaml").write_text(
            "source: app.py\nroot: .\n",
            encoding="utf-8",
        )
        prompt = build_prompt(self.root, self.feature.name)
        self.assertIn("Existing implementation or adapter: `app.py`", prompt)

    def test_missing_source_is_an_error(self):
        with self.assertRaises(ValueError):
            build_prompt(self.root, self.feature.name, "missing.py")

    def test_cli_writes_prompt(self):
        out = self.root / "discover.md"
        with redirect_stdout(io.StringIO()):
            code = main([
                "--root", str(self.root),
                "--feature", self.feature.name,
                "--source", "app.py",
                "--out", str(out),
            ])
        self.assertEqual(code, 0)
        self.assertIn("Brownfield behavior discovery", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
