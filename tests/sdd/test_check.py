import tempfile
import unittest
from pathlib import Path

from sdd.check import check_root

from tests.sdd.helpers import (
    constitution,
    plan,
    project,
    roadmap,
    spec,
    tasks,
    validation,
    write,
)


def codes(report) -> list[str]:
    return [
        issue.code
        for group in (report.constitution_issues, report.roadmap_issues)
        for issue in group
    ] + [issue.code for feature in report.features for issue in feature.issues]


class ValidProjectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_clean_project_has_no_issues(self):
        project(self.root)
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertEqual(report.warnings, 0, report.to_dict())

    def test_clean_project_with_contract(self):
        project(self.root, contract=True)
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertEqual(report.warnings, 0, report.to_dict())
        self.assertIsNotNone(report.features[0].contract)
        self.assertEqual(report.features[0].contract.pack_id, "demo/cli")

    def test_draft_placeholders_are_allowed(self):
        project(self.root, status="draft")
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())

    def test_summary_counts(self):
        project(self.root)
        report = check_root(self.root)
        self.assertEqual(report.to_dict()["summary"]["features"], 1)


class StructureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def replace(self, name: str, old: str, new: str):
        path = self.directory / name
        path.write_text(
            path.read_text(encoding="utf-8").replace(old, new),
            encoding="utf-8",
        )

    def test_missing_constitution(self):
        (self.root / "specs/constitution.md").unlink()
        report = check_root(self.root)
        self.assertIn("sdd.constitution.missing", codes(report))

    def test_missing_section(self):
        self.replace("spec.md", "## Why", "## Motivation")
        report = check_root(self.root)
        self.assertIn("sdd.spec.sections", codes(report))

    def test_duplicate_requirement(self):
        self.replace(
            "spec.md",
            "| FR-001 | the thing works | must | US-001 |",
            "| FR-001 | the thing works | must | US-001 |\n| FR-001 | again | must | US-001 |",
        )
        report = check_root(self.root)
        self.assertIn("sdd.spec.duplicate_requirement", codes(report))

    def test_placeholder_in_specified_spec(self):
        path = self.root / "specs/001-demo/spec.md"
        path.write_text(
            spec(status="specified").replace("Because the test needs a feature.", "TODO"),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertIn("sdd.spec.placeholder", codes(report))

    def test_unknown_status(self):
        self.replace("spec.md", "status: accepted", "status: shipped")
        report = check_root(self.root)
        self.assertIn("sdd.spec.status", codes(report))

    def test_invalid_priority(self):
        self.replace("spec.md", "| must | US-001 |", "| urgent | US-001 |")
        report = check_root(self.root)
        self.assertIn("sdd.spec.priority", codes(report))

    def test_stage_scoping_allows_plan_placeholder_before_planned(self):
        path = self.root / "specs/001-demo/spec.md"
        path.write_text(spec(status="specified"), encoding="utf-8")
        plan_path = self.root / "specs/001-demo/plan.md"
        plan_path.write_text(plan().replace("Small.", "TODO"), encoding="utf-8")
        write(self.root / "specs/roadmap.md", roadmap(status="specified"))
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())

    def test_accepted_rejects_open_question(self):
        self.replace("spec.md", "None.", "- [ ] still undecided")
        report = check_root(self.root)
        self.assertIn("sdd.spec.open_question", codes(report))


class TraceabilityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_unknown_story(self):
        path = self.directory / "spec.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace("| must | US-001 |", "| must | US-999 |"),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertIn("sdd.spec.story_undefined", codes(report))

    def test_story_without_requirement_warns(self):
        path = self.directory / "spec.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "### US-001 — Do the thing",
                "### US-001 — Do the thing\n\n### US-002 — Unused",
            ),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertIn("sdd.spec.empty_story", codes(report))

    def test_untraced_requirement(self):
        path = self.directory / "spec.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "| FR-001 | the thing works | must | US-001 |",
                "| FR-001 | the thing works | must | US-001 |\n| FR-002 | another thing | must | US-001 |",
            ),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertIn("sdd.tasks.uncovered", codes(report))
        self.assertIn("sdd.validation.unmapped", codes(report))

    def test_task_cites_unknown_requirement(self):
        (self.directory / "tasks.md").write_text(tasks(cite="FR-999"), encoding="utf-8")
        report = check_root(self.root)
        self.assertIn("sdd.tasks.unknown_requirement", codes(report))

    def test_task_without_requirement(self):
        (self.directory / "tasks.md").write_text(tasks(cite="the feature"), encoding="utf-8")
        report = check_root(self.root)
        self.assertIn("sdd.tasks.requirement", codes(report))

    def test_unfinished_task_blocks_acceptance(self):
        (self.directory / "tasks.md").write_text(tasks(done=False), encoding="utf-8")
        report = check_root(self.root)
        self.assertIn("sdd.tasks.open", codes(report))


class ConstitutionCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_principle_row(self):
        write(
            self.root / "specs/constitution.md",
            constitution(principles=("P1", "P2", "P3")),
        )
        report = check_root(self.root)
        self.assertIn("sdd.plan.constitution_missing", codes(report))

    def test_exception_without_evidence(self):
        (self.directory / "plan.md").write_text(
            plan().replace("| P1 | PASS | spec.md |", "| P1 | EXCEPTION |  |"),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertIn("sdd.plan.constitution_evidence", codes(report))

    def test_unknown_principle(self):
        (self.directory / "plan.md").write_text(
            plan().replace("| P2 | PASS | tests |", "| P9 | PASS | tests |"),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertIn("sdd.plan.constitution_unknown", codes(report))


class RoadmapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_status_mismatch(self):
        write(self.root / "specs/roadmap.md", roadmap(status="tasked"))
        report = check_root(self.root)
        self.assertIn("sdd.roadmap.status", codes(report))

    def test_unlisted_feature(self):
        write(self.root / "specs/roadmap.md", roadmap(feature="009-other"))
        report = check_root(self.root)
        self.assertIn("sdd.roadmap.unlisted", codes(report))
        self.assertIn("sdd.roadmap.unknown", codes(report))


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root, contract=True)

    def tearDown(self):
        self.tmp.cleanup()

    def mutate_behavior(self, old: str, new: str):
        path = self.directory / "behaviors.yaml"
        path.write_text(
            path.read_text(encoding="utf-8").replace(old, new),
            encoding="utf-8",
        )

    def test_unknown_requirement_link(self):
        self.mutate_behavior("requirements: [FR-001]", "requirements: [FR-999]")
        report = check_root(self.root)
        self.assertIn("sdd.contract.unknown_requirement", codes(report))

    def test_missing_requirements_link(self):
        self.mutate_behavior("    requirements: [FR-001]\n", "")
        report = check_root(self.root)
        self.assertIn("sdd.contract", codes(report))

    def test_example_not_in_corpus(self):
        self.mutate_behavior("examples: [TR-0001]", "examples: [TR-9999]")
        report = check_root(self.root)
        self.assertIn("sdd.contract.unknown_trace", codes(report))

    def test_trace_behavior_mismatch(self):
        path = self.directory / "corpus.jsonl"
        path.write_text('{"id": "TR-0001", "behavior": "BEH-OTHER"}\n', encoding="utf-8")
        report = check_root(self.root)
        self.assertIn("sdd.contract.trace_behavior", codes(report))

    def test_requirement_without_behavior_warns(self):
        path = self.directory / "spec.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "| FR-001 | the thing works | must | US-001 |",
                "| FR-001 | the thing works | must | US-001 |\n| FR-002 | another thing | must | US-001 |",
            ),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertIn("sdd.contract.requirement_unmapped", codes(report))

    def test_missing_boundary(self):
        (self.root / "specs/systems/demo.boundary.yaml").unlink()
        report = check_root(self.root)
        self.assertIn("sdd.contract", codes(report))

    def test_evidence_reference_must_resolve(self):
        path = self.directory / "validation.md"
        path.write_text(validation(evidence="tests/sdd/test_check.py::Nope"), encoding="utf-8")
        report = check_root(self.root)
        self.assertIn("sdd.validation.evidence_unresolved", codes(report))


