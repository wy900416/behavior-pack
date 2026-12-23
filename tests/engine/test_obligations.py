import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.obligations import (
    ObligationError,
    normalize_path,
    plan_obligations,
)
from tests.trust_helpers import commit_all, git


POLICY = """\
schema: behavior-pack.policy/v1
profile: behavior-change@1
surface_rules:
  documentation:
    required_methods: [structure]
  behavior:
    required_methods: [behavior-contract, frozen-suite]
  automation:
    required_methods: [test-program]
"""


def declaration(*surfaces: tuple[str, str, list[str]], obligations: list[str]):
    surface_rows = "\n".join(
        f"""\
  - id: {surface_id}
    kind: {kind}
    paths:
{chr(10).join(f"      - {path}" for path in paths)}"""
        for surface_id, kind, paths in surfaces
    )
    obligation_rows = "\n".join(obligations) if obligations else ""
    return f"""\
schema: behavior-pack.verification-declaration/v1
feature: 010-demo
surfaces:
{surface_rows}
obligations:
{obligation_rows}
"""


def obligation(
    obligation_id: str,
    surface: str,
    method: str,
    subject: str = "the declared evidence is required",
):
    return f"""\
  - id: {obligation_id}
    subject: {subject}
    surface: {surface}
    method:
      type: {method}"""


def run_bp(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp_main(list(argv))
    return code, out.getvalue(), err.getvalue()


def init_repository(root: Path) -> None:
    git(root, "init")
    git(root, "config", "user.email", "tester@example.invalid")
    git(root, "config", "user.name", "Tester")


class ObligationPlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        init_repository(self.root)
        self.policy = self.root / "policy.yaml"
        self.policy.write_text(POLICY, encoding="utf-8")
        self.declaration_path = "specs/010-demo/verification.yaml"

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, message: str, files: dict[str, str]):
        for path, content in files.items():
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        commit_all(self.root, message)

    def plan(self, *declarations: str):
        return plan_obligations(
            self.root,
            base="HEAD~1",
            head="HEAD",
            policy_path=self.policy,
            declaration_paths=declarations or (self.declaration_path,),
        )

    def test_documentation_profile_maps_a_documentation_change(self):
        value = declaration(
            ("DOCS", "documentation", ["docs/"]),
            obligations=[obligation("OB-001", "DOCS", "structure")],
        )
        self.commit(
            "base",
            {"README.md": "base\n", self.declaration_path: value},
        )
        self.commit("docs", {"docs/guide.md": "changed\n"})

        plan = self.plan()

        self.assertTrue(plan["mapping"]["complete"], plan["mapping"]["missing"])
        self.assertEqual(plan["mapping"]["changed_paths"], 1)
        self.assertEqual(plan["paths"][0]["mappings"][0]["surface"], "010-demo/DOCS")
        self.assertEqual(plan["paths"][0]["mappings"][0]["missing_methods"], [])
        self.assertEqual(plan["obligations"][0]["result"], "not_run")
        self.assertFalse(plan["authority"]["trusted"])
        self.assertFalse(plan["authority"]["verification_run"])

    def test_documentation_policy_cannot_map_executable_code_without_behavior_evidence(self):
        policy = self.root / "docs-policy.yaml"
        policy.write_text(
            """\
schema: behavior-pack.policy/v1
profile: documentation@1
surface_rules:
  documentation:
    required_methods: [structure]
""",
            encoding="utf-8",
        )
        value = declaration(
            ("CODE", "behavior", ["src/demo.py"]),
            obligations=[obligation("OB-001", "CODE", "behavior-contract")],
        )
        self.commit(
            "base",
            {"src/demo.py": "before\n", self.declaration_path: value},
        )
        self.commit("change code", {"src/demo.py": "after\n"})

        plan = plan_obligations(
            self.root,
            base="HEAD~1",
            head="HEAD",
            policy_path=policy,
            declaration_paths=[self.declaration_path],
        )

        self.assertFalse(plan["mapping"]["complete"])
        finding = plan["mapping"]["missing"][0]
        self.assertEqual(finding["surface"], "010-demo/CODE")
        self.assertIn("does not allow this surface kind", finding["reason"])

    def test_missing_required_method_is_a_mapping_gap(self):
        value = declaration(
            ("API", "behavior", ["src/api.py"]),
            obligations=[obligation("OB-001", "API", "behavior-contract")],
        )
        self.commit(
            "base",
            {"src/api.py": "before\n", self.declaration_path: value},
        )
        self.commit("change API", {"src/api.py": "after\n"})

        plan = self.plan()

        self.assertFalse(plan["mapping"]["complete"])
        mapping = plan["paths"][0]["mappings"][0]
        self.assertEqual(mapping["present_methods"], ["behavior-contract"])
        self.assertEqual(mapping["missing_methods"], ["frozen-suite"])
        self.assertEqual(mapping["mapping_complete"], False)

    def test_an_automation_change_uses_a_different_method_without_claiming_behavior(self):
        value = declaration(
            ("TOOLS", "automation", ["tools/"]),
            obligations=[obligation("OB-001", "TOOLS", "test-program")],
        )
        self.commit(
            "base",
            {"tools/check.py": "before\n", self.declaration_path: value},
        )
        self.commit("change tool", {"tools/check.py": "after\n"})

        plan = self.plan()

        self.assertTrue(plan["mapping"]["complete"])
        mapping = plan["paths"][0]["mappings"][0]
        self.assertEqual(mapping["surface_kind"], "automation")
        self.assertEqual(mapping["present_methods"], ["test-program"])
        self.assertEqual(mapping["mapping_complete"], True)
        self.assertEqual(plan["obligations"][0]["result"], "not_run")

    def test_an_undeclared_path_is_not_treated_as_documentation(self):
        value = declaration(
            ("DOCS", "documentation", ["docs/"]),
            obligations=[obligation("OB-001", "DOCS", "structure")],
        )
        self.commit(
            "base",
            {"src/hidden.py": "before\n", self.declaration_path: value},
        )
        self.commit("change unreported code", {"src/hidden.py": "after\n"})

        plan = self.plan()

        self.assertFalse(plan["mapping"]["complete"])
        self.assertEqual(plan["mapping"]["missing"][0]["surface"], None)
        self.assertEqual(
            plan["mapping"]["missing"][0]["surface_kind"],
            "unclassified",
        )

    def test_a_new_declaration_is_a_control_change_not_verification_coverage(self):
        value = declaration(
            ("API", "behavior", ["src/api.py"]),
            obligations=[
                obligation("OB-001", "API", "behavior-contract"),
                obligation("OB-002", "API", "frozen-suite"),
            ],
        )
        self.commit("base", {"README.md": "base\n"})
        self.commit(
            "feature",
            {"src/api.py": "value = 1\n", self.declaration_path: value},
        )

        plan = self.plan()

        self.assertTrue(plan["mapping"]["complete"])
        self.assertEqual(
            [item["path"] for item in plan["control_changes"]],
            [self.declaration_path],
        )
        self.assertTrue(plan["control_changes"][0]["requires_review"])
        self.assertEqual([row["path"] for row in plan["paths"]], ["src/api.py"])

    def test_a_move_requires_coverage_for_both_paths(self):
        value = declaration(
            ("DOCS", "documentation", ["docs/old/"]),
            obligations=[obligation("OB-001", "DOCS", "structure")],
        )
        self.commit(
            "base",
            {"docs/old/guide.md": "base\n", self.declaration_path: value},
        )
        (self.root / "docs/old/guide.md").unlink()
        self.commit("move", {"docs/new/guide.md": "base\n"})

        plan = self.plan()

        self.assertFalse(plan["mapping"]["complete"])
        self.assertEqual(
            [(row["status"], row["path"]) for row in plan["paths"]],
            [("A", "docs/new/guide.md"), ("D", "docs/old/guide.md")],
        )
        self.assertFalse(plan["paths"][0]["mapping_complete"])
        self.assertTrue(plan["paths"][1]["mapping_complete"])


