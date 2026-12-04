#!/usr/bin/env python3
"""Evaluate the two regenerated implementations against the frozen suite."""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HELD = {"TR-0011", "TR-0016", "TR-0020"}
suite_dir = REPO / "tests/frozen/specd.cli@1"

sys.path.insert(0, str(REPO))
from engine.frozen import load_suite, run_suite  # noqa: E402
from engine.regenerate import compare_implementations  # noqa: E402

suite = load_suite(suite_dir)
HERE = Path(__file__).resolve().parent
impls = {"a": HERE / "impl-a.py", "b": HERE / "impl-b.py"}
results = {}
for name, path in impls.items():
    if not path.is_file():
        results[name] = {"error": f"missing {path}"}
        continue
    run = run_suite(suite, path, root=REPO)
    failed = [f.trace for f in run.failures]
    training = [t for t in failed if t not in HELD]
    held = [t for t in failed if t in HELD]
    results[name] = {
        "path": str(path),
        "cases": run.cases,
        "passed": run.cases - len(run.failures),
        "failed": failed,
        "training_failed": training,
        "heldout_failed": held,
        "details": {f.trace: [d.detail for d in f.differences] for f in run.failures},
    }

if all("error" not in results[n] for n in ("a", "b")):
    ambig = compare_implementations(suite, impls, root=REPO)
    results["ambiguity"] = ambig.to_dict()
    results["ambiguity_markdown"] = ambig.to_markdown()

Path(__file__).with_name("eval.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
for name in ("a", "b"):
    r = results[name]
    if "error" in r:
        print(name, r["error"])
    else:
        print(f"{name}: {r['passed']}/{r['cases']} pass; training failures={r['training_failed']}; "
              f"held-out failures={r['heldout_failed']}")
if "ambiguity" in results:
    a = results["ambiguity"]
    print(f"ambiguity: {a['divergent_cases']} case(s), {len(a['divergent_behaviors'])} behavior(s), "
          f"rate={a['ambiguity_rate']}")
print("wrote eval.json")
