import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from engine.classify import Change
from engine.frozen import generate
from engine.frozen.audit import audit_suite_change
from engine.frozen.suite import SuiteError
from engine.validate import load_yaml


class FrozenAuditTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.boundary = copy.deepcopy(load_yaml(self.repo / "specs/systems/specd.boundary.yaml"))
        self.pack = copy.deepcopy(load_yaml(self.repo / "specs/002-specd-seam/behaviors.yaml"))
        self.corpus = self.repo / "specs/002-specd-seam/corpus.jsonl"
        self.rows = [json.loads(line) for line in self.corpus.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.base = self.make_suite("base")

    def tearDown(self):
        self.tmp.cleanup()

    def make_suite(self, name, *, boundary=None, pack=None, rows=None):
        out = self.root / name
        corpus = self.corpus
        if rows is not None:
            corpus = self.root / f"{name}.jsonl"
            corpus.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
        generate(
            boundary or self.boundary, pack or self.pack, corpus, out,
            root=self.repo, created_at="2026-12-04T00:00:00+00:00",
        )
        return out

    def change(self, behaviors=("BEH-SPECD-011",), status="accepted", pack="specd/cli@6"):
        return Change(
            change="CHG-1", pack=pack, boundary="specd@1",
            behaviors=frozenset(behaviors), status=status,
        )

    def changed_rows(self):
        rows = copy.deepcopy(self.rows)
        for row in rows:
            if row["id"] == "TR-0021":
                row["outbound"]["stdout"] = row["outbound"]["stdout"].replace(
                    "high  asm", "risk=high asm",
                )
        return rows

    def test_identical_suites_are_clean(self):
        result = audit_suite_change(self.base, self.base)
        self.assertEqual(result.errors, [])
        self.assertEqual(result.changed_behaviors, set())
        self.assertEqual(result.comparator_changes, [])

    def test_expected_output_change_needs_a_change(self):
        new = self.make_suite("changed", rows=self.changed_rows())
        result = audit_suite_change(self.base, new)
        self.assertIn("BEH-SPECD-011", result.changed_behaviors)
        self.assertTrue(any("without a change record" in error for error in result.errors), result.errors)

    def test_expected_output_change_accepts_a_covering_change(self):
        new = self.make_suite("changed", rows=self.changed_rows())
        result = audit_suite_change(self.base, new, self.change())
        self.assertEqual(result.errors, [])
        self.assertIn("BEH-SPECD-011", result.changed_behaviors)

    def test_proposed_change_is_rejected(self):
        new = self.make_suite("changed", rows=self.changed_rows())
        result = audit_suite_change(self.base, new, self.change(status="proposed"))
        self.assertTrue(any("not accepted" in error for error in result.errors), result.errors)

    def test_out_of_scope_change_is_rejected(self):
        new = self.make_suite("changed", rows=self.changed_rows())
        result = audit_suite_change(self.base, new, self.change(behaviors=("BEH-SPECD-001",)))
        self.assertTrue(any("does not cover" in error for error in result.errors), result.errors)

    def test_removing_a_case_is_weakening(self):
        pack = copy.deepcopy(self.pack)
        behavior = next(b for b in pack["behaviors"] if b["id"] == "BEH-SPECD-005")
        behavior["examples"] = behavior["examples"][:-1]
        new = self.make_suite("removed", pack=pack)
        result = audit_suite_change(self.base, new, self.change(behaviors=("BEH-SPECD-005",)))
        self.assertTrue(any("was removed" in error for error in result.errors), result.errors)

    def test_comparator_weakening_is_rejected(self):
        boundary = copy.deepcopy(self.boundary)
        for comparator in boundary["comparators"]:
            if comparator["path"] == "stdout":
                comparator.clear()
                comparator.update({
                    "path": "stdout", "mode": "normalized", "rule": "mask-timestamp",
                    "clock": True, "reason": "weaker", "owner": "yukun-wang",
                })
        new = self.make_suite("weaker", boundary=boundary)
        result = audit_suite_change(self.base, new)
        self.assertEqual(result.comparator_changes, ["stdout"])
        self.assertTrue(any("comparator" in error and "stdout" in error for error in result.errors), result.errors)

    def test_change_for_the_wrong_pack_is_rejected(self):
        change = self.change(pack="specd/cli@9")
        result = audit_suite_change(self.base, self.base, change)
        self.assertTrue(any("targets pack" in error for error in result.errors), result.errors)
        self.assertTrue(
            any("old and new suites both declare specd/cli@6" in error for error in result.errors),
            result.errors,
        )
        self.assertTrue(
            any("expected suite directory" in error for error in result.errors),
            result.errors,
        )

    def test_standard_suite_directory_must_match_manifest(self):
        wrong = self.root / "tests" / "frozen" / "specd.cli@5"
        shutil.copytree(self.base, wrong)
        result = audit_suite_change(self.base, wrong, self.change())
        self.assertTrue(
            any("manifest suite is 'specd.cli@6'" in error for error in result.errors),
            result.errors,
        )


if __name__ == "__main__":
    unittest.main()
