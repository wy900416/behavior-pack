import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from sdd.model import load_feature
from sdd.scaffold import ScaffoldError, init, new, set_status, slugify

from tests.sdd.helpers import project


def quiet(fn, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


class InitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_creates_both_files(self):
        quiet(init, self.root)
        self.assertTrue((self.root / "specs/constitution.md").is_file())
        self.assertTrue((self.root / "specs/roadmap.md").is_file())
        self.assertTrue((self.root / "specs/systems").is_dir())
        self.assertIn("version: 1.0.0", (self.root / "specs/constitution.md").read_text())
        self.assertIn("| Phase | Feature | Status |", (self.root / "specs/roadmap.md").read_text())

    def test_init_refuses_to_clobber(self):
        quiet(init, self.root)
        with self.assertRaises(ScaffoldError):
            quiet(init, self.root)

    def test_init_force_overwrites(self):
        quiet(init, self.root)
        target = self.root / "specs/constitution.md"
        target.write_text("local edit", encoding="utf-8")
        quiet(init, self.root, force=True)
        self.assertNotEqual(target.read_text(encoding="utf-8"), "local edit")


class NewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        quiet(init, self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_creates_numbered_artifacts(self):
        directory = quiet(new, self.root, "My First Feature", owner="tester")
        self.assertEqual(directory.name, "001-my-first-feature")
        for name in ("spec.md", "plan.md", "tasks.md", "validation.md"):
            self.assertTrue((directory / name).is_file(), name)
        self.assertIn("status: draft", (directory / "spec.md").read_text())
        self.assertIn("owner: tester", (directory / "spec.md").read_text())
        self.assertIn("| 1 | 001-my-first-feature | draft |", (self.root / "specs/roadmap.md").read_text())
        feature = load_feature(directory)
        self.assertEqual(feature.status, "draft")

    def test_new_increments_number(self):
        quiet(new, self.root, "One")
        second = quiet(new, self.root, "Two")
        self.assertEqual(second.name, "002-two")
        from sdd.check import check_root

        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())

    def test_new_requires_constitution(self):
        with tempfile.TemporaryDirectory() as other:
            with self.assertRaises(ScaffoldError):
                quiet(new, Path(other), "Nope")

    def test_slugify(self):
        self.assertEqual(slugify("Spec-Driven Development!"), "spec-driven-development")
        self.assertEqual(slugify("  "), "feature")


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_status_updates_spec_and_roadmap(self):
        quiet(set_status, self.root, "001-demo", "tasked")
        spec = (self.directory / "spec.md").read_text()
        self.assertIn("status: tasked", spec)
        self.assertIn("| 1 | 001-demo | tasked |", (self.root / "specs/roadmap.md").read_text())

    def test_invalid_status_rejected(self):
        with self.assertRaises(ScaffoldError):
            quiet(set_status, self.root, "001-demo", "done")

    def test_unknown_feature_rejected(self):
        with self.assertRaises(ScaffoldError):
            quiet(set_status, self.root, "009-nope", "tasked")


if __name__ == "__main__":
    unittest.main()
