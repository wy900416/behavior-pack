"""Execute a CLI trace and build the actual observation (used by check/frozen)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from engine.corpus import Trace


def run_cli(source: str | Path, traces, root: str | Path = ".") -> dict[str, dict]:
    """Run `python3 <source> <argv...>` for every trace, cwd = root.

    Returns `{trace_id: {"exit_code", "stdout", "stderr"}}`.
    """
    env = dict(os.environ)
    env.update({
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
        "TZ": "UTC",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONHASHSEED": "0",
    })
    source = Path(source).resolve()
    root = Path(root)
    actuals: dict[str, dict] = {}
    for trace in traces:
        argv = trace.inbound.get("argv") if isinstance(trace.inbound, dict) else None
        if not isinstance(argv, list) or not argv:
            raise ValueError(f"trace {trace.id}: inbound.argv must be a non-empty list")
        proc = subprocess.run(
            [sys.executable, str(source), *argv],
            cwd=root, env=env, capture_output=True, text=True,
        )
        actuals[trace.id] = {
            "exit_code": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    return actuals
