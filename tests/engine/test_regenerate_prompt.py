import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from engine.regenerate.prompt import build_prompt, main
from engine.validate import load_yaml


class RegenerationPromptTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.boundary = load_yaml(self.repo / "specs/systems/specd.boundary.yaml")
        self.pack = load_yaml(self.repo / "specs/002-specd-seam/behaviors.yaml")
        self.corpus = "specs/002-specd-seam/corpus.jsonl"

    def test_prompt_covers_the_pack_and_hides_the_implementation(self):
        prompt = build_prompt(self.boundary, self.pack, self.corpus)
        for behavior in self.pack["behaviors"]:
            self.assertIn(behavior["id"], prompt)
        for command in ("check", "hash", "ctx", "render", "index", "digest"):
            self.assertIn(command, prompt)
        self.assertIn("tests/frozen/specd.cli@6", prompt)
        self.assertNotIn("tools/specd.py", prompt)
        self.assertIn("Do **not** read", prompt)
        self.assertIn("## Execution environment", prompt)
        self.assertIn("repository root", prompt)
        self.assertIn("`git`: `\"present\"`", prompt)
        self.assertIn("en_US.UTF-8", prompt)

    def test_cli_writes_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "prompt.md"
            with redirect_stdout(io.StringIO()):
                code = main([
                    "--boundary", str(self.repo / "specs/systems/specd.boundary.yaml"),
                    "--pack", str(self.repo / "specs/002-specd-seam/behaviors.yaml"),
                    "--corpus", self.corpus,
                    "--out", str(out),
                ])
            self.assertEqual(code, 0)
            self.assertTrue(out.read_text().startswith("# Regenerate"))


if __name__ == "__main__":
    unittest.main()