class ObligationInputTest(unittest.TestCase):
    def test_paths_must_be_repository_relative_and_literal(self):
        for value in ("../outside.py", "/absolute.py", "src/*.py", "src//file.py"):
            with self.subTest(value=value):
                with self.assertRaises(ObligationError):
                    normalize_path(value, "path")

    def test_directory_prefix_is_kept_distinct_from_an_exact_path(self):
        self.assertEqual(normalize_path("src/api.py", "path"), "src/api.py")
        self.assertEqual(normalize_path("src/api/", "path"), "src/api/")

    def test_cli_exit_codes_distinguish_planning_and_input_errors(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            init_repository(root)
            policy = root / "policy.yaml"
            policy.write_text(POLICY, encoding="utf-8")
            value = declaration(
                ("API", "behavior", ["src/api.py"]),
                obligations=[
                    obligation("OB-001", "API", "behavior-contract"),
                    obligation("OB-002", "API", "frozen-suite"),
                ],
            )
            declaration_path = "specs/demo/verification.yaml"
            for path, content in (
                ("src/api.py", "before\n"),
                (declaration_path, value),
            ):
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            commit_all(root, "base")
            (root / "src/api.py").write_text("after\n", encoding="utf-8")
            commit_all(root, "change")

            common = [
                "obligations",
                "plan",
                "--root",
                str(root),
                "--base",
                "HEAD~1",
                "--policy",
                str(policy),
                "--declaration",
                declaration_path,
            ]
            code, out, err = run_bp(*common)
            self.assertEqual(code, 0, err)
            plan = json.loads(out)
            self.assertTrue(plan["mapping"]["complete"])
            self.assertFalse(plan["authority"]["verification_run"])

            code, out, err = run_bp(*common, "--format", "markdown")
            self.assertEqual(code, 0, err)
            self.assertIn("Methods run: `0`", out)
            self.assertIn("does not constitute verification", out)

            code, _, err = run_bp(
                "obligations",
                "plan",
                "--root",
                str(root),
                "--base",
                "does-not-exist",
                "--policy",
                str(policy),
                "--declaration",
                declaration_path,
            )
            self.assertEqual(code, 2)
            self.assertIn("cannot resolve Git commit", err)


if __name__ == "__main__":
    unittest.main()
