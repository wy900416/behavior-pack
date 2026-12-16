import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.frozen import load_suite
from engine.mutation import Mutation, MutationError, load_mutations, run_mutations
from tests.sdd.helpers import write
from tests.trust_helpers import executable_project

MAIN = """\
import argparse
import sys

from helper import message

parser = argparse.ArgumentParser()
sub = parser.add_subparsers(dest="cmd")
run = sub.add_parser("run")
run.add_argument("path")
args = parser.parse_args()
if args.cmd != "run":
    print("bad usage", file=sys.stderr)
    raise SystemExit(2)
print(message())
"""

HELPER = """\
def message():
    return "ok"
"""

MUTATION = """\
- id: helper-output
  file: legacy/helper.py
  description: change the imported helper output
  find: 'return "ok"'
  replace: 'return "wrong"'
  count: 1
"""


def run_bp(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp_main(list(argv))
    return code, out.getvalue(), err.getvalue()


class MultiFileMutationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        executable_project(self.root)
        write(self.root / "legacy/demo.py", MAIN)
        write(self.root / "legacy/helper.py", HELPER)
        self.mutations = self.root / "mutations/multi.yaml"
        write(self.mutations, MUTATION)
        self.source = self.root / "legacy/demo.py"
        self.suite = load_suite(self.root / "tests/frozen/demo.cli@1")

    def tearDown(self):
        self.tmp.cleanup()

    def test_mutation_targets_imported_file_in_isolated_mirror(self):
        data = run_mutations(
            self.source,
            self.suite,
            load_mutations(self.mutations),
            project_root=self.root,
        )
        self.assertEqual(data["killed"], 1)
        self.assertEqual(data["survived"], 0)
        self.assertEqual(data["results"][0]["failing"], ["TR-0001"])
        # The source checkout is never mutated.
        self.assertIn('return "ok"', (self.root / "legacy/helper.py").read_text(encoding="utf-8"))

    def test_cli_metrics_uses_project_root_for_multi_file_mutations(self):
        code, out, err = run_bp(
            "metrics",
            "--root", str(self.root),
            "--mutants", "mutations/multi.yaml",
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["mutation"]["killed"], 1)
        self.assertEqual(data["mutation_score"], 1.0)

    def test_mutation_target_must_exist_inside_project_root(self):
        missing = Mutation(
            id="missing-target", file="legacy/missing.py",
            find="ok", replace="wrong",
        )
        with self.assertRaises(MutationError) as ctx:
            run_mutations(self.source, self.suite, [missing], project_root=self.root)
        self.assertIn("target file not found", str(ctx.exception))

        escaping = Mutation(
            id="escape", file="../outside.py",
            find="ok", replace="wrong",
        )
        with self.assertRaises(MutationError) as ctx:
            run_mutations(self.source, self.suite, [escaping], project_root=self.root)
        self.assertIn("inside the project root", str(ctx.exception))

    def test_source_must_be_inside_project_root(self):
        with tempfile.TemporaryDirectory() as outside:
            source = Path(outside) / "demo.py"
            source.write_text(MAIN, encoding="utf-8")
            with self.assertRaises(MutationError) as ctx:
                run_mutations(
                    source,
                    self.suite,
                    load_mutations(self.mutations),
                    project_root=self.root,
                )
            self.assertIn("outside project root", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
