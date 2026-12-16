import copy
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from engine.frozen import (
    FILES,
    SuiteError,
    generate,
    load_suite,
    run_suite,
)
from engine.frozen.suite import ROOT_MARKER
from engine.frozen.runner import main as run_main
from engine.selection import SelectionError
from engine.validate import load_yaml


class FrozenSuiteTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.boundary = load_yaml(self.repo / "specs/systems/specd.boundary.yaml")
        self.pack = load_yaml(self.repo / "specs/002-specd-seam/behaviors.yaml")
        self.corpus = self.repo / "specs/002-specd-seam/corpus.jsonl"
        self.source = self.repo / "legacy/specd/specd.py"
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def make_suite(self, name="suite", created_at="2026-12-04T00:00:00+00:00"):
        out = self.root / name
        manifest = generate(
            self.boundary, self.pack, self.corpus, out,
            root=self.repo, created_at=created_at,
        )
        return out, manifest

    def test_generate_and_load(self):
        out, manifest = self.make_suite()
        self.assertEqual(set(manifest["files"]), set(FILES))
        suite = load_suite(out)
        self.assertEqual(suite.suite_id, "specd.cli@6")
        self.assertEqual(len(suite.cases), 25)
        self.assertEqual(len(suite.traces), 25)
        self.assertEqual(len(suite.behavior_ids), 12)
        self.assertEqual(manifest["generator"], "engine.frozen.generator@1")

    def test_live_contract_reproduces_the_checked_in_suite(self):
        out = self.root / "live"
        manifest = generate(
            self.boundary, self.pack, self.corpus, out,
            root=self.repo, created_at="2026-12-04T00:00:00+00:00",
        )
        checked_in = load_suite(self.repo / "tests/frozen/specd.cli@6")
        self.assertEqual(manifest["suite_hash"], checked_in.manifest["suite_hash"])
        pack_doc = json.loads((out / "pack.json").read_text())
        self.assertFalse(any("requirements" in b for b in pack_doc["behaviors"]))


    def test_suite_hash_is_deterministic(self):
        _, first = self.make_suite("a", "2026-12-04T00:00:00+00:00")
        _, second = self.make_suite("b", "2026-12-04T00:00:00+00:00")
        _, other_time = self.make_suite("c", "2026-12-05T00:00:00+00:00")
        self.assertEqual(first["suite_hash"], second["suite_hash"])
        self.assertEqual(first["suite_hash"], other_time["suite_hash"])
        self.assertNotEqual(first["created_at"], other_time["created_at"])

    def test_refuses_to_overwrite(self):
        out, _ = self.make_suite()
        with self.assertRaises(SuiteError):
            generate(self.boundary, self.pack, self.corpus, out, root=self.repo)

    def test_tampered_corpus_is_rejected(self):
        out, _ = self.make_suite()
        path = out / "corpus.jsonl"
        path.write_text(path.read_text() + "\n", encoding="utf-8")
        with self.assertRaises(SuiteError) as ctx:
            load_suite(out)
        self.assertIn("sha256", str(ctx.exception))

    def test_tampered_boundary_is_rejected(self):
        out, _ = self.make_suite()
        path = out / "boundary.json"
        data = json.loads(path.read_text())
        data["owner"] = "someone-else"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(SuiteError):
            load_suite(out)

    def test_tampered_manifest_hash_is_rejected(self):
        out, _ = self.make_suite()
        path = out / "manifest.json"
        data = json.loads(path.read_text())
        data["suite_hash"] = "0" * 64
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(SuiteError) as ctx:
            load_suite(out)
        self.assertIn("suite_hash", str(ctx.exception))

    def test_cases_bind_since(self):
        out, _ = self.make_suite()
        suite = load_suite(out)
        behaviors = {b["id"]: b for b in self.pack["behaviors"]}
        for case in suite.cases:
            self.assertEqual(case.since, behaviors[case.behavior]["since"])

    def test_run_against_the_recorded_implementation(self):
        out, _ = self.make_suite()
        suite = load_suite(out)
        result = run_suite(suite, self.source, root=self.repo)
        self.assertEqual(result.cases, 25)
        self.assertEqual(result.failures, ())

    def test_run_suite_can_select_traces_and_behaviors(self):
        out, _ = self.make_suite()
        suite = load_suite(out)
        result = run_suite(suite, self.source, trace_ids=["TR-0021"])
        self.assertEqual(result.cases, 1)
        self.assertEqual(result.total_cases, 25)
        self.assertEqual(result.failures, ())

        selected = run_suite(
            suite,
            self.source,
            behaviors=["BEH-SPECD-005"],
            limit=1,
        )
        self.assertEqual(selected.cases, 1)
        self.assertEqual(selected.total_cases, 25)
        self.assertEqual(selected.failures, ())

    def test_run_suite_rejects_unknown_selection(self):
        out, _ = self.make_suite()
        suite = load_suite(out)
        with self.assertRaisesRegex(SelectionError, "unknown trace"):
            run_suite(suite, self.source, trace_ids=["TR-9999"])

    def test_suite_bundles_every_declared_fixture(self):
        out, manifest = self.make_suite()
        self.assertIn(ROOT_MARKER, manifest["requires"])
        self.assertIn(
            "corpus/fixtures/url-shortener/specs/system/url-shortener.slf",
            manifest["requires"],
        )
        self.assertNotIn("corpus/fixtures/nope", manifest["requires"])
        copied = self.root / "copied-suite"
        shutil.copytree(out, copied)
        suite = load_suite(copied)
        result = run_suite(suite, self.source)
        self.assertEqual(result.failures, ())

    def test_self_contained_suite_exposes_only_declared_environment(self):
        out, _ = self.make_suite()
        suite = load_suite(out)
        implementations = (
            self.source,
            self.repo / "ledger/2026-12-05-regen3/impl-a.py",
            self.repo / "ledger/2026-12-05-regen3/impl-b.py",
        )
        with suite.execution_root() as base:
            self.assertTrue((base / ".git").is_dir())
            self.assertFalse((base / ROOT_MARKER).exists())
        for source in implementations:
            with self.subTest(source=source.name):
                result = run_suite(suite, source)
                self.assertEqual(result.failures, ())

    def test_missing_bundled_fixture_is_a_hard_error(self):
        out, manifest = self.make_suite()
        copied = self.root / "missing-suite"
        shutil.copytree(out, copied)
        victim = copied / "corpus/views/url-shortener.md"
        victim.unlink()
        with self.assertRaises(SuiteError) as ctx:
            load_suite(copied)
        self.assertIn("missing fixture", str(ctx.exception))

    def test_tampered_bundled_fixture_is_rejected(self):
        out, manifest = self.make_suite()
        victim = out / "corpus/views/url-shortener.md"
        victim.write_text(victim.read_text(encoding="utf-8") + "tamper\n", encoding="utf-8")
        with self.assertRaises(SuiteError) as ctx:
            load_suite(out)
        self.assertIn("fixture hash", str(ctx.exception))

    def test_old_suite_without_requires_still_runs(self):
        suite = load_suite(self.repo / "tests/frozen/specd.cli@5")
        self.assertEqual(suite.requires, {})
        self.assertEqual(suite.resolve_root(self.repo), self.repo)
        result = run_suite(suite, self.source, root=self.repo)
        self.assertEqual(result.failures, ())

    def test_run_detects_a_regression(self):
        out, _ = self.make_suite()
        suite = load_suite(out)
        source = self.source.read_text(encoding="utf-8")
        needle = 'print(f"{category:<6}asm'
        self.assertEqual(source.count(needle), 1)
        mutant = self.root / "mutant.py"
        mutant.write_text(source.replace(needle, 'print(f"risk={category} asm'), encoding="utf-8")
        result = run_suite(suite, mutant, root=self.repo)
        self.assertEqual(len(result.failures), 1)
        self.assertEqual(result.failures[0].trace, "TR-0021")

    def test_runner_cli_passes(self):
        out, _ = self.make_suite()
        self.assertEqual(run_main([str(out), "--source", str(self.source), "--root", str(self.repo)]), 0)

    def test_runner_cli_filters_and_reports_selection(self):
        out, _ = self.make_suite()
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = run_main([
                str(out),
                "--source", str(self.source),
                "--trace", "TR-0021",
            ])
        self.assertEqual(code, 0)
        self.assertIn("1/1 case(s) pass (selected 1/25)", stdout.getvalue())

    def test_checked_in_suites_exist_and_run(self):
        for version in ("specd.cli@1", "specd.cli@2", "specd.cli@3", "specd.cli@4", "specd.cli@5", "specd.cli@6"):
            checked_in = self.repo / "tests/frozen" / version
            if not checked_in.is_dir():
                self.skipTest(f"{version} not generated yet")
            suite = load_suite(checked_in)
            result = run_suite(suite, self.source, root=self.repo)
            self.assertEqual(result.failures, (), version)


    def test_snapshot_omits_implementation_metadata(self):
        boundary = copy.deepcopy(self.boundary)
        boundary["source"] = {"repo": "legacy/specd", "entry": "specd.py"}
        boundary["faces"]["upstream"][0]["entry"] = "python3 legacy/specd/specd.py"
        pack = copy.deepcopy(self.pack)
        pack["source"] = "legacy/specd/specd.py"
        out = self.root / "privacy"
        generate(boundary, pack, self.corpus, out, root=self.repo,
                 created_at="2026-12-04T00:00:00+00:00")
        boundary_doc = json.loads((out / "boundary.json").read_text())
        pack_doc = json.loads((out / "pack.json").read_text())
        self.assertNotIn("source", boundary_doc)
        self.assertNotIn("source", pack_doc)
        self.assertNotIn("entry", boundary_doc["faces"]["upstream"][0])
        self.assertNotIn("legacy/specd", json.dumps(boundary_doc) + json.dumps(pack_doc))


if __name__ == "__main__":
    unittest.main()
