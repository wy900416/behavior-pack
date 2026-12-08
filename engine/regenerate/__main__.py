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
        suite = load_suite(args.suite)
        report = compare_implementations(suite, implementations, root=args.root)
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
