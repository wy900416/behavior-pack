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
        for group in (
            report.constitution_issues,
            report.roadmap_issues,
            report.pack_issues,
        )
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
        self.assertEqual(report.errors, 0)
        self.assertEqual(report.warnings, 0, report.to_dict())

    def test_draft_placeholders_are_allowed(self):
        project(self.root, status="draft")
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())

    def test_summary_counts(self):
        project(self.root)
        report = check_root(self.root)
        self.assertEqual(report.to_dict()["summary"]["features"], 1)
        self.assertEqual(
            [feature.feature.feature_id for feature in report.features],
            ["001-demo"],
        )


class StructureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def replace(self, name: str, old: str, new: str):
        path = self.directory / name
        path.write_text(path.read_text().replace(old, new), encoding="utf-8")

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
        path.write_text(spec(status="specified").replace("Because the test needs a feature.", "TODO"))
        report = check_root(self.root)
        self.assertIn("sdd.spec.placeholder", codes(report))

    def test_unknown_status(self):
        self.replace("spec.md", "status: accepted", "status: shipped")
        report = check_root(self.root)
        self.assertIn("sdd.spec.status", codes(report))

    def test_stage_scoping_allows_plan_placeholder_before_planned(self):
        path = self.root / "specs/001-demo/spec.md"
        path.write_text(spec(status="specified"))
        plan_path = self.root / "specs/001-demo/plan.md"
        plan_path.write_text(plan().replace("Small.", "TODO"))
        write(self.root / "specs/roadmap.md", roadmap(status="specified"))
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())

    def test_accepted_rejects_open_question(self):
        self.replace("spec.md", "None.", "- [ ] still undecided")
        report = check_root(self.root)
        self.assertIn("sdd.spec.open_question", codes(report))

    def test_invalid_priority(self):
        self.replace("spec.md", "| must | US-001 |", "| urgent | US-001 |")
        report = check_root(self.root)
        self.assertIn("sdd.spec.priority", codes(report))


class TraceabilityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_unknown_story(self):
        path = self.directory / "spec.md"
        path.write_text(path.read_text().replace("| must | US-001 |", "| must | US-999 |"))
        report = check_root(self.root)
        self.assertIn("sdd.spec.story_undefined", codes(report))

    def test_story_without_requirement_warns(self):
        path = self.directory / "spec.md"
        path.write_text(
            path.read_text().replace(
                "### US-001 — Do the thing",
                "### US-001 — Do the thing\n\n### US-002 — Unused",
            )
        )
        report = check_root(self.root)
        self.assertIn("sdd.spec.empty_story", codes(report))

    def test_untraced_requirement(self):
        path = self.directory / "spec.md"
        path.write_text(
            path.read_text().replace(
                "| FR-001 | the thing works | must | US-001 |",
                "| FR-001 | the thing works | must | US-001 |\n| FR-002 | another thing | must | US-001 |",
            )
        )
        report = check_root(self.root)
        self.assertIn("sdd.tasks.uncovered", codes(report))
        self.assertIn("sdd.validation.unmapped", codes(report))

    def test_task_cites_unknown_requirement(self):
        (self.directory / "tasks.md").write_text(tasks(cite="FR-999"))
        report = check_root(self.root)
        self.assertIn("sdd.tasks.unknown_requirement", codes(report))

    def test_task_without_requirement(self):
        (self.directory / "tasks.md").write_text(tasks(cite="the feature"))
        report = check_root(self.root)
        self.assertIn("sdd.tasks.requirement", codes(report))

    def test_unfinished_task_blocks_acceptance(self):
        (self.directory / "tasks.md").write_text(tasks(done=False))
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
            plan().replace("| P1 | PASS | spec.md |", "| P1 | EXCEPTION |  |")
        )
        report = check_root(self.root)
        self.assertIn("sdd.plan.constitution_evidence", codes(report))

    def test_unknown_principle(self):
        (self.directory / "plan.md").write_text(
            plan().replace("| P2 | PASS | tests |", "| P9 | PASS | tests |")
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


class PackBridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def make_pack(self, behavior="BEH-DEMO-001", trace="TR-0001"):
        write(
            self.root / "pack/behaviors/demo.pack.yaml",
            f"pack: demo/cli\nversion: 1\nbehaviors:\n  - id: {behavior}\n    examples: [TR-0001]\n",
        )
        write(self.root / "corpus/demo.jsonl", f'{{"id": "{trace}", "behavior": "{behavior}"}}\n')

    def test_known_behavior_and_trace(self):
        self.make_pack()
        project(self.root)
        (self.root / "specs/001-demo/validation.md").write_text(
            validation(behavior="BEH-DEMO-001", trace="TR-0001")
        )
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertEqual(report.warnings, 0, report.to_dict())

    def test_unknown_behavior(self):
        self.make_pack()
        project(self.root)
        (self.root / "specs/001-demo/validation.md").write_text(
            validation(behavior="BEH-DEMO-999", trace="TR-0001")
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.unknown_behavior", codes(report))

    def test_unknown_trace(self):
        self.make_pack()
        project(self.root)
        (self.root / "specs/001-demo/validation.md").write_text(
            validation(behavior="BEH-DEMO-001", trace="TR-9999")
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.unknown_trace", codes(report))

    def test_referenced_pack_missing(self):
        project(self.root)
        (self.root / "specs/001-demo/validation.md").write_text(
            validation(behavior="BEH-DEMO-001", trace="TR-0001")
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.pack", codes(report))

    def make_two(self):
        write(
            self.root / "pack/behaviors/demo.pack.yaml",
            "pack: demo/cli\nversion: 1\nbehaviors:\n"
            "  - id: BEH-DEMO-001\n    examples: [TR-0001]\n"
            "  - id: BEH-DEMO-002\n    examples: [TR-0002]\n",
        )
        write(
            self.root / "corpus/demo.jsonl",
            '{"id": "TR-0001", "behavior": "BEH-DEMO-001"}\n'
            '{"id": "TR-0002", "behavior": "BEH-DEMO-002"}\n',
        )

    def test_trace_must_belong_to_the_behavior(self):
        self.make_two()
        directory = project(self.root)
        (directory / "validation.md").write_text(
            validation(behavior="BEH-DEMO-001", trace="TR-0002")
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.trace_behavior", codes(report))

    def test_trace_must_be_an_example(self):
        write(
            self.root / "pack/behaviors/demo.pack.yaml",
            "pack: demo/cli\nversion: 1\nbehaviors:\n"
            "  - id: BEH-DEMO-001\n    examples: [TR-0009]\n",
        )
        write(self.root / "corpus/demo.jsonl", '{"id": "TR-0001", "behavior": "BEH-DEMO-001"}\n')
        directory = project(self.root)
        (directory / "validation.md").write_text(
            validation(behavior="BEH-DEMO-001", trace="TR-0001")
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.trace_example", codes(report))

    def test_behavior_row_without_trace_is_an_error(self):
        self.make_pack()
        directory = project(self.root)
        (directory / "validation.md").write_text(
            validation(behavior="BEH-DEMO-001", trace="n/a")
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.trace", codes(report))

    def test_trace_without_behavior_is_an_error(self):
        self.make_pack()
        directory = project(self.root)
        (directory / "validation.md").write_text(
            validation(behavior="n/a", trace="TR-0001")
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.mixed_na", codes(report))

    def test_unreferenced_pack_ids_warn(self):
        self.make_two()
        directory = project(self.root)
        (directory / "validation.md").write_text(
            validation(behavior="BEH-DEMO-001", trace="TR-0001")
        )
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertIn("sdd.pack.unreferenced_behavior", codes(report))
        self.assertIn("sdd.pack.unreferenced_trace", codes(report))

    def test_duplicate_validation_row_is_an_error(self):
        directory = project(self.root)
        row = "| FR-001 | n/a | n/a | unit test |"
        text = (directory / "validation.md").read_text().replace(row, row + "\n" + row)
        (directory / "validation.md").write_text(text)
        report = check_root(self.root)
        self.assertIn("sdd.validation.duplicate_row", codes(report))

    def test_feature_cannot_mix_na_and_behavior(self):
        self.make_pack()
        directory = project(self.root)
        spec_path = directory / "spec.md"
        spec_path.write_text(
            spec_path.read_text().replace(
                "| FR-001 | the thing works | must | US-001 |",
                "| FR-001 | the thing works | must | US-001 |\n"
                "| FR-002 | another thing | must | US-001 |",
            )
        )
        tasks_path = directory / "tasks.md"
        tasks_path.write_text(
            tasks_path.read_text().replace(
                "- [x] T001 do the thing (FR-001) in `src/app.py`",
                "- [x] T001 do the thing (FR-001) in `src/app.py`\n"
                "- [x] T002 do another thing (FR-002) in `src/app.py`",
            )
        )
        (directory / "validation.md").write_text(
            validation(behavior="BEH-DEMO-001", trace="TR-0001").replace(
                "| FR-001 | BEH-DEMO-001 | TR-0001 | unit test |",
                "| FR-001 | BEH-DEMO-001 | TR-0001 | unit test |\n"
                "| FR-002 | n/a | n/a | unit test |",
            )
        )
        report = check_root(self.root)
        self.assertIn("sdd.validation.feature_mixed_na", codes(report))

    def test_stale_validation_warns(self):
        directory = project(self.root)
        spec_path = directory / "spec.md"
        spec_path.write_text(
            spec_path.read_text().replace("updated: 2026-01-01", "updated: 2026-01-02")
        )
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())
        self.assertIn("sdd.validation.stale", codes(report))


class EvidenceResolutionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)
        write(
            self.root / "tests/sdd/test_sample.py",
            "import unittest\n\n"
            "class ExitCodeTest(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        pass\n",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def set_evidence(self, evidence: str):
        (self.directory / "validation.md").write_text(validation(evidence=evidence))

    def test_existing_class_resolves(self):
        self.set_evidence("`tests/sdd/test_sample.py::ExitCodeTest`")
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())

    def test_existing_method_resolves(self):
        self.set_evidence("`tests/sdd/test_sample.py::ExitCodeTest::test_ok`")
        report = check_root(self.root)
        self.assertEqual(report.errors, 0, report.to_dict())

    def test_renamed_class_is_rejected(self):
        self.set_evidence("`tests/sdd/test_sample.py::ThisTestDoesNotExist`")
        report = check_root(self.root)
        self.assertIn("sdd.validation.evidence_unresolved", codes(report))

    def test_missing_method_is_rejected(self):
        self.set_evidence("`tests/sdd/test_sample.py::ExitCodeTest::test_nope`")
        report = check_root(self.root)
        self.assertIn("sdd.validation.evidence_unresolved", codes(report))

    def test_missing_file_is_rejected(self):
        self.set_evidence("`tests/sdd/nope.py::ExitCodeTest`")
        report = check_root(self.root)
        self.assertIn("sdd.validation.evidence_unresolved", codes(report))


class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_mapping_row(self):
        text = validation().replace(
            "| FR-001 | n/a | n/a | unit test |",
            "| FR-999 | n/a | n/a | unit test |",
        )
        (self.directory / "validation.md").write_text(text)
        report = check_root(self.root)
        self.assertIn("sdd.validation.unknown_requirement", codes(report))
        self.assertIn("sdd.validation.unmapped", codes(report))

    def test_missing_criterion_evidence(self):
        text = validation().replace("| SC-001 | unit test |", "| SC-001 |  |")
        (self.directory / "validation.md").write_text(text)
        report = check_root(self.root)
        self.assertIn("sdd.validation.criterion_evidence", codes(report))

    def test_not_applicable_is_not_a_warning(self):
        report = check_root(self.root)
        self.assertEqual(report.warnings, 0, report.to_dict())


if __name__ == "__main__":
    unittest.main()
