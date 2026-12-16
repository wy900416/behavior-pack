import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine.corpus import Trace
from engine.runner import RunnerError, build_env, run_cli


def trace(*argv, state_paths=None, trace_id="T1"):
    return Trace(
        id=trace_id,
        behavior="BEH-TEST",
        boundary="test@1",
        outcome="success",
        inbound={"argv": list(argv)},
        state={"paths": list(state_paths or [])},
        env={"clock": "real"},
        outbound={},
        source="hand",
    )


class RunnerHardeningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / "impl.py"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text: str) -> Path:
        self.source.write_text(text, encoding="utf-8")
        return self.source

    def test_timeout_is_enforced(self):
        self.write("import time\ntime.sleep(5)\n")
        with self.assertRaises(RunnerError) as ctx:
            run_cli(self.source, [trace("go")], self.root, timeout=0.2)
        self.assertIn("timed out", str(ctx.exception))

    def test_environment_is_allowlisted(self):
        self.write("import os\nprint(os.environ.get('BP_SECRET', 'absent'))\n")
        with mock.patch.dict(os.environ, {"BP_SECRET": "leak"}):
            actuals = run_cli(self.source, [trace("go")], self.root)
        self.assertEqual(actuals["T1"]["stdout"], "absent\n")

    def test_explicit_env_can_be_added(self):
        self.write("import os\nprint(os.environ.get('BP_MODE', 'absent'))\n")
        actuals = run_cli(self.source, [trace("go")], self.root, env={"BP_MODE": "test"})
        self.assertEqual(actuals["T1"]["stdout"], "test\n")

    def test_read_only_state_is_checked_before_and_after(self):
        data = self.root / "data.txt"
        data.write_text("before\n", encoding="utf-8")
        self.write(
            "import pathlib, sys\n"
            "pathlib.Path(sys.argv[1]).write_text('after\\n')\n"
            "print('ok')\n"
        )
        with self.assertRaises(RunnerError) as ctx:
            run_cli(self.source, [trace(str(data), state_paths=[str(data)])], self.root)
        self.assertIn("read-only state changed", str(ctx.exception))

    def test_unchanged_read_only_state_passes(self):
        data = self.root / "data.txt"
        data.write_text("before\n", encoding="utf-8")
        self.write("print('ok')\n")
        actuals = run_cli(self.source, [trace("go", state_paths=[str(data)])], self.root)
        self.assertEqual(actuals["T1"]["stdout"], "ok\n")

    def test_state_verification_can_be_disabled_for_recorded_runs(self):
        data = self.root / "data.txt"
        data.write_text("before\n", encoding="utf-8")
        self.write("print('ok')\n")
        actuals = run_cli(
            self.source, [trace("go", state_paths=[str(data)])], self.root, verify_state=False,
        )
        self.assertEqual(actuals["T1"]["exit_code"], 0)

    def test_missing_argv_is_rejected(self):
        self.write("print('ok')\n")
        broken = trace()
        with self.assertRaises(RunnerError):
            run_cli(self.source, [broken], self.root)

    def test_build_env_keeps_path_and_forces_deterministic_values(self):
        env = build_env()
        self.assertIn("PATH", env)
        self.assertEqual(env["TZ"], "UTC")
        self.assertEqual(env["PYTHONHASHSEED"], "0")

    def test_explicit_command_prefix_runs_non_python_style_source(self):
        script = self.root / "impl.tool"
        script.write_text("import sys\nprint(sys.argv[1])\n", encoding="utf-8")
        actuals = run_cli(
            script,
            [trace("hello")],
            self.root,
            command_prefix=[sys.executable],
        )
        self.assertEqual(actuals["T1"]["stdout"], "hello\n")

    def test_empty_command_prefix_executes_source_directly(self):
        actuals = run_cli(
            sys.executable,
            [trace("--version")],
            self.root,
            command_prefix=[],
        )
        self.assertEqual(actuals["T1"]["exit_code"], 0)
        self.assertIn("Python", actuals["T1"]["stdout"])


if __name__ == "__main__":
    unittest.main()
