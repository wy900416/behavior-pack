import tempfile
import unittest
from pathlib import Path

from sdd.trace import trace_root

from tests.sdd.helpers import project, tasks, validation, write


class TraceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_complete_requirement(self):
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

    def test_gap_without_task(self):
        (self.directory / "tasks.md").write_text(tasks(cite=""))
        report = trace_root(self.root)
        feature = report["features"][0]
        self.assertEqual(feature["coverage"]["complete"], 0)
        self.assertEqual(feature["gaps"][0]["missing"], ["task"])

    def test_behavior_and_trace_are_linked(self):
        write(
            self.root / "pack/behaviors/demo.pack.yaml",
            "pack: demo/cli\nversion: 1\nbehaviors:\n  - id: BEH-DEMO-001\n    examples: [TR-0001]\n",
        )
        write(self.root / "corpus/demo.jsonl", '{"id": "TR-0001"}\n')
        (self.directory / "validation.md").write_text(
            validation(behavior="BEH-DEMO-001", trace="TR-0001")
        )
        report = trace_root(self.root)
        row = report["features"][0]["requirements"][0]
        self.assertEqual(row["behaviors"], ["BEH-DEMO-001"])
        self.assertEqual(row["traces"], ["TR-0001"])
        self.assertEqual(report["summary"]["pack"]["traces"], 1)

    def test_selected_feature(self):
        report = trace_root(self.root, ["001"])
        self.assertEqual(len(report["features"]), 1)
        with self.assertRaises(ValueError):
            trace_root(self.root, ["999"])


if __name__ == "__main__":
    unittest.main()
