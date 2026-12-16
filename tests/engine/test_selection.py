import unittest

from engine.corpus import Trace
from engine.selection import SelectionError, select_traces


def trace(trace_id, behavior):
    return Trace(
        id=trace_id,
        behavior=behavior,
        boundary="demo@1",
        outcome="success",
        inbound={"argv": ["run", trace_id]},
        state={"paths": []},
        env={"clock": "fixed"},
        outbound={"exit_code": 0, "stdout": "", "stderr": ""},
        source="hand",
    )


class SelectionTest(unittest.TestCase):
    def setUp(self):
        self.traces = [
            trace("TR-1", "BEH-1"),
            trace("TR-2", "BEH-1"),
            trace("TR-3", "BEH-2"),
        ]

    def test_no_filter_returns_all_traces_in_order(self):
        selected = select_traces(self.traces)
        self.assertEqual([item.id for item in selected], ["TR-1", "TR-2", "TR-3"])

    def test_trace_and_behavior_filters_are_ored_then_anded(self):
        by_trace = select_traces(self.traces, trace_ids=["TR-3", "TR-1"])
        self.assertEqual([item.id for item in by_trace], ["TR-1", "TR-3"])

        by_behavior = select_traces(self.traces, behaviors=["BEH-1"])
        self.assertEqual([item.id for item in by_behavior], ["TR-1", "TR-2"])

        both = select_traces(
            self.traces,
            trace_ids=["TR-2", "TR-3"],
            behaviors=["BEH-1"],
        )
        self.assertEqual([item.id for item in both], ["TR-2"])

    def test_limit_takes_the_first_matches(self):
        selected = select_traces(self.traces, behaviors=["BEH-1", "BEH-2"], limit=2)
        self.assertEqual([item.id for item in selected], ["TR-1", "TR-2"])

    def test_unknown_ids_are_errors(self):
        with self.assertRaisesRegex(SelectionError, "unknown trace"):
            select_traces(self.traces, trace_ids=["TR-9"])
        with self.assertRaisesRegex(SelectionError, "unknown behavior"):
            select_traces(self.traces, behaviors=["BEH-9"])

    def test_limit_must_be_positive(self):
        for value in (0, -1):
            with self.subTest(value=value):
                with self.assertRaisesRegex(SelectionError, "positive integer"):
                    select_traces(self.traces, limit=value)

    def test_empty_intersection_is_an_error(self):
        with self.assertRaisesRegex(SelectionError, "matched no traces"):
            select_traces(
                self.traces,
                trace_ids=["TR-1"],
                behaviors=["BEH-2"],
            )


if __name__ == "__main__":
    unittest.main()
