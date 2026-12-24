"""behavior-pack CLI (`bp`): the thin shell over the P1/P2 engine.

Run as `python3 -m cli <command>` or `./cli/bp <command>`.

Every behavior command resolves its paths against `--root` (default: the
current directory). That is what lets the same CLI verify a checkout other than
the tool's own repository: `bp check --root /path/to/project`.

SDD commands keep their own `--root` and are passed through unchanged.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import date
from pathlib import Path

def _root(args) -> Path:
    """The project root the command operates on (default: the current directory)."""
    value = getattr(args, "root", None) or "."
    return Path(value).expanduser().resolve()


def _feature_contract(value: str | None, root: Path):
    """Resolve a feature and its executable contract from the merged layout."""
    from sdd.workspace import default_feature, load_contract, resolve_feature

    feature = default_feature(root) if value is None else resolve_feature(root, value)
    contract = load_contract(root, feature)
    if contract is None:
        raise ValueError(f"{feature.feature_id}: no behaviors.yaml/corpus.jsonl")
    if contract.errors:
        raise ValueError("; ".join(contract.errors))
    return feature, contract


def _resolve(value: str | Path, root: Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else root / path


def _display(value: str | Path, root: Path) -> str:
    """A path as the project sees it, for prompts and reports."""
    path = Path(value)
    try:
        return str(path.resolve().relative_to(root))
    except ValueError:
        return str(path)


def _impl_map(pairs: list[str], root: Path) -> dict[str, Path]:
    implementations: dict[str, Path] = {}
    for pair in pairs:
        name, sep, path = pair.partition("=")
        if not sep or not name or not path:
            raise ValueError(f"--impl expects NAME=PATH, got {pair!r}")
        implementations[name] = _resolve(path, root)
    if len(implementations) < 2:
        raise ValueError("need at least two --impl values to compare")
    return implementations


def _suite_execution_root(suite, root: Path) -> Path | None:
    """Use bundled inputs for a self-contained suite.

    `root` is the project root used to resolve command-line paths. It is also
    the execution root for historical suites that do not bundle their fixtures.
    A self-contained suite must instead resolve read-only state from its own
    directory.
    """
    return None if suite.requires else root


def _parse_interpreter_json(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"--interpreter-json is invalid JSON: {exc}") from exc
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item for item in value
    ):
        raise ValueError("--interpreter-json must be a JSON list of non-empty strings")
    return value


def _parse_runner_config_json(raw: str | None) -> dict | None:
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"--runner-config-json is invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("--runner-config-json must be a JSON object")
    return value


def _write(text: str, out: str | None, root: Path) -> None:
    if out:
        path = _resolve(out, root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path}")
    else:
        sys.stdout.write(text)


def cmd_check(args) -> int:
    from engine.check import main as check_main

    root = _root(args)
    contract = None
    if not (args.boundary and args.pack and args.corpus):
        _, contract = _feature_contract(args.feature, root)
    boundary = _resolve(args.boundary, root) if args.boundary else contract.boundary_path
    pack = _resolve(args.pack, root) if args.pack else contract.path / "behaviors.yaml"
    corpus = _resolve(args.corpus, root) if args.corpus else contract.corpus_path
    source = args.source or (contract.source if contract else "")
    if not boundary or not pack or not corpus:
        raise ValueError("pass --feature or all of --boundary/--pack/--corpus")
    if contract and contract.runner.get("python"):
        recorded = str(contract.runner["python"])
        if recorded.replace(".", "").isdigit() and recorded != platform.python_version():
            print(
                f"bp: warning: runner.yaml records Python {recorded}; "
                f"running {platform.python_version()}",
                file=sys.stderr,
            )
    run_root = _resolve(contract.run_root, root) if contract else root
    argv = [str(boundary), str(pack), str(corpus), "--root", str(run_root), "--format", args.format]
    if contract and contract.interpreter is not None:
        argv += ["--interpreter-json", json.dumps(contract.interpreter)]
    runner_config = (
        _parse_runner_config_json(args.runner_config_json)
        if args.runner_config_json is not None
        else (contract.runner_config() if contract else None)
    )
    if runner_config:
        argv += ["--runner-config-json", json.dumps(runner_config)]
    if args.actuals:
        argv += ["--actuals", str(_resolve(args.actuals, root))]
    elif source:
        argv += ["--source", str(_resolve(source, root))]
    else:
        raise ValueError("pass --source or add `source:` to runner.yaml")
    if args.change:
        argv += ["--change", str(_resolve(args.change, root))]
    known = args.known_deviations
    if known is None:
        default_ledger = root / "ledger/known-deviations.yaml"
        if default_ledger.is_file():
            known = str(default_ledger)
    if known:
        argv += ["--known-deviations", str(_resolve(known, root))]
    if args.allow_proposed:
        argv += ["--allow-proposed"]
    if args.today:
        argv += ["--today", args.today]
    if args.out:
        argv += ["--out", str(_resolve(args.out, root))]
    for trace in args.trace:
        argv += ["--trace", trace]
    for behavior in args.behavior:
        argv += ["--behavior", behavior]
    if args.limit is not None:
        argv += ["--limit", str(args.limit)]
    return check_main(argv)


def cmd_reconcile(args) -> int:
    from engine.reconcile import main as reconcile_main
    from engine.runner import is_python_runner

    root = _root(args)
    contract = None
    if not (args.boundary and args.pack and args.corpus):
        _, contract = _feature_contract(args.feature, root)
    boundary = _resolve(args.boundary, root) if args.boundary else contract.boundary_path
    pack = _resolve(args.pack, root) if args.pack else contract.path / "behaviors.yaml"
    corpus = _resolve(args.corpus, root) if args.corpus else contract.corpus_path
    source = args.source or (contract.source if contract else "")
    if not boundary or not pack or not corpus:
        raise ValueError("pass --feature or all of --boundary/--pack/--corpus")
    if not source:
        raise ValueError("pass --source or add `source:` to runner.yaml")
    run_root = _resolve(contract.run_root, root) if contract else root
    reconcile_argv = [
        str(boundary),
        str(pack),
        str(corpus),
        "--root", str(run_root),
    ]
    declared_impl = (
        contract.implementation_routes
        if (contract and contract.implementation_routes is not None)
        else (contract.implementation_commands if contract else None)
    )
    if declared_impl is not None:
        reconcile_argv += [
            "--actual-commands-json",
            json.dumps(declared_impl),
        ]
    elif contract and not is_python_runner(
        _resolve(source, root),
        contract.interpreter,
    ):
        raise ValueError(
            "non-Python runner must declare `commands` (or `routes`) in runner.yaml for reconciliation"
        )
    else:
        reconcile_argv += ["--source", str(_resolve(source, root))]
    return reconcile_main(reconcile_argv)


def cmd_diff(args) -> int:
    from engine.frozen import load_suite
    from engine.regenerate import compare_implementations

    root = _root(args)
    contract = None
    if args.suite:
        suite_path = _resolve(args.suite, root)
    else:
        _, contract = _feature_contract(args.feature, root)
        suite_path = contract.suite_path(root)
        if not suite_path or not suite_path.is_dir():
            raise ValueError(f"no frozen suite at {suite_path}; run `bp freeze --feature {contract.feature_id}`")
    suite = load_suite(suite_path)
    interpreter = (
        _parse_interpreter_json(args.interpreter_json)
        if args.interpreter_json is not None
        else (contract.interpreter if contract else None)
    )
    runner_config = (
        _parse_runner_config_json(args.runner_config_json)
        if args.runner_config_json is not None
        else (contract.runner_config() if contract else None)
    )
    report = compare_implementations(
        suite,
        _impl_map(args.impl, root),
        root=_suite_execution_root(suite, root),
        interpreter=interpreter,
        runner_config=runner_config,
    )
    if args.format == "json":
        _write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n", args.out, root)
    else:
        _write(report.to_markdown(), args.out, root)
    return 1 if report.divergences else 0


def cmd_regen(args) -> int:
    from engine.regenerate.prompt import build_prompt
    from engine.validate import load_yaml

    root = _root(args)
    contract = None
    if not (args.boundary and args.pack and args.corpus):
        _, contract = _feature_contract(args.feature, root)
    boundary = _resolve(args.boundary, root) if args.boundary else contract.boundary_path
    pack = _resolve(args.pack, root) if args.pack else contract.path / "behaviors.yaml"
    corpus = _resolve(args.corpus, root) if args.corpus else contract.corpus_path
    prompt = build_prompt(load_yaml(boundary), load_yaml(pack), _display(corpus, root))
    _write(prompt, args.out, root)
    return 0


def cmd_discover(args) -> int:
    from sdd.discover import build_prompt

    root = _root(args)
    prompt = build_prompt(root, args.feature, args.source)
    _write(prompt, args.out, root)
    return 0


def cmd_accept(args) -> int:
    from engine.classify import load_change
    from engine.frozen import load_suite
    from engine.frozen.audit import audit_suite_change

    root = _root(args)
    change = load_change(_resolve(args.change, root))
    if not change.approved:
        print(f"bp: change {change.change} is {change.status}, not accepted", file=sys.stderr)
        return 1
    old = load_suite(_resolve(args.old, root))
    new = load_suite(_resolve(args.new, root))
    # Hard-block accepting a suite whose feature spec still has unresolved open questions.
    from sdd.model import discover_features, extract_open_questions, load_feature
    from sdd.workspace import load_contract as _load_contract

    target_pack = str(new.manifest.get("pack") or "")
    for fdir in discover_features(root):
        try:
            feat = load_feature(fdir)
            con = _load_contract(root, feat)
        except Exception:  # noqa: BLE001
            continue
        if con is not None and con.pack_id and con.version is not None:
            if f"{con.pack_id}@{con.version}" == target_pack:
                beh_text = (
                    (fdir / "behaviors.yaml").read_text(encoding="utf-8")
                    if (fdir / "behaviors.yaml").is_file()
                    else ""
                )
                oqs = extract_open_questions(
                    feat.spec_body,
                    behaviors_text=beh_text,
                    spec_file=f"specs/{feat.feature_id}/spec.md",
                    behaviors_file=f"specs/{feat.feature_id}/behaviors.yaml",
                )
                if oqs:
                    for oq in oqs:
                        print(
                            f"error: {oq['location']}: unresolved open question ({oq['id']}): {oq['question']}",
                            file=sys.stderr,
                        )
                    return 1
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
    ledger = _resolve(args.ledger, root) if args.ledger else (
        root / "ledger" / f"{date.today().isoformat()}-accept-{change.change}.md"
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
        newline="\n",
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
    if "mutation" in data:
        mutation = data["mutation"]
        lines += [
            "## Mutation",
            "",
            f"- killed: {mutation['killed']}/{mutation['total']}",
            f"- mutation score: {mutation['mutation_score']}",
            "",
            "> **Human review required**: the mutation score is advisory evidence,",
            "> not an automatic gate.",
            "",
        ]
    else:
        lines += ["Mutation score: not measured (pass --mutants).", ""]
    return "\n".join(lines)


def cmd_metrics(args) -> int:
    from engine.frozen import load_suite
    from engine.metrics import diff_noise, flaky_rate, human_minutes, load_human_minutes
    from engine.mutation import load_mutations, run_mutations
    from engine.regenerate import compare_implementations

    root = _root(args)
    contract = None
    if args.suite:
        suite_path = _resolve(args.suite, root)
    else:
        _, contract = _feature_contract(args.feature, root)
        suite_path = contract.suite_path(root)
        if not suite_path or not suite_path.is_dir():
            raise ValueError(f"no frozen suite at {suite_path}; run `bp freeze --feature {contract.feature_id}`")
    suite = load_suite(suite_path)
    interpreter = (
        _parse_interpreter_json(args.interpreter_json)
        if args.interpreter_json is not None
        else (contract.interpreter if contract else None)
    )
    runner_config = (
        _parse_runner_config_json(args.runner_config_json)
        if args.runner_config_json is not None
        else (contract.runner_config() if contract else None)
    )
    data: dict = {
        "suite": suite.suite_id,
        "cases": len(suite.cases),
        "mutation_score": None,
    }
    if args.runs:
        source = args.source or (contract.source if contract else "")
        if not source:
            raise ValueError("pass --source or add `source:` to runner.yaml")
        data["flaky"] = flaky_rate(
            suite,
            _resolve(source, root),
            runs=args.runs,
            root=_suite_execution_root(suite, root),
            interpreter=interpreter,
            runner_config=runner_config,
        )
    if args.impl:
        data["ambiguity"] = compare_implementations(
            suite,
            _impl_map(args.impl, root),
            root=_suite_execution_root(suite, root),
            interpreter=interpreter,
            runner_config=runner_config,
        ).to_dict()
    if args.report:
        data["diff_noise"] = diff_noise(json.loads(_resolve(args.report, root).read_text(encoding="utf-8")))
    if args.human_minutes:
        data["human_minutes"] = human_minutes(load_human_minutes(_resolve(args.human_minutes, root)))
    if args.mutants:
        source = args.source or (contract.source if contract else "")
        if not source:
            raise ValueError("--mutants needs --source or a runner.yaml source")
        data["mutation"] = run_mutations(
            _resolve(source, root), suite,
            load_mutations(_resolve(args.mutants, root)),
            root=_suite_execution_root(suite, root),
            project_root=root,
            interpreter=interpreter,
            runner_config=runner_config,
        )
        data["mutation_score"] = data["mutation"]["mutation_score"]
    elif getattr(args, "auto_mutants", False):
        from engine.mutation import run_auto_mutations

        source = args.source or (contract.source if contract else "")
        if not source:
            raise ValueError("--auto-mutants needs --source or a runner.yaml source")
        data["mutation"] = run_auto_mutations(
            _resolve(source, root),
            suite,
            root=_suite_execution_root(suite, root),
            project_root=root,
            interpreter=interpreter,
            runner_config=runner_config,
        )
        data["mutation_score"] = data["mutation"]["mutation_score"]
    if "mutation" in data:
        mutation = data["mutation"]
        print(
            f"!! mutation score {mutation['mutation_score']} "
            f"({mutation['killed']}/{mutation['total']} killed): "
            "advisory evidence; a human reviews it before acceptance",
            file=sys.stderr,
        )
    if not any(key in data for key in ("flaky", "ambiguity", "diff_noise", "human_minutes", "mutation")):
        raise ValueError("no metric inputs; pass --runs, --impl, --report, --human-minutes, --mutants, or --auto-mutants")
    if args.format == "json":
        _write(json.dumps(data, ensure_ascii=False, indent=2) + "\n", args.out, root)
    else:
        _write(_metrics_markdown(data), args.out, root)
    min_score = getattr(args, "min_mutation_score", None)
    if min_score is not None:
        if not (0.0 <= min_score <= 1.0):
            raise ValueError(f"--min-mutation-score must be between 0.0 and 1.0, got {min_score}")
        score = data.get("mutation_score")
        if score is None or float(score) + 1e-12 < min_score:
            print(
                f"error: mutation score {score!r} is below --min-mutation-score {min_score}",
                file=sys.stderr,
            )
            return 1
    return 0


def cmd_obligations(args) -> int:
    """Plan verification obligations without executing their methods."""
    from engine.obligations import plan_obligations, render

    plan = plan_obligations(
        _root(args),
        base=args.base,
        head=args.head,
        policy_path=args.policy,
        declaration_paths=args.declaration,
    )
    _write(render(plan, args.format), args.out, _root(args))
    return 0 if plan["mapping"]["complete"] else 1


def cmd_protect(args) -> int:
    from engine.protection import main as protection_main

    argv = ["--root", str(_root(args)), "--format", args.format]
    if args.pre_approval:
        argv += ["--pre-approval", args.pre_approval]
    if args.approval:
        argv += ["--approval", args.approval]
    if args.base:
        argv += ["--base", args.base]
    if args.head:
        argv += ["--head", args.head]
    return protection_main(argv)


def cmd_gate(args) -> int:
    from engine.gate import run_gate

    root = _root(args)
    report = run_gate(
        root,
        base=args.base,
        head=args.head,
        max_unverified=args.max_unverified,
        min_verified_ratio=args.min_verified_ratio,
        features=args.feature,
        holdout=args.holdout,
        checkout_head=args.checkout_head,
        auto_mutants=args.auto_mutants,
        min_mutation_score=args.min_mutation_score,
    )
    if args.format == "json":
        _write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n", args.out, root)
    else:
        _write(report.to_markdown(), args.out, root)
    return report.exit_code


def cmd_freeze(args) -> int:
    from engine.frozen import generate
    from engine.frozen.generator import strip_holdout_traces
    from engine.validate import load_yaml
    from sdd.model import extract_open_questions

    root = _root(args)
    feature, contract = _feature_contract(args.feature, root)
    # Hard-block freezing specs with unresolved open questions (QG-04).
    beh_path = contract.path / "behaviors.yaml"
    beh_text = beh_path.read_text(encoding="utf-8") if beh_path.is_file() else ""
    oqs = extract_open_questions(
        feature.spec_body,
        behaviors_text=beh_text,
        spec_file=f"specs/{feature.feature_id}/spec.md",
        behaviors_file=f"specs/{feature.feature_id}/behaviors.yaml",
    )
    if oqs:
        for oq in oqs:
            print(
                f"error: {oq['location']}: unresolved open question ({oq['id']}): {oq['question']}",
                file=sys.stderr,
            )
        return 1

    # Strip private holdout traces before generating the frozen suite.
    holdout_out = _resolve(args.holdout_out, root) if args.holdout_out else None
    holdout_info = strip_holdout_traces(
        contract.path,
        holdout_out,
        require_holdout=bool(args.require_holdout),
    )
    if holdout_info["stripped_now"]:
        print(
            f"stripped {holdout_info['stripped_now']} holdout trace(s) to {holdout_info['holdout_out']}",
            file=sys.stderr,
        )
        # Reload contract after public corpus.jsonl / behaviors.yaml rewrite.
        feature, contract = _feature_contract(args.feature, root)

    out = _resolve(args.out, root) if args.out else contract.suite_path(root)
    if out is None:
        raise ValueError(f"{feature.feature_id}: cannot derive a suite path")
    frozen_root = (root / "tests" / "frozen").resolve()
    if out.resolve().parent == frozen_root and out.name != contract.suite_name:
        raise ValueError(
            f"suite directory {out.name!r} does not match behaviors.yaml suite "
            f"{contract.suite_name!r}; align `version` and the change scope instead of "
            "renaming the suite"
        )
    boundary = load_yaml(contract.boundary_path)
    pack = load_yaml(contract.path / "behaviors.yaml")
    if getattr(args, "verify_discriminating", False):
        from engine.discriminating import verify_discriminating

        disc_errors = verify_discriminating(
            boundary,
            pack,
            contract.corpus_path,
            root=root,
            runner_config=contract.runner_config() or None,
        )
        if disc_errors:
            for err in disc_errors:
                print(f"error: {err}", file=sys.stderr)
            return 1
    for warning in _freeze_change_warnings(root, contract):
        print(f"bp: warning: {warning}", file=sys.stderr)
    generate(
        boundary,
        pack,
        contract.corpus_path,
        out,
        root=root,
    )
    print(f"froze {contract.suite_name} at {out}")
    return 0


def _freeze_change_warnings(root: Path, contract) -> list[str]:
    """Warn when live pack changes have no matching change scope."""
    from engine.validate import safe_load_yaml

    changes_dir = root / "changes"
    if not changes_dir.is_dir() or not contract.pack_id or contract.version is None:
        return []
    live = f"{contract.pack_id}@{contract.version}"
    same_pack: list[str] = []
    matched = False
    for path in sorted(changes_dir.glob("*.yaml")):
        try:
            data = safe_load_yaml(path.read_text(encoding="utf-8")) or {}
        except Exception:  # noqa: BLE001 - an unrelated malformed change is not a freeze blocker
            continue
        if not isinstance(data, dict):
            continue
        pack_ref = str(data.get("pack") or "").strip()
        pack_id, separator, _ = pack_ref.rpartition("@")
        if not separator or pack_id != contract.pack_id:
            continue
        change_id = str(data.get("change") or path.stem).strip()
        status = str(data.get("status") or "unknown").strip()
        same_pack.append(f"{change_id}->{pack_ref} ({status})")
        if pack_ref == live and status in {"proposed", "accepted"}:
            matched = True
    if not same_pack or matched:
        return []
    return [
        f"pack {live} has no matching change scope ({', '.join(same_pack)})",
        "align `version` in behaviors.yaml and the change's `pack` before running `bp accept`",
    ]


def cmd_adopt(args) -> int:
    from sdd.adopt import adopt, format_text

    result = adopt(
        _root(args),
        owner=args.owner,
        dry_run=args.dry_run,
        force=args.force,
    )
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        sys.stdout.write(format_text(result))
    return 0


def cmd_spec(args) -> int:
    """Delegate `bp spec ...` to the SDD CLI."""
    from sdd.cli import main as sdd_main

    argv = list(args.spec_args)
    return sdd_main(argv or ["--help"])


def _add_behavior_commands(sub) -> None:
    check = sub.add_parser("check", help="run boundary+behavior contract+corpus")
    check.add_argument("--root", default=".", help="project root (default: current directory)")
    check.add_argument("--feature")
    check.add_argument("--boundary")
    check.add_argument("--pack")
    check.add_argument("--corpus")
    check.add_argument("--source")
    check.add_argument(
        "--runner-config-json",
        help="JSON object configuring protocol/HTTP runner settings",
    )
    check.add_argument("--actuals")
    check.add_argument("--change")
    check.add_argument("--known-deviations")
    check.add_argument("--allow-proposed", action="store_true",
                       help="exit 0 for declared changes whose scope is still proposed")
    check.add_argument("--today", help="ISO date for known-deviation expiry review (default: today)")
    check.add_argument("--format", choices=["json", "markdown"], default="json")
    check.add_argument("--out")
    check.add_argument("--trace", action="append", default=[], metavar="TRACE_ID",
                       help="run only this trace id (repeatable)")
    check.add_argument("--behavior", action="append", default=[], metavar="BEHAVIOR_ID",
                       help="run only traces for this behavior (repeatable)")
    check.add_argument("--limit", type=int, metavar="N",
                       help="run at most N selected traces in corpus order")
    check.set_defaults(func=cmd_check)

    reconcile = sub.add_parser(
        "reconcile",
        help="reconcile declared commands/outcomes/behaviors/stores with the implementation and corpus",
    )
    reconcile.add_argument("--root", default=".", help="project root (default: current directory)")
    reconcile.add_argument("--feature")
    reconcile.add_argument("--boundary")
    reconcile.add_argument("--pack")
    reconcile.add_argument("--corpus")
    reconcile.add_argument("--source")
    reconcile.set_defaults(func=cmd_reconcile)

    diff = sub.add_parser("diff", help="compare N implementations pairwise on a frozen suite")
    diff.add_argument("--root", default=".", help="project root (default: current directory)")
    diff.add_argument("--feature")
    diff.add_argument("--suite")
    diff.add_argument("--impl", action="append", required=True, metavar="NAME=PATH")
    diff.add_argument(
        "--interpreter-json",
        help="JSON argv prefix placed before each implementation (overrides runner.yaml)",
    )
    diff.add_argument(
        "--runner-config-json",
        help="JSON object configuring protocol/HTTP runner settings",
    )
    diff.add_argument("--format", choices=["json", "markdown"], default="json")
    diff.add_argument("--out")
    diff.set_defaults(func=cmd_diff)

    regen = sub.add_parser("regen", help="emit the pack-only regeneration prompt")
    regen.add_argument("--root", default=".", help="project root (default: current directory)")
    regen.add_argument("--feature")
    regen.add_argument("--boundary")
    regen.add_argument("--pack")
    regen.add_argument("--corpus")
    regen.add_argument("--out")
    regen.set_defaults(func=cmd_regen)

    discover = sub.add_parser(
        "discover",
        help="emit a brownfield prompt that turns an existing implementation into a behavior baseline",
    )
    discover.add_argument("--root", default=".", help="project root (default: current directory)")
    discover.add_argument("--feature", required=True)
    discover.add_argument("--source", help="existing entrypoint or adapter (default: runner.yaml source)")
    discover.add_argument("--out")
    discover.set_defaults(func=cmd_discover)

    accept = sub.add_parser("accept", help="audit old->new suite and write an acceptance record")
    accept.add_argument("--root", default=".", help="project root (default: current directory)")
    accept.add_argument("--old", required=True)
    accept.add_argument("--new", required=True)
    accept.add_argument("--change", required=True)
    accept.add_argument("--ledger")
    accept.add_argument("--dry-run", action="store_true")
    accept.set_defaults(func=cmd_accept)

    freeze = sub.add_parser("freeze", help="freeze a feature's current behavior contract")
    freeze.add_argument("--root", default=".", help="project root (default: current directory)")
    freeze.add_argument("--feature")
    freeze.add_argument("--out")
    freeze.add_argument("--holdout-out", help="external JSONL path for stripped holdout traces")
    freeze.add_argument(
        "--require-holdout",
        action="store_true",
        help="require every behavior to have at least one holdout trace",
    )
    freeze.add_argument(
        "--verify-discriminating",
        action="store_true",
        help="verify every behavior's public traces kill trivial stubs",
    )
    freeze.set_defaults(func=cmd_freeze)

    metrics = sub.add_parser("metrics", help="flaky / ambiguity / diff-noise / human-minutes")
    metrics.add_argument("--root", default=".", help="project root (default: current directory)")
    metrics.add_argument("--feature")
    metrics.add_argument("--suite")
    metrics.add_argument("--source")
    metrics.add_argument("--runs", type=int, default=0)
    metrics.add_argument("--impl", action="append", default=[], metavar="NAME=PATH")
    metrics.add_argument(
        "--interpreter-json",
        help="JSON argv prefix placed before implementation(s) (overrides runner.yaml)",
    )
    metrics.add_argument(
        "--runner-config-json",
        help="JSON object configuring protocol/HTTP runner settings",
    )
    metrics.add_argument("--report")
    metrics.add_argument("--human-minutes")
    metrics.add_argument("--mutants", help="mutation YAML; requires --source or runner.yaml")
    metrics.add_argument(
        "--auto-mutants",
        action="store_true",
        help="generate deterministic AST mutants for Python source",
    )
    metrics.add_argument(
        "--min-mutation-score",
        type=float,
        help="exit 1 if mutation score is below R (0.0-1.0)",
    )
    metrics.add_argument("--format", choices=["json", "markdown"], default="json")
    metrics.add_argument("--out")
    metrics.set_defaults(func=cmd_metrics)

    obligations = sub.add_parser(
        "obligations",
        help="plan obligations for a Git change set without running verification methods",
    )
    obligations_sub = obligations.add_subparsers(
        dest="obligations_command", required=True
    )
    obligation_plan = obligations_sub.add_parser(
        "plan",
        help="map changed paths to declared surfaces and required methods",
    )
    obligation_plan.add_argument(
        "--root", default=".", help="repository root (default: current directory)"
    )
    obligation_plan.add_argument(
        "--base", required=True, help="Git object at the base side of the change"
    )
    obligation_plan.add_argument(
        "--head", default="HEAD", help="candidate Git object (default: HEAD)"
    )
    obligation_plan.add_argument(
        "--policy", required=True, help="verification policy YAML supplied by the caller"
    )
    obligation_plan.add_argument(
        "--declaration",
        action="append",
        required=True,
        metavar="PATH",
        help="candidate declaration path; repeat for more than one feature",
    )
    obligation_plan.add_argument(
        "--format", choices=["json", "markdown"], default="json"
    )
    obligation_plan.add_argument("--out")
    obligation_plan.set_defaults(func=cmd_obligations)

    protect = sub.add_parser(
        "protect",
        help="CI guard: audit base→candidate suite changes, deviations, and approval records",
    )
    protect.add_argument("--root", default=".", help="repository root")
    protect.add_argument("--pre-approval", help="pre-approval base git ref for three-stage lineage check")
    protect.add_argument("--approval", help="approval commit git ref (Commit 1) for three-stage lineage check")
    protect.add_argument("--base", help="trusted base (or contract) git ref")
    protect.add_argument("--head", default="HEAD", help="candidate git ref")
    protect.add_argument("--format", choices=["json", "markdown"], default="json")
    protect.set_defaults(func=cmd_protect)

    gate = sub.add_parser(
        "gate",
        help="run protect (optional), strict spec check, and check/reconcile/frozen for all accepted features",
    )
    gate.add_argument("--root", default=".", help="repository root (default: current directory)")
    gate.add_argument("--base", help="optional trusted base git ref for bp protect")
    gate.add_argument("--head", default=None, help="candidate git ref (exports clean tree when specified)")
    gate.add_argument(
        "--feature",
        action="append",
        default=[],
        metavar="FEATURE_ID",
        help="include a candidate feature not yet accepted on roadmap (repeatable)",
    )
    gate.add_argument(
        "--holdout",
        metavar="JSONL_OR_DIR",
        help="external private holdout corpus JSONL file or directory",
    )
    gate.add_argument(
        "--checkout-head",
        action="store_true",
        default=None,
        help="export exact --head Git tree into a clean temp dir for dynamic checks",
    )
    gate.add_argument(
        "--no-checkout-head",
        action="store_false",
        dest="checkout_head",
        help="run dynamic checks directly on the working tree",
    )
    gate.add_argument(
        "--auto-mutants",
        action="store_true",
        help="run deterministic AST auto-mutants against each feature's frozen suite",
    )
    gate.add_argument(
        "--min-mutation-score",
        type=float,
        help="fail if mutation score is below R (0.0-1.0)",
    )
    gate.add_argument("--max-unverified", type=int, help="fail if unverified must FR count exceeds N")
    gate.add_argument(
        "--min-verified-ratio",
        type=float,
        help="fail if verified / (verified + unverified) must FR ratio is below R (0.0-1.0)",
    )
    gate.add_argument("--format", choices=["json", "markdown"], default="json")
    gate.add_argument("--out")
    gate.set_defaults(func=cmd_gate)

    adopt = sub.add_parser(
        "adopt",
        help="install behavior-pack workspace and Copilot CLI guidance in an existing repository",
    )
    adopt.add_argument("--root", default=".", help="project root (default: current directory)")
    adopt.add_argument("--owner", default="unassigned", help="owner recorded in the constitution")
    adopt.add_argument("--dry-run", action="store_true", help="show changes without writing")
    adopt.add_argument(
        "--force",
        action="store_true",
        help="replace an unmanaged generated agent or skill at the same path",
    )
    adopt.add_argument("--json", action="store_true", help="emit a machine-readable adoption report")
    adopt.set_defaults(func=cmd_adopt)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bp", description="behavior-pack + SDD CLI")
    parser.add_argument("--version", action="version", version="bp 0.2.0")
    sub = parser.add_subparsers(dest="command", required=True)

    spec = sub.add_parser("spec", help="SDD: init/new/check/trace/next/prompt/status", add_help=False)
    spec.add_argument("spec_args", nargs=argparse.REMAINDER, metavar="COMMAND")
    spec.set_defaults(func=cmd_spec)

    _add_behavior_commands(sub)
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
