import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.protection import report
from engine.frozen import generate
from engine.validate import load_yaml
from tests.sdd.helpers import write
from tests.trust_helpers import (
    commit_all,
    executable_project,
    git,
    init_git,
)


class ProtectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        executable_project(self.root)
        self.base_files = self.root
        init_git(self.root)
        self.base = git(self.root, "rev-parse", "HEAD")

    def tearDown(self):
        self.tmp.cleanup()

    def advance(self):
        return commit_all(self.root, "candidate")

    def test_removing_a_frozen_case_is_blocked(self):
        cases = self.root / "tests/frozen/demo.cli@1/cases.json"
        data = json.loads(cases.read_text(encoding="utf-8"))
        data["cases"] = []
        cases.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        self.advance()
        result = report(self.root, self.base, "HEAD")
        self.assertFalse(result.ok())
        self.assertTrue(
            any("frozen suite" in error and "immutable" in error for error in result.errors),
            result.errors,
        )

    def test_deleting_a_frozen_suite_is_blocked(self):
        shutil.rmtree(self.root / "tests/frozen/demo.cli@1")
        self.advance()
        result = report(self.root, self.base, "HEAD")
        self.assertFalse(result.ok())
        self.assertTrue(any("cannot be deleted" in error for error in result.errors), result.errors)

    def test_new_suite_is_audited_against_base_scope_and_predecessor(self):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        try:
            directory = executable_project(root)
            write(root / "changes/CHG-2.yaml", """\
change: CHG-2
pack: demo/cli@2
boundary: demo@1
behaviors: [BEH-DEMO-001]
reason: re-freeze without behavior change
owner: tester
status: accepted
declared_at: 2026-01-02
""")
            init_git(root)
            base = git(root, "rev-parse", "HEAD")
            behaviors = directory / "behaviors.yaml"
            behaviors.write_text(
                behaviors.read_text(encoding="utf-8").replace("version: 1", "version: 2", 1),
                encoding="utf-8",
            )
            boundary = load_yaml(root / "specs/systems/demo.boundary.yaml")
            pack = load_yaml(behaviors)
            generate(
                boundary,
                pack,
                directory / "corpus.jsonl",
                root / "tests/frozen/demo.cli@2",
                root=root,
                created_at="2026-01-02T00:00:00+00:00",
            )
            commit_all(root, "candidate")
            result = report(root, base, "HEAD")
            self.assertTrue(result.ok(), result.errors)
            self.assertTrue(
                any(item["path"] == "tests/frozen/demo.cli@2" and item["audit"] == "clean"
                    for item in result.suites),
                result.suites,
            )
        finally:
            tmp.cleanup()

    def test_candidate_cannot_edit_its_own_acceptance_record(self):
        write(self.root / "ledger/acceptance/001-demo.json", '{"decision":"accepted"}\n')
        self.advance()
        result = report(self.root, self.base, "HEAD")
        self.assertFalse(result.ok())
        self.assertTrue(
            any("acceptance records are trusted data" in error for error in result.errors),
            result.errors,
        )

    def test_candidate_cannot_grant_its_own_exception(self):
        write(self.root / "ledger/exceptions.yaml", "version: 1\nexceptions: []\n")
        self.advance()
        result = report(self.root, self.base, "HEAD")
        self.assertFalse(result.ok())
        self.assertTrue(any("exception grants are approval records" in error for error in result.errors))

    def test_widening_a_known_deviation_is_blocked(self):
        write(self.root / "ledger/known-deviations.yaml", """\
- id: KD-001
  system: demo@1
  behaviors: [BEH-DEMO-001]
  traces: [TR-0001]
  symptom: known symptom
  repro: run TR-0001
  why_excluded: accepted legacy behavior
  risk: low
  owner: tester
  review_by: 2099-01-01
  status: open
  match:
    path: stdout
    equals: known
""")
        base = commit_all(self.root, "base deviation")
        ledger = self.root / "ledger/known-deviations.yaml"
        ledger.write_text(
            ledger.read_text(encoding="utf-8").replace(
                "  traces: [TR-0001]\n", ""
            ).replace(
                "  match:\n    path: stdout\n    equals: known\n", ""
            ),
            encoding="utf-8",
        )
        self.advance()
        result = report(self.root, base, "HEAD")
        self.assertFalse(result.ok())
        self.assertTrue(
            any("widens the oracle" in error for error in result.errors), result.errors
        )

    def test_downgrading_verified_must_fr_to_unverified_is_blocked(self):
        val = self.root / "specs/001-demo/validation.md"
        val.write_text(
            val.read_text(encoding="utf-8").replace(
                "unverified: unit test fixture; tests/test_demo.py::DemoTest::test_demo",
                "`bp check --feature 001-demo` -> TR-0001 clean",
            ),
            encoding="utf-8",
        )
        base = commit_all(self.root, "base verified")
        val.write_text(
            val.read_text(encoding="utf-8").replace(
                "`bp check --feature 001-demo` -> TR-0001 clean",
                "unverified: dropped trace temporarily",
            ),
            encoding="utf-8",
        )
        self.advance()
        result = report(self.root, base, "HEAD")
        self.assertFalse(result.ok())
        self.assertTrue(
            any("FR-001" in error and "downgraded from TR-verified" in error for error in result.errors),
            result.errors,
        )

    def test_downgrading_verified_must_fr_allowed_by_base_change_scope(self):
        val = self.root / "specs/001-demo/validation.md"
        val.write_text(
            val.read_text(encoding="utf-8").replace(
                "unverified: unit test fixture; tests/test_demo.py::DemoTest::test_demo",
                "`bp check --feature 001-demo` -> TR-0001 clean",
            ),
            encoding="utf-8",
        )
        write(self.root / "changes/CHG-9.yaml", """\
change: CHG-9
pack: demo/cli@1
boundary: demo@1
feature: 001-demo
behaviors: [BEH-DEMO-001]
unverified_requirements: [FR-001]
reason: unmask bogus behavior mapping
owner: tester
status: accepted
declared_at: 2026-01-02
expires_at: 2099-01-01
""")
        base = commit_all(self.root, "base verified with change scope")
        val.write_text(
            val.read_text(encoding="utf-8").replace(
                "`bp check --feature 001-demo` -> TR-0001 clean",
                "unverified: does not belong to demo CLI seam",
            ),
            encoding="utf-8",
        )
        self.advance()
        result = report(self.root, base, "HEAD")
        self.assertTrue(result.ok(), result.errors)
        self.assertTrue(
            any("authorized by CHG-9" in warning for warning in result.warnings),
            result.warnings,
        )

    def test_candidate_cannot_self_authorize_unverified_downgrade(self):
        val = self.root / "specs/001-demo/validation.md"
        val.write_text(
            val.read_text(encoding="utf-8").replace(
                "unverified: unit test fixture; tests/test_demo.py::DemoTest::test_demo",
                "`bp check --feature 001-demo` -> TR-0001 clean",
            ),
            encoding="utf-8",
        )
        base = commit_all(self.root, "base verified")
        write(self.root / "changes/CHG-9.yaml", """\
change: CHG-9
pack: demo/cli@1
boundary: demo@1
feature: 001-demo
behaviors: [BEH-DEMO-001]
unverified_requirements: [FR-001]
reason: attempt self-authorization
owner: tester
status: accepted
declared_at: 2026-01-02
expires_at: 2099-01-01
""")
        val.write_text(
            val.read_text(encoding="utf-8").replace(
                "`bp check --feature 001-demo` -> TR-0001 clean",
                "unverified: dropped trace",
            ),
            encoding="utf-8",
        )
        self.advance()
        result = report(self.root, base, "HEAD")
        self.assertFalse(result.ok())
        self.assertTrue(
            any("FR-001" in error and "downgraded from TR-verified" in error for error in result.errors),
            result.errors,
        )

    def test_malformed_base_change_scope_emits_warning(self):
        write(self.root / "changes/CHG-bad.yaml", """\
change: CHG-bad
pack: demo/cli@1
status: accepted
""")
        base = commit_all(self.root, "malformed base change")
        val = self.root / "specs/001-demo/validation.md"
        val.write_text(val.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.advance()
        result = report(self.root, base, "HEAD")
        self.assertTrue(result.ok(), result.errors)
        self.assertTrue(
            any(
                "changes/CHG-bad.yaml" in warning
                and "ignoring invalid change scope on base" in warning
                and "boundary" in warning
                for warning in result.warnings
            ),
            result.warnings,
        )

    def test_expired_or_wrong_version_unverified_scope_is_rejected(self):
        val = self.root / "specs/001-demo/validation.md"
        val.write_text(
            val.read_text(encoding="utf-8").replace(
                "unverified: unit test fixture; tests/test_demo.py::DemoTest::test_demo",
                "`bp check --feature 001-demo` -> TR-0001 clean",
            ),
            encoding="utf-8",
        )
        write(self.root / "changes/CHG-expired.yaml", """\
change: CHG-expired
pack: demo/cli@1
boundary: demo@1
feature: 001-demo
behaviors: [BEH-DEMO-001]
unverified_requirements: [FR-001]
reason: temporary unmask
owner: tester
status: accepted
declared_at: 2020-01-01
expires_at: 2020-02-01
""")
        write(self.root / "changes/CHG-wrong-ver.yaml", """\
change: CHG-wrong-ver
pack: demo/cli@2
boundary: demo@1
feature: 001-demo
behaviors: [BEH-DEMO-001]
unverified_requirements: [FR-001]
reason: applies only to v2
owner: tester
status: accepted
declared_at: 2026-01-01
expires_at: 2099-01-01
""")
        write(self.root / "changes/CHG-wrong-base.yaml", """\
change: CHG-wrong-base
pack: demo/cli@1
boundary: demo@1
feature: 001-demo
behaviors: [BEH-DEMO-001]
unverified_requirements: [FR-001]
reason: bound to another base commit
owner: tester
status: accepted
declared_at: 2026-01-01
expires_at: 2099-01-01
base_commit: deadbeef0000
""")
        base = commit_all(self.root, "base with expired/wrong scopes")
        val.write_text(
            val.read_text(encoding="utf-8").replace(
                "`bp check --feature 001-demo` -> TR-0001 clean",
                "unverified: dropped trace",
            ),
            encoding="utf-8",
        )
        self.advance()
        result = report(self.root, base, "HEAD")
        self.assertFalse(result.ok())
        self.assertTrue(
            any("FR-001" in error and "downgraded from TR-verified" in error for error in result.errors),
            result.errors,
        )

    def test_contract_and_gate_changes_require_host_review(self):
        behaviors = self.root / "specs/001-demo/behaviors.yaml"
        behaviors.write_text(
            behaviors.read_text(encoding="utf-8").replace(
                "title: run reports success", "title: run reports success clearly",
            ),
            encoding="utf-8",
        )
        write(self.root / "engine/evidence.py", "# candidate edit\n")
        self.advance()
        result = report(self.root, self.base, "HEAD")
        roles = {(item["path"], item["required_role"]) for item in result.requires_review}
        self.assertIn(("specs/001-demo/behaviors.yaml", "contract-owner"), roles)
        self.assertIn(("engine/evidence.py", "gate-owner"), roles)
        # Review enforcement is host-owned; the semantic audit still returns a
        # report instead of pretending to authenticate reviewers.
        self.assertIn("host branch protection + CODEOWNERS review", result.requires_review[0]["enforced_by"])

    def test_candidate_cannot_change_or_add_its_own_accepted_change_scope(self):
        write(self.root / "changes/CHG-1.yaml", """\
change: CHG-1
pack: demo/cli@1
boundary: demo@1
behaviors: [BEH-DEMO-001]
reason: accepted on base
owner: tester
status: accepted
declared_at: 2026-01-01
""")
        base = commit_all(self.root, "accepted scope on base")
        change = self.root / "changes/CHG-1.yaml"
        change.write_text(
            change.read_text(encoding="utf-8").replace(
                "reason: accepted on base", "reason: edited by candidate",
            ),
            encoding="utf-8",
        )
        write(self.root / "changes/CHG-2.yaml", """\
change: CHG-2
pack: demo/cli@2
boundary: demo@1
behaviors: [BEH-DEMO-001]
reason: self approved
owner: tester
status: accepted
declared_at: 2026-01-02
""")
        self.advance()
        result = report(self.root, base, "HEAD")
        self.assertEqual(len(result.errors), 2, result.errors)
        self.assertTrue(any("accepted change scope changed" in error for error in result.errors))
        self.assertTrue(any("cannot accept its own change scope" in error for error in result.errors))

    def test_cli_exit_codes(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = bp_main([
                "protect", "--root", str(self.root),
                "--base", self.base, "--head", "HEAD",
            ])
        self.assertEqual(code, 0, stderr.getvalue())
        data = json.loads(stdout.getvalue())
        self.assertTrue(data["ok"])
        write(self.root / "ledger/acceptance/self.json", "{}\n")
        self.advance()
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = bp_main([
                "protect", "--root", str(self.root),
                "--base", self.base, "--head", "HEAD",
            ])
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(stdout.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
