"""One-command check: boundary + pack + corpus -> machine-readable diff report.

This is the P1 acceptance command:

    python3 -m engine.check pack/systems/specd.boundary.yaml \\
        pack/behaviors/specd.pack.yaml corpus/specd.cli.jsonl \\
        --source ../specd/tools/specd.py

It validates the declarations, loads the corpus, runs the CLI implementation for
each trace (or consumes recorded actuals), applies the comparators, classifies
every trace, prints the report, and exits 1 on a regression.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from engine.classify import ClassificationError, ChangeError, classify, load_change
from engine.compare import ComparatorError
from engine.corpus import CorpusError, load_corpus
from engine.validate import ValidationError, load_yaml, validate


def run_cli(source: str | Path, traces, root: str | Path) -> dict[str, dict]:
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


def load_actuals(path: str | Path) -> dict[str, dict]:
    actuals: dict[str, dict] = {}
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or "id" not in row or "actual" not in row:
            raise ValueError(f"{path}:{number}: expected {{'id': ..., 'actual': ...}}")
        actuals[row["id"]] = row["actual"]
    return actuals


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the behavior-pack P1 check.")
    parser.add_argument("boundary")
    parser.add_argument("pack")
    parser.add_argument("corpus")
    parser.add_argument("--source", help="CLI implementation to run (python3 <source> <argv...>)")
    parser.add_argument("--actuals", help="recorded actuals JSONL instead of running --source")
    parser.add_argument("--change", help="change scope YAML (changes/<id>.yaml)")
    parser.add_argument("--root", default=".", help="repository root for relative paths (default: .)")
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    parser.add_argument("--out", help="write the report to a file instead of stdout")
    args = parser.parse_args(argv)

    try:
        boundary = load_yaml(args.boundary)
        pack = load_yaml(args.pack)
        errors = validate(boundary, pack)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            print(f"validation failed: {len(errors)} error(s)")
            return 2
        traces = load_corpus(
            args.corpus, boundary=boundary, pack=pack,
            check_paths=True, root=args.root,
        )
        if args.actuals:
            actuals = load_actuals(args.actuals)
        elif args.source:
            actuals = run_cli(args.source, traces, args.root)
        else:
            print("error: one of --source or --actuals is required", file=sys.stderr)
            return 2
        change = load_change(args.change) if args.change else None
        report = classify(
            traces, actuals, boundary["comparators"], change=change,
            pack=f"{pack['pack']}@{pack['version']}",
        )
    except (ValidationError, CorpusError, ChangeError, ClassificationError, ComparatorError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n" \
        if args.format == "json" else report.to_markdown()
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(rendered)
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
