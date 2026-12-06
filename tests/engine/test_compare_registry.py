import json
import unittest
from pathlib import Path

from engine.compare import ComparatorError, compare, resolve, validate_comparator


def comparator(path, mode, **extra):
    spec = {"path": path, "mode": mode}
    spec.update(extra)
    return spec


class ExactTest(unittest.TestCase):
    def test_equal_values_pass(self):
        self.assertEqual(compare({"a": 1}, {"a": 1}, [comparator("a", "exact")]), [])

    def test_different_values_fail(self):
        diffs = compare({"a": 1}, {"a": 2}, [comparator("a", "exact")])
        self.assertEqual(len(diffs), 1)
        self.assertEqual(diffs[0].path, "a")
        self.assertEqual(diffs[0].mode, "exact")

    def test_nested_path(self):
        expected = {"response": {"status": 200}}
        actual = {"response": {"status": 201}}
        diffs = compare(expected, actual, [comparator("response.status", "exact")])
        self.assertEqual(len(diffs), 1)


class NormalizedTest(unittest.TestCase):
    def test_mask_timestamp(self):
        spec = comparator("at", "normalized", rule="mask-timestamp")
        self.assertEqual(
            compare({"at": "2026-01-01T00:00:00Z"}, {"at": "2026-06-01T12:00:00+08:00"}, [spec]),
            [],
        )
        diffs = compare({"at": "2026-01-01T00:00:00Z"}, {"at": "not-a-time"}, [spec])
        self.assertEqual(len(diffs), 1)

    def test_mask_json_field_only_touches_the_value(self):
        spec = comparator("stdout", "normalized", rule="mask-json-field", field="generated_at",
                          clock=True, reason="clock", owner="t")
        expected = {"stdout": '{"generated_at": "2026-01-01T00:00:00Z", "spec_count": 1}\n'}
        actual = {"stdout": '{"generated_at": "2026-12-04T00:11:21+00:00", "spec_count": 1}\n'}
        self.assertEqual(compare(expected, actual, [spec]), [])

    def test_mask_json_field_still_catches_other_bytes(self):
        spec = comparator("stdout", "normalized", rule="mask-json-field", field="generated_at",
                          clock=True, reason="clock", owner="t")
        expected = {"stdout": '{"generated_at": "2026-01-01T00:00:00Z", "spec_count": 1}\n'}
        actual = {"stdout": '{"generated_at": "2026-01-01T00:00:00Z", "spec_count": 2}\n'}
        diffs = compare(expected, actual, [spec])
        self.assertEqual(len(diffs), 1)

    def test_mask_json_field_key_rename_fails(self):
        spec = comparator("stdout", "normalized", rule="mask-json-field", field="generated_at",
                          clock=True, reason="clock", owner="t")
        expected = {"stdout": '{"generated_at": "2026-01-01T00:00:00Z"}\n'}
        actual = {"stdout": '{"created_at": "2026-01-01T00:00:00Z"}\n'}
        self.assertEqual(len(compare(expected, actual, [spec])), 1)

    def test_mask_json_field_only_first_line(self):
        spec = comparator("stdout", "normalized", rule="mask-json-field", field="generated_at",
                          clock=True, reason="clock", owner="t")
        expected = {"stdout": '{"generated_at": "2026-01-01T00:00:00Z"}\n{"generated_at": "2026-01-01T00:00:00Z"}\n'}
        actual = {"stdout": '{"generated_at": "2026-01-01T00:00:00Z"}\n{"generated_at": "2027-01-01T00:00:00Z"}\n'}
        self.assertEqual(len(compare(expected, actual, [spec])), 1)


class InvariantTest(unittest.TestCase):
    def test_unique(self):
        spec = comparator("effects", "invariant", rule="unique")
        self.assertEqual(compare({"effects": []}, {"effects": [{"id": "a"}, {"id": "b"}]}, [spec]), [])
        diffs = compare({"effects": []}, {"effects": [{"id": "a"}, {"id": "a"}]}, [spec])
        self.assertEqual(len(diffs), 1)

    def test_sorted(self):
        spec = comparator("ids", "invariant", rule="sorted")
        self.assertEqual(compare({"ids": []}, {"ids": ["a", "b"]}, [spec]), [])
        self.assertEqual(len(compare({"ids": []}, {"ids": ["b", "a"]}, [spec])), 1)

    def test_non_empty(self):
        spec = comparator("ids", "invariant", rule="non-empty")
        self.assertEqual(compare({"ids": []}, {"ids": ["a"]}, [spec]), [])
        self.assertEqual(len(compare({"ids": []}, {"ids": []}, [spec])), 1)


