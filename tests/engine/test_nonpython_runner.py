import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.evidence import verify_evidence_record
from engine.frozen import load_suite, run_suite
from engine.runner import RUNNER_VERSION
from sdd.model import load_feature
from sdd.workspace import load_contract
from tests.trust_helpers import executable_project, write

NON_ARGSCLI = """\
import sys

if len(sys.argv) < 2 or sys.argv[1] != "run":
    print("bad usage", file=sys.stderr)
    raise SystemExit(2)
print("ok")
"""


def run_bp(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp_main(list(argv))
    return code, out.getvalue(), err.getvalue()


class ConfigurableRunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.directory = executable_project(self.root, status="accepted")
        write(self.root / "legacy/demo.tool", NON_ARGSCLI)
        (self.root / "legacy/demo.py").unlink()
        self.runner = self.directory / "runner.yaml"
        self.runner.write_text(
            "source: legacy/demo.tool\n"
            "root: .\n"
            "interpreter: [%s]\n"
            "commands: [run]\n" % json.dumps(sys.executable),
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_contract_loads_interpreter_and_explicit_commands(self):
        contract = load_contract(
            self.root,
            load_feature(self.directory),
        )
        self.assertEqual(contract.errors, [])
        self.assertEqual(contract.interpreter, [sys.executable])
        self.assertEqual(contract.implementation_commands, ["run"])

    def test_check_reconcile_evidence_and_gate_use_configured_runner(self):
        code, out, err = run_bp("check", "--feature", "001-demo", "--root", str(self.root))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["summary"]["clean"], 1)

        code, out, err = run_bp("reconcile", "--feature", "001-demo", "--root", str(self.root))
        self.assertEqual(code, 0, err)
        self.assertIn("0 error(s)", out)

        evidence = self.root / "ledger/evidence/001-demo.json"
        code, out, err = run_bp(
            "evidence", "record",
            "--feature", "001-demo",
            "--root", str(self.root),
            "--out", str(evidence),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("ordinary=true", out)
        record = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(record["runner"]["version"], RUNNER_VERSION)
        self.assertEqual(record["runner"]["interpreter"], [sys.executable])
        self.assertEqual(record["runner"]["implementation_commands"], ["run"])
        self.assertTrue(record["result"]["ordinary"])

        code, out, err = run_bp(
            "spec", "gate", "001-demo",
            "--root", str(self.root),
            "--evidence", str(evidence),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("accepted (ordinary)", out)

    def test_frozen_suite_accepts_configured_interpreter(self):
        suite = load_suite(self.root / "tests/frozen/demo.cli@1")
        result = run_suite(
            suite,
            self.root / "legacy/demo.tool",
            interpreter=[sys.executable],
        )
        self.assertEqual(result.failures, ())

    def test_non_python_reconcile_requires_explicit_commands(self):
        self.runner.write_text(
            "source: legacy/demo.tool\n"
            "root: .\n"
            "interpreter: [%s]\n" % json.dumps(sys.executable),
            encoding="utf-8",
        )
        code, out, err = run_bp("check", "--feature", "001-demo", "--root", str(self.root))
        self.assertEqual(code, 0, err)

        code, _, err = run_bp("reconcile", "--feature", "001-demo", "--root", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("must declare `commands`", err)

        evidence = self.root / "ledger/evidence/001-demo.json"
        code, _, err = run_bp(
            "evidence", "record",
            "--feature", "001-demo",
            "--root", str(self.root),
            "--out", str(evidence),
        )
        self.assertEqual(code, 1)
        record = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertFalse(record["result"]["acceptance_eligible"])
        self.assertTrue(
            any("commands" in error for error in record["result"]["errors"]),
            record["result"]["errors"],
        )

    def test_runner_metadata_change_invalidates_evidence(self):
        evidence = self.root / "ledger/evidence/001-demo.json"
        code, _, err = run_bp(
            "evidence", "record",
            "--feature", "001-demo",
            "--root", str(self.root),
            "--out", str(evidence),
        )
        self.assertEqual(code, 0, err)
        record = json.loads(evidence.read_text(encoding="utf-8"))
        self.runner.write_text(
            "source: legacy/demo.tool\n"
            "root: .\n"
            "interpreter: [%s]\n"
            "commands: [run, extra]\n" % json.dumps(sys.executable),
            encoding="utf-8",
        )
        verification = verify_evidence_record(
            record,
            self.root,
            "001-demo",
            evidence_path=evidence,
        )
        self.assertFalse(verification.ok)
        self.assertTrue(
            any("implementation commands" in reason for reason in verification.stale_reasons),
            verification.stale_reasons,
        )

    def test_invalid_interpreter_and_commands_are_contract_errors(self):
        self.runner.write_text(
            "source: legacy/demo.tool\ninterpreter: node\ncommands: []\n",
            encoding="utf-8",
        )
        contract = load_contract(self.root, load_feature(self.directory))
        self.assertTrue(any("interpreter must be a list" in error for error in contract.errors))
        self.assertTrue(any("commands must be" in error for error in contract.errors))


if __name__ == "__main__":
    unittest.main()
