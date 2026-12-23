import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from engine.corpus import Trace, load_corpus
from engine.frozen.runner import main as frozen_main
from engine.http_runner import is_http_boundary, run_http
from engine.reconcile import reconcile, scan_http_routes
from engine.runner import RunnerError
from tests.sdd.helpers import project, write

SERVICE_SOURCE = """\
import json
import os
import sqlite3
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

ROUTES = [
    "GET /health",
    "POST /tasks",
    "GET /tasks",
    "POST /tasks/{id}/complete",
]

DB = "tasks.db"

def db():
    conn = sqlite3.connect(DB)
    conn.execute("CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, title TEXT, done INTEGER)")
    return conn

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, status, payload):
        raw = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"ok": True})
        elif self.path == "/tasks":
            conn = db()
            rows = [{"id": r[0], "title": r[1], "done": r[2]} for r in conn.execute("SELECT id, title, done FROM tasks ORDER BY id")]
            conn.close()
            self._send(200, {"tasks": rows})
        elif self.path == "/hang":
            time.sleep(5.0)
        elif self.path == "/boom":
            self._send(500, {"error": "boom"})
        else:
            self._send(404, {"error": "not_found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        if self.path == "/tasks":
            conn = db()
            cur = conn.execute("INSERT INTO tasks (title, done) VALUES (?, 0)", (body["title"],))
            conn.commit()
            tid = cur.lastrowid
            conn.close()
            self._send(201, {"id": tid, "title": body["title"], "done": 0})
        elif self.path.startswith("/tasks/") and self.path.endswith("/complete"):
            tid = int(self.path.split("/")[2])
            conn = db()
            conn.execute("UPDATE tasks SET done = 1 WHERE id = ?", (tid,))
            conn.commit()
            conn.close()
            base = os.environ["WEBHOOK_BASE_URL"]
            req = urllib.request.Request(
                base + "/notify",
                data=json.dumps({"id": tid, "done": True}, sort_keys=True).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                resp.read()
            self._send(200, {"id": tid, "done": 1})
        else:
            self._send(404, {"error": "not_found"})

def main():
    port = None
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    else:
        port = int(os.environ["PORT"])
    server = HTTPServer(("127.0.0.1", port), Handler)
    server.serve_forever()

if __name__ == "__main__":
    main()
"""

BOUNDARY_YAML = """\
system: mini
owner: tester
version: 1
declared_at: 2026-12-23
faces:
  upstream:
    - protocol: http
      operations:
        - "POST /tasks"
        - "GET /tasks"
        - "POST /tasks/{id}/complete"
      auth: none
  user:
    - surface: http
      observables: [response]
  downstream:
    - name: webhook
      kind: http
      base_url_env: WEBHOOK_BASE_URL
outcomes:
  created: "HTTP 201"
  ok: "HTTP 200"
exclude:
  - what: "GET /health"
    why: "internal readiness probe"
    risk_owner: tester
state:
  tasks_db:
    mode: inside
    kind: sqlite
    target: tasks.db
env:
  clock: fixed
comparators:
  - path: response.status
    mode: exact
  - path: response.body
    mode: exact
  - path: state.tasks_db.tasks
    mode: exact
  - path: downstream
    mode: exact
unknowns: []
"""

BEHAVIORS_YAML = """\
pack: mini/http
version: 1
boundary: mini@1
owner: tester
updated_at: 2026-12-23
behaviors:
  - id: BEH-MINI-001
    requirements: [FR-001]
    title: create and read task
    given: empty tasks db
    when: POST /tasks then GET /tasks
    then: task persisted and returned
    examples: [TR-0001]
    invariants: []
    comparators: [response.status, response.body, state.tasks_db.tasks, downstream]
    since: 1
  - id: BEH-MINI-002
    requirements: [FR-001]
    title: complete task and notify webhook
    given: seeded task 1
    when: POST /tasks/1/complete
    then: sqlite updated and webhook called
    examples: [TR-0002]
    invariants: []
    comparators: [response.status, response.body, state.tasks_db.tasks, downstream]
    since: 1
"""


