"""One-command check: boundary + pack + corpus -> machine-readable diff report.

This is the P1 acceptance command:

    python3 -m engine.check pack/systems/specd.boundary.yaml \\
        pack/behaviors/specd.pack.yaml corpus/specd.cli.jsonl \\
        --source legacy/specd/specd.py

It validates the declarations, loads the corpus, runs the CLI implementation for
each trace (or consumes recorded actuals), applies the comparators, classifies
every trace, prints the report, and exits 1 on a regression.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from engine.classify import ClassificationError, ChangeError, classify, load_change
from engine.known import DeviationError, load_deviations
from engine.compare import ComparatorError
from engine.corpus import CorpusError, load_corpus
from engine.runner import run_cli
from engine.selection import select_traces
from engine.validate import ValidationError, load_yaml, validate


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
    parser.add_argument(
        "--known-deviations",
        help="known-deviations ledger YAML; open entries classify matching diffs",
    )
    parser.add_argument("--root", default=".", help="repository root for relative paths (default: .)")
    parser.add_argument(
        "--allow-proposed", action="store_true",
        help="exit 0 for declared changes whose change scope is still proposed",
    )
    parser.add_argument(
        "--today", help="ISO date for known-deviation expiry review (default: today)",
    )
    parser.add_argument(
        "--trace", action="append", default=[], metavar="TRACE_ID",
        help="run only this trace id (repeatable; combines with --behavior)",
    )
    parser.add_argument(
        "--behavior", action="append", default=[], metavar="BEHAVIOR_ID",
        help="run only traces for this behavior (repeatable; combines with --trace)",
    )
    parser.add_argument(
        "--limit", type=int, metavar="N",
        help="run at most N selected traces in corpus order",
    )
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
        all_traces = load_corpus(
            args.corpus, boundary=boundary, pack=pack,
            check_paths=True, root=args.root,
        )
        behavior_ids = {
            str(behavior.get("id"))
            for behavior in pack.get("behaviors") or []
            if isinstance(behavior, dict) and behavior.get("id")
        }
        traces = select_traces(
            all_traces,
            trace_ids=args.trace,
            behaviors=args.behavior,
            limit=args.limit,
            known_behaviors=behavior_ids,
        )
        selected_ids = {trace.id for trace in traces}
        if args.actuals:
            actuals = load_actuals(args.actuals)
            if args.trace or args.behavior or args.limit is not None:
                actuals = {
                    trace_id: actual
                    for trace_id, actual in actuals.items()
                    if trace_id in selected_ids
                }
        elif args.source:
            actuals = run_cli(args.source, traces, args.root)
        else:
            print("error: one of --source or --actuals is required", file=sys.stderr)
            return 2
        change = load_change(args.change) if args.change else None
        today = date.fromisoformat(args.today) if args.today else date.today()
        known = []
        if args.known_deviations:
            trace_ids = {trace.id for trace in all_traces}
            comparator_paths = {
                str(spec.get("path"))
                for spec in boundary.get("comparators") or []
                if isinstance(spec, dict) and spec.get("path")
            }
            for deviation in load_deviations(args.known_deviations):
                if deviation.status != "open":
                    continue
                if not deviation.behaviors:
                    raise ClassificationError(
                        f"known deviation {deviation.id} has no `behaviors`; it cannot classify a diff"
                    )
                unknown_behaviors = sorted(set(deviation.behaviors) - behavior_ids)
                if unknown_behaviors:
                    raise ClassificationError(
                        f"known deviation {deviation.id}: behavior(s) not in the pack: "
                        f"{unknown_behaviors}"
                    )
                if deviation.traces:
                    unknown_traces = sorted(set(deviation.traces) - trace_ids)
                    if unknown_traces:
                        raise ClassificationError(
                            f"known deviation {deviation.id}: trace(s) not in the corpus: "
                            f"{unknown_traces}"
                        )
                if deviation.match is not None:
                    match_path = deviation.match.get("path")
                    if match_path not in comparator_paths:
                        raise ClassificationError(
                            f"known deviation {deviation.id}: match.path {match_path!r} "
                            "is not a declared comparator"
                        )
                if deviation.due(today):
                    raise DeviationError(
                        f"known deviation {deviation.id} is due for review "
                        f"(review_by {deviation.review_by})"
                    )
                known.append({
                    "id": deviation.id,
                    "behaviors": list(deviation.behaviors),
                    "traces": list(deviation.traces),
                    "match": deviation.match,
                })
        report = classify(
            traces, actuals, boundary["comparators"], change=change,
            known_deviations=known,
            pack=f"{pack['pack']}@{pack['version']}",
            require_accepted=not args.allow_proposed,
            known_behaviors=behavior_ids,
            total_traces=len(all_traces),
        )
    except (ValidationError, CorpusError, ChangeError, ClassificationError, ComparatorError, DeviationError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n" \
        if args.format == "json" else report.to_markdown()
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8", newline="\n")
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(rendered)
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
