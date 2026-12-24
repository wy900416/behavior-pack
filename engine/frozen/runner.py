"""Run a frozen suite against an implementation (TODO B-021)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from engine.compare import Difference, compare
from engine.frozen.suite import Suite, SuiteError, load_suite
from engine.runner import RunnerError, run_traces
from engine.selection import SelectionError, select_traces


@dataclass(frozen=True)
class Failure:
    trace: str
    behavior: str
    differences: tuple[Difference, ...]


@dataclass(frozen=True)
class RunResult:
    suite: str
    cases: int
    failures: tuple[Failure, ...]
    total_cases: int | None = None
    actuals: dict[str, dict] = field(default_factory=dict)
    selected: tuple[str, ...] = ()
    filters: dict = field(default_factory=dict)

    def ok(self) -> bool:
        return self.cases > 0 and not self.failures


def run_suite(
    suite: Suite,
    source: str | Path,
    root: str | Path | None = None,
    *,
    interpreter: Sequence[str] | None = None,
    runner_config: dict | None = None,
    env: dict[str, str] | None = None,
    trace_ids: Iterable[str] | str | None = None,
    behaviors: Iterable[str] | str | None = None,
    limit: int | None = None,
) -> RunResult:
    """Run the selected cases against one implementation.

    `env` is an optional child-environment override forwarded to the runner;
    callers that need isolation (for example mutation runs needing clean Python
    bytecode state) can pass it without changing the default allowlist.
    """
    ordered = [suite.trace(case.trace) for case in suite.cases]
    selected = select_traces(
        ordered,
        trace_ids=trace_ids,
        behaviors=behaviors,
        limit=limit,
        known_behaviors=suite.behavior_ids,
    )
    selected_ids = {trace.id for trace in selected}
    cases = [case for case in suite.cases if case.trace in selected_ids]
    if not cases:
        raise SuiteError(["0 frozen cases selected/executed (fail-closed)"])
    by_id = {trace.id: trace for trace in selected}
    with suite.execution_root(root) as base:
        actuals = run_traces(
            source,
            selected,
            base,
            boundary=suite.boundary,
            command_prefix=interpreter,
            env=env,
            runner_config=runner_config,
        )
    comparators = suite.boundary["comparators"]
    failures: list[Failure] = []
    for case in cases:
        trace = by_id[case.trace]
        differences = tuple(compare(trace.outbound, actuals[trace.id], comparators))
        if differences:
            failures.append(Failure(case.trace, case.behavior, differences))
    return RunResult(
        suite.suite_id,
        len(cases),
        tuple(failures),
        total_cases=len(suite.cases),
        actuals=actuals,
        selected=tuple(case.trace for case in cases),
        filters={
            "trace": (
                [trace_ids] if isinstance(trace_ids, str)
                else list(trace_ids) if trace_ids is not None else []
            ),
            "behavior": (
                [behaviors] if isinstance(behaviors, str)
                else list(behaviors) if behaviors is not None else []
            ),
            "limit": limit,
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a frozen suite against an implementation.")
    parser.add_argument("suite")
    parser.add_argument("--source", required=True)
    parser.add_argument(
        "--interpreter-json",
        help="JSON argv prefix placed before --source (default: sys.executable)",
    )
    parser.add_argument(
        "--runner-config-json",
        help="JSON object configuring protocol/HTTP runner settings",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="explicit execution root (default: an isolated root materialized from a self-contained suite)",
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
        help="run at most N selected cases in suite order",
    )
    args = parser.parse_args(argv)

    try:
        suite = load_suite(args.suite)
        interpreter = None
        if args.interpreter_json is not None:
            interpreter = json.loads(args.interpreter_json)
            if not isinstance(interpreter, list) or not all(
                isinstance(item, str) and item for item in interpreter
            ):
                raise ValueError(
                    "--interpreter-json must be a JSON list of non-empty strings"
                )
        runner_config = None
        if args.runner_config_json is not None:
            runner_config = json.loads(args.runner_config_json)
            if not isinstance(runner_config, dict):
                raise ValueError("--runner-config-json must be a JSON object")
        result = run_suite(
            suite,
            args.source,
            args.root,
            interpreter=interpreter,
            runner_config=runner_config,
            trace_ids=args.trace,
            behaviors=args.behavior,
            limit=args.limit,
        )
    except SuiteError as exc:
        for error in exc.errors:
            print(f"error: {error}", file=sys.stderr)
        return 2
    except (RunnerError, SelectionError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for failure in result.failures:
        print(f"FAIL {failure.trace} {failure.behavior}: {failure.differences[0].detail}",
              file=sys.stderr)
    suffix = ""
    if result.total_cases is not None and result.cases != result.total_cases:
        suffix = f" (selected {result.cases}/{result.total_cases})"
    print(
        f"suite {result.suite}: {result.cases - len(result.failures)}/{result.cases} "
        f"case(s) pass{suffix}"
    )
    return 1 if result.failures else 0


if __name__ == "__main__":
    sys.exit(main())
