import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main

REPO = Path(__file__).resolve().parents[2]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class BpCheckTest(unittest.TestCase):
    def test_check_defaults(self):
        code, out, err = run("check")
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["summary"]["clean"], 25)
        self.assertEqual(report["pack"], "specd/cli@6")
        self.assertEqual(report["selection"], {"selected": 25, "total": 25})

    def test_check_trace_filter(self):
        code, out, err = run("check", "--trace", "TR-0021")
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["selection"], {"selected": 1, "total": 25})
        self.assertEqual(report["summary"]["clean"], 1)
        self.assertEqual(report["results"][0]["trace"], "TR-0021")

    def test_check_behavior_and_limit_filters(self):
        code, out, err = run("check", "--behavior", "BEH-SPECD-005", "--limit", "1")
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["selection"], {"selected": 1, "total": 25})
        self.assertEqual(report["results"][0]["behavior"], "BEH-SPECD-005")

    def test_check_unknown_trace_is_a_usage_error(self):
        code, _, err = run("check", "--trace", "TR-NOPE")
        self.assertEqual(code, 2)
        self.assertIn("unknown trace(s): TR-NOPE", err)

    def test_known_deviation_uses_default_ledger(self):
        rows = [json.loads(line) for line in (REPO / "specs/002-specd-seam/corpus.jsonl").read_text().splitlines()]
        for row in rows:
            if row["id"] == "TR-0008":
                row["outbound"]["stderr"] = "Traceback (most recent call last):\n  ...\n"
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps({"id": row["id"], "actual": row["outbound"]}) + "\n")
            path = fh.name
        try:
            code, out, _ = run("check", "--actuals", path)
        finally:
            Path(path).unlink()
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["summary"]["known deviation"], 1)
        self.assertEqual(report["summary"]["regression"], 0)

    def test_default_ledger_does_not_excuse_an_unrelated_diff(self):
        rows = [json.loads(line) for line in (REPO / "specs/002-specd-seam/corpus.jsonl").read_text().splitlines()]
        for row in rows:
            if row["id"] == "TR-0008":
                row["outbound"]["stdout"] = "bogus\n"
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps({"id": row["id"], "actual": row["outbound"]}) + "\n")
            path = fh.name
        try:
            code, out, _ = run("check", "--actuals", path)
        finally:
            Path(path).unlink()
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertEqual(report["summary"]["known deviation"], 0)
        self.assertEqual(report["summary"]["regression"], 1)

    def test_check_regression_via_actuals(self):
        rows = [json.loads(line) for line in (REPO / "specs/002-specd-seam/corpus.jsonl").read_text().splitlines()]
        for row in rows:
            if row["id"] == "TR-0021":
                row["outbound"]["stdout"] = row["outbound"]["stdout"].replace("high  asm", "risk=high asm")
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps({"id": row["id"], "actual": row["outbound"]}) + "\n")
            path = fh.name
        try:
            code, out, _ = run("check", "--actuals", path)
        finally:
            Path(path).unlink()
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertEqual(report["summary"]["regression"], 1)


class BpReconcileTest(unittest.TestCase):
    def test_reconcile_defaults(self):
        code, out, err = run("reconcile")
        self.assertEqual(code, 0, err)
        self.assertIn("reconciled 25 trace(s): 0 error(s), 0 warning(s)", out)

    def test_reconcile_explicit_feature(self):
        code, out, err = run("reconcile", "--feature", "002-specd-seam")
        self.assertEqual(code, 0, err)
        self.assertIn("reconciled 25 trace(s): 0 error(s), 0 warning(s)", out)

    def test_reconcile_blocks_a_declared_command_missing_from_source(self):
        source = REPO / "legacy/specd/specd.py"
        with tempfile.TemporaryDirectory() as tmp:
            mutant = Path(tmp) / "specd.py"
            mutant.write_text(
                source.read_text(encoding="utf-8").replace('"hash", ', ""),
                encoding="utf-8",
            )
            code, _, err = run("reconcile", "--source", str(mutant))
        self.assertEqual(code, 1, err)
        self.assertIn("declared command 'hash' is absent", err)

    def test_reconcile_accepts_a_signed_command_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            for name in ("specs", "corpus", "legacy"):
                shutil.copytree(REPO / name, root / name)
            boundary = root / "specs/systems/specd.boundary.yaml"
            text = boundary.read_text(encoding="utf-8")
            text = text.replace(
                "\nstate:\n",
                '  - what: "write*"\n'
                '    why: "read-only adoption"\n'
                '    risk_owner: test-owner\n\n'
                "state:\n",
                1,
            )
            boundary.write_text(text, encoding="utf-8")

            source = root / "legacy/specd/specd.py"
            source.write_text(
                source.read_text(encoding="utf-8").replace(
                    '"hash", ',
                    '"hash", "write-all", ',
                ),
                encoding="utf-8",
            )
            code, out, err = run(
                "reconcile",
                "--root", str(root),
                "--feature", "002-specd-seam",
            )
        self.assertEqual(code, 0, err)
        self.assertIn("implementation command 'write-all' is excluded", out)
        self.assertIn("test-owner", out)
        self.assertIn("read-only adoption", out)


