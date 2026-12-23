"""`python3 -m engine.regenerate --suite ... --impl name=path ...`"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from engine.frozen import load_suite
from engine.frozen.suite import SuiteError

from .ambiguity import AmbiguityError, compare_implementations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure divergence between implementations.")
    parser.add_argument("--suite", required=True)
    parser.add_argument("--impl", action="append", default=[], metavar="NAME=PATH",
                        help="implementation to run; repeat for N versions")
    parser.add_argument(
        "--root",
        default=None,
        help="explicit execution root (default: an isolated root materialized from a self-contained suite)",
    )
    parser.add_argument(
        "--interpreter-json",
        help="JSON argv prefix placed before each implementation (default: sys.executable)",
    )
    parser.add_argument(
        "--runner-config-json",
        help="JSON object configuring protocol/HTTP runner settings",
    )
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    args = parser.parse_args(argv)

    implementations: dict[str, str] = {}
    for spec in args.impl:
        name, sep, path = spec.partition("=")
        if not sep or not name or not path:
            print(f"error: --impl expects NAME=PATH, got {spec!r}", file=sys.stderr)
            return 2
        implementations[name] = path

    try:
        interpreter = None
        if args.interpreter_json is not None:
            try:
                interpreter = json.loads(args.interpreter_json)
            except json.JSONDecodeError as exc:
                raise ValueError(f"--interpreter-json is invalid JSON: {exc}") from exc
            if not isinstance(interpreter, list) or not all(
                isinstance(item, str) and item for item in interpreter
            ):
                raise ValueError(
                    "--interpreter-json must be a JSON list of non-empty strings"
                )
        runner_config = None
        if args.runner_config_json is not None:
            try:
                runner_config = json.loads(args.runner_config_json)
            except json.JSONDecodeError as exc:
                raise ValueError(f"--runner-config-json is invalid JSON: {exc}") from exc
            if not isinstance(runner_config, dict):
                raise ValueError("--runner-config-json must be a JSON object")
        suite = load_suite(args.suite)
        report = compare_implementations(
            suite,
            implementations,
            root=args.root,
            interpreter=interpreter,
            runner_config=runner_config,
        )
    except (SuiteError, AmbiguityError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        sys.stdout.write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(report.to_markdown())
    return 1 if report.divergences else 0


if __name__ == "__main__":
    sys.exit(main())
