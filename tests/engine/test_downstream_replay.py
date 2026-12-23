import io
import json
import socket
import tempfile
import time
import unittest
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from engine.check import evaluate_check
from engine.corpus import CorpusError, Trace, load_corpus
from engine.frozen import generate
from engine.frozen.runner import main as frozen_main
from engine.replay import ReplayContext
from engine.runner import RunnerError, run_cli
from engine.validate import validate_boundary

WEBHOOK_CLIENT = """\
import os, sys, urllib.error, urllib.request

base = os.environ["WEBHOOK_BASE_URL"]
mode = sys.argv[1]

def post(path, body):
    req = urllib.request.Request(
        base + path,
        data=body.encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Source": "app"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")

if mode == "ok":
    status, body = post("/notify", '{"event":"done"}')
    print(f"{status}:{body}")
elif mode == "retry":
    s1, _ = post("/notify", '{"attempt":1}')
    s2, b2 = post("/notify", '{"attempt":2}')
    print(f"{s1}->{s2}:{b2}")
elif mode == "extra":
    s1, _ = post("/notify", '{"event":"done"}')
    s2, _ = post("/extra", '{}')
    print(f"{s1}:{s2}")
elif mode == "noop":
    print("skipped")
elif mode == "close":
    try:
        post("/notify", '{"event":"drop"}')
        print("unexpected")
    except Exception as exc:
        print(f"closed:{type(exc).__name__}")
elif mode == "delay":
    import time
    t0 = time.monotonic()
    s1, _ = post("/notify", '{"event":"slow"}')
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    print(f"{s1}:slow={elapsed_ms >= 80}")
elif mode == "sleep":
    import time
    post("/notify", '{"event":"before-hang"}')
    time.sleep(5.0)
"""


def _boundary(*, record_headers=None):
    face = {
        "name": "webhook",
        "kind": "http",
        "base_url_env": "WEBHOOK_BASE_URL",
    }
    if record_headers is not None:
        face["record_headers"] = list(record_headers)
    return {
        "system": "notifier",
        "owner": "tester",
        "version": 1,
        "declared_at": "2026-12-23",
        "faces": {
            "upstream": [{"protocol": "cli", "operations": ["ok"], "auth": "none"}],
            "user": [{"surface": "terminal", "observables": ["stdout", "exit_code"]}],
            "downstream": [face],
        },
        "outcomes": {"success": "exit 0"},
        "exclude": [],
        "state": {"ro": {"mode": "read-only", "paths": "per trace"}},
        "env": {"clock": "fixed"},
        "comparators": [
            {"path": "exit_code", "mode": "exact"},
            {"path": "stdout", "mode": "exact"},
            {"path": "downstream", "mode": "exact"},
        ],
        "unknowns": [],
    }


def _pack(examples=("TR-1",)):
    return {
        "pack": "notifier/cli",
        "version": 1,
        "boundary": "notifier@1",
        "owner": "tester",
        "updated_at": "2026-12-23",
        "behaviors": [{
            "id": "BEH-NOT-001",
            "title": "send webhook",
            "given": "stubbed webhook",
            "when": "notifier runs",
            "then": "expected calls recorded",
            "examples": list(examples),
            "invariants": [],
            "comparators": ["exit_code", "stdout", "downstream"],
            "since": 1,
        }],
    }


class DownstreamReplayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "fixtures").mkdir()
        (self.root / "fixtures/in.txt").write_text("ok", encoding="utf-8")
        self.source = self.root / "client.py"
        self.source.write_text(WEBHOOK_CLIENT, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _corpus(self, rows):
        path = self.root / "corpus.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def test_validate_boundary_and_corpus_downstream(self):
        self.assertEqual(validate_boundary(_boundary()), [])
        bad = _boundary()
        del bad["faces"]["downstream"][0]["base_url_env"]
        self.assertTrue(any("base_url_env" in err for err in validate_boundary(bad)))

        bad_corpus = self._corpus([{
            "id": "TR-1",
            "behavior": "BEH-NOT-001",
            "boundary": "notifier@1",
            "outcome": "success",
            "inbound": {"argv": ["ok"]},
            "state": {"paths": ["fixtures/in.txt"]},
            "env": {"clock": "fixed"},
            "downstream": [{
                "service": "unknown",
                "match": {"method": "POST", "path": "/notify"},
                "respond": {"status": 200, "body": "{}"},
            }],
            "outbound": {"exit_code": 0, "stdout": "", "downstream": []},
            "source": "hand",
        }])
        with self.assertRaises(CorpusError) as ctx:
            load_corpus(bad_corpus, boundary=_boundary(), pack=_pack())
        self.assertIn("not declared", str(ctx.exception))

    def test_happy_path_retry_fault_close_and_delay(self):
        boundary = _boundary(record_headers=["X-Source"])
        pack = _pack(["TR-1", "TR-2", "TR-3", "TR-4"])
        corpus = self._corpus([
            {
                "id": "TR-1",
                "behavior": "BEH-NOT-001",
                "boundary": "notifier@1",
                "outcome": "success",
                "inbound": {"argv": ["ok"]},
                "state": {"paths": ["fixtures/in.txt"]},
                "env": {"clock": "fixed"},
                "downstream": [{
                    "service": "webhook",
                    "match": {"method": "POST", "path": "/notify"},
                    "respond": {"status": 200, "headers": {"Content-Type": "application/json"}, "body": '{"ok":true}'},
                }],
                "outbound": {
                    "exit_code": 0,
                    "stdout": '200:{"ok":true}\n',
                    "downstream": [{
                        "service": "webhook",
                        "method": "POST",
                        "path": "/notify",
                        "body": '{"event":"done"}',
                        "headers": {"x-source": "app"},
                    }],
                },
                "source": "hand",
            },
            {
                "id": "TR-2",
                "behavior": "BEH-NOT-001",
                "boundary": "notifier@1",
                "outcome": "success",
                "inbound": {"argv": ["retry"]},
                "state": {"paths": ["fixtures/in.txt"]},
                "env": {"clock": "fixed"},
                "downstream": [
                    {
                        "service": "webhook",
                        "match": {"method": "POST", "path": "/notify"},
                        "respond": {"status": 503, "body": "busy"},
                    },
                    {
                        "service": "webhook",
                        "match": {"method": "POST", "path": "/notify"},
                        "respond": {"status": 200, "body": "recovered"},
                    },
                ],
                "outbound": {
                    "exit_code": 0,
                    "stdout": "503->200:recovered\n",
                    "downstream": [
                        {"service": "webhook", "method": "POST", "path": "/notify", "body": '{"attempt":1}', "headers": {"x-source": "app"}},
                        {"service": "webhook", "method": "POST", "path": "/notify", "body": '{"attempt":2}', "headers": {"x-source": "app"}},
                    ],
                },
                "source": "hand",
            },
            {
                "id": "TR-3",
                "behavior": "BEH-NOT-001",
                "boundary": "notifier@1",
                "outcome": "success",
                "inbound": {"argv": ["close"]},
                "state": {"paths": ["fixtures/in.txt"]},
                "env": {"clock": "fixed"},
                "downstream": [{
                    "service": "webhook",
                    "match": {"method": "POST", "path": "/notify"},
                    "respond": {"fault": "close"},
                }],
                "outbound": {
                    "exit_code": 0,
                    "stdout": "closed:RemoteDisconnected\n",
                    "downstream": [
                        {"service": "webhook", "method": "POST", "path": "/notify", "body": '{"event":"drop"}', "headers": {"x-source": "app"}},
                    ],
                },
                "source": "hand",
            },
            {
                "id": "TR-4",
                "behavior": "BEH-NOT-001",
                "boundary": "notifier@1",
                "outcome": "success",
                "inbound": {"argv": ["delay"]},
                "state": {"paths": ["fixtures/in.txt"]},
                "env": {"clock": "fixed"},
                "downstream": [{
                    "service": "webhook",
                    "match": {"method": "POST", "path": "/notify"},
                    "respond": {"status": 200, "body": "ok", "delay_ms": 100},
                }],
                "outbound": {
                    "exit_code": 0,
                    "stdout": "200:slow=True\n",
                    "downstream": [
                        {"service": "webhook", "method": "POST", "path": "/notify", "body": '{"event":"slow"}', "headers": {"x-source": "app"}},
                    ],
                },
                "source": "hand",
            },
        ])
        outcome = evaluate_check(boundary, pack, corpus, source=self.source, root=self.root)
        self.assertEqual(outcome.report.exit_code, 0, outcome.report.to_dict())
        self.assertEqual(outcome.report.summary()["clean"], 4)

    def test_extra_call_gets_599_and_missing_call_regresses(self):
        boundary = _boundary()
        pack = _pack(["TR-1", "TR-2"])
        corpus = self._corpus([
            {
                "id": "TR-1",
                "behavior": "BEH-NOT-001",
                "boundary": "notifier@1",
                "outcome": "success",
                "inbound": {"argv": ["extra"]},
                "state": {"paths": ["fixtures/in.txt"]},
                "env": {"clock": "fixed"},
                "downstream": [{
                    "service": "webhook",
                    "match": {"method": "POST", "path": "/notify"},
                    "respond": {"status": 200, "body": "ok"},
                }],
                "outbound": {
                    "exit_code": 0,
                    "stdout": "200:599\n",
                    "downstream": [
                        {"service": "webhook", "method": "POST", "path": "/notify", "body": '{"event":"done"}'},
                    ],
                },
                "source": "hand",
            },
            {
                "id": "TR-2",
                "behavior": "BEH-NOT-001",
                "boundary": "notifier@1",
                "outcome": "success",
                "inbound": {"argv": ["noop"]},
                "state": {"paths": ["fixtures/in.txt"]},
                "env": {"clock": "fixed"},
                "downstream": [],
                "outbound": {
                    "exit_code": 0,
                    "stdout": "skipped\n",
                    "downstream": [
                        {"service": "webhook", "method": "POST", "path": "/notify", "body": '{"event":"done"}'},
                    ],
                },
                "source": "hand",
            },
        ])
        outcome = evaluate_check(boundary, pack, corpus, source=self.source, root=self.root)
        self.assertEqual(outcome.report.exit_code, 1)
        self.assertEqual(outcome.report.summary()["regression"], 2)
        self.assertEqual(outcome.actuals["TR-1"]["stdout"], "200:599\n")

    def test_timeout_shuts_down_replay_socket_cleanly(self):
        boundary = _boundary()
        trace = Trace(
            id="TR-HANG",
            behavior="BEH-NOT-001",
            boundary="notifier@1",
            outcome="success",
            inbound={"argv": ["sleep"]},
            state={"paths": ["fixtures/in.txt"]},
            env={"clock": "fixed"},
            outbound={},
            source="hand",
            downstream=[{
                "service": "webhook",
                "match": {"method": "POST", "path": "/notify"},
                "respond": {"status": 200, "body": "ok"},
            }],
        )
        with ReplayContext(boundary, trace) as env:
            parsed = urllib.parse.urlparse(env["WEBHOOK_BASE_URL"])
            port = parsed.port
            with socket.create_connection(("127.0.0.1", port), timeout=1.0):
                pass
        time.sleep(0.05)
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=0.5)

        with self.assertRaises(RunnerError) as ctx:
            run_cli(self.source, [trace], self.root, boundary=boundary, timeout=0.25)
        self.assertIn("timed out", str(ctx.exception))

    def test_frozen_suite_runs_offline_with_downstream_replay(self):
        boundary = _boundary()
        pack = _pack(["TR-1"])
        corpus = self._corpus([{
            "id": "TR-1",
            "behavior": "BEH-NOT-001",
            "boundary": "notifier@1",
            "outcome": "success",
            "inbound": {"argv": ["ok"]},
            "state": {"paths": ["fixtures/in.txt"]},
            "env": {"clock": "fixed"},
            "downstream": [{
                "service": "webhook",
                "match": {"method": "POST", "path": "/notify"},
                "respond": {"status": 200, "body": '{"ok":true}'},
            }],
            "outbound": {
                "exit_code": 0,
                "stdout": '200:{"ok":true}\n',
                "downstream": [{
                    "service": "webhook",
                    "method": "POST",
                    "path": "/notify",
                    "body": '{"event":"done"}',
                }],
            },
            "source": "hand",
        }])
        suite_dir = self.root / "notifier.cli@1"
        generate(boundary, pack, corpus, suite_dir, root=self.root)
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            code = frozen_main([str(suite_dir), "--source", str(self.source)])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("1/1 case(s) pass", out.getvalue())


if __name__ == "__main__":
    unittest.main()
