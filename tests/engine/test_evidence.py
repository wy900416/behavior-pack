import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.evidence import (
    EVIDENCE_SCHEMA,
    collect_evidence,
    environment_identity,
    verify_evidence_record,
)
from engine.runner import RUNNER_VERSION
from tests.trust_helpers import commit_all, executable_project, init_git, write


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = executable_project(self.root)
        init_git(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, **kwargs):
        return collect_evidence(self.root, "001-demo", **kwargs)

    def test_record_binds_exact_inputs_and_is_repeatable(self):
        record = self.record()
        self.assertEqual(record["schema"], EVIDENCE_SCHEMA)
        self.assertEqual(record["feature"], "001-demo")
        self.assertEqual(record["kind"], "executable")
        self.assertTrue(record["candidate"]["commit"])
        self.assertEqual(record["candidate"]["working_tree"], [])
        self.assertTrue(record["candidate"]["content_sha256"])
        self.assertTrue(record["inputs"]["behavior_contract"]["sha256"])
        self.assertTrue(record["inputs"]["boundary"]["sha256"])
        self.assertTrue(record["inputs"]["corpus"]["sha256"])
        self.assertTrue(record["inputs"]["suite"]["suite_hash"])
        self.assertEqual(record["runner"]["version"], RUNNER_VERSION)
        self.assertEqual(record["environment"]["identity"], environment_identity()["identity"])
        self.assertEqual(
            record["selection"]["selected"],
            ["TR-0001"],
        )
        self.assertTrue(record["selection"]["full"])
        behavior = next(c for c in record["checks"] if c["name"] == "behavior-check")
        self.assertNotIn("observations", behavior)
        self.assertEqual(behavior["selected"], ["TR-0001"])
        self.assertEqual(behavior["summary"]["clean"], 1)
        frozen = next(c for c in record["checks"] if c["name"] == "frozen-suite")
        self.assertNotIn("observations", frozen)
        self.assertTrue(record["result"]["ordinary"])

        second = self.record()
        self.assertEqual(second["evidence_id"], record["evidence_id"])
        self.assertEqual(second, record)
        verification = verify_evidence_record(record, self.root, "001-demo")
        self.assertTrue(verification.ok, verification.errors)
        self.assertTrue(verification.ordinary)
        self.assertEqual(verification.decision, "accepted")

    def test_code_change_invalidates_evidence(self):
        record = self.record()
        source = self.root / "legacy/demo.py"
        source.write_text(source.read_text(encoding="utf-8").replace('print("ok")', 'print("changed")'), encoding="utf-8")
        verification = verify_evidence_record(record, self.root, "001-demo")
        self.assertFalse(verification.ok)
        self.assertTrue(any("candidate content" in reason for reason in verification.stale_reasons))
        self.assertTrue(any("source" in reason for reason in verification.stale_reasons))

    def test_fixture_change_invalidates_evidence(self):
        record = self.record()
        write(self.root / "corpus/fixtures/input.txt", "changed\n")
        verification = verify_evidence_record(record, self.root, "001-demo")
        self.assertFalse(verification.ok)
        self.assertTrue(any("fixtures" in reason for reason in verification.stale_reasons))

    def test_comparator_change_invalidates_evidence(self):
        record = self.record()
        boundary = self.root / "specs/systems/demo.boundary.yaml"
        boundary.write_text(
            boundary.read_text(encoding="utf-8").replace(
                "  - path: stdout\n    mode: exact",
                "  - path: stdout\n"
                "    mode: normalized\n"
                "    rule: mask-timestamp\n"
                "    clock: true\n"
                "    reason: test comparator change\n"
                "    owner: tester",
                1,
            ),
            encoding="utf-8",
        )
        verification = verify_evidence_record(record, self.root, "001-demo")
        self.assertFalse(verification.ok)
        self.assertTrue(any("boundary" in reason for reason in verification.stale_reasons))

    def test_filtered_run_cannot_stand_in_for_full_coverage(self):
        record = self.record(trace_ids=["TR-0001"], limit=1)
        self.assertFalse(record["selection"]["full"])
        self.assertFalse(record["result"]["acceptance_eligible"])
        self.assertTrue(any("filtered run" in error for error in record["result"]["errors"]))
        verification = verify_evidence_record(record, self.root, "001-demo")
        self.assertFalse(verification.ok)
        self.assertTrue(any("filtered run" in error for error in verification.errors))

    def test_evidence_for_another_commit_is_rejected(self):
        record = self.record()
        write(self.root / "README.md", "new commit\n")
        commit_all(self.root, "advance")
        verification = verify_evidence_record(record, self.root, "001-demo")
        self.assertFalse(verification.ok)
        self.assertTrue(any("candidate commit changed" in reason for reason in verification.stale_reasons))

        forged = dict(record)
        forged["candidate"] = dict(record["candidate"])
        forged["candidate"]["commit"] = "0" * 40
        verification = verify_evidence_record(forged, self.root, "001-demo")
        self.assertFalse(verification.ok)
        self.assertTrue(any("commit" in error for error in verification.errors))

    def test_evidence_id_and_observations_are_not_trusted_when_edited(self):
        record = self.record()
        record["checks"][-1]["status"] = "skipped"
        verification = verify_evidence_record(record, self.root, "001-demo")
        self.assertFalse(verification.ok)
        self.assertTrue(any("evidence_id" in error for error in verification.errors))

        behavior = next(c for c in record["checks"] if c["name"] == "behavior-check")
        behavior["summary"]["clean"] = 99
        # Recompute the id so freshness alone cannot hide a false summary.
        from engine.evidence import _record_id
        record["evidence_id"] = _record_id(record)
        verification = verify_evidence_record(record, self.root, "001-demo")
        self.assertFalse(verification.ok)
        self.assertTrue(
            any("behavior-check" in error and "does not match a fresh run" in error
                for error in verification.errors),
            verification.errors,
        )

    def test_recomputed_identity_cannot_hide_a_forged_pass(self):
        """A forged record must reproduce from the current implementation.

        Recomputing candidate identity and the evidence id after breaking the
        implementation neutralizes the freshness checks, so the only thing left
        to catch the forgery is actually re-running the implementation.
        """
        good = self.record()
        source = self.root / "legacy/demo.py"
        source.write_text(
            source.read_text(encoding="utf-8").replace('print("ok")', 'print("forged")'),
            encoding="utf-8",
        )
        # Rebuild the record's identity from the broken working tree, then keep
        # the original pass checks: this is the forgery path from the review.
        from engine.evidence import _record_id
        broken = collect_evidence(self.root, "001-demo")
        forged = dict(broken)
        forged["checks"] = good["checks"]
        forged["result"] = good["result"]
        forged["evidence_id"] = _record_id(forged)
        verification = verify_evidence_record(forged, self.root, "001-demo")
        self.assertFalse(verification.ok)
        self.assertTrue(
            any("does not match a fresh run" in error for error in verification.errors),
            verification.errors,
        )

    def test_cli_record_and_verify(self):
        out_path = self.root / "ledger/evidence/001-demo.json"
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = bp_main([
                "evidence", "record",
                "--root", str(self.root),
                "--feature", "001-demo",
                "--out", str(out_path),
            ])
        self.assertEqual(code, 0, err.getvalue())
        self.assertTrue(out_path.is_file())
        self.assertIn("ordinary=true", out.getvalue())

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = bp_main([
                "evidence", "verify",
                "--root", str(self.root),
                "--feature", "001-demo",
                "--evidence", str(out_path),
            ])
        self.assertEqual(code, 0, err.getvalue())
        data = json.loads(out.getvalue())
        self.assertTrue(data["ok"])
        self.assertTrue(data["ordinary"])

        write(self.root / "legacy/demo.py", "raise SystemExit(9)\n")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = bp_main([
                "evidence", "verify",
                "--root", str(self.root),
                "--feature", "001-demo",
                "--evidence", str(out_path),
            ])
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
