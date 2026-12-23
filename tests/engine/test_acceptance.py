import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from cli.bp import main as bp_main
from engine.acceptance import evaluate_acceptance
from engine.evidence import _record_id, collect_evidence, write_evidence
from sdd.scaffold import ScaffoldError, set_status
from tests.sdd.helpers import project, write
from tests.trust_helpers import commit_all, executable_project, git, init_git


def run_bp(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp_main(list(argv))
    return code, out.getvalue(), err.getvalue()


class ExecutableAcceptanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = executable_project(self.root)
        init_git(self.root)
        self.evidence = self.root / "ledger/evidence/001-demo.json"

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, **kwargs):
        record = collect_evidence(self.root, "001-demo", out_path=self.evidence, **kwargs)
        write_evidence(record, self.evidence)
        return record

    def test_missing_required_evidence_is_rejected(self):
        decision = evaluate_acceptance(self.root, "001-demo")
        self.assertFalse(decision.ok)
        self.assertFalse(decision.ordinary)
        self.assertIn("missing required verification evidence", decision.errors[0])
        code, _, err = run_bp("spec", "status", "001-demo", "accepted", "--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("refusing accepted", err)
        self.assertIn("missing required verification evidence", err)

    def test_fresh_full_evidence_accepts_ordinarily(self):
        record = self.record()
        self.assertTrue(record["result"]["ordinary"])
        decision = evaluate_acceptance(self.root, "001-demo")
        self.assertTrue(decision.ok, decision.errors)
        self.assertTrue(decision.ordinary)
        self.assertEqual(decision.decision, "accepted")
        code, out, err = run_bp(
            "spec", "status", "001-demo", "accepted", "--root", str(self.root),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("accepted: ordinary verification pass", out)
        self.assertIn("status: accepted", (self.directory / "spec.md").read_text(encoding="utf-8"))

    def test_behavior_regression_blocks_acceptance(self):
        source = self.root / "legacy/demo.py"
        source.write_text(
            source.read_text(encoding="utf-8").replace('print("ok")', 'print("wrong")'),
            encoding="utf-8",
        )
        record = self.record()
        self.assertFalse(record["result"]["acceptance_eligible"])
        code, _, err = run_bp("spec", "status", "001-demo", "accepted", "--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("refusing accepted", err)
        self.assertIn("status: implemented", (self.directory / "spec.md").read_text(encoding="utf-8"))

    def test_evidence_for_another_commit_blocks_acceptance(self):
        self.record()
        write(self.root / "README.md", "next\n")
        commit_all(self.root, "next")
        decision = evaluate_acceptance(self.root, "001-demo")
        self.assertFalse(decision.ok)
        self.assertTrue(any("candidate commit changed" in error for error in decision.stale_reasons))

    def test_requirement_coverage_and_frozen_oracle_are_both_required(self):
        spec = self.directory / "spec.md"
        spec.write_text(
            spec.read_text(encoding="utf-8").replace(
                "| FR-001 | the thing works | must | US-001 |",
                "| FR-001 | the thing works | must | US-001 |\n"
                "| FR-002 | a second thing works | must | US-001 |",
            ),
            encoding="utf-8",
        )
        tasks = self.directory / "tasks.md"
        tasks.write_text(
            tasks.read_text(encoding="utf-8").replace(
                "- [x] T001 do the thing (FR-001)",
                "- [x] T001 do the thing (FR-001)\n"
                "- [x] T002 do the second thing (FR-002)",
            ),
            encoding="utf-8",
        )
        validation = self.directory / "validation.md"
        validation.write_text(
            validation.read_text(encoding="utf-8").replace(
                "| FR-001 | unit test |",
                "| FR-001 | unit test |\n| FR-002 | unit test |",
            ),
            encoding="utf-8",
        )
        record = self.record()
        oracle = next(c for c in record["checks"] if c["name"] == "oracle-reconciliation")
        coverage = next(c for c in record["checks"] if c["name"] == "requirement-coverage")
        self.assertEqual(oracle["status"], "fail")
        self.assertTrue(any("FR-002" in error for error in oracle["errors"]))
        self.assertEqual(coverage["status"], "fail")
        self.assertFalse(evaluate_acceptance(self.root, "001-demo").ok)

    def test_missing_frozen_suite_blocks_acceptance(self):
        import shutil
        shutil.rmtree(self.root / "tests/frozen/demo.cli@1")
        record = self.record()
        self.assertFalse(record["result"]["acceptance_eligible"])
        self.assertFalse(evaluate_acceptance(self.root, "001-demo").ok)

    def test_proposed_scope_preview_is_not_acceptance_evidence(self):
        write(self.root / "changes/CHG-1.yaml", """\
change: CHG-1
pack: demo/cli@1
boundary: demo@1
behaviors: [BEH-DEMO-001]
reason: preview
owner: tester
status: proposed
declared_at: 2026-01-01
""")
        source = self.root / "legacy/demo.py"
        source.write_text(
            source.read_text(encoding="utf-8").replace('print("ok")', 'print("declared")'),
            encoding="utf-8",
        )
        record = self.record(
            change_path=self.root / "changes/CHG-1.yaml",
            allow_proposed=True,
        )
        self.assertEqual(record["result"]["status"], "preview")
        self.assertFalse(record["result"]["acceptance_eligible"])
        self.assertFalse(evaluate_acceptance(self.root, "001-demo").ok)

    def test_force_never_becomes_trusted_or_ordinary_acceptance(self):
        # A local force transition may still write the status field, but the
        # acceptance gate remains false.
        self.record()
        write(self.root / "legacy/demo.py", "raise SystemExit(9)\n")
        code, out, err = run_bp(
            "spec", "status", "001-demo", "accepted", "--force",
            "--root", str(self.root),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("forced: accepted", out)
        self.assertIn("not trusted acceptance", out)
        gate_code, gate_out, _ = run_bp(
            "spec", "gate", "001-demo", "--root", str(self.root), "--json",
        )
        self.assertEqual(gate_code, 1)
        self.assertIn('"ordinary": false', gate_out)

    def test_known_deviation_is_visible_and_not_ordinary(self):
        source = self.root / "legacy/demo.py"
        source.write_text(
            source.read_text(encoding="utf-8").replace('print("ok")', 'print("known")'),
            encoding="utf-8",
        )
        write(self.root / "ledger/known-deviations.yaml", """\
- id: KD-001
  system: demo@1
  behaviors: [BEH-DEMO-001]
  traces: [TR-0001]
  symptom: prints known instead of ok
  repro: run TR-0001
  why_excluded: accepted legacy behavior
  risk: low
  owner: tester
  review_by: 2099-01-01
  status: open
  match:
    path: stdout
    contains: known
""")
        record = self.record()
        self.assertTrue(record["result"]["acceptance_eligible"])
        self.assertFalse(record["result"]["ordinary"])
        decision = evaluate_acceptance(self.root, "001-demo")
        self.assertTrue(decision.ok, decision.errors)
        self.assertFalse(decision.ordinary)
        self.assertEqual(decision.decision, "accepted_with_exceptions")
        self.assertEqual(decision.exceptions[0]["id"], "KD-001")

    def test_missing_runner_requires_an_authorized_scoped_exception(self):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        try:
            executable_project(root, with_runner=False)
            init_git(root)
            head = git(root, "rev-parse", "HEAD")
            write(root / "ledger/exceptions.yaml", f"""\
version: 1
exceptions:
  - id: EX-WAIVER-1
    feature: 001-demo
    check: behavior-check
    reason: intentional fixture without executable
    owner: tester
    approved_by: maintainer
    granted: 2026-01-01
    expires: 2099-01-01
    status: active
    scope:
      commits: [{head}]
  - id: EX-WAIVER-2
    feature: 001-demo
    check: reconcile
    reason: intentional fixture without executable
    owner: tester
    approved_by: maintainer
    granted: 2026-01-01
    expires: 2099-01-01
    status: active
    scope:
      commits: [{head}]
  - id: EX-WAIVER-3
    feature: 001-demo
    check: frozen-suite
    reason: intentional fixture without executable
    owner: tester
    approved_by: maintainer
    granted: 2026-01-01
    expires: 2099-01-01
    status: active
    scope:
      commits: [{head}]
""")
            evidence_path = root / "ledger/evidence/001-demo.json"
            record = collect_evidence(root, "001-demo", out_path=evidence_path)
            write_evidence(record, evidence_path)
            self.assertTrue(record["result"]["acceptance_eligible"], record["result"])
            self.assertFalse(record["result"]["ordinary"])
            decision = evaluate_acceptance(
                root, "001-demo", evidence_path=evidence_path,
                today=date(2026, 12, 16),
            )
            self.assertTrue(decision.ok, decision.errors)
            self.assertFalse(decision.ordinary)
            self.assertEqual(decision.decision, "accepted_with_exceptions")
            expired = evaluate_acceptance(
                root, "001-demo", evidence_path=evidence_path,
                today=date(2100, 1, 1),
            )
            self.assertFalse(expired.ok)
            self.assertTrue(any("expired" in error for error in expired.errors), expired.errors)
        finally:
            tmp.cleanup()

    def test_missing_runner_without_exception_and_skipped_check_are_rejected(self):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        try:
            executable_project(root, with_runner=False)
            init_git(root)
            record = collect_evidence(root, "001-demo")
            self.assertFalse(record["result"]["acceptance_eligible"])
            self.assertTrue(any("missing runner" in error for error in record["result"]["errors"]))
        finally:
            tmp.cleanup()

        record = self.record()
        frozen = next(check for check in record["checks"] if check["name"] == "frozen-suite")
        frozen["status"] = "skipped"
        record["evidence_id"] = _record_id(record)
        write_evidence(record, self.evidence)
        decision = evaluate_acceptance(self.root, "001-demo")
        self.assertFalse(decision.ok)
        self.assertTrue(
            any("frozen-suite" in error and "skipped" in error for error in decision.errors),
            decision.errors,
        )


class DocsOnlyAcceptanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = project(self.root, status="implemented")

    def tearDown(self):
        self.tmp.cleanup()

    def test_docs_only_uses_structural_policy_and_does_not_run_prose(self):
        marker = self.root / "should-not-exist"
        validation = self.directory / "validation.md"
        validation.write_text(
            validation.read_text(encoding="utf-8").replace(
                "| FR-001 | unit test |",
                f"| FR-001 | run `touch {marker}` |",
            ),
            encoding="utf-8",
        )
        decision = evaluate_acceptance(self.root, "001-demo")
        self.assertTrue(decision.ok, decision.errors)
        self.assertTrue(decision.ordinary)
        self.assertEqual(decision.kind, "docs-only")
        self.assertEqual(
            decision.required_checks,
            ["spec-check", "requirement-coverage"],
        )
        self.assertFalse(marker.exists())
        set_status(
            self.root,
            "001-demo",
            "accepted",
            acceptance_evaluator=evaluate_acceptance,
        )
        self.assertFalse(marker.exists())
        self.assertIn("status: accepted", (self.directory / "spec.md").read_text(encoding="utf-8"))

    def test_docs_only_missing_validation_evidence_blocks_acceptance(self):
        validation = self.directory / "validation.md"
        validation.write_text(
            validation.read_text(encoding="utf-8").replace("| FR-001 | unit test |", "| FR-001 |  |"),
            encoding="utf-8",
        )
        with self.assertRaises(ScaffoldError):
            set_status(
                self.root,
                "001-demo",
                "accepted",
                acceptance_evaluator=evaluate_acceptance,
            )

    def test_set_status_accepted_requires_evaluator_when_not_forced(self):
        with self.assertRaises(ScaffoldError) as ctx:
            set_status(self.root, "001-demo", "accepted")
        self.assertIn("no acceptance evaluator", str(ctx.exception))
        self.assertNotIn(
            "status: accepted",
            (self.directory / "spec.md").read_text(encoding="utf-8"),
        )


if __name__ == "__main__":
    unittest.main()
