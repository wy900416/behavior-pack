"""Compact stdlib-only HTTP + SQLite + outbound-webhook task service."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

ROUTES = [
    "GET /health",
    "POST /tasks",
    "GET /tasks",
    "POST /tasks/{id}/complete",
]

DB_PATH = "tasks.db"
COMPLETE_RE = re.compile(r"^/tasks/(\d+)/complete$")


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS tasks ("
        "id INTEGER PRIMARY KEY, "
        "title TEXT NOT NULL, "
        "status TEXT NOT NULL DEFAULT 'open', "
        "idempotency_key TEXT UNIQUE"
        ")"
    )
    return conn


def row_to_task(row: tuple) -> dict:
    return {"id": row[0], "title": row[1], "status": row[2]}


def post_webhook(task_id: int, title: str) -> tuple[bool, int | None]:
    base = os.environ["WEBHOOK_BASE_URL"].rstrip("/")
    payload = json.dumps(
        {"event": "task.completed", "task_id": task_id, "title": title},
        sort_keys=True,
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base}/notify",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            resp.read()
            return 200 <= resp.status < 300, resp.status
    except urllib.error.HTTPError as exc:
        exc.read()
        return False, exc.code
    except (OSError, urllib.error.URLError):
        return False, None


class TaskHubHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send_json(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)
        self.close_connection = True

    def _read_json(self) -> tuple[dict | None, bool]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return None, False
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, False
        if not isinstance(data, dict):
            return None, False
        return data, True

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send_json(200, {"ok": True})
            return
        if path == "/tasks":
            conn = connect_db()
            try:
                rows = conn.execute(
                    "SELECT id, title, status FROM tasks ORDER BY id ASC"
                ).fetchall()
            finally:
                conn.close()
            self._send_json(200, {"tasks": [row_to_task(row) for row in rows]})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/tasks":
            self._handle_create()
            return
        match = COMPLETE_RE.fullmatch(path)
        if match:
            self._handle_complete(int(match.group(1)))
            return
        self._send_json(404, {"error": "not_found"})

    def _handle_create(self) -> None:
        data, ok = self._read_json()
        if not ok or data is None:
            self._send_json(400, {"error": "invalid_json"})
            return
        raw_title = data.get("title")
        if not isinstance(raw_title, str) or not raw_title.strip():
            self._send_json(400, {"error": "title_required"})
            return
        title = raw_title.strip()
        idem_key = data.get("idempotency_key")
        if idem_key is not None and (not isinstance(idem_key, str) or not idem_key.strip()):
            self._send_json(400, {"error": "invalid_idempotency_key"})
            return
        conn = connect_db()
        try:
            if idem_key is not None:
                existing = conn.execute(
                    "SELECT id, title, status FROM tasks WHERE idempotency_key = ?",
                    (idem_key,),
                ).fetchone()
                if existing is not None:
                    self._send_json(200, row_to_task(existing))
                    return
            cur = conn.execute(
                "INSERT INTO tasks (title, status, idempotency_key) VALUES (?, 'open', ?)",
                (title, idem_key),
            )
            conn.commit()
            task = {"id": cur.lastrowid, "title": title, "status": "open"}
        finally:
            conn.close()
        self._send_json(201, task)

    def _handle_complete(self, task_id: int) -> None:
        conn = connect_db()
        try:
            row = conn.execute(
                "SELECT id, title, status FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
            if row is None:
                self._send_json(404, {"error": "not_found"})
                return
            current = row_to_task(row)
            if current["status"] == "done":
                self._send_json(200, {**current, "notified": False})
                return
            notified, wh_status = post_webhook(task_id, current["title"])
            if not notified:
                payload: dict = {"error": "webhook_failed"}
                if wh_status is not None:
                    payload["status"] = wh_status
                self._send_json(502, payload)
                return
            conn.execute("UPDATE tasks SET status = 'done' WHERE id = ?", (task_id,))
            conn.commit()
            current["status"] = "done"
        finally:
            conn.close()
        self._send_json(200, {**current, "notified": True})


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    port = int(args[args.index("--port") + 1]) if "--port" in args else int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "127.0.0.1")
    connect_db().close()
    server = HTTPServer((host, port), TaskHubHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
