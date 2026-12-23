import tempfile
import unittest
from pathlib import Path

from sdd.model import ArtifactError, load_feature
from sdd.prompt import build_prompt, next_stage

from tests.sdd.helpers import project, spec, tasks, validation


class PromptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_plan_prompt_is_brief(self):
        brief = build_prompt(self.root, "001-demo", "plan")
        full = build_prompt(self.root, "001-demo", "plan", mode="full")

        self.assertIn("# SDD plan: 001-demo", brief)
        self.assertIn("Prompt mode: `brief`", brief)
        self.assertIn("## Stage", brief)
        self.assertIn("## Hard rules", brief)
        self.assertIn("## Constitution", brief)
        self.assertIn("P1 — Spec first", brief)
        self.assertIn("## Artifact index", brief)
        self.assertIn("`specs/001-demo/spec.md`", brief)
        self.assertIn("bp spec status 001-demo planned", brief)
        self.assertIn("bp spec prompt plan 001-demo --full", brief)
        self.assertNotIn("P1 body.", brief)
        self.assertNotIn("the thing works", brief)
        self.assertLess(len(brief), len(full))

    def test_full_plan_prompt_embeds_constitution_and_artifacts(self):
        prompt = build_prompt(self.root, "001-demo", "plan", mode="full")

        self.assertIn("## Constitution (`specs/constitution.md`)", prompt)
        self.assertIn("P1 body.", prompt)
        self.assertIn("the thing works", prompt)
        self.assertIn("### `specs/001-demo/spec.md`", prompt)

    def test_implement_prompt_includes_only_unfinished_tasks(self):
        done_prompt = build_prompt(self.root, "001", "implement")
        self.assertIn("Tasks: 1/1 complete", done_prompt)
        self.assertIn("Unfinished tasks: none", done_prompt)
        self.assertNotIn("T001 do the thing", done_prompt)

        (self.directory / "tasks.md").write_text(tasks(done=False), encoding="utf-8")
        prompt = build_prompt(self.root, "001", "implement")
        self.assertIn("Tasks: 0/1 complete", prompt)
        self.assertIn("T001 do the thing", prompt)
        self.assertIn("`specs/001-demo/tasks.md`", prompt)

    def test_clarify_prompt_includes_open_questions(self):
        (self.directory / "spec.md").write_text(
            spec(status="draft", extra_question="- [ ] Should we ship it?"),
            encoding="utf-8",
        )
        prompt = build_prompt(self.root, "001-demo", "clarify")
        self.assertIn("Should we ship it?", prompt)

    def test_validate_prompt_lists_evidence_gaps(self):
        (self.directory / "validation.md").write_text(
            validation(evidence="TODO"),
            encoding="utf-8",
        )
        prompt = build_prompt(self.root, "001-demo", "validate")
        self.assertIn("Missing requirement evidence: FR-001", prompt)
        self.assertIn("Validation placeholders: TODO", prompt)

    def test_accept_prompt_summarizes_gate(self):
        prompt = build_prompt(self.root, "001-demo", "accept")
        self.assertIn("### Acceptance snapshot", prompt)
        self.assertIn("Tasks: 1/1 complete", prompt)
        self.assertIn("Requirement evidence: 1/1", prompt)
        self.assertIn("Open questions: none", prompt)
        self.assertIn("Behavior contract: absent", prompt)
        self.assertIn("bp gate", prompt)

    def test_unknown_mode(self):
        with self.assertRaises(ArtifactError):
            build_prompt(self.root, "001-demo", "plan", mode="verbose")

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
