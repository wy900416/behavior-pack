import unittest
from pathlib import Path

from engine.classify import (
    AMBIGUITY,
    CLEAN,
    DECLARED_CHANGE,
    KNOWN_DEVIATION,
    REGRESSION,
    Change,
    ChangeError,
    ClassificationError,
    classify,
    load_change,
)
from engine.compare import Difference
from engine.corpus import Trace

COMPARATORS = [
    {"path": "exit_code", "mode": "exact"},
    {"path": "stdout", "mode": "exact"},
    {"path": "stderr", "mode": "exact"},
]


def make_trace(tid="TR-1", behavior="BEH-1", stdout="ok\n"):
    return Trace(
        id=tid, behavior=behavior, boundary="demo@1", outcome="success",
        inbound={"argv": ["run"]}, state={"paths": []}, env={"clock": "fixed"},
        outbound={"exit_code": 0, "stdout": stdout, "stderr": ""}, source="hand",
    )


def make_change(**over):
    values = dict(
        change="CHG-1", pack="demo/cli@1", boundary="demo@1",
        behaviors=frozenset({"BEH-1"}), status="accepted",
    )
    values.update(over)
    return Change(**values)


class ClassifyTest(unittest.TestCase):
    def test_clean(self):
        traces = [make_trace()]
        report = classify(traces, {t.id: t.outbound for t in traces}, COMPARATORS)
        self.assertEqual(report.results[0].klass, CLEAN)
        self.assertFalse(report.has_regressions())
        self.assertEqual(report.exit_code, 0)

    def test_regression_outside_any_change(self):
        traces = [make_trace()]
        actual = {t.id: dict(t.outbound, stdout="changed\n") for t in traces}
        report = classify(traces, actual, COMPARATORS)
        self.assertEqual(report.results[0].klass, REGRESSION)
        self.assertEqual(report.results[0].action, "block")
        self.assertTrue(report.has_regressions())
        self.assertEqual(report.exit_code, 1)

    def test_declared_change_accepted(self):
        traces = [make_trace()]
        actual = {t.id: dict(t.outbound, stdout="changed\n") for t in traces}
        report = classify(traces, actual, COMPARATORS, change=make_change())
        self.assertEqual(report.results[0].klass, DECLARED_CHANGE)
        self.assertEqual(report.results[0].action, "accept")
        self.assertFalse(report.has_regressions())
        self.assertEqual(report.change_status, "accepted")

    def test_declared_change_proposed_holds(self):
        traces = [make_trace()]
        actual = {t.id: dict(t.outbound, stdout="changed\n") for t in traces}
        report = classify(traces, actual, COMPARATORS, change=make_change(status="proposed"))
        self.assertEqual(report.results[0].klass, DECLARED_CHANGE)
        self.assertEqual(report.results[0].action, "hold")
        self.assertTrue(report.has_unapproved_changes)
        self.assertEqual(report.exit_code, 1)
        allowed = classify(
            traces, actual, COMPARATORS,
            change=make_change(status="proposed"), require_accepted=False,
        )
        self.assertEqual(allowed.exit_code, 0)

    def test_known_deviation(self):
        traces = [make_trace()]
        actual = {t.id: dict(t.outbound, stdout="changed\n") for t in traces}
        report = classify(
            traces, actual, COMPARATORS,
            known_deviations=[{"id": "KD-001", "behaviors": ["BEH-1"]}],
        )
        self.assertEqual(report.results[0].klass, KNOWN_DEVIATION)
        self.assertEqual(report.results[0].known_deviation, "KD-001")
        self.assertFalse(report.has_regressions())

    def test_known_deviation_match_narrows_the_excuse(self):
        traces = [make_trace()]
        actual = {t.id: dict(t.outbound, stdout="changed\n") for t in traces}
        matching = classify(
            traces, actual, COMPARATORS,
            known_deviations=[{
                "id": "KD-001", "behaviors": ["BEH-1"],
                "match": {"path": "stdout", "contains": "changed"},
            }],
        )
        self.assertEqual(matching.results[0].klass, KNOWN_DEVIATION)
        missing = classify(
            traces, actual, COMPARATORS,
            known_deviations=[{
                "id": "KD-001", "behaviors": ["BEH-1"],
                "match": {"path": "stdout", "contains": "unrelated"},
            }],
        )
        self.assertEqual(missing.results[0].klass, REGRESSION)

    def test_known_deviation_traces_narrows_the_excuse(self):
        traces = [make_trace()]
        actual = {t.id: dict(t.outbound, stdout="changed\n") for t in traces}
        outside = classify(
            traces, actual, COMPARATORS,
            known_deviations=[{
                "id": "KD-001", "behaviors": ["BEH-1"], "traces": ["TR-OTHER"],
            }],
        )
        self.assertEqual(outside.results[0].klass, REGRESSION)
        inside = classify(
            traces, actual, COMPARATORS,
            known_deviations=[{
                "id": "KD-001", "behaviors": ["BEH-1"], "traces": ["TR-1"],
            }],
        )
        self.assertEqual(inside.results[0].klass, KNOWN_DEVIATION)

    def test_known_deviation_match_must_cover_every_difference(self):
        traces = [make_trace()]
        actual = {t.id: dict(t.outbound, stdout="changed\n", stderr="also changed\n") for t in traces}
        report = classify(
            traces, actual, COMPARATORS,
            known_deviations=[{
                "id": "KD-001", "behaviors": ["BEH-1"],
                "match": {"path": "stdout", "contains": "changed"},
            }],
        )
        self.assertEqual(report.results[0].klass, REGRESSION)

    def test_ambiguity_wins(self):
        traces = [make_trace()]
        divergences = {"TR-1": [Difference("stdout", "exact", "a", "b", "runs differ")]}
        report = classify(traces, {t.id: t.outbound for t in traces}, COMPARATORS,
                          divergences=divergences)
        self.assertEqual(report.results[0].klass, AMBIGUITY)
        self.assertEqual(report.results[0].action, "open behavior question")

    def test_missing_actual_is_rejected(self):
        traces = [make_trace()]
        with self.assertRaises(ClassificationError):
            classify(traces, {}, COMPARATORS)

    def test_extra_actual_is_rejected(self):
        traces = [make_trace()]
        actual = {t.id: t.outbound for t in traces}
        actual["TR-9"] = actual["TR-1"]
        with self.assertRaises(ClassificationError):
            classify(traces, actual, COMPARATORS)

    def test_change_behavior_not_in_corpus_is_rejected(self):
        traces = [make_trace()]
        change = make_change(behaviors=frozenset({"BEH-NOPE"}))
        with self.assertRaises(ClassificationError):
            classify(traces, {t.id: t.outbound for t in traces}, COMPARATORS, change=change)

    def test_boundary_mismatch_is_rejected(self):
        traces = [make_trace()]
        change = make_change(boundary="demo@2")
        with self.assertRaises(ClassificationError):
            classify(traces, {t.id: t.outbound for t in traces}, COMPARATORS, change=change)


