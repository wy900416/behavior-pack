import json
import tempfile
import unittest
from pathlib import Path

from engine.check import evaluate_check
from engine.compare import compare
from engine.corpus import CorpusError, load_corpus
from engine.reconcile import reconcile
from engine.runner import RunnerError, run_cli
from engine.validate import validate_boundary

SQLITE_APP = """\
import pathlib, sqlite3, sys

db_path = pathlib.Path("app.db")
cmd = sys.argv[1]
conn = sqlite3.connect(db_path)
conn.execute("CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT)")
if cmd == "add":
    conn.execute("INSERT INTO items (id, name) VALUES (?, ?)", (int(sys.argv[2]), sys.argv[3]))
    conn.commit()
    print("added")
elif cmd == "tamper":
    pathlib.Path(sys.argv[2]).write_text("tampered\\n", encoding="utf-8")
    print("tampered")
conn.close()
"""

FS_APP = """\
import pathlib, sys

base = pathlib.Path("data")
base.mkdir(parents=True, exist_ok=True)
cmd = sys.argv[1]
if cmd == "write":
    (base / sys.argv[2]).write_text(sys.argv[3], encoding="utf-8")
    print("wrote")
elif cmd == "write-bin":
    (base / sys.argv[2]).write_bytes(b"\\xff\\xfe")
    print("wrote-bin")
"""


def _sqlite_boundary():
    return {
        "system": "orders",
        "owner": "tester",
        "version": 1,
        "declared_at": "2026-12-23",
        "faces": {
            "upstream": [{"protocol": "cli", "operations": ["add"], "auth": "none"}],
            "user": [{"surface": "terminal", "observables": ["stdout", "exit_code"]}],
            "downstream": [],
        },
        "outcomes": {"success": "exit 0"},
        "exclude": [],
        "state": {
            "ro": {"mode": "read-only", "paths": "per trace"},
            "orders_db": {"mode": "inside", "kind": "sqlite", "target": "app.db"},
        },
        "env": {"clock": "fixed"},
        "comparators": [
            {"path": "exit_code", "mode": "exact"},
            {"path": "stdout", "mode": "exact"},
            {"path": "state.orders_db.items", "mode": "exact"},
        ],
        "unknowns": [],
    }


def _sqlite_pack():
    return {
        "pack": "orders/cli",
        "version": 1,
        "boundary": "orders@1",
        "owner": "tester",
        "updated_at": "2026-12-23",
        "behaviors": [{
            "id": "BEH-ORD-001",
            "title": "add item",
            "given": "seed db",
            "when": "add",
            "then": "row persisted",
            "examples": ["TR-1", "TR-2"],
            "invariants": [],
            "comparators": ["exit_code", "stdout", "state.orders_db.items"],
            "since": 1,
        }],
    }


def _fs_boundary():
    return {
        "system": "files",
        "owner": "tester",
        "version": 1,
        "declared_at": "2026-12-23",
        "faces": {
            "upstream": [{"protocol": "cli", "operations": ["write"], "auth": "none"}],
            "user": [{"surface": "terminal", "observables": ["stdout", "exit_code"]}],
            "downstream": [],
        },
        "outcomes": {"success": "exit 0"},
        "exclude": [],
        "state": {
            "files": {"mode": "inside", "kind": "fs", "target": "data"},
        },
        "env": {"clock": "fixed"},
        "comparators": [
            {"path": "exit_code", "mode": "exact"},
            {"path": "state.files", "mode": "exact"},
        ],
        "unknowns": [],
    }


def _fs_pack():
    return {
        "pack": "files/cli",
        "version": 1,
        "boundary": "files@1",
        "owner": "tester",
        "updated_at": "2026-12-23",
        "behaviors": [{
            "id": "BEH-FS-001",
            "title": "write file",
            "given": "fs dir",
            "when": "write",
            "then": "file stored",
            "examples": ["TR-1", "TR-2", "TR-3"],
            "invariants": [],
            "comparators": ["exit_code", "state.files"],
            "since": 1,
        }],
    }


class StatefulRunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "fixtures").mkdir(parents=True)
        (self.root / "fixtures/seed.sql").write_text(
            "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);\n"
            "INSERT INTO items (id, name) VALUES (1, 'seed');\n",
            encoding="utf-8",
        )
        (self.root / "fixtures/ro.txt").write_text("immutable\n", encoding="utf-8")
        (self.root / "fixtures/fs_seed").mkdir()
        (self.root / "fixtures/fs_seed/init.txt").write_text("hello", encoding="utf-8")
        self.sqlite_app = self.root / "sqlite_app.py"
        self.sqlite_app.write_text(SQLITE_APP, encoding="utf-8")
        self.fs_app = self.root / "fs_app.py"
        self.fs_app.write_text(FS_APP, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _write_corpus(self, rows, name="corpus.jsonl"):
        path = self.root / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def test_validate_inside_kind_and_target(self):
        self.assertEqual(validate_boundary(_sqlite_boundary()), [])
        bad = _sqlite_boundary()
        bad["state"]["orders_db"] = {"mode": "inside", "kind": "postgres", "target": "app.db"}
        errors = validate_boundary(bad)
        self.assertTrue(any("kind" in err for err in errors), errors)
        bad["state"]["orders_db"] = {"mode": "inside", "kind": "sqlite", "target": "../escape.db"}
        errors = validate_boundary(bad)
        self.assertTrue(any("target" in err for err in errors), errors)

    def test_sqlite_traces_are_isolated_and_mixed_with_read_only(self):
        boundary = _sqlite_boundary()
        pack = _sqlite_pack()
        corpus = self._write_corpus([
            {
                "id": "TR-1",
                "behavior": "BEH-ORD-001",
                "boundary": "orders@1",
                "outcome": "success",
                "inbound": {"argv": ["add", "2", "alpha"]},
                "state": {"paths": ["fixtures/ro.txt"], "orders_db": "fixtures/seed.sql"},
                "env": {"clock": "fixed"},
                "outbound": {
                    "exit_code": 0,
                    "stdout": "added\n",
                    "state": {"orders_db": {"items": [{"id": 1, "name": "seed"}, {"id": 2, "name": "alpha"}]}},
                },
                "source": "hand",
            },
            {
                "id": "TR-2",
                "behavior": "BEH-ORD-001",
                "boundary": "orders@1",
                "outcome": "success",
                "inbound": {"argv": ["add", "3", "beta"]},
                "state": {"orders_db": "empty"},
                "env": {"clock": "fixed"},
                "outbound": {
                    "exit_code": 0,
                    "stdout": "added\n",
                    "state": {"orders_db": {"items": [{"id": 3, "name": "beta"}]}},
                },
                "source": "hand",
            },
        ])
        traces = load_corpus(corpus, boundary=boundary, pack=pack, check_paths=True, root=self.root)
        self.assertTrue(reconcile(boundary, pack, traces).ok())
        outcome = evaluate_check(boundary, pack, corpus, source=self.sqlite_app, root=self.root)
        self.assertEqual(outcome.report.exit_code, 0)
        self.assertEqual(outcome.report.summary()["clean"], 2)

    def test_sqlite_post_run_mismatch_classifies_regression_and_declared_change(self):
        boundary = _sqlite_boundary()
        pack = _sqlite_pack()
        corpus = self._write_corpus([
            {
                "id": "TR-1",
                "behavior": "BEH-ORD-001",
                "boundary": "orders@1",
                "outcome": "success",
                "inbound": {"argv": ["add", "2", "actual"]},
                "state": {"orders_db": "fixtures/seed.sql"},
                "env": {"clock": "fixed"},
                "outbound": {
                    "exit_code": 0,
                    "stdout": "added\n",
                    "state": {"orders_db": {"items": [{"id": 1, "name": "seed"}, {"id": 2, "name": "expected"}]}},
                },
                "source": "hand",
            },
            {
                "id": "TR-2",
                "behavior": "BEH-ORD-001",
                "boundary": "orders@1",
                "outcome": "success",
                "inbound": {"argv": ["add", "3", "beta"]},
                "state": {"orders_db": "empty"},
                "env": {"clock": "fixed"},
                "outbound": {
                    "exit_code": 0,
                    "stdout": "added\n",
                    "state": {"orders_db": {"items": [{"id": 3, "name": "beta"}]}},
                },
                "source": "hand",
            },
        ])
        reg = evaluate_check(boundary, pack, corpus, source=self.sqlite_app, root=self.root)
        self.assertEqual(reg.report.exit_code, 1)
        self.assertEqual(reg.report.summary()["regression"], 1)

        change = self.root / "CHG-1.yaml"
        change.write_text(
            "change: CHG-1\n"
            "pack: orders/cli@1\n"
            "boundary: orders@1\n"
            "behaviors: [BEH-ORD-001]\n"
            "reason: update item name\n"
            "owner: tester\n"
            "status: accepted\n"
            "declared_at: 2026-12-23\n",
            encoding="utf-8",
        )
        declared = evaluate_check(
            boundary, pack, corpus, source=self.sqlite_app, root=self.root, change_path=change,
        )
        self.assertEqual(declared.report.exit_code, 0)
        self.assertEqual(declared.report.summary()["declared change"], 1)

    def test_read_only_tamper_alongside_inside_store_raises_runner_error(self):
        boundary = _sqlite_boundary()
        pack = _sqlite_pack()
        corpus = self._write_corpus([
            {
                "id": "TR-1",
                "behavior": "BEH-ORD-001",
                "boundary": "orders@1",
                "outcome": "success",
                "inbound": {"argv": ["tamper", "fixtures/ro.txt"]},
                "state": {"paths": ["fixtures/ro.txt"], "orders_db": "fixtures/seed.sql"},
                "env": {"clock": "fixed"},
                "outbound": {"exit_code": 0, "stdout": "tampered\n", "state": {"orders_db": {"items": []}}},
                "source": "hand",
            },
            {
                "id": "TR-2",
                "behavior": "BEH-ORD-001",
                "boundary": "orders@1",
                "outcome": "success",
                "inbound": {"argv": ["add", "2", "ok"]},
                "state": {"orders_db": "empty"},
                "env": {"clock": "fixed"},
                "outbound": {"exit_code": 0, "stdout": "added\n", "state": {"orders_db": {"items": []}}},
                "source": "hand",
            },
        ])
        traces = load_corpus(corpus, boundary=boundary, pack=pack, check_paths=True, root=self.root)
        with self.assertRaises(RunnerError) as ctx:
            run_cli(self.sqlite_app, traces, self.root, boundary=boundary)
        self.assertIn("read-only state changed", str(ctx.exception))
        # Original fixture outside trace workspace must remain untouched.
        self.assertEqual((self.root / "fixtures/ro.txt").read_text(encoding="utf-8"), "immutable\n")

    def test_fs_isolation_binary_hash_and_dotted_comparator_paths(self):
        import hashlib

        boundary = _fs_boundary()
        pack = _fs_pack()
        expected_hash = "sha256:" + hashlib.sha256(b"\xff\xfe").hexdigest()
        corpus = self._write_corpus([
            {
                "id": "TR-1",
                "behavior": "BEH-FS-001",
                "boundary": "files@1",
                "outcome": "success",
                "inbound": {"argv": ["write", "out.txt", "first"]},
                "state": {"files": "fixtures/fs_seed"},
                "env": {"clock": "fixed"},
                "outbound": {
                    "exit_code": 0,
                    "state": {"files": {"init.txt": "hello", "out.txt": "first"}},
                },
                "source": "hand",
            },
            {
                "id": "TR-2",
                "behavior": "BEH-FS-001",
                "boundary": "files@1",
                "outcome": "success",
                "inbound": {"argv": ["write", "second.txt", "clean"]},
                "state": {"files": "fixtures/fs_seed"},
                "env": {"clock": "fixed"},
                "outbound": {
                    "exit_code": 0,
                    "state": {"files": {"init.txt": "hello", "second.txt": "clean"}},
                },
                "source": "hand",
            },
            {
                "id": "TR-3",
                "behavior": "BEH-FS-001",
                "boundary": "files@1",
                "outcome": "success",
                "inbound": {"argv": ["write-bin", "blob.bin"]},
                "state": {"files": "empty"},
                "env": {"clock": "fixed"},
                "outbound": {
                    "exit_code": 0,
                    "state": {"files": {"blob.bin": expected_hash}},
                },
                "source": "hand",
            },
        ])
        outcome = evaluate_check(boundary, pack, corpus, source=self.fs_app, root=self.root)
        self.assertEqual(outcome.report.exit_code, 0)
        self.assertEqual(outcome.report.summary()["clean"], 3)

        diffs = compare(
            {"state": {"files": {"out.txt": "first"}, "orders_db": {"orders": [{"id": 1}]}}},
            {"state": {"files": {"out.txt": "first"}, "orders_db": {"orders": [{"id": 1}]}}},
            [
                {"path": "state.files.out.txt", "mode": "exact"},
                {"path": "state.orders_db.orders", "mode": "exact"},
            ],
        )
        self.assertEqual(diffs, [])

    def test_missing_inside_fixture_rejected_by_check_paths(self):
        boundary = _sqlite_boundary()
        pack = _sqlite_pack()
        corpus = self._write_corpus([
            {
                "id": "TR-1",
                "behavior": "BEH-ORD-001",
                "boundary": "orders@1",
                "outcome": "success",
                "inbound": {"argv": ["add", "2", "x"]},
                "state": {"orders_db": "fixtures/missing.sql"},
                "env": {"clock": "fixed"},
                "outbound": {"exit_code": 0, "stdout": "added\n", "state": {"orders_db": {"items": []}}},
                "source": "hand",
            },
            {
                "id": "TR-2",
                "behavior": "BEH-ORD-001",
                "boundary": "orders@1",
                "outcome": "success",
                "inbound": {"argv": ["add", "3", "y"]},
                "state": {"orders_db": "empty"},
                "env": {"clock": "fixed"},
                "outbound": {"exit_code": 0, "stdout": "added\n", "state": {"orders_db": {"items": []}}},
                "source": "hand",
            },
        ])
        with self.assertRaises(CorpusError) as ctx:
            load_corpus(corpus, boundary=boundary, pack=pack, check_paths=True, root=self.root)
        self.assertIn("missing fixture", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
