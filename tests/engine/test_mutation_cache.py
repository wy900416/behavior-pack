"""Regression tests for Python bytecode caches leaking between mutants."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import engine.mutation as mutation
from engine.frozen import load_suite, run_suite
from engine.mutation import load_mutations, run_mutations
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

MUTATIONS = """\
- id: helper-wrong
  file: legacy/helper.py
  find: 'return "ok"'
  replace: 'return "NO"'
  count: 1
- id: neutral-demo
  file: legacy/demo.py
  find: 'print(message())'
  replace: 'print(message())  # neutral'
  count: 1
"""

# First mutant is behaviour-neutral and same length as the original helper;
# second mutant changes behaviour with the same length. A stale cache from the
# first mutant would mask the second mutant's kill (false survivor).
MUTATIONS_REVERSE = """\
- id: helper-neutral
  file: legacy/helper.py
  find: 'return "ok"'
  replace: "return 'ok'"
  count: 1
- id: helper-wrong
  file: legacy/helper.py
  find: 'return "ok"'
  replace: 'return "NO"'
  count: 1
"""


class MutationCacheIsolationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        executable_project(self.root)
        write(self.root / "legacy/demo.py", MAIN)
        write(self.root / "legacy/helper.py", HELPER)
        self.mutations = self.root / "mutations/cache.yaml"
        write(self.mutations, MUTATIONS)
        self.source = self.root / "legacy/demo.py"
        self.suite = load_suite(self.root / "tests/frozen/demo.cli@1")

    def tearDown(self):
        self.tmp.cleanup()

    def run_with_fixed_mtimes(self, mutations_path):
        real_write_text = Path.write_text
        fixed_time = 1_700_000_000

        def write_with_fixed_mtime(path, *args, **kwargs):
            result = real_write_text(path, *args, **kwargs)
            if path.suffix == ".py":
                os.utime(path, (fixed_time, fixed_time))
            return result

        # Force every mutation write (and the restore) to share one mtime so a
        # stale .pyc compiled for a previous mutant would validate against the
        # restored source.
        with mock.patch.object(Path, "write_text", write_with_fixed_mtime):
            return run_mutations(
                self.source,
                self.suite,
                load_mutations(mutations_path),
                project_root=self.root,
            )

    def test_stale_bytecode_does_not_leak_between_mutants(self):
        data = self.run_with_fixed_mtimes(self.mutations)
        results = {row["id"]: row for row in data["results"]}
        self.assertEqual((data["killed"], data["survived"]), (1, 1))
        self.assertTrue(results["helper-wrong"]["killed"])
        self.assertEqual(results["helper-wrong"]["failing"], ["TR-0001"])
        self.assertFalse(results["neutral-demo"]["killed"])
        self.assertEqual(results["neutral-demo"]["failing"], [])
        self.assertIn(
            'return "ok"',
            (self.root / "legacy/helper.py").read_text(encoding="utf-8"),
        )

    def test_stale_bytecode_does_not_mask_a_later_mutant(self):
        mutations = self.root / "mutations/reverse.yaml"
        write(mutations, MUTATIONS_REVERSE)
        data = self.run_with_fixed_mtimes(mutations)
        results = {row["id"]: row for row in data["results"]}
        self.assertEqual((data["killed"], data["survived"]), (1, 1))
        self.assertFalse(results["helper-neutral"]["killed"])
        self.assertTrue(results["helper-wrong"]["killed"])
        self.assertEqual(results["helper-wrong"]["failing"], ["TR-0001"])
        self.assertIn(
            'return "ok"',
            (self.root / "legacy/helper.py").read_text(encoding="utf-8"),
        )

    def test_no_bytecode_cache_is_written_or_left_between_mutants(self):
        real_run_suite = mutation.run_suite
        observations = []

        def snapshot_caches(source):
            mirror = Path(source).resolve().parent.parent
            return sorted(
                path.relative_to(mirror).as_posix()
                for path in mirror.rglob("*")
                if path.name == "__pycache__" or path.suffix in {".pyc", ".pyo"}
            )

        def recording_run_suite(suite, source, **kwargs):
            before = snapshot_caches(source)
            result = real_run_suite(suite, source, **kwargs)
            observations.append((before, snapshot_caches(source)))
            return result

        with mock.patch.object(
            mutation, "run_suite", side_effect=recording_run_suite,
        ):
            data = run_mutations(
                self.source,
                self.suite,
                load_mutations(self.mutations),
                project_root=self.root,
            )
        self.assertEqual((data["killed"], data["survived"]), (1, 1))
        self.assertEqual(observations, [([], []), ([], [])])

    def test_purge_removes_generated_bytecode_but_keeps_baseline(self):
        from engine.mutation import _purge_python_cache

        root = Path(self.tmp.name) / "mirror"
        generated_dir = root / "legacy/__pycache__"
        generated_dir.mkdir(parents=True)
        (generated_dir / "helper.cpython-313.pyc").write_bytes(b"generated")
        nested_dir = generated_dir / "nested"
        nested_dir.mkdir()
        (nested_dir / "other.cpython-313.pyc").write_bytes(b"generated")
        generated_file = root / "legacy/generated.pyc"
        generated_file.write_bytes(b"generated")
        generated_pyo = root / "legacy/generated.pyo"
        generated_pyo.write_bytes(b"generated")
        baseline = root / "legacy/vendor.pyc"
        baseline.write_bytes(b"baseline")
        kept_dir = root / "vendor/__pycache__"
        kept_dir.mkdir(parents=True)
        baseline_in_cache = kept_dir / "vendor.cpython-313.pyc"
        baseline_in_cache.write_bytes(b"baseline")
        generated_in_kept_dir = kept_dir / "generated.cpython-313.pyc"
        generated_in_kept_dir.write_bytes(b"generated")

        _purge_python_cache(root, keep={baseline, baseline_in_cache})

        self.assertFalse(generated_dir.exists())
        self.assertFalse(generated_file.exists())
        self.assertFalse(generated_pyo.exists())
        self.assertFalse(generated_in_kept_dir.exists())
        self.assertTrue(baseline.is_file())
        self.assertTrue(baseline_in_cache.is_file())

    def test_frozen_suite_forwards_explicit_environment(self):
        write(
            self.root / "legacy/demo.py",
            "import os\nprint(os.environ.get('BP_MODE', 'missing'))\n",
        )
        with_env = run_suite(
            self.suite, self.source, root=self.root, env={"BP_MODE": "ok"},
        )
        without_env = run_suite(self.suite, self.source, root=self.root)
        self.assertEqual(with_env.failures, ())
        self.assertTrue(without_env.failures)


if __name__ == "__main__":
    unittest.main()