class BpDiffTest(unittest.TestCase):
    def setUp(self):
        self.source = REPO / "legacy/specd/specd.py"
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_identical_implementations(self):
        code, out, _ = run("diff", "--impl", f"a={self.source}", "--impl", f"b={self.source}")
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["divergent_cases"], 0)
        self.assertEqual(report["ambiguity_rate"], 0.0)

    def test_self_contained_suite_uses_its_bundled_fixtures(self):
        suite = self.root / "suite"
        shutil.copytree(REPO / "tests/frozen/specd.cli@6", suite)
        code, out, err = run(
            "diff",
            "--root", str(self.root),
            "--suite", str(suite),
            "--impl", f"a={self.source}",
            "--impl", f"b={self.source}",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["divergent_cases"], 0)

    def test_mutant_diverges(self):
        text = self.source.read_text(encoding="utf-8")
        needle = 'print(f"{category:<6}asm'
        self.assertEqual(text.count(needle), 1)
        mutant = self.root / "mutant.py"
        mutant.write_text(text.replace(needle, 'print(f"risk={category} asm'), encoding="utf-8")
        code, out, _ = run("diff", "--impl", f"old={self.source}", "--impl", f"risk={mutant}")
        self.assertEqual(code, 1)
        report = json.loads(out)
        self.assertEqual(report["divergent_cases"], 1)
        self.assertEqual(report["divergent_behaviors"], ["BEH-SPECD-011"])

    def test_one_impl_is_usage_error(self):
        code, _, err = run("diff", "--impl", f"only={self.source}")
        self.assertEqual(code, 2)
        self.assertIn("at least two", err)


class BpRegenTest(unittest.TestCase):
    def test_prompt_has_behaviors_and_no_old_path(self):
        code, out, _ = run("regen")
        self.assertEqual(code, 0)
        self.assertIn("BEH-SPECD-001", out)
        self.assertIn("tests/frozen/specd.cli@6", out)
        self.assertNotIn("tools/specd.py", out)


class BpAcceptTest(unittest.TestCase):
    def test_accept_writes_a_ledger_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "accept.md"
            code, out, err = run(
                "accept",
                "--old", "tests/frozen/specd.cli@5",
                "--new", "tests/frozen/specd.cli@6",
                "--change", "changes/CHG-6.yaml",
                "--ledger", str(ledger),
            )
            self.assertEqual(code, 0, err)
            text = ledger.read_text(encoding="utf-8")
            self.assertIn("Accept CHG-6", text)
            self.assertIn("specd.cli@6", text)
            self.assertIn("audit: 0 errors", text)

    def test_accept_rejects_a_proposed_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "accept.md"
            code, _, err = run(
                "accept",
                "--old", "tests/frozen/specd.cli@3",
                "--new", "tests/frozen/specd.cli@4",
                "--change", "changes/CHG-1.yaml",
                "--ledger", str(ledger),
            )
            self.assertEqual(code, 1)
            self.assertFalse(ledger.exists())
            self.assertIn("not accepted", err)

    def test_accept_reports_version_alignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "accept.md"
            code, _, err = run(
                "accept",
                "--old", "tests/frozen/specd.cli@5",
                "--new", "tests/frozen/specd.cli@6",
                "--change", "changes/CHG-5.yaml",
                "--ledger", str(ledger),
            )
            self.assertEqual(code, 1)
            self.assertFalse(ledger.exists())
            self.assertIn(
                "change CHG-5 targets pack specd/cli@5, but the new suite is specd/cli@6",
                err,
            )
            self.assertIn("expected suite directory", err)


