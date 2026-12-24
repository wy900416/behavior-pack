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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from engine.classify import ClassificationError, ChangeError, classify, load_change
from engine.classify.report import REGRESSION, Report, TraceResult
from engine.known import DeviationError, load_deviations
from engine.compare import ComparatorError, Difference
from engine.corpus import CorpusError, Trace, load_corpus
from engine.runner import run_traces
from engine.selection import select_traces
from engine.validate import ValidationError, load_yaml, validate


@dataclass
class CheckOutcome:
    """Structured result of one corpus check.

    The CLI renders `report`; evidence recording also needs the exact selected
    traces, the actual observations, and the known-deviation entries that were
    applied. Keeping that data here avoids re-running a command or parsing its
    prose output.
    """

    report: object
    actuals: dict[str, dict]
    traces: list[Trace]
    all_traces: list[Trace]
    boundary: dict
    pack: dict
    change: object | None
    known_deviations: list[dict]
    filters: dict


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


def known_deviation_entries(
    path: str | Path | None,
    *,
    all_traces: list[Trace],
    boundary: dict,
    behavior_ids: set[str],
    today: date,
) -> list[dict]:
    if not path:
        return []
    trace_ids = {trace.id for trace in all_traces}
    comparator_paths = {
        str(spec.get("path"))
        for spec in boundary.get("comparators") or []
        if isinstance(spec, dict) and spec.get("path")
    }
    known: list[dict] = []
    current_system = str(boundary.get("system") or "")
    for deviation in load_deviations(path):
        if deviation.status != "open":
            continue
        dev_system = str(deviation.system or "").split("@", 1)[0]
        if current_system and dev_system and dev_system != current_system:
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
    return known


def _check_declarative_invariants(
    traces: list[Trace],
    observations: Mapping[str, dict],
    pack: dict,
) -> dict[str, list[Difference]]:
    """Evaluate structured declarative invariants on each trace observation.

    Supports dict entries in `behavior.invariants` (string labels remain
    documentation-only):
      - {"type": "exit_code_in", "values": [0, 2]}
      - {"type": "stdout_contains", "value": "..."}
      - {"type": "stderr_empty_on_success"} / {"type": "no_stderr_on_success"}
      - {"type": "json_valid"}
    """
    beh_invariants: dict[str, list[dict]] = {}
    for beh in pack.get("behaviors") or []:
        if not isinstance(beh, dict) or not beh.get("id"):
            continue
        items = [
            inv for inv in (beh.get("invariants") or [])
            if isinstance(inv, dict) and inv.get("type")
        ]
        if items:
            beh_invariants[str(beh["id"])] = items
    if not beh_invariants:
        return {}
    failures: dict[str, list[Difference]] = {}
    for trace in traces:
        specs = beh_invariants.get(trace.behavior)
        if not specs:
            continue
        actual = observations.get(trace.id)
        if not isinstance(actual, dict):
            continue
        diffs: list[Difference] = []
        for spec in specs:
            inv_type = str(spec.get("type"))
            if inv_type == "exit_code_in":
                allowed = spec.get("values") or []
                exit_code = actual.get("exit_code")
                if exit_code not in allowed:
                    diffs.append(Difference(
                        path=f"invariant:{inv_type}",
                        mode="invariant",
                        expected=allowed,
                        actual=exit_code,
                        detail=f"exit_code {exit_code!r} not in {allowed!r}",
                    ))
            elif inv_type == "stdout_contains":
                needle = str(spec.get("value", ""))
                stdout = str(actual.get("stdout", ""))
                if needle not in stdout:
                    diffs.append(Difference(
                        path=f"invariant:{inv_type}",
                        mode="invariant",
                        expected=needle,
                        actual=stdout[:80],
                        detail=f"stdout missing required substring {needle!r}",
                    ))
            elif inv_type in ("stderr_empty_on_success", "no_stderr_on_success"):
                if actual.get("exit_code") == 0 and str(actual.get("stderr", "")):
                    diffs.append(Difference(
                        path=f"invariant:{inv_type}",
                        mode="invariant",
                        expected="",
                        actual=str(actual.get("stderr", ""))[:80],
                        detail="non-empty stderr on exit_code 0",
                    ))
            elif inv_type == "json_valid":
                stdout = str(actual.get("stdout", ""))
                try:
                    json.loads(stdout)
                except json.JSONDecodeError as exc:
                    diffs.append(Difference(
                        path=f"invariant:{inv_type}",
                        mode="invariant",
                        expected="valid JSON",
                        actual=stdout[:80],
                        detail=f"stdout is not valid JSON: {exc.msg}",
                    ))
            else:
                diffs.append(Difference(
                    path=f"invariant:{inv_type}",
                    mode="invariant",
                    expected="known invariant type",
                    actual=inv_type,
                    detail=f"unsupported declarative invariant type {inv_type!r}",
                ))
        if diffs:
            failures[trace.id] = diffs
    return failures