class MembershipTest(unittest.TestCase):
    def test_uuid(self):
        spec = comparator("id", "membership", rule="uuid")
        self.assertEqual(
            compare({"id": "<uuid>"}, {"id": "3f2504e0-4f89-11d3-9a0c-0305e82c3301"}, [spec]),
            [],
        )
        self.assertEqual(len(compare({"id": "<uuid>"}, {"id": "x"}, [spec])), 1)

    def test_one_of(self):
        spec = comparator("status", "membership", rule="one-of", values=["ok", "pending"])
        self.assertEqual(compare({"status": "x"}, {"status": "ok"}, [spec]), [])
        self.assertEqual(len(compare({"status": "x"}, {"status": "bad"}, [spec])), 1)


class DistributionalTest(unittest.TestCase):
    def test_lt(self):
        spec = comparator("latency", "distributional", rule="lt:200")
        self.assertEqual(compare({"latency": 0}, {"latency": 120}, [spec]), [])
        self.assertEqual(len(compare({"latency": 0}, {"latency": 250}, [spec])), 1)

    def test_non_numeric_fails(self):
        spec = comparator("latency", "distributional", rule="lt:200")
        self.assertEqual(len(compare({"latency": 0}, {"latency": "fast"}, [spec])), 1)


class SequenceTest(unittest.TestCase):
    def test_ordered(self):
        spec = comparator("events", "sequence", rule="ordered")
        self.assertEqual(compare({"events": ["a", "b"]}, {"events": ["a", "b"]}, [spec]), [])
        self.assertEqual(len(compare({"events": ["a", "b"]}, {"events": ["b", "a"]}, [spec])), 1)

    def test_multiset(self):
        spec = comparator("events", "sequence", rule="multiset")
        self.assertEqual(compare({"events": ["a", "b"]}, {"events": ["b", "a"]}, [spec]), [])
        self.assertEqual(len(compare({"events": ["a", "a"]}, {"events": ["a", "b"]}, [spec])), 1)


class ValidationTest(unittest.TestCase):
    def test_missing_path_raises(self):
        with self.assertRaises(ComparatorError):
            compare({"a": 1}, {"b": 1}, [comparator("a", "exact")])
        with self.assertRaises(ComparatorError):
            resolve({"a": 1}, "a.b")

    def test_unknown_mode(self):
        with self.assertRaises(ComparatorError):
            validate_comparator(comparator("a", "fuzzy"))

    def test_exact_must_not_have_a_rule(self):
        with self.assertRaises(ComparatorError):
            validate_comparator(comparator("a", "exact", rule="x"))

    def test_normalized_needs_a_known_rule(self):
        with self.assertRaises(ComparatorError):
            validate_comparator(comparator("a", "normalized"))
        with self.assertRaises(ComparatorError):
            validate_comparator(comparator("a", "normalized", rule="nope"))

    def test_clock_needs_reason_and_owner(self):
        with self.assertRaises(ComparatorError):
            validate_comparator(comparator("a", "normalized", rule="mask-timestamp", clock=True))
        validate_comparator(comparator(
            "a", "normalized", rule="mask-timestamp", clock=True, reason="r", owner="o",
        ))

    def test_distributional_needs_a_numeric_gate(self):
        with self.assertRaises(ComparatorError):
            validate_comparator(comparator("a", "distributional", rule="p99<200"))

    def test_sequence_needs_a_known_rule(self):
        with self.assertRaises(ComparatorError):
            validate_comparator(comparator("a", "sequence", rule="idempotent"))


class LiveSpecdBoundaryTest(unittest.TestCase):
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

    def test_every_comparator_validates(self):
        for spec in self.boundary["comparators"]:
            validate_comparator(spec)

    def test_each_expected_outbound_matches_itself(self):
        for trace in self.traces:
            self.assertEqual(
                compare(trace.outbound, trace.outbound, self.boundary["comparators"]), [],
                trace.id,
            )

    def test_index_timestamp_is_masked(self):
        trace = next(t for t in self.traces if t.id == "TR-0017")
        actual = dict(trace.outbound)
        actual["stdout"] = actual["stdout"].replace("2026-12-04T00:11:21+00:00", "2027-01-01T00:00:00+00:00")
        self.assertEqual(compare(trace.outbound, actual, self.boundary["comparators"]), [])

    def test_index_other_fields_are_exact(self):
        trace = next(t for t in self.traces if t.id == "TR-0017")
        actual = dict(trace.outbound)
        actual["stdout"] = actual["stdout"].replace('"spec_count": 1', '"spec_count": 2')
        diffs = compare(trace.outbound, actual, self.boundary["comparators"])
        self.assertEqual(len(diffs), 1)
        self.assertEqual(diffs[0].path, "stdout")


if __name__ == "__main__":
    unittest.main()
