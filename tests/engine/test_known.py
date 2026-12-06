import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from engine.known import DeviationError, due, load_deviations, main


class KnownDeviationsTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(__file__).resolve().parents[2]
        self.ledger = self.repo / "ledger/known-deviations.yaml"

    def test_live_ledger(self):
        deviations = load_deviations(self.ledger)
        self.assertEqual([d.id for d in deviations], ["KD-001"])
        self.assertEqual(deviations[0].owner, "yukun-wang")
        self.assertEqual(deviations[0].status, "open")
        self.assertEqual(
            deviations[0].behaviors,
            ("BEH-SPECD-004", "BEH-SPECD-005", "BEH-SPECD-006"),
        )
        self.assertEqual(deviations[0].traces, ())
        self.assertEqual(
            deviations[0].match,
            {"path": "stderr", "contains": "Traceback (most recent call last)"},
        )

    def test_due_window(self):
        deviations = load_deviations(self.ledger)
        self.assertEqual(due(deviations, date(2027, 1, 1)), [])
        self.assertEqual([d.id for d in due(deviations, date(2027, 2, 1))], ["KD-001"])

    def test_traces_and_match_are_parsed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.yaml"
            path.write_text(
                "- id: KD-9\n"
                "  system: s@1\n"
                "  behaviors: [BEH-1]\n"
                "  traces: [TR-1, TR-2]\n"
                "  match: {path: stderr, regex: 'Traceback.*'}\n"
                "  symptom: s\n"
                "  repro: r\n"
                "  why_excluded: w\n"
                "  risk: r\n"
                "  owner: o\n"
                "  review_by: 2027-01-01\n",
                encoding="utf-8",
            )
            deviation = load_deviations(path)[0]
        self.assertEqual(deviation.traces, ("TR-1", "TR-2"))
        self.assertEqual(deviation.match, {"path": "stderr", "regex": "Traceback.*"})

    def test_bad_match_is_rejected(self):
        base = (
            "- id: KD-9\n  system: s@1\n  behaviors: [BEH-1]\n  symptom: s\n"
            "  repro: r\n  why_excluded: w\n  risk: r\n  owner: o\n"
            "  review_by: 2027-01-01\n"
        )
        cases = {
            "no operator": base + "  match: {path: stderr}\n",
            "no path": base + "  match: {contains: x}\n",
            "bad regex": base + "  match: {path: stderr, regex: '['}\n",
            "unknown key": base + "  match: {path: stderr, contains: x, extra: y}\n",
        }
        for name, text in cases.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "ledger.yaml"
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(DeviationError):
                    load_deviations(path)

    def test_empty_traces_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.yaml"
            path.write_text(
                "- id: KD-9\n  system: s@1\n  behaviors: [BEH-1]\n  traces: []\n"
                "  symptom: s\n  repro: r\n  why_excluded: w\n  risk: r\n"
                "  owner: o\n  review_by: 2027-01-01\n",
                encoding="utf-8",
            )
            with self.assertRaises(DeviationError):
                load_deviations(path)

    def test_closed_entries_are_not_due(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.yaml"
            path.write_text(
                "- id: KD-9\n"
                "  system: s@1\n"
                "  behaviors: [BEH-1]\n"
                "  symptom: s\n"
                "  repro: r\n"
                "  why_excluded: w\n"
                "  risk: r\n"
                "  owner: o\n"
                "  review_by: 2020-01-01\n"
                "  status: closed\n",
                encoding="utf-8",
            )
            deviations = load_deviations(path)
            self.assertEqual(due(deviations, date(2027, 1, 1)), [])

    def test_missing_field_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.yaml"
            path.write_text("- id: KD-9\n  system: s@1\n", encoding="utf-8")
            with self.assertRaises(DeviationError):
                load_deviations(path)

    def test_bad_date_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.yaml"
            path.write_text(
                "- id: KD-9\n  system: s@1\n  behaviors: [BEH-1]\n"
                "  symptom: s\n  repro: r\n"
                "  why_excluded: w\n  risk: r\n  owner: o\n  review_by: soon\n",
                encoding="utf-8",
            )
            with self.assertRaises(DeviationError):
                load_deviations(path)

    def test_cli_exit_codes(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(self.ledger), "--today", "2027-01-01"]), 0)
            self.assertEqual(main([str(self.ledger), "--today", "2027-02-01"]), 1)

    def test_cli_bad_ledger_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.yaml"
            path.write_text("not: a list\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(path)]), 2)


if __name__ == "__main__":
    unittest.main()
