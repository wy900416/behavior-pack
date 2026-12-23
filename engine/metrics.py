"""Minimal P3 metrics (TODO B-031).

Implemented:
  - flaky_rate:   run one implementation N times and count unstable cases
  - diff_noise:   non-regression diffs / all diffs in a `bp check` report
                  (a proxy: without labels it cannot tell a true declared
                  change from a false positive)
  - human_minutes: median/total minutes from a JSONL change ledger
  - ambiguity:    delegated to engine.regenerate.compare_implementations
  - mutation:     delegated to engine.mutation.run_mutations
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from engine.frozen import Suite, run_suite


def flaky_rate(
    suite: Suite,
    source: str | Path,
    *,
    runs: int = 3,
    root: str | Path | None = None,
    interpreter: Sequence[str] | None = None,
    runner_config: dict | None = None,
) -> dict:
    if runs < 2:
        raise ValueError("flaky_rate needs at least 2 runs")
    states: dict[str, set[bool]] = defaultdict(set)
    failures_per_run: list[int] = []
    with suite.execution_root(root) as base:
        for _ in range(runs):
            result = run_suite(
                suite,
                source,
                root=base,
                interpreter=interpreter,
                runner_config=runner_config,
            )
            failed = {failure.trace for failure in result.failures}
            failures_per_run.append(len(failed))
            for case in suite.cases:
                states[case.trace].add(case.trace not in failed)
    unstable = sorted(trace for trace, seen in states.items() if len(seen) > 1)
    cases = len(suite.cases)
    return {
        "runs": runs,
        "cases": cases,
        "failures_per_run": failures_per_run,
        "unstable": unstable,
        "flaky_rate": round(len(unstable) / cases, 4) if cases else 0.0,
    }


def diff_noise(report: dict) -> dict:
    results = report.get("results") or []
    diffs = [row for row in results if row.get("differences")]
    noise = [row for row in diffs if row.get("class") != "regression"]
    return {
        "diffs": len(diffs),
        "noise": len(noise),
        "diff_noise": round(len(noise) / len(diffs), 4) if diffs else 0.0,
        "by_class": {
            klass: sum(1 for row in diffs if row.get("class") == klass)
            for klass in sorted({row.get("class") for row in diffs})
        },
    }


def human_minutes(records: list[dict]) -> dict:
    values = [float(record["minutes"]) for record in records if "minutes" in record]
    if not values:
        return {"changes": 0, "median": None, "total": 0.0}
    return {
        "changes": len(values),
        "median": statistics.median(values),
        "total": sum(values),
    }


def load_human_minutes(path: str | Path) -> list[dict]:
    import json

    records = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{number}: expected a JSON object")
        records.append(row)
    return records