def evaluate_check(
    boundary: dict,
    pack: dict,
    corpus: str | Path,
    *,
    source: str | Path | None = None,
    interpreter: Sequence[str] | None = None,
    runner_config: dict | None = None,
    actuals: Mapping[str, dict] | None = None,
    root: str | Path = ".",
    change_path: str | Path | None = None,
    known_deviations_path: str | Path | None = None,
    allow_proposed: bool = False,
    today: date | None = None,
    trace_ids: list[str] | tuple[str, ...] = (),
    behaviors: list[str] | tuple[str, ...] = (),
    limit: int | None = None,
    subset: bool = False,
):
    """Evaluate one corpus check and retain its structured observations."""
    all_traces = load_corpus(
        corpus, boundary=boundary, pack=pack,
        check_paths=True, root=root, subset=subset,
    )
    behavior_ids = {
        str(behavior.get("id"))
        for behavior in pack.get("behaviors") or []
        if isinstance(behavior, dict) and behavior.get("id")
    }
    traces = select_traces(
        all_traces,
        trace_ids=trace_ids,
        behaviors=behaviors,
        limit=limit,
        known_behaviors=behavior_ids,
    )
    if not traces:
        raise CorpusError(["0 traces selected/executed (fail-closed)"])
    selected_ids = {trace.id for trace in traces}
    if actuals is not None:
        if trace_ids or behaviors or limit is not None:
            observations = {
                trace_id: actual
                for trace_id, actual in actuals.items()
                if trace_id in selected_ids
            }
        else:
            observations = dict(actuals)
    elif source:
        observations = run_traces(
            source,
            traces,
            root,
            boundary=boundary,
            command_prefix=interpreter,
            runner_config=runner_config,
        )
    else:
        raise ValueError("one of --source or --actuals is required")

    change = load_change(change_path) if change_path else None
    check_day = today or date.today()
    known = known_deviation_entries(
        known_deviations_path,
        all_traces=all_traces,
        boundary=boundary,
        behavior_ids=behavior_ids,
        today=check_day,
    )
    report = classify(
        traces, observations, boundary["comparators"], change=change,
        known_deviations=known,
        pack=f"{pack['pack']}@{pack['version']}",
        require_accepted=not allow_proposed,
        known_behaviors=behavior_ids,
        total_traces=len(all_traces),
    )
    inv_failures = _check_declarative_invariants(traces, observations, pack)
    if inv_failures:
        merged_results = []
        for res in report.results:
            extra = inv_failures.get(res.trace_id)
            if extra:
                merged_results.append(TraceResult(
                    trace_id=res.trace_id,
                    behavior=res.behavior,
                    klass=REGRESSION,
                    action="block",
                    differences=tuple(res.differences) + tuple(extra),
                    change=res.change,
                    known_deviation=None,
                ))
            else:
                merged_results.append(res)
        report = Report(
            boundary=report.boundary,
            pack=report.pack,
            change=report.change,
            change_status=report.change_status,
            results=tuple(merged_results),
            require_accepted=report.require_accepted,
            available_traces=report.available_traces,
        )
    return CheckOutcome(
        report=report,
        actuals=observations,
        traces=traces,
        all_traces=all_traces,
        boundary=boundary,
        pack=pack,
        change=change,
        known_deviations=known,
        filters={
            "trace": list(trace_ids),
            "behavior": list(behaviors),
            "limit": limit,
            "allow_proposed": allow_proposed,
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the behavior-pack P1 check.")
    parser.add_argument("boundary")
    parser.add_argument("pack")
    parser.add_argument("corpus")
    parser.add_argument("--source", help="CLI implementation to run (python3 <source> <argv...>)")
    parser.add_argument(
        "--interpreter-json",
        help="JSON argv prefix placed before --source (default: sys.executable)",
    )
    parser.add_argument(
        "--runner-config-json",
        help="JSON object configuring protocol/HTTP runner settings",
    )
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
        observations = None
        if args.actuals:
            observations = load_actuals(args.actuals)
        elif args.source:
            observations = None
        else:
            print("error: one of --source or --actuals is required", file=sys.stderr)
            return 2
        today = date.fromisoformat(args.today) if args.today else date.today()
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
        outcome = evaluate_check(
            boundary,
            pack,
            args.corpus,
            source=args.source,
            interpreter=interpreter,
            runner_config=runner_config,
            actuals=observations,
            root=args.root,
            change_path=args.change,
            known_deviations_path=args.known_deviations,
            allow_proposed=args.allow_proposed,
            today=today,
            trace_ids=args.trace,
            behaviors=args.behavior,
            limit=args.limit,
        )
        report = outcome.report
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