def _corpus_lines() -> str:
    rows = [
        {
            "id": "TR-0001",
            "behavior": "BEH-MINI-001",
            "boundary": "mini@1",
            "outcome": "created",
            "inbound": {
                "requests": [
                    {"method": "POST", "path": "/tasks", "body": {"title": "alpha"}},
                    {"method": "GET", "path": "/tasks"},
                ],
            },
            "state": {"tasks_db": "empty"},
            "env": {"clock": "fixed"},
            "downstream": [],
            "outbound": {
                "response": {"status": 200, "body": '{"tasks": [{"done": 0, "id": 1, "title": "alpha"}]}'},
                "state": {"tasks_db": {"tasks": [{"id": 1, "title": "alpha", "done": 0}]}},
                "downstream": [],
            },
            "source": "hand",
        },
        {
            "id": "TR-0002",
            "behavior": "BEH-MINI-002",
            "boundary": "mini@1",
            "outcome": "ok",
            "inbound": {"method": "POST", "path": "/tasks/1/complete"},
            "state": {"tasks_db": "corpus/fixtures/seed.sql"},
            "env": {"clock": "fixed"},
            "downstream": [{
                "service": "webhook",
                "match": {"method": "POST", "path": "/notify"},
                "respond": {"status": 200, "body": '{"ok":true}'},
            }],
            "outbound": {
                "response": {"status": 200, "body": '{"done": 1, "id": 1}'},
                "state": {"tasks_db": {"tasks": [{"id": 1, "title": "seed", "done": 1}]}},
                "downstream": [{
                    "service": "webhook",
                    "method": "POST",
                    "path": "/notify",
                    "body": '{"done": true, "id": 1}',
                }],
            },
            "source": "hand",
        },
    ]
    return "".join(json.dumps(row) + "\n" for row in rows)


