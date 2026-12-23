import json
import tempfile
import unittest
from pathlib import Path

from sdd.adopt import AdoptionError, adopt


class AdoptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_dry_run_reports_but_does_not_write(self):
        result = adopt(self.root, owner="team", dry_run=True)

        self.assertTrue(any(change.path == "specs/constitution.md" for change in result.changes))
        self.assertFalse((self.root / "specs").exists())
        self.assertFalse((self.root / "AGENTS.md").exists())

    def test_installs_workspace_and_copilot_integration(self):
        result = adopt(self.root, owner="team")

        self.assertTrue((self.root / "specs/constitution.md").is_file())
        self.assertTrue((self.root / "specs/roadmap.md").is_file())
        self.assertTrue((self.root / "specs/systems").is_dir())
        self.assertTrue((self.root / "AGENTS.md").is_file())
        self.assertTrue((self.root / ".github/copilot-instructions.md").is_file())
        self.assertTrue((self.root / ".github/agents/behavior-pack.agent.md").is_file())
        self.assertTrue((self.root / ".github/skills/behavior-pack/SKILL.md").is_file())
        self.assertIn('owner: "team"', (self.root / "specs/constitution.md").read_text())
        self.assertTrue(any(change.action == "create" for change in result.changes))

    def test_generated_entrypoints_do_not_preload_or_duplicate_context(self):
        adopt(self.root, owner="team")
        agent = (self.root / ".github/agents/behavior-pack.agent.md").read_text(encoding="utf-8")
        skill = (self.root / ".github/skills/behavior-pack/SKILL.md").read_text(encoding="utf-8")
        agents = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        copilot = (self.root / ".github/copilot-instructions.md").read_text(encoding="utf-8")

        self.assertNotIn("\nskills:", agent)
        self.assertNotIn("Read `AGENTS.md`", agent)
        self.assertIn("`behavior-pack` skill", agent)
        self.assertNotIn("Read `AGENTS.md`", skill)
        self.assertNotIn("whenToUse:", skill)
        self.assertIn("Use when asked", skill)
        self.assertNotIn("1. Read `specs/constitution.md`.", agents)
        self.assertIn("Read `specs/constitution.md` only when", agents)
        self.assertNotIn("bp spec prompt", copilot)
        self.assertIn("AGENTS.md", copilot)

    def test_preserves_existing_instructions_and_is_idempotent(self):
        agents = self.root / "AGENTS.md"
        agents.write_text("# Existing rules\n\nKeep this line.\n", encoding="utf-8")
        copilot = self.root / ".github/copilot-instructions.md"
        copilot.parent.mkdir(parents=True)
        copilot.write_text("# Existing Copilot rules\n", encoding="utf-8")

        adopt(self.root, owner="team")
        first = agents.read_text(encoding="utf-8")
        second_result = adopt(self.root, owner="team")

        self.assertIn("Keep this line.", first)
        self.assertIn("# Existing Copilot rules", copilot.read_text(encoding="utf-8"))
        self.assertEqual(first.count("<!-- BEGIN behavior-pack:managed -->"), 1)
        self.assertTrue(
            any(
                change.path == "AGENTS.md" and change.action == "unchanged"
                for change in second_result.changes
            )
        )

    def test_generated_guidance_requires_discriminating_traces(self):
        adopt(self.root, owner="team")
        agents = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        skill = (self.root / ".github/skills/behavior-pack/SKILL.md").read_text(
            encoding="utf-8",
        )
        agent = (self.root / ".github/agents/behavior-pack.agent.md").read_text(
            encoding="utf-8",
        )

        self.assertIn("discriminating trace", agents)
        self.assertIn("plausible naive implementation", agents)
        self.assertIn("second happy path", agents)
        self.assertIn("discriminating trace", skill)
        self.assertIn("plausible naive implementation", skill)
        self.assertIn("bp gate --root .", skill)
        self.assertIn("bp gate --root .", agents)
        self.assertIn("discriminating trace", agent)
        self.assertIn("naive implementation it rules out", " ".join(agent.split()))

    def test_does_not_overwrite_existing_workspace_artifacts(self):
        specs = self.root / "specs"
        specs.mkdir()
        constitution = specs / "constitution.md"
        constitution.write_text("---\nowner: local\n---\n# Local\n", encoding="utf-8")

        result = adopt(self.root, owner="team")

        self.assertIn("owner: local", constitution.read_text(encoding="utf-8"))
        self.assertTrue(
            any(
                change.path == "specs/constitution.md" and change.action == "skip"
                for change in result.changes
            )
        )

    def test_preserves_unmanaged_agent_unless_forced(self):
        agent = self.root / ".github/agents/behavior-pack.agent.md"
        agent.parent.mkdir(parents=True)
        agent.write_text("local agent\n", encoding="utf-8")

        result = adopt(self.root, owner="team")
        self.assertEqual(agent.read_text(encoding="utf-8"), "local agent\n")
        self.assertTrue(
            any(
                change.path == ".github/agents/behavior-pack.agent.md"
                and change.action == "skip"
                for change in result.changes
            )
        )

        adopt(self.root, owner="team", force=True)
        self.assertIn("Behavior-pack agent", agent.read_text(encoding="utf-8"))

    def test_malformed_managed_markers_block_adoption(self):
        (self.root / "AGENTS.md").write_text(
            "<!-- BEGIN behavior-pack:managed -->\n",
            encoding="utf-8",
        )
        with self.assertRaises(AdoptionError):
            adopt(self.root, owner="team")
        self.assertFalse((self.root / "specs").exists())

    def test_result_is_json_serializable(self):
        result = adopt(self.root, owner="team", dry_run=True)
        data = json.loads(json.dumps(result.to_dict()))
        self.assertEqual(data["owner"], "team")
        self.assertTrue(data["changes"])


if __name__ == "__main__":
    unittest.main()
