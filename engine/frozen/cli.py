"""`python3 -m engine.frozen generate|run ...` dispatcher."""

from __future__ import annotations

import argparse

from .audit import main as audit_main
from .generator import main as generate_main
from .runner import main as run_main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m engine.frozen")
    parser.add_argument("command", choices=["generate", "run", "audit"])
    parser.add_argument("args", nargs=argparse.REMAINDER)
    parsed = parser.parse_args(argv)
    if parsed.command == "generate":
        return generate_main(parsed.args)
    if parsed.command == "audit":
        return audit_main(parsed.args)
    return run_main(parsed.args)