class BpRootTest(unittest.TestCase):
    """The behavior commands must operate on --root, not on the tool checkout."""

    def make_project(self, root: Path) -> None:
        # The vendored CLI treats the nearest `.git` ancestor as the repository
        # root, exactly as it does in this checkout.
        (root / ".git").mkdir()
        for name in ("specs", "legacy", "corpus", "ledger", "changes"):
            shutil.copytree(REPO / name, root / name)

    def test_check_another_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_project(root)
            code, out, err = run("check", "--root", str(root))
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["summary"]["clean"], 25)
        self.assertEqual(report["pack"], "specd/cli@6")

    def test_freeze_another_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_project(root)
            out_dir = root / "suite"
            code, stdout, err = run("freeze", "--root", str(root), "--out", str(out_dir))
            self.assertEqual(code, 0, err)
            self.assertEqual(err, "")
            self.assertTrue((out_dir / "manifest.json").is_file())
            self.assertIn("specd.cli@6", stdout)

    def test_freeze_warns_when_change_version_does_not_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_project(root)
            behaviors = root / "specs/002-specd-seam/behaviors.yaml"
            behaviors.write_text(
                behaviors.read_text(encoding="utf-8").replace("version: 6", "version: 7", 1),
                encoding="utf-8",
            )
            code, _, err = run(
                "freeze",
                "--root", str(root),
                "--out", str(root / "suite"),
            )
            self.assertEqual(code, 0, err)
            self.assertIn("pack specd/cli@7 has no matching change scope", err)
            self.assertIn("CHG-6->specd/cli@6", err)

    def test_freeze_rejects_a_mismatched_suite_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_project(root)
            code, _, err = run(
                "freeze",
                "--root", str(root),
                "--out", str(root / "tests/frozen/specd.cli@5"),
            )
            self.assertEqual(code, 2)
            self.assertIn("does not match behaviors.yaml suite", err)

    def test_reconcile_another_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_project(root)
            code, out, err = run("reconcile", "--root", str(root))
        self.assertEqual(code, 0, err)
        self.assertIn("reconciled 25 trace(s): 0 error(s), 0 warning(s)", out)

    def test_root_without_the_feature_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = run("check", "--root", tmp)
        self.assertEqual(code, 2)
        self.assertIn("no feature has", err)


class BpMergeTest(unittest.TestCase):
    def test_spec_passthrough(self):
        code, out, err = run("spec", "check")
        self.assertEqual(code, 0, err)
        self.assertIn("002-specd-seam: accepted", out)

    def test_freeze_feature_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "demo-suite"
            code, stdout, err = run("freeze", "--feature", "002-specd-seam", "--out", str(out))
            self.assertEqual(code, 0, err)
            self.assertTrue((out / "manifest.json").is_file())
            self.assertIn("specd.cli@6", stdout)
            pack_doc = json.loads((out / "pack.json").read_text())
            boundary_doc = json.loads((out / "boundary.json").read_text())
            self.assertNotIn("source", pack_doc)
            self.assertNotIn("source", boundary_doc)
            self.assertFalse(any("requirements" in b for b in pack_doc["behaviors"]))
            self.assertNotIn("legacy/specd", json.dumps(pack_doc) + json.dumps(boundary_doc))

    def test_explicit_paths_need_a_source(self):
        code, _, err = run(
            "check",
            "--boundary", "specs/systems/specd.boundary.yaml",
            "--pack", "specs/002-specd-seam/behaviors.yaml",
            "--corpus", "specs/002-specd-seam/corpus.jsonl",
        )
        self.assertEqual(code, 2)
        self.assertIn("pass --source", err)

    def test_check_explicit_feature(self):
        code, out, err = run("check", "--feature", "002-specd-seam")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["summary"]["clean"], 25)


class BpAdoptTest(unittest.TestCase):
    def test_adopt_dry_run_is_machine_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run("adopt", "--root", tmp, "--owner", "team", "--dry-run", "--json")
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertEqual(report["owner"], "team")
        self.assertTrue(any(change["path"] == "AGENTS.md" for change in report["changes"]))


class BpDiscoverTest(unittest.TestCase):
    def test_discover_uses_runner_source(self):
        code, out, err = run("discover", "--feature", "002-specd-seam")
        self.assertEqual(code, 0, err)
        self.assertIn("# Brownfield behavior discovery", out)
        self.assertIn("legacy/specd/specd.py", out)


if __name__ == "__main__":
    unittest.main()