class ReportRenderingTest(unittest.TestCase):
    def setUp(self):
        self.traces = [make_trace()]
        self.actual = {t.id: dict(t.outbound, stdout="changed\n") for t in self.traces}
        self.report = classify(self.traces, self.actual, COMPARATORS, change=make_change())

    def test_to_dict(self):
        data = self.report.to_dict()
        self.assertEqual(data["boundary"], "demo@1")
        self.assertEqual(data["pack"], "demo/cli@1")
        self.assertEqual(data["change"], "CHG-1")
        self.assertEqual(data["summary"][DECLARED_CHANGE], 1)
        self.assertEqual(data["results"][0]["trace"], "TR-1")
        self.assertEqual(data["results"][0]["differences"][0]["path"], "stdout")

    def test_to_markdown(self):
        text = self.report.to_markdown()
        self.assertIn("# Diff report", text)
        self.assertIn("TR-1", text)
        self.assertIn("declared change", text)


class ChangeLoadingTest(unittest.TestCase):
    def test_live_change_file(self):
        repo = Path(__file__).resolve().parents[2]
        change = load_change(repo / "changes/CHG-1.yaml")
        self.assertEqual(change.change, "CHG-1")
        self.assertEqual(change.behaviors, frozenset({"BEH-SPECD-011"}))
        self.assertEqual(change.status, "proposed")
        self.assertFalse(change.approved)

    def test_missing_field_is_rejected(self):
        with self.assertRaises(ChangeError):
            from engine.classify import change_from_dict
            change_from_dict({"change": "CHG-1", "pack": "p", "boundary": "b", "behaviors": ["x"]})

    def test_bad_status_is_rejected(self):
        with self.assertRaises(ChangeError):
            from engine.classify import change_from_dict
            change_from_dict({
                "change": "CHG-1", "pack": "p", "boundary": "b",
                "behaviors": ["x"], "status": "merged",
            })


