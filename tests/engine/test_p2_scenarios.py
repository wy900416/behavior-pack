import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engine.classify import CLEAN, DECLARED_CHANGE, Change, classify
from engine.frozen import generate, load_suite, run_suite
from engine.frozen.audit import audit_suite_change
from engine.runner import run_cli
from engine.validate import load_yaml


class P2ScenarioTest(unittest.TestCase):
    """The three P2 acceptance scenarios: refactor, increment, behavior change."""

    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.boundary = load_yaml(self.repo / "specs/systems/specd.boundary.yaml")
        self.pack = load_yaml(self.repo / "specs/002-specd-seam/behaviors.yaml")
        self.corpus = self.repo / "specs/002-specd-seam/corpus.jsonl"
        self.source = self.repo / "legacy/specd/specd.py"
        self.suite_v1 = load_suite(self.repo / "tests/frozen/specd.cli@1")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def variant(self, name, transform):
        source = self.source.read_text(encoding="utf-8")
        mutated = transform(source)
        self.assertNotEqual(source, mutated)
        path = self.root / f"{name}.py"
        path.write_text(mutated, encoding="utf-8")
        return path

    def test_refactor_keeps_the_old_suite_green(self):
        refactored = self.variant(
            "refactored",
            lambda text: text.replace("def canon(recs):", "def canonical_records(recs):")
                            .replace("canon(recs)", "canonical_records(recs)"),
        )
        result = run_suite(self.suite_v1, refactored, root=self.repo)
        self.assertEqual(result.failures, ())

    def test_behavior_change_fails_only_the_declared_behavior(self):
        mutant = self.variant(
            "risk", lambda text: text.replace('print(f"{category:<6}asm', 'print(f"risk={category} asm'),
        )
        actuals = run_cli(mutant, self.suite_v1.traces, root=self.repo)
        change = Change(
            change="CHG-1", pack="specd/cli@1", boundary="specd@1",
            behaviors=frozenset({"BEH-SPECD-011"}), status="accepted",
        )
        report = classify(
            self.suite_v1.traces, actuals, self.boundary["comparators"], change=change,
        )
        self.assertEqual(report.summary()[DECLARED_CHANGE], 1)
        self.assertEqual(report.summary()[CLEAN], 22)
        self.assertFalse(report.has_regressions())

    def test_increment_adds_a_case_and_keeps_the_old_suite_green(self):
        rows = [json.loads(line) for line in self.corpus.read_text(encoding="utf-8").splitlines() if line.strip()]
        proc = subprocess.run(
            [sys.executable, str(self.source), "check", "corpus/fixtures/broken"],
            cwd=self.repo, capture_output=True, text=True,
        )
        new_row = {
            "id": "TR-0025",
            "behavior": "BEH-SPECD-002",
            "boundary": "specd@1",
            "outcome": "blocked",
            "inbound": {"argv": ["check", "corpus/fixtures/broken"], "cwd": "."},
            "downstream": [],
            "state": {"paths": ["corpus/fixtures/broken"]},
            "env": {"python": "3.13.5", "locale": "en_US.UTF-8", "clock": "real"},
            "outbound": {
                "exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr,
            },
            "effects": [],
            "source": "hand",
            "sanitized": True,
            "captured_at": "2026-12-04T00:00:00Z",
        }
        rows_v2 = rows + [new_row]
        pack_v2 = copy.deepcopy(self.suite_v1.pack)
        pack_v2["version"] = 2
        behavior = next(b for b in pack_v2["behaviors"] if b["id"] == "BEH-SPECD-002")
        behavior["examples"].append("TR-0025")

        corpus_v2 = self.root / "corpus-v2.jsonl"
        corpus_v2.write_text("\n".join(json.dumps(r) for r in rows_v2) + "\n", encoding="utf-8")
        out = self.root / "suite-v2"
        generate(self.boundary, pack_v2, corpus_v2, out, root=self.repo, created_at="2026-12-04T00:00:00+00:00")
        suite_v2 = load_suite(out)
        self.assertEqual(len(suite_v2.cases), 24)
        self.assertEqual(suite_v2.manifest["pack"], "specd/cli@2")

        # old tests stay green; the new suite covers the added case
        self.assertEqual(run_suite(self.suite_v1, self.source, root=self.repo).failures, ())
        self.assertEqual(run_suite(suite_v2, self.source, root=self.repo).failures, ())

        # old corpus rows are unchanged
        old_by_id = {row["id"]: row for row in rows}
        for row in rows_v2[:-1]:
            self.assertEqual(row, old_by_id[row["id"]])

        change = Change(
            change="CHG-2", pack="specd/cli@2", boundary="specd@1",
            behaviors=frozenset({"BEH-SPECD-002"}), status="accepted",
        )
        audit = audit_suite_change(
            self.repo / "tests/frozen/specd.cli@1", out, change,
        )
        self.assertEqual(audit.errors, [])
        self.assertIn("BEH-SPECD-002", audit.changed_behaviors)


if __name__ == "__main__":
    unittest.main()
