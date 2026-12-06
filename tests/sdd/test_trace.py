import tempfile
import unittest
from pathlib import Path

from sdd.trace import trace_root

from tests.sdd.helpers import project, tasks


class TraceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_complete_requirement_without_contract(self):
        project(self.root)
        report = trace_root(self.root)
        feature = report["features"][0]
        self.assertEqual(feature["coverage"]["requirements"], 1)
        self.assertEqual(feature["coverage"]["complete"], 1)
        self.assertEqual(feature["coverage"]["criteria_with_evidence"], 1)
        row = feature["requirements"][0]
        self.assertEqual(row["requirement"], "FR-001")
        self.assertEqual(row["story"], "US-001")
        self.assertEqual(row["tasks"], ["T001"])
        self.assertEqual(feature["gaps"], [])

    def test_behavior_and_trace_are_derived_from_contract(self):
        project(self.root, contract=True)
        report = trace_root(self.root)
        feature = report["features"][0]
        row = feature["requirements"][0]
        self.assertEqual(row["behaviors"], ["BEH-DEMO-001"])
        self.assertEqual(row["traces"], ["TR-0001"])
        self.assertEqual(feature["contract"]["pack"], "demo/cli")
        self.assertEqual(report["summary"]["executable_features"], 1)

    def test_gap_without_task(self):
        directory = project(self.root)
        (directory / "tasks.md").write_text(tasks(cite=""))
        report = trace_root(self.root)
        feature = report["features"][0]
        self.assertEqual(feature["coverage"]["complete"], 0)
        self.assertEqual(feature["gaps"][0]["missing"], ["task"])

    def test_gap_with_unmapped_requirement_in_executable_feature(self):
        directory = project(self.root, contract=True)
        spec = directory / "spec.md"
        spec.write_text(
            spec.read_text().replace(
                "| FR-001 | the thing works | must | US-001 |",
                "| FR-001 | the thing works | must | US-001 |\n| FR-002 | another | must | US-001 |",
            )
        )
        report = trace_root(self.root)
        rows = report["features"][0]["requirements"]
        second = next(row for row in rows if row["requirement"] == "FR-002")
        self.assertEqual(second["behaviors"], [])

    def test_selected_feature(self):
        project(self.root)
        report = trace_root(self.root, ["001"])
        self.assertEqual(len(report["features"]), 1)
        with self.assertRaises(ValueError):
            trace_root(self.root, ["999"])


if __name__ == "__main__":
    unittest.main()