class LiveSpecdClassificationTest(unittest.TestCase):
    def setUp(self):
        import yaml

        from engine.corpus import load_corpus

        self.repo = Path(__file__).resolve().parents[2]
        self.boundary = yaml.safe_load((self.repo / "specs/systems/specd.boundary.yaml").read_text())
        pack = yaml.safe_load((self.repo / "specs/002-specd-seam/behaviors.yaml").read_text())
        self.traces = load_corpus(
            self.repo / "specs/002-specd-seam/corpus.jsonl", boundary=self.boundary, pack=pack,
            check_paths=True, root=self.repo,
        )
        self.change = load_change(self.repo / "changes/CHG-1.yaml")

    def test_all_clean(self):
        report = classify(
            self.traces, {t.id: dict(t.outbound) for t in self.traces},
            self.boundary["comparators"], pack="specd/cli@1",
        )
        self.assertEqual(report.summary()[CLEAN], 25)
        self.assertEqual(report.exit_code, 0)

    def _mutated(self):
        actual = {t.id: dict(t.outbound) for t in self.traces}
        trace = next(t for t in self.traces if t.id == "TR-0021")
        actual["TR-0021"]["stdout"] = actual["TR-0021"]["stdout"].replace("high  asm", "risk=high asm")
        return actual, trace

    def test_regression_without_change(self):
        actual, _ = self._mutated()
        report = classify(self.traces, actual, self.boundary["comparators"], pack="specd/cli@1")
        self.assertEqual(report.summary()[REGRESSION], 1)
        result = next(r for r in report.results if r.trace_id == "TR-0021")
        self.assertEqual(result.klass, REGRESSION)
        self.assertEqual(report.exit_code, 1)

    def test_declared_change_with_proposed_scope(self):
        actual, _ = self._mutated()
        report = classify(self.traces, actual, self.boundary["comparators"], change=self.change)
        result = next(r for r in report.results if r.trace_id == "TR-0021")
        self.assertEqual(result.klass, DECLARED_CHANGE)
        self.assertEqual(result.action, "hold")
        self.assertTrue(report.has_unapproved_changes)
        self.assertEqual(report.exit_code, 1)
        allowed = classify(
            self.traces, actual, self.boundary["comparators"],
            change=self.change, require_accepted=False,
        )
        self.assertEqual(allowed.exit_code, 0)

    def test_known_deviation_overrides_regression(self):
        actual, _ = self._mutated()
        report = classify(
            self.traces, actual, self.boundary["comparators"], pack="specd/cli@1",
            known_deviations=[{"id": "KD-001", "behaviors": ["BEH-SPECD-011"]}],
        )
        result = next(r for r in report.results if r.trace_id == "TR-0021")
        self.assertEqual(result.klass, KNOWN_DEVIATION)
        self.assertEqual(report.exit_code, 0)


if __name__ == "__main__":
    unittest.main()