class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_evidence_row(self):
        text = validation().replace(
            "| FR-001 |",
            "| FR-999 |",
        )
        (self.directory / "validation.md").write_text(text, encoding="utf-8")
        report = check_root(self.root)
        self.assertIn("sdd.validation.unknown_requirement", codes(report))
        self.assertIn("sdd.validation.unmapped", codes(report))

    def test_must_requirement_requires_test_reference(self):
        (self.directory / "validation.md").write_text(
            validation(evidence="`bp check` -> TR-0001 clean"),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.no_test_reference", codes(report))
        messages = [issue.message for issue in report.features[0].issues]
        self.assertTrue(
            any("FR-001 cites no test symbol" in message for message in messages),
            messages,
        )

    def test_should_requirement_allows_prose_evidence(self):
        spec_path = self.directory / "spec.md"
        spec_path.write_text(
            spec_path.read_text(encoding="utf-8").replace("| must | US-001 |", "| should | US-001 |"),
            encoding="utf-8",
        )
        (self.directory / "validation.md").write_text(
            validation(evidence="`bp check` -> TR-0001 clean"),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertNotIn("sdd.validation.no_test_reference", codes(report))

    def test_unresolved_reference_does_not_also_emit_no_test_reference(self):
        (self.directory / "validation.md").write_text(
            validation(evidence="tests/test_demo.py::DemoTest::test_missing"),
            encoding="utf-8",
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.evidence_unresolved", codes(report))
        self.assertNotIn("sdd.validation.no_test_reference", codes(report))

    def test_empty_or_tautological_test_body_warns(self):
        write(
            self.root / "tests/test_vacuous.py",
            (
                "import unittest\n\n"
                "class VacuousTest(unittest.TestCase):\n"
                "    def test_empty(self):\n"
                "        pass\n\n"
                "    def test_true_literal(self):\n"
                "        self.assertTrue(True)\n\n"
                "    def test_self_equal(self):\n"
                "        x = 1\n"
                "        self.assertEqual(x, x)\n\n"
                "    def test_assert_true(self):\n"
                "        assert True\n"
            ),
        )
        for method in ("test_empty", "test_true_literal", "test_self_equal", "test_assert_true"):
            (self.directory / "validation.md").write_text(
                validation(evidence=f"tests/test_vacuous.py::VacuousTest::{method}"),
                encoding="utf-8",
            )
            report = check_root(self.root)
            self.assertEqual(report.errors, 0, (method, report.to_dict()))
            self.assertEqual(report.warnings, 1, (method, report.to_dict()))
            self.assertIn("sdd.validation.evidence_no_assertion", codes(report), method)

    def test_single_test_backing_all_must_requirements_warns(self):
        spec_path = self.directory / "spec.md"
        spec_path.write_text(
            spec_path.read_text(encoding="utf-8").replace(
                "| FR-001 | the thing works | must | US-001 |",
                "| FR-001 | the thing works | must | US-001 |\n"
                "| FR-002 | another thing works | must | US-001 |",
            ),
            encoding="utf-8",
        )
        (self.directory / "tasks.md").write_text(
            tasks(cite="FR-001, FR-002"),
            encoding="utf-8",
        )
        val_text = validation().replace(
            "| FR-001 | tests/test_demo.py::DemoTest::test_demo |",
            "| FR-001 | tests/test_demo.py::DemoTest::test_demo |\n"
            "| FR-002 | tests/test_demo.py::DemoTest::test_demo |",
        )
        (self.directory / "validation.md").write_text(val_text, encoding="utf-8")
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertIn("sdd.validation.shared_test_reference", codes(report))

    def test_distinct_tests_for_multiple_must_requirements_are_clean(self):
        write(
            self.root / "tests/test_demo.py",
            (
                "import unittest\n\n"
                "class DemoTest(unittest.TestCase):\n"
                "    def test_demo(self):\n"
                "        self.assertEqual(1 + 1, 2)\n\n"
                "    def test_other(self):\n"
                "        self.assertEqual(2 + 2, 4)\n"
            ),
        )
        spec_path = self.directory / "spec.md"
        spec_path.write_text(
            spec_path.read_text(encoding="utf-8").replace(
                "| FR-001 | the thing works | must | US-001 |",
                "| FR-001 | the thing works | must | US-001 |\n"
                "| FR-002 | another thing works | must | US-001 |",
            ),
            encoding="utf-8",
        )
        (self.directory / "tasks.md").write_text(
            tasks(cite="FR-001, FR-002"),
            encoding="utf-8",
        )
        val_text = validation().replace(
            "| FR-001 | tests/test_demo.py::DemoTest::test_demo |",
            "| FR-001 | tests/test_demo.py::DemoTest::test_demo |\n"
            "| FR-002 | tests/test_demo.py::DemoTest::test_other |",
        )
        (self.directory / "validation.md").write_text(val_text, encoding="utf-8")
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertEqual(report.warnings, 0, report.to_dict())

    def test_missing_criterion_evidence(self):
        text = validation().replace("| SC-001 | unit test |", "| SC-001 |  |")
        (self.directory / "validation.md").write_text(text, encoding="utf-8")
        report = check_root(self.root)
        self.assertIn("sdd.validation.criterion_evidence", codes(report))

    def test_docs_only_feature_is_valid(self):
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertIsNone(report.features[0].contract)


if __name__ == "__main__":
    unittest.main()
