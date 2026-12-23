import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine.frozen import generate, load_suite
from engine.frozen.runner import main as frozen_main

APP = """\
import pathlib, sqlite3, sys

conn = sqlite3.connect("app.db")
conn.execute("CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT)")
conn.execute("INSERT INTO items (id, name) VALUES (?, ?)", (int(sys.argv[1]), sys.argv[2]))
conn.commit()
conn.close()
out = pathlib.Path("data")
out.mkdir(parents=True, exist_ok=True)
(out / "last.txt").write_text(sys.argv[2], encoding="utf-8")
print("ok")
"""

MUTANT_APP = APP.replace('(out / "last.txt").write_text(sys.argv[2]', '(out / "last.txt").write_text("wrong"')


class StatefulFreezeTest(unittest.TestCase):
    def test_frozen_stateful_suite_runs_self_contained_outside_repo(self):
        with tempfile.TemporaryDirectory() as src_tmp, tempfile.TemporaryDirectory() as run_tmp:
            project = Path(src_tmp)
            (project / "fixtures/fs_init").mkdir(parents=True)
            (project / "fixtures/seed.sql").write_text(
                "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);\n"
                "INSERT INTO items (id, name) VALUES (1, 'seed');\n",
                encoding="utf-8",
            )
            (project / "fixtures/fs_init/note.txt").write_text("init", encoding="utf-8")
            boundary = {
                "system": "stateful",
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
                    "db": {"mode": "inside", "kind": "sqlite", "target": "app.db"},
                    "files": {"mode": "inside", "kind": "fs", "target": "data"},
                },
                "env": {"clock": "fixed"},
                "comparators": [
                    {"path": "exit_code", "mode": "exact"},
                    {"path": "state.db.items", "mode": "exact"},
                    {"path": "state.files", "mode": "exact"},
                ],
                "unknowns": [],
            }
            pack = {
                "pack": "stateful/cli",
                "version": 1,
                "boundary": "stateful@1",
                "owner": "tester",
                "updated_at": "2026-12-23",
                "behaviors": [{
                    "id": "BEH-ST-001",
                    "title": "persist sqlite and fs",
                    "given": "seed fixtures",
                    "when": "add id name",
                    "then": "both sqlite and fs updated",
                    "examples": ["TR-1"],
                    "invariants": [],
                    "comparators": ["exit_code", "state.db.items", "state.files"],
                    "since": 1,
                }],
            }
            corpus = project / "corpus.jsonl"
            corpus.write_text(
                json.dumps({
                    "id": "TR-1",
                    "behavior": "BEH-ST-001",
                    "boundary": "stateful@1",
                    "outcome": "success",
                    "inbound": {"argv": ["2", "widget"]},
                    "state": {"db": "fixtures/seed.sql", "files": "fixtures/fs_init"},
                    "env": {"clock": "fixed"},
                    "outbound": {
                        "exit_code": 0,
                        "state": {
                            "db": {"items": [{"id": 1, "name": "seed"}, {"id": 2, "name": "widget"}]},
                            "files": {"last.txt": "widget", "note.txt": "init"},
                        },
                    },
                    "source": "hand",
                }) + "\n",
                encoding="utf-8",
            )
            suite_src = project / "suite"
            manifest = generate(boundary, pack, corpus, suite_src, root=project)
            self.assertIn("fixtures/seed.sql", manifest["requires"])
            self.assertIn("fixtures/fs_init/note.txt", manifest["requires"])

            # Copy suite and implementations into a completely isolated temp directory.
            isolated = Path(run_tmp)
            copied_suite = isolated / "stateful.cli@1"
            shutil.copytree(suite_src, copied_suite)
            load_suite(copied_suite)
            clean_impl = isolated / "app.py"
            clean_impl.write_text(APP, encoding="utf-8")
            mutant_impl = isolated / "mutant.py"
            mutant_impl.write_text(MUTANT_APP, encoding="utf-8")

            with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                code = frozen_main([str(copied_suite), "--source", str(clean_impl)])
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn("1/1 case(s) pass", out.getvalue())

            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                code = frozen_main([str(copied_suite), "--source", str(mutant_impl)])
            self.assertEqual(code, 1)
            self.assertIn("FAIL TR-1", err.getvalue())


if __name__ == "__main__":
    unittest.main()
