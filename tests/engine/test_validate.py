import copy
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine.validate import load_yaml, main, validate, validate_boundary, validate_files, validate_pack


class ValidateBoundaryTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.boundary = copy.deepcopy(load_yaml(self.repo / "specs/systems/specd.boundary.yaml"))
        self.pack = copy.deepcopy(load_yaml(self.repo / "specs/002-specd-seam/behaviors.yaml"))

    def errors(self):
        return validate(self.boundary, self.pack)

    def assert_error(self, fragment):
        errors = self.errors()
        self.assertTrue(any(fragment in error for error in errors), errors)

    def test_live_files_are_valid(self):
        self.assertEqual(self.errors(), [])
        self.assertEqual(
            validate_files(
                self.repo / "specs/systems/specd.boundary.yaml",
                self.repo / "specs/002-specd-seam/behaviors.yaml",
            ),
            [],
        )

    def test_unknowns_must_be_empty(self):
        self.boundary["unknowns"] = ["who owns the cache?"]
        self.assert_error("unknowns")

    def test_unknown_state_mode(self):
        self.boundary["state"]["repo-tree"]["mode"] = "sometimes"
        self.assert_error("mode must be one of")

    def test_inside_needs_snapshot_and_reset(self):
        self.boundary["state"]["repo-tree"] = {"mode": "inside"}
        self.assert_error("inside needs")

    def test_outside_needs_replay_and_contract(self):
        self.boundary["state"]["repo-tree"] = {"mode": "outside"}
        self.assert_error("outside needs")

    def test_shared_needs_contract(self):
        self.boundary["state"]["repo-tree"] = {"mode": "shared"}
        self.assert_error("shared needs")

    def test_read_only_needs_paths(self):
        self.boundary["state"]["repo-tree"] = {"mode": "read-only"}
        self.assert_error("read-only needs")

    def test_exclude_needs_risk_owner(self):
        self.boundary["exclude"].append({"what": "x", "why": "y"})
        self.assert_error("risk_owner")

    def test_bad_comparator(self):
        self.boundary["comparators"].append({"path": "x", "mode": "fuzzy"})
        self.assert_error("unknown mode")

    def test_bad_clock(self):
        self.boundary["env"]["clock"] = {"mode": "sometimes"}
        self.assert_error("clock.mode")


class ValidatePackTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.boundary = copy.deepcopy(load_yaml(self.repo / "specs/systems/specd.boundary.yaml"))
        self.pack = copy.deepcopy(load_yaml(self.repo / "specs/002-specd-seam/behaviors.yaml"))

    def assert_error(self, fragment):
        errors = validate_pack(self.pack, self.boundary)
        self.assertTrue(any(fragment in error for error in errors), errors)

    def test_pack_boundary_must_match(self):
        self.pack["boundary"] = "specd@9"
        self.assert_error("does not match")

    def test_duplicate_behavior_id(self):
        self.pack["behaviors"].append(copy.deepcopy(self.pack["behaviors"][0]))
        self.assert_error("duplicate behavior id")

    def test_behavior_needs_examples(self):
        self.pack["behaviors"][0]["examples"] = []
        self.assert_error("examples")

    def test_behavior_comparator_must_be_declared(self):
        self.pack["behaviors"][0]["comparators"] = ["not_declared"]
        self.assert_error("not declared in the boundary")

    def test_missing_since(self):
        del self.pack["behaviors"][0]["since"]
        self.assert_error("since")


class ValidateCliTest(unittest.TestCase):
    def test_main_accepts_the_live_files(self):
        repo = Path(__file__).resolve().parents[2]
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            code = main([
                str(repo / "specs/systems/specd.boundary.yaml"),
                str(repo / "specs/002-specd-seam/behaviors.yaml"),
            ])
        self.assertEqual(code, 0)
        self.assertIn("0 error(s)", out.getvalue())

    def test_main_rejects_an_invalid_boundary(self):
        repo = Path(__file__).resolve().parents[2]
        boundary = copy.deepcopy(load_yaml(repo / "specs/systems/specd.boundary.yaml"))
        boundary["unknowns"] = ["x"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "boundary.yaml"
            import yaml
            path.write_text(yaml.safe_dump(boundary), encoding="utf-8")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                code = main([str(path)])
        self.assertEqual(code, 1)
        self.assertIn("unknowns", err.getvalue())


if __name__ == "__main__":
    unittest.main()
