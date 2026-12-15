import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main

from tests.sdd.helpers import plan, project, tasks


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(["spec", *argv])
    return code, out.getvalue(), err.getvalue()


class CheckCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_clean_exit_zero(self):
        code, out, err = run("check", "--root", str(self.root))
        self.assertEqual(code, 0, err)
        self.assertIn("summary: 1 feature(s), 0 error(s), 0 warning(s)", out)

    def test_json_output(self):
        code, out, _ = run("check", "--root", str(self.root), "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["summary"]["features"], 1)
        self.assertEqual(data["features"][0]["feature"], "001-demo")

    def test_violation_exit_one(self):
        path = self.root / "specs/001-demo/plan.md"
        path.write_text(plan().replace("| P2 | PASS | tests |", "| P2 | EXCEPTION |  |"))
        code, out, _ = run("check", "--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertIn("exception without evidence", out)

    def test_strict_promotes_warnings(self):
        path = self.root / "specs/001-demo/tasks.md"
        path.write_text(tasks(path="the obvious place"))
        code, _, _ = run("check", "--root", str(self.root))
        self.assertEqual(code, 0)
        code, _, _ = run("check", "--root", str(self.root), "--strict")
        self.assertEqual(code, 1)

    def test_unusable_root_exit_two(self):
        with tempfile.TemporaryDirectory() as empty:
            code, _, err = run("check", "--root", empty)
        self.assertEqual(code, 2)
        self.assertIn("no specs/", err)

    def test_unknown_feature_exit_two(self):
        code, _, err = run("check", "999-nope", "--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("no such feature", err)


class TraceCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_trace_json(self):
        code, out, _ = run("trace", "--root", str(self.root), "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["summary"]["requirements"], 1)
        self.assertEqual(data["features"][0]["requirements"][0]["requirement"], "FR-001")


class NextCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_draft_has_next_command(self):
        project(self.root, status="draft")
        code, out, _ = run("next", "--root", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("001-demo: draft — bp spec prompt specify 001-demo", out)

    def test_accepted_is_done(self):
        project(self.root)
        code, out, _ = run("next", "--root", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("all features are accepted", out)


class PromptStatusCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        project(self.root, status="draft")

    def tearDown(self):
        self.tmp.cleanup()

    def test_prompt(self):
        code, out, _ = run("prompt", "plan", "001-demo", "--root", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("# SDD plan: 001-demo", out)
        self.assertIn("Prompt mode: `brief`", out)
        self.assertNotIn("P1 body.", out)

    def test_prompt_full(self):
        code, out, _ = run(
            "prompt", "plan", "001-demo", "--root", str(self.root), "--full"
        )
        self.assertEqual(code, 0)
        self.assertIn("P1 body.", out)
        self.assertIn("### `specs/001-demo/spec.md`", out)

    def test_status_transition(self):
        code, out, _ = run("status", "001-demo", "tasked", "--root", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("status -> tasked", out)
        self.assertIn("status: tasked", (self.root / "specs/001-demo/spec.md").read_text())

    def test_accepted_refuses_an_incomplete_feature(self):
        with tempfile.TemporaryDirectory() as other:
            root = Path(other)
            run("init", "--root", str(root))
            run("new", "Demo", "--root", str(root))
            code, _, err = run("status", "001-demo", "accepted", "--root", str(root))
            self.assertEqual(code, 2)
            self.assertIn("refusing accepted", err)
            self.assertIn("status: draft", (root / "specs/001-demo/spec.md").read_text(encoding="utf-8"))

    def test_accepted_force_records_that_it_was_forced(self):
        with tempfile.TemporaryDirectory() as other:
            root = Path(other)
            run("init", "--root", str(root))
            run("new", "Demo", "--root", str(root))
            code, out, _ = run("status", "001-demo", "accepted", "--force", "--root", str(root))
            self.assertEqual(code, 0)
            self.assertIn("forced: accepted with", out)
            self.assertIn("status: accepted", (root / "specs/001-demo/spec.md").read_text(encoding="utf-8"))

    def test_backwards_transition_requires_force(self):
        code, _, err = run("status", "001-demo", "accepted", "--root", str(self.root))
        self.assertEqual(code, 0, err)
        code, _, err = run("status", "001-demo", "specified", "--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("backwards", err)
        code, _, _ = run("status", "001-demo", "specified", "--force", "--root", str(self.root))
        self.assertEqual(code, 0)


class ScaffoldCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_then_new(self):
        code, out, _ = run("init", "--root", str(self.root))
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "specs/constitution.md").is_file())
        code, out, _ = run("new", "Cli feature", "--root", str(self.root), "--owner", "tester")
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "specs/001-cli-feature/spec.md").is_file())
        self.assertIn("001-cli-feature", out)


if __name__ == "__main__":
    unittest.main()
