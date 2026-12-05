#!/usr/bin/env python3
"""Evaluate the pack@2 regeneration run against tests/frozen/specd.cli@2 (23 cases).

Usage: python3 evaluate.py [--impls a=/path/a.py,b=/path/b.py]
Writes eval.json next to this file.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
HELD = {"TR-0011", "TR-0016", "TR-0020"}
DEFAULT_SUITE = "tests/frozen/specd.cli@2"

sys.path.insert(0, str(REPO))
from engine.frozen import load_suite, run_suite  # noqa: E402
from engine.regenerate import compare_implementations  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--impl", action="append", default=[])
    parser.add_argument("--suite", default=DEFAULT_SUITE)
    parser.add_argument("--out", default=str(HERE / "eval.json"))
    args = parser.parse_args(argv)
    pairs = args.impl or [
        f"a={Path('/tmp/bp-regen-v2/a/impl.py')}",
        f"b={Path('/tmp/bp-regen-v2/b/impl.py')}",
    ]
    impls = {}
    for pair in pairs:
        name, _, path = pair.partition("=")
        impls[name] = Path(path)

    suite = load_suite(REPO / args.suite)
    results: dict = {"suite": suite.suite_id, "suite_hash": suite.manifest["suite_hash"], "pack": suite.manifest["pack"]}
    for name, path in impls.items():
        if not path.is_file():
            results[name] = {"error": f"missing {path}"}
            continue
        run = run_suite(suite, path, root=REPO)
        failed = [f.trace for f in run.failures]
        results[name] = {
            "path": str(path),
            "lines": len(path.read_text(encoding="utf-8").splitlines()),
            "cases": run.cases,
            "passed": run.cases - len(run.failures),
            "failed": failed,
            "training_failed": [t for t in failed if t not in HELD],
            "heldout_failed": [t for t in failed if t in HELD],
            "details": {f.trace: [d.detail for d in f.differences] for f in run.failures},
        }

    if len(impls) >= 2 and all("error" not in results.get(n, {"error": 1}) for n in impls):
        ambig = compare_implementations(suite, impls, root=REPO)
        results["ambiguity"] = ambig.to_dict()
        results["ambiguity_markdown"] = ambig.to_markdown()

    Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name in impls:
        r = results[name]
        if "error" in r:
            print(name, r["error"])
        else:
            print(f"{name}: {r['passed']}/{r['cases']} pass ({r['lines']} lines); "
                  f"training failures={r['training_failed']}; held-out failures={r['heldout_failed']}")
    if "ambiguity" in results:
        a = results["ambiguity"]
        print(f"ambiguity: {a['divergent_cases']} case(s), {len(a['divergent_behaviors'])} behavior(s), "
              f"rate={a['ambiguity_rate']}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
