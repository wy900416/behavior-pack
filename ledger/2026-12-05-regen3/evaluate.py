#!/usr/bin/env python3
"""Evaluate the pack@4 regeneration round against tests/frozen/specd.cli@4 (24 cases)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
HELD = {"TR-0011", "TR-0016", "TR-0020"}
SUITE = REPO / "tests/frozen/specd.cli@4"

sys.path.insert(0, str(REPO))
from engine.frozen import load_suite, run_suite  # noqa: E402
from engine.regenerate import compare_implementations  # noqa: E402


def display(path: Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def main() -> int:
    impls = {"a": HERE / "impl-a.py", "b": HERE / "impl-b.py"}
    suite = load_suite(SUITE)
    results: dict = {
        "suite": suite.suite_id,
        "suite_hash": suite.manifest["suite_hash"],
        "pack": suite.manifest["pack"],
    }
    for name, path in impls.items():
        run = run_suite(suite, path, root=REPO)
        failed = [f.trace for f in run.failures]
        results[name] = {
            "path": display(path),
            "cases": run.cases,
            "passed": run.cases - len(run.failures),
            "failed": failed,
            "training_failed": [t for t in failed if t not in HELD],
            "heldout_failed": [t for t in failed if t in HELD],
            "details": {f.trace: [d.detail for d in f.differences] for f in run.failures},
        }
    ambig = compare_implementations(suite, impls, root=REPO)
    results["ambiguity"] = ambig.to_dict()
    results["ambiguity_markdown"] = ambig.to_markdown()
    (HERE / "eval.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    for name in ("a", "b"):
        r = results[name]
        print(f"{name}: {r['passed']}/{r['cases']} pass; training failures={r['training_failed']}; "
              f"held-out failures={r['heldout_failed']}")
    print(f"ambiguity: {ambig.to_dict()['divergent_cases']} case(s), "
          f"{ambig.to_dict()['ambiguity_rate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
