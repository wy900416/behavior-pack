"""behavior-pack CLI (`bp`): the thin shell over the P1/P2 engine.

Run as `python3 -m cli <command>` or `./cli/bp <command>`.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

DEFAULT_SOURCE = "legacy/specd/specd.py"


def _feature_contract(value: str | None):
    """Resolve a feature and its executable contract from the merged layout."""
    from sdd.workspace import default_feature, load_contract, resolve_feature

    feature = default_feature(REPO) if value is None else resolve_feature(REPO, value)
    contract = load_contract(REPO, feature)
    if contract is None:
        raise ValueError(f"{feature.feature_id}: no behaviors.yaml/corpus.jsonl")
    if contract.errors:
        raise ValueError("; ".join(contract.errors))
    return feature, contract


def _resolve(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else REPO / path


def _impl_map(pairs: list[str]) -> dict[str, Path]:
    implementations: dict[str, Path] = {}
    for pair in pairs:
        name, sep, path = pair.partition("=")
        if not sep or not name or not path:
            raise ValueError(f"--impl expects NAME=PATH, got {pair!r}")
        implementations[name] = _resolve(path)
    if len(implementations) < 2:
        raise ValueError("need at least two --impl values to compare")
    return implementations


def _write(text: str, out: str | None) -> None:
    if out:
        Path(out).write_text(text, encoding="utf-8")
        print(f"wrote {out}")
    else:
        sys.stdout.write(text)


def cmd_check(args) -> int:
    from engine.check import main as check_main

    contract = None
    if not (args.boundary and args.pack and args.corpus):
        _, contract = _feature_contract(args.feature)
    boundary = _resolve(args.boundary) if args.boundary else contract.boundary_path
    pack = _resolve(args.pack) if args.pack else contract.path / "behaviors.yaml"
    corpus = _resolve(args.corpus) if args.corpus else contract.corpus_path
    source = args.source or (contract.source if contract else DEFAULT_SOURCE)
    if not boundary or not pack or not corpus:
        raise ValueError("pass --feature or all of --boundary/--pack/--corpus")
    root = _resolve(contract.run_root) if contract else REPO
    argv = [str(boundary), str(pack), str(corpus), "--root", str(root), "--format", args.format]
    if args.actuals:
        argv += ["--actuals", str(_resolve(args.actuals))]
    elif source:
        argv += ["--source", str(_resolve(source))]
    else:
        raise ValueError("pass --source or add `source:` to runner.yaml")
    if args.change:
        argv += ["--change", str(_resolve(args.change))]
    known = args.known_deviations
    if known is None:
        default_ledger = REPO / "ledger/known-deviations.yaml"
        if default_ledger.is_file():
            known = str(default_ledger)
    if known:
        argv += ["--known-deviations", str(_resolve(known))]
    if args.out:
        argv += ["--out", str(_resolve(args.out))]
    return check_main(argv)


def cmd_diff(args) -> int:
    from engine.frozen import load_suite
    from engine.regenerate import compare_implementations

    contract = None
    if args.suite:
        suite_path = _resolve(args.suite)
    else:
        _, contract = _feature_contract(args.feature)
        suite_path = contract.suite_path(REPO)
        if not suite_path or not suite_path.is_dir():
            raise ValueError(f"no frozen suite at {suite_path}; run `bp freeze --feature {contract.feature_id}`")
    suite = load_suite(suite_path)
    report = compare_implementations(suite, _impl_map(args.impl), root=REPO)
    if args.format == "json":
        _write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n", args.out)
    else:
        _write(report.to_markdown(), args.out)
    return 1 if report.divergences else 0


def cmd_regen(args) -> int:
    from engine.regenerate.prompt import build_prompt
    from engine.validate import load_yaml

    contract = None
    if not (args.boundary and args.pack and args.corpus):
        _, contract = _feature_contract(args.feature)
    boundary = _resolve(args.boundary) if args.boundary else contract.boundary_path
    pack = _resolve(args.pack) if args.pack else contract.path / "behaviors.yaml"
    corpus = _resolve(args.corpus) if args.corpus else contract.corpus_path
    prompt = build_prompt(load_yaml(boundary), load_yaml(pack), str(corpus))
    if args.out:
        Path(args.out).write_text(prompt, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(prompt)
    return 0


def cmd_accept(args) -> int:
    from engine.classify import load_change
    from engine.frozen import load_suite
    from engine.frozen.audit import audit_suite_change

    change = load_change(_resolve(args.change))
    if not change.approved:
        print(f"bp: change {change.change} is {change.status}, not accepted", file=sys.stderr)
        return 1
    old = load_suite(_resolve(args.old))
    new = load_suite(_resolve(args.new))
    result = audit_suite_change(old.path, new.path, change)
    for warning in result.warnings:
        print(f"warning: {warning}")
    for error in result.errors:
        print(f"error: {error}", file=sys.stderr)
    if result.errors:
        return 1
    if args.dry_run:
        print(f"would accept {change.change}: {old.suite_id} -> {new.suite_id}")
        return 0
    ledger = Path(args.ledger) if args.ledger else (
        REPO / "ledger" / f"{date.today().isoformat()}-accept-{change.change}.md"
    )
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(
        "\n".join([
            f"# Accept {change.change}",
            "",
            f"- date: {date.today().isoformat()}",
            f"- change: {change.change} ({change.status})",
            f"- old suite: {old.suite_id} ({old.manifest['suite_hash']})",
            f"- new suite: {new.suite_id} ({new.manifest['suite_hash']})",
            f"- changed behaviors: {', '.join(sorted(result.changed_behaviors)) or '-'}",
            f"- comparator changes: {', '.join(result.comparator_changes) or '-'}",
            "- audit: 0 errors",
            "",
        ]),
        encoding="utf-8",
    )
    print(f"accepted {change.change}: {old.suite_id} -> {new.suite_id} ({ledger})")
    return 0



def _metrics_markdown(data: dict) -> str:
    lines = [
        "# Metrics",
        "",
        f"- suite: `{data['suite']}`",
        f"- cases: {data['cases']}",
        "",
    ]
    if "flaky" in data:
        flaky = data["flaky"]
        lines += [
            "## Flaky",
            "",
            f"- runs: {flaky['runs']}",
            f"- failures per run: {flaky['failures_per_run']}",
            f"- unstable: {', '.join(flaky['unstable']) or '-'}",
            f"- flaky rate: {flaky['flaky_rate']}",
            "",
        ]
    if "ambiguity" in data:
        ambiguity = data["ambiguity"]
        lines += [
            "## Ambiguity",
            "",
            f"- divergent cases: {ambiguity['divergent_cases']}",
            f"- rate: {ambiguity['ambiguity_rate']}",
            "",
        ]
    if "diff_noise" in data:
        noise = data["diff_noise"]
        lines += [
            "## Diff noise",
            "",
            f"- diffs: {noise['diffs']}",
            f"- non-regression diffs: {noise['noise']}",
            f"- diff noise: {noise['diff_noise']}",
            "",
        ]
    if "human_minutes" in data:
        minutes = data["human_minutes"]
        lines += [
            "## Human minutes",
            "",
            f"- changes: {minutes['changes']}",
            f"- median: {minutes['median']}",
            f"- total: {minutes['total']}",
            "",
        ]
    lines += ["Mutation score: not implemented (needs a mutation runner).", ""]
    return "\n".join(lines)


def cmd_metrics(args) -> int:
    from engine.frozen import load_suite
    from engine.metrics import diff_noise, flaky_rate, human_minutes, load_human_minutes
    from engine.regenerate import compare_implementations

    contract = None
    if args.suite:
        suite_path = _resolve(args.suite)
    else:
        _, contract = _feature_contract(args.feature)
        suite_path = contract.suite_path(REPO)
        if not suite_path or not suite_path.is_dir():
            raise ValueError(f"no frozen suite at {suite_path}; run `bp freeze --feature {contract.feature_id}`")
    suite = load_suite(suite_path)
    data: dict = {
        "suite": suite.suite_id,
        "cases": len(suite.cases),
        "mutation_score": None,
    }
    if args.runs:
        source = args.source or (contract.source if contract else DEFAULT_SOURCE)
        if not source:
            raise ValueError("pass --source or add `source:` to runner.yaml")
        data["flaky"] = flaky_rate(suite, _resolve(source), runs=args.runs, root=REPO)
    if args.impl:
        data["ambiguity"] = compare_implementations(suite, _impl_map(args.impl), root=REPO).to_dict()
    if args.report:
        data["diff_noise"] = diff_noise(json.loads(_resolve(args.report).read_text(encoding="utf-8")))
    if args.human_minutes:
        data["human_minutes"] = human_minutes(load_human_minutes(_resolve(args.human_minutes)))
    if not any(key in data for key in ("flaky", "ambiguity", "diff_noise", "human_minutes")):
        raise ValueError("no metric inputs; pass --runs, --impl, --report, or --human-minutes")
    if args.format == "json":
        _write(json.dumps(data, ensure_ascii=False, indent=2) + "\n", args.out)
    else:
        _write(_metrics_markdown(data), args.out)
    return 0


def cmd_freeze(args) -> int:
    from engine.frozen import generate
    from engine.validate import load_yaml

    feature, contract = _feature_contract(args.feature)
    out = _resolve(args.out) if args.out else contract.suite_path(REPO)
    if out is None:
        raise ValueError(f"{feature.feature_id}: cannot derive a suite path")
    generate(
        load_yaml(contract.boundary_path),
        load_yaml(contract.path / "behaviors.yaml"),
        contract.corpus_path,
        out,
        root=REPO,
    )
    print(f"froze {contract.suite_name} at {out}")
    return 0


def cmd_spec(args) -> int:
    """Delegate `bp spec ...` to the SDD CLI without duplicating its logic."""
    from sdd.cli import main as sdd_main

    argv = list(args.spec_args)
    return sdd_main(argv or ["--help"])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bp", description="behavior-pack + SDD CLI")
    parser.add_argument("--version", action="version", version="bp 0.1.0")
    sub = parser.add_subparsers(dest="command", required=True)

    spec = sub.add_parser("spec", help="SDD: init/new/check/trace/next/prompt/status", add_help=False)
    spec.add_argument("spec_args", nargs=argparse.REMAINDER, metavar="COMMAND")
    spec.set_defaults(func=cmd_spec)

    check = sub.add_parser("check", help="run boundary+behavior contract+corpus")
    check.add_argument("--feature")
    check.add_argument("--boundary")
    check.add_argument("--pack")
    check.add_argument("--corpus")
    check.add_argument("--source")
    check.add_argument("--actuals")
    check.add_argument("--change")
    check.add_argument("--known-deviations")
    check.add_argument("--format", choices=["json", "markdown"], default="json")
    check.add_argument("--out")
    check.set_defaults(func=cmd_check)

    diff = sub.add_parser("diff", help="compare N implementations pairwise on a frozen suite")
    diff.add_argument("--feature")
    diff.add_argument("--suite")
    diff.add_argument("--impl", action="append", required=True, metavar="NAME=PATH")
    diff.add_argument("--format", choices=["json", "markdown"], default="json")
    diff.add_argument("--out")
    diff.set_defaults(func=cmd_diff)

    regen = sub.add_parser("regen", help="emit the pack-only regeneration prompt")
    regen.add_argument("--feature")
    regen.add_argument("--boundary")
    regen.add_argument("--pack")
    regen.add_argument("--corpus")
    regen.add_argument("--out")
    regen.set_defaults(func=cmd_regen)

    accept = sub.add_parser("accept", help="audit old->new suite and write an acceptance record")
    accept.add_argument("--old", required=True)
    accept.add_argument("--new", required=True)
    accept.add_argument("--change", required=True)
    accept.add_argument("--ledger")
    accept.add_argument("--dry-run", action="store_true")
    accept.set_defaults(func=cmd_accept)

    freeze = sub.add_parser("freeze", help="freeze a feature's current behavior contract")
    freeze.add_argument("--feature")
    freeze.add_argument("--out")
    freeze.set_defaults(func=cmd_freeze)

    metrics = sub.add_parser("metrics", help="flaky / ambiguity / diff-noise / human-minutes")
    metrics.add_argument("--feature")
    metrics.add_argument("--suite")
    metrics.add_argument("--source")
    metrics.add_argument("--runs", type=int, default=0)
    metrics.add_argument("--impl", action="append", default=[], metavar="NAME=PATH")
    metrics.add_argument("--report")
    metrics.add_argument("--human-minutes")
    metrics.add_argument("--format", choices=["json", "markdown"], default="json")
    metrics.add_argument("--out")
    metrics.set_defaults(func=cmd_metrics)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "spec" and (len(argv) == 1 or argv[1] in ("-h", "--help")):
        from sdd.cli import main as sdd_main
        return sdd_main(["--help"])
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"bp: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
