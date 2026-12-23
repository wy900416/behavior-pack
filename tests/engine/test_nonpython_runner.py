import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.frozen import load_suite, run_suite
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

    def test_check_and_reconcile_use_configured_runner(self):
        code, out, err = run_bp("check", "--feature", "001-demo", "--root", str(self.root))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["summary"]["clean"], 1)

        code, out, err = run_bp("reconcile", "--feature", "001-demo", "--root", str(self.root))
        self.assertEqual(code, 0, err)
        self.assertIn("0 error(s)", out)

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
