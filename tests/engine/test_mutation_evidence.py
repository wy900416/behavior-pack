"""Tests confirming mutation diagnostics stay decoupled from evidence and acceptance."""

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

    def test_evidence_and_acceptance_do_not_include_mutation_check(self):
        code, _, err = self.record()
        self.assertEqual(code, 0, err)
        record = json.loads(self.evidence.read_text(encoding="utf-8"))
        names = [check["name"] for check in record["checks"]]
        self.assertNotIn("mutation-check", names)
        self.assertNotIn("mutants", record["inputs"])
        self.assertNotIn("mutants", record["runner"])
        self.assertNotIn("review_required", record["result"])
        self.assertNotIn("advisory", record["result"])
        self.assertTrue(record["result"]["ordinary"])

        record_path = self.root / "ledger/acceptance/acceptance.json"
        code, out, err = run_bp(
            "spec", "gate", "--all",
            "--root", str(self.root),
            "--record", str(record_path),
            "--json",
        )
        self.assertEqual(code, 0, err)
        acceptance = json.loads(record_path.read_text(encoding="utf-8"))
        check_names = [item["name"] for item in acceptance["features"][0]["checks"]]
        self.assertNotIn("mutation-check", check_names)

    def test_surviving_or_missing_mutation_file_does_not_affect_evidence(self):
        write(self.mutations, SURVIVOR_MUTATION)
        code, _, err = self.record()
        self.assertEqual(code, 0, err)
        self.assertNotIn("human review required", err)
        record = json.loads(self.evidence.read_text(encoding="utf-8"))
        self.assertTrue(record["result"]["ordinary"])

        # Modifying the mutation file is not tracked as a verification input.
        self.mutations.unlink()
        stale = verify_evidence_record(
            record,
            self.root,
            "001-demo",
            evidence_path=self.evidence,
        )
        self.assertFalse(any("mutants" in reason for reason in stale.stale_reasons), stale.stale_reasons)
        self.assertFalse(any("verification inputs changed" in reason for reason in stale.stale_reasons), stale.stale_reasons)

        # Even with a missing mutation file, evidence recording succeeds cleanly.
        code, _, err = self.record()
        self.assertEqual(code, 0, err)
        record = json.loads(self.evidence.read_text(encoding="utf-8"))
        self.assertTrue(record["result"]["ordinary"])
        verification = verify_evidence_record(
            record,
            self.root,
            "001-demo",
            evidence_path=self.evidence,
        )
        self.assertTrue(verification.ok, verification.errors)

    def test_metrics_still_runs_mutation_diagnostics_independently(self):
        write(self.mutations, SURVIVOR_MUTATION)
        code, out, err = run_bp(
            "metrics",
            "--root", str(self.root),
            "--feature", "001-demo",
            "--mutants", "mutations/demo.yaml",
            "--format", "json",
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["mutation"]["total"], 1)
        self.assertEqual(data["mutation"]["survived"], 1)
        self.assertEqual(data["mutation"]["mutation_score"], 0.0)


if __name__ == "__main__":
    unittest.main()
