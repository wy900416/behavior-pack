import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.evidence import verify_evidence_record
from tests.sdd.helpers import write
from tests.trust_helpers import executable_project


def run_bp(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp_main(list(argv))
    return code, out.getvalue(), err.getvalue()


KILLED_MUTATION = """\
- id: wrong-output
  file: legacy/demo.py
  description: print the wrong result
  find: 'print("ok")'
  replace: 'print("wrong")'
  count: 1
"""

SURVIVOR_MUTATION = """\
- id: neutral-comment
  file: legacy/demo.py
  description: add a comment without changing output
  find: 'import argparse'
  replace: 'import argparse  # neutral'
  count: 1
"""


class MutationEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = executable_project(self.root, status="accepted")
        self.mutations = self.root / "mutations/demo.yaml"
        write(self.mutations, KILLED_MUTATION)
        self.runner = self.directory / "runner.yaml"
        self.runner.write_text(
            self.runner.read_text(encoding="utf-8").replace(
                "root: .\n",
                "root: .\nmutants: mutations/demo.yaml\n",
                1,
            ),
            encoding="utf-8",
        )
        self.evidence = self.root / "ledger/evidence/001-demo.json"

    def tearDown(self):
        self.tmp.cleanup()

    def record(self):
        return run_bp(
            "evidence", "record",
            "--feature", "001-demo",
            "--root", str(self.root),
            "--out", str(self.evidence),
        )

    def mutation_check(self, record):
        return next(
            check for check in record["checks"]
            if check["name"] == "mutation-check"
        )

    def test_killed_mutation_is_advisory_and_bound_to_evidence(self):
        code, out, err = self.record()
        self.assertEqual(code, 0, err)
        record = json.loads(self.evidence.read_text(encoding="utf-8"))
        mutation = self.mutation_check(record)
        self.assertTrue(mutation["advisory"])
        self.assertFalse(mutation["required"])
        self.assertEqual(mutation["status"], "pass")
        self.assertEqual(mutation["summary"]["total"], 1)
        self.assertEqual(mutation["summary"]["killed"], 1)
        self.assertEqual(mutation["summary"]["survived"], 0)
        self.assertEqual(mutation["summary"]["mutation_score"], 1.0)
        self.assertFalse(mutation["summary"]["review_required"])
        self.assertEqual(mutation["results"][0]["failing"], ["TR-0001"])
        self.assertTrue(record["result"]["ordinary"])
        self.assertFalse(record["result"]["review_required"])
        self.assertEqual(record["runner"]["mutants"], "mutations/demo.yaml")

        verification = verify_evidence_record(
            record,
            self.root,
            "001-demo",
            evidence_path=self.evidence,
        )
        self.assertTrue(verification.ok, verification.errors)

    def test_surviving_mutation_requires_review_but_does_not_fake_failure(self):
        write(self.mutations, SURVIVOR_MUTATION)
        code, _, err = self.record()
        self.assertEqual(code, 0, err)
        self.assertIn("human review required", err)
        record = json.loads(self.evidence.read_text(encoding="utf-8"))
        mutation = self.mutation_check(record)
        self.assertEqual(mutation["status"], "review")
        self.assertEqual(mutation["summary"]["survived"], 1)
        self.assertTrue(mutation["summary"]["review_required"])
        self.assertEqual(mutation["survivors"], ["neutral-comment"])
        self.assertTrue(record["result"]["acceptance_eligible"])
        self.assertTrue(record["result"]["ordinary"])
        self.assertTrue(record["result"]["review_required"])

        record_path = self.root / "ledger/acceptance/acceptance.json"
        code, out, err = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--record", str(record_path),
            "--json",
        )
        self.assertEqual(code, 0, err)
        gate = json.loads(out)
        self.assertTrue(gate["ordinary"])
        acceptance = json.loads(record_path.read_text(encoding="utf-8"))
        checks = acceptance["features"][0]["checks"]
        mutation_record = next(item for item in checks if item["name"] == "mutation-check")
        self.assertEqual(mutation_record["status"], "review")
        self.assertEqual(mutation_record["summary"]["survived"], 1)

    def test_missing_mutation_file_blocks_evidence_and_acceptance(self):
        self.runner.write_text(
            self.runner.read_text(encoding="utf-8").replace(
                "mutations/demo.yaml",
                "mutations/missing.yaml",
                1,
            ),
            encoding="utf-8",
        )
        code, _, err = self.record()
        self.assertEqual(code, 1)
        self.assertIn("missing mutation file", err)
        record = json.loads(self.evidence.read_text(encoding="utf-8"))
        self.assertFalse(record["result"]["acceptance_eligible"])
        self.assertTrue(
            any("missing mutation file" in error for error in record["result"]["errors"]),
            record["result"]["errors"],
        )
        code, _, _ = run_bp(
            "spec", "gate", "001-demo",
            "--root", str(self.root),
            "--evidence", str(self.evidence),
        )
        self.assertEqual(code, 1)

    def test_mutation_file_change_invalidates_evidence(self):
        code, _, err = self.record()
        self.assertEqual(code, 0, err)
        record = json.loads(self.evidence.read_text(encoding="utf-8"))
        self.mutations.write_text(
            KILLED_MUTATION + "\n# changed mutation input\n",
            encoding="utf-8",
        )
        verification = verify_evidence_record(
            record,
            self.root,
            "001-demo",
            evidence_path=self.evidence,
        )
        self.assertFalse(verification.ok)
        self.assertTrue(
            any("mutants" in reason for reason in verification.stale_reasons),
            verification.stale_reasons,
        )

    def test_edited_mutation_summary_is_rejected(self):
        code, _, err = self.record()
        self.assertEqual(code, 0, err)
        from engine.evidence import _record_id
        record = json.loads(self.evidence.read_text(encoding="utf-8"))
        mutation = self.mutation_check(record)
        mutation["status"] = "review"
        mutation["summary"]["survived"] = 1
        mutation["survived"] = 1
        mutation["survivors"] = ["forged"]
        record["evidence_id"] = _record_id(record)
        verification = verify_evidence_record(
            record,
            self.root,
            "001-demo",
            evidence_path=self.evidence,
        )
        self.assertFalse(verification.ok)
        self.assertTrue(
            any("mutation-check" in error for error in verification.errors),
            verification.errors,
        )


if __name__ == "__main__":
    unittest.main()
