import tempfile
import unittest
from pathlib import Path

from sdd.model import ArtifactError, load_feature
from sdd.prompt import build_prompt, next_stage

from tests.sdd.helpers import project


class PromptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_plan_prompt_contains_governance_and_artifacts(self):
        prompt = build_prompt(self.root, "001-demo", "plan")
        self.assertIn("# SDD plan: 001-demo", prompt)
        self.assertIn("## Stage", prompt)
        self.assertIn("## Hard rules", prompt)
        self.assertIn("## Constitution", prompt)
        self.assertIn("Demo feature", prompt)
        self.assertIn("python3 -m sdd status 001-demo planned", prompt)
        self.assertIn("P1 — Spec first", prompt)

    def test_implement_prompt_includes_tasks(self):
        prompt = build_prompt(self.root, "001", "implement")
        self.assertIn("### `specs/001-demo/tasks.md`", prompt)
        self.assertIn("T001", prompt)

    def test_unknown_stage(self):
        with self.assertRaises(ArtifactError):
            build_prompt(self.root, "001-demo", "deploy")

    def test_unknown_feature(self):
        with self.assertRaises(ArtifactError):
            build_prompt(self.root, "999-nope", "plan")

    def test_next_stage(self):
        feature = load_feature(self.directory)
        self.assertIsNone(next_stage(feature))
        feature.spec_meta["status"] = "implemented"
        self.assertEqual(next_stage(feature), "validate")
        feature.spec_meta["status"] = "draft"
        self.assertEqual(next_stage(feature), "specify")


if __name__ == "__main__":
    unittest.main()