def run_bp(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp_main(list(argv))
    return code, out.getvalue(), err.getvalue()


class HttpRunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.feature_dir = project(self.root, status="implemented")
        write(self.root / "specs/systems/mini.boundary.yaml", BOUNDARY_YAML)
        write(self.feature_dir / "behaviors.yaml", BEHAVIORS_YAML)
        write(self.feature_dir / "corpus.jsonl", _corpus_lines())
        write(
            self.root / "corpus/fixtures/seed.sql",
            "CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT, done INTEGER);\n"
            "INSERT INTO tasks (id, title, done) VALUES (1, 'seed', 0);\n",
        )
        write(self.root / "legacy/mini.py", SERVICE_SOURCE)
        write(
            self.feature_dir / "runner.yaml",
            "source: legacy/mini.py\n"
            "root: .\n"
            "protocol: http\n"
            'serve_args: ["--port", "{port}"]\n'
            "health_path: /health\n"
            "startup_timeout: 5\n",
        )
        write(
            self.root / "mutations/mini.yaml",
            "- id: done-flag\n"
            "  file: legacy/mini.py\n"
            '  find: "SET done = 1"\n'
            '  replace: "SET done = 0"\n',
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_end_to_end_check_reconcile_freeze_diff_and_mutation(self):
        code, out, err = run_bp("check", "--root", str(self.root), "--feature", "001-demo")
        self.assertEqual(code, 0, err + out)
        self.assertEqual(json.loads(out)["summary"]["clean"], 2)

        code, out, err = run_bp("reconcile", "--root", str(self.root), "--feature", "001-demo")
        self.assertEqual(code, 0, err + out)
        self.assertIn("0 error(s)", out)

        # Freeze and run the frozen suite offline.
        code, out, err = run_bp("freeze", "--root", str(self.root), "--feature", "001-demo")
        self.assertEqual(code, 0, err)
        suite_dir = self.root / "tests/frozen/mini.http@1"
        with redirect_stdout(io.StringIO()) as f_out, redirect_stderr(io.StringIO()) as f_err:
            code = frozen_main([
                str(suite_dir),
                "--source", str(self.root / "legacy/mini.py"),
                "--runner-config-json", json.dumps({
                    "protocol": "http",
                    "serve_args": ["--port", "{port}"],
                    "health_path": "/health",
                }),
            ])
        self.assertEqual(code, 0, f_err.getvalue())
        self.assertIn("2/2 case(s) pass", f_out.getvalue())

        # Diff identical vs divergent HTTP implementation.
        mutant = self.root / "legacy/mini_bad.py"
        mutant.write_text(SERVICE_SOURCE.replace("SET done = 1", "SET done = 0"), encoding="utf-8")
        code, out, err = run_bp(
            "diff", "--root", str(self.root), "--feature", "001-demo",
            "--impl", "good=legacy/mini.py",
            "--impl", "bad=legacy/mini_bad.py",
        )
        self.assertEqual(code, 1, err)
        self.assertEqual(json.loads(out)["divergent_behaviors"], ["BEH-MINI-002"])

        # Mutation metrics kill HTTP mutant.
        code, out, err = run_bp(
            "metrics", "--root", str(self.root), "--feature", "001-demo",
            "--mutants", "mutations/mini.yaml",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["mutation_score"], 1.0)

    def test_port_env_tcp_readiness_and_crash_timeout_cleanup(self):
        boundary = {"faces": {"upstream": [{"protocol": "http", "operations": ["GET /tasks"]}]}}
        self.assertTrue(is_http_boundary(boundary))
        self.assertFalse(is_http_boundary({"faces": {"upstream": [{"protocol": "cli"}]}}))

        # Port via PORT env and TCP readiness (no health_path).
        ok_trace = Trace(
            id="T-OK", behavior="B", boundary="mini@1", outcome="ok",
            inbound={"method": "GET", "path": "/boom"},
            state={}, env={"clock": "fixed"}, outbound={}, source="hand",
        )
        actuals = run_http(
            self.root / "legacy/mini.py", [ok_trace], self.root, boundary=boundary,
        )
        self.assertEqual(actuals["T-OK"]["response"]["status"], 500)

        # Request timeout cleans up server process cleanly.
        hang_trace = Trace(
            id="T-HANG", behavior="B", boundary="mini@1", outcome="ok",
            inbound={"method": "GET", "path": "/hang"},
            state={}, env={"clock": "fixed"}, outbound={}, source="hand",
        )
        with self.assertRaises(RunnerError) as ctx:
            run_http(
                self.root / "legacy/mini.py", [hang_trace], self.root,
                boundary=boundary, timeout=0.3,
            )
        self.assertIn("failed", str(ctx.exception))

        # Startup crash raises RunnerError with exit code.
        crash = self.root / "legacy/crash.py"
        crash.write_text("import sys\nprint('bad startup', file=sys.stderr)\nsys.exit(3)\n", encoding="utf-8")
        with self.assertRaises(RunnerError) as ctx:
            run_http(crash, [ok_trace], self.root, boundary=boundary, runner_config={"startup_timeout": 2})
        self.assertIn("exited before ready (code 3)", str(ctx.exception))
        self.assertIn("bad startup", str(ctx.exception))

    def test_http_route_scanning_and_reconciliation(self):
        routes = scan_http_routes(SERVICE_SOURCE)
        self.assertEqual(routes, {"GET /health", "POST /tasks", "GET /tasks", "POST /tasks/{id}/complete"})

        dec_routes = scan_http_routes(
            '@app.route("/items", methods=["GET", "POST"])\n'
            "def items(): pass\n"
            '@app.delete("/items/{id}")\n'
            "def del_item(): pass\n"
        )
        self.assertEqual(dec_routes, {"GET /items", "POST /items", "DELETE /items/{id}"})

        from engine.validate import load_yaml
        boundary = load_yaml(self.root / "specs/systems/mini.boundary.yaml")
        pack = load_yaml(self.feature_dir / "behaviors.yaml")
        traces = load_corpus(self.feature_dir / "corpus.jsonl", boundary=boundary, pack=pack)

        # Missing route error.
        missing = reconcile(boundary, pack, traces, actual_commands={"GET /tasks", "POST /tasks"})
        self.assertTrue(any("POST /tasks/{id}/complete" in e and "absent" in e for e in missing.errors))

        # Uncovered operation error when corpus lacks POST /tasks/{id}/complete.
        only_first = [t for t in traces if t.id == "TR-0001"]
        uncovered = reconcile(boundary, pack, only_first, actual_commands=routes)
        self.assertTrue(any("POST /tasks/{id}/complete" in e and "no corpus trace" in e for e in uncovered.errors))

        # Non-Python HTTP runner requires `routes` (or `commands`) for reconciliation.
        write(self.root / "legacy/mini.tool", SERVICE_SOURCE)
        write(
            self.feature_dir / "runner.yaml",
            f"source: legacy/mini.tool\nroot: .\nprotocol: http\ninterpreter: [{json.dumps(sys.executable)}]\n",
        )
        code, _, err = run_bp("reconcile", "--root", str(self.root), "--feature", "001-demo")
        self.assertEqual(code, 2)
        self.assertIn("must declare `commands` (or `routes`)", err)

        # Explicit routes in runner.yaml succeeds.
        write(
            self.feature_dir / "runner.yaml",
            f"source: legacy/mini.tool\nroot: .\nprotocol: http\ninterpreter: [{json.dumps(sys.executable)}]\n"
            "routes:\n  - 'GET /health'\n  - 'POST /tasks'\n  - 'GET /tasks'\n  - 'POST /tasks/{id}/complete'\n",
        )
        code, out, err = run_bp("reconcile", "--root", str(self.root), "--feature", "001-demo")
        self.assertEqual(code, 0, err + out)


if __name__ == "__main__":
    unittest.main()
