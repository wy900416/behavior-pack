import json
import tempfile
import unittest
from pathlib import Path

from engine.corpus import CorpusError, boundary_id, load_corpus


def make_boundary(**over):
    boundary = {
        "system": "demo",
        "owner": "demo-team",
        "version": 1,
        "declared_at": "2026-12-04",
        "faces": {
            "upstream": [{"protocol": "cli", "operations": ["run"], "auth": "none"}],
            "user": [{"surface": "terminal", "observables": ["stdout"]}],
            "downstream": [],
        },
        "outcomes": {"success": "exit 0"},
        "exclude": [],
        "state": {"tree": {"mode": "read-only", "paths": "per trace"}},
        "env": {"clock": "fixed"},
        "comparators": [{"path": "stdout", "mode": "exact"}],
        "unknowns": [],
    }
    boundary.update(over)
    return boundary


def make_pack(**over):
    pack = {
        "pack": "demo/cli",
        "version": 1,
        "boundary": "demo@1",
        "owner": "demo-team",
        "updated_at": "2026-12-04",
        "behaviors": [{
            "id": "BEH-DEMO-001",
            "title": "run",
            "given": "a fixture",
            "when": "run",
            "then": "stdout is ok",
            "examples": ["TR-1"],
            "invariants": [],
            "comparators": ["stdout"],
            "since": 1,
        }],
    }
    pack.update(over)
    return pack


def make_trace(**over):
    trace = {
        "id": "TR-1",
        "behavior": "BEH-DEMO-001",
        "boundary": "demo@1",
        "outcome": "success",
        "inbound": {"argv": ["run"]},
        "downstream": [],
        "state": {"paths": ["fixtures/a"]},
        "env": {"clock": "fixed"},
        "outbound": {"exit": 0, "stdout": "ok\n", "stderr": ""},
        "effects": [],
        "source": "hand",
        "sanitized": True,
        "captured_at": "2026-12-04T00:00:00Z",
    }
    trace.update(over)
    return trace


class CorpusLoaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "fixtures" / "a").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, traces):
        path = self.root / "corpus.jsonl"
        path.write_text("".join(json.dumps(t) + "\n" for t in traces), encoding="utf-8")
        return path

    def load(self, traces=None, boundary=None, pack=None, **kwargs):
        path = self.write([make_trace()] if traces is None else traces)
        return load_corpus(
            path,
            boundary=make_boundary() if boundary is None else boundary,
            pack=make_pack() if pack is None else pack,
            **kwargs,
        )

    def test_loads_a_valid_trace(self):
        traces = self.load(check_paths=True, root=self.root)
        self.assertEqual(len(traces), 1)
        self.assertEqual(traces[0].id, "TR-1")
        self.assertEqual(traces[0].state_paths, ("fixtures/a",))
        self.assertEqual(boundary_id(make_boundary()), "demo@1")

    def test_missing_state_is_rejected(self):
        trace = make_trace()
        del trace["state"]
        with self.assertRaises(CorpusError) as ctx:
            self.load([trace])
        self.assertIn("state", str(ctx.exception))

    def test_missing_env_is_rejected(self):
        trace = make_trace()
        del trace["env"]
        with self.assertRaises(CorpusError) as ctx:
            self.load([trace])
        self.assertIn("env", str(ctx.exception))

    def test_env_without_clock_is_rejected(self):
        with self.assertRaises(CorpusError) as ctx:
            self.load([make_trace(env={"locale": "C"})])
        self.assertIn("clock", str(ctx.exception))

    def test_prod_trace_must_be_sanitized(self):
        with self.assertRaises(CorpusError) as ctx:
            self.load([make_trace(source="prod", sanitized=False)])
        self.assertIn("sanitized", str(ctx.exception))

    def test_unknown_outcome_is_rejected(self):
        with self.assertRaises(CorpusError) as ctx:
            self.load([make_trace(outcome="mystery")])
        self.assertIn("outcome", str(ctx.exception))

    def test_unknown_behavior_is_rejected(self):
        with self.assertRaises(CorpusError) as ctx:
            self.load([make_trace(behavior="BEH-NOPE-001")])
        self.assertIn("not in the pack", str(ctx.exception))

    def test_duplicate_trace_id_is_rejected(self):
        with self.assertRaises(CorpusError) as ctx:
            self.load([make_trace(), make_trace()])
        self.assertIn("duplicate trace id", str(ctx.exception))

    def test_uncovered_outcome_is_rejected(self):
        boundary = make_boundary(outcomes={"success": "exit 0", "blocked": "exit 1"})
        with self.assertRaises(CorpusError) as ctx:
            self.load([make_trace()], boundary=boundary)
        self.assertIn("'blocked'", str(ctx.exception))

    def test_boundary_mismatch_is_rejected(self):
        with self.assertRaises(CorpusError) as ctx:
            self.load([make_trace(boundary="demo@2")])
        self.assertIn("does not match", str(ctx.exception))

    def test_non_empty_unknowns_block_the_load(self):
        boundary = make_boundary(unknowns=["who owns the cache?"])
        with self.assertRaises(CorpusError) as ctx:
            self.load(boundary=boundary)
        self.assertIn("unknowns", str(ctx.exception))

    def test_missing_example_is_rejected(self):
        pack = make_pack()
        pack["behaviors"][0]["examples"] = ["TR-9"]
        with self.assertRaises(CorpusError) as ctx:
            self.load(pack=pack)
        self.assertIn("TR-9", str(ctx.exception))

    def test_missing_read_only_path_is_rejected(self):
        self.load(check_paths=True, root=self.root)
        (self.root / "fixtures" / "a").rmdir()
        with self.assertRaises(CorpusError) as ctx:
            self.load(check_paths=True, root=self.root)
        self.assertIn("missing fixture", str(ctx.exception))

    def test_paths_need_a_read_only_store(self):
        boundary = make_boundary(state={"db": {"mode": "inside"}})
        with self.assertRaises(CorpusError) as ctx:
            self.load(boundary=boundary)
        self.assertIn("read-only", str(ctx.exception))

    def test_store_shaped_state_is_accepted(self):
        boundary = make_boundary(state={"db": {"mode": "inside", "snapshot": "dump"}})
        trace = make_trace(state={"db": "snapshots/empty"})
        traces = self.load([trace], boundary=boundary)
        self.assertEqual(traces[0].state, {"db": "snapshots/empty"})
        self.assertEqual(traces[0].state_paths, ())

    def test_live_specd_corpus_loads(self):
        import yaml

        repo = Path(__file__).resolve().parents[2]
        boundary = yaml.safe_load((repo / "specs/systems/specd.boundary.yaml").read_text())
        pack = yaml.safe_load((repo / "specs/002-specd-seam/behaviors.yaml").read_text())
        traces = load_corpus(
            repo / "specs/002-specd-seam/corpus.jsonl",
            boundary=boundary,
            pack=pack,
            check_paths=True,
            root=repo,
        )
        self.assertEqual(len(traces), 25)
        self.assertEqual({t.outcome for t in traces}, {"success", "blocked", "usage-error"})
        self.assertEqual(len({t.id for t in traces}), 25)


if __name__ == "__main__":
    unittest.main()
