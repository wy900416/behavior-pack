"""Run a frozen suite against an implementation (TODO B-021)."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from engine.compare import Difference, compare
from engine.frozen.suite import Suite, SuiteError, load_suite
from engine.runner import RunnerError, run_cli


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

    def ok(self) -> bool:
        return not self.failures


def run_suite(
    suite: Suite,
    source: str | Path,
    root: str | Path | None = None,
) -> RunResult:
    selected = [suite.trace(case.trace) for case in suite.cases]
    with suite.execution_root(root) as base:
        actuals = run_cli(source, selected, base)
    comparators = suite.boundary["comparators"]
    failures: list[Failure] = []
    for case in suite.cases:
        trace = suite.trace(case.trace)
        differences = tuple(compare(trace.outbound, actuals[trace.id], comparators))
        if differences:
            failures.append(Failure(case.trace, case.behavior, differences))
    return RunResult(suite.suite_id, len(suite.cases), tuple(failures))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a frozen suite against an implementation.")
    parser.add_argument("suite")
    parser.add_argument("--source", required=True)
    parser.add_argument(
        "--root",
        default=None,
        help="explicit execution root (default: an isolated root materialized from a self-contained suite)",
    )
    args = parser.parse_args(argv)

    try:
        suite = load_suite(args.suite)
        result = run_suite(suite, args.source, args.root)
    except SuiteError as exc:
        for error in exc.errors:
            print(f"error: {error}", file=sys.stderr)
        return 2
    except RunnerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for failure in result.failures:
        print(f"FAIL {failure.trace} {failure.behavior}: {failure.differences[0].detail}",
              file=sys.stderr)
    print(f"suite {result.suite}: {result.cases - len(result.failures)}/{result.cases} case(s) pass")
    return 1 if result.failures else 0


if __name__ == "__main__":
    sys.exit(main())
