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
    if contract and contract.implementation_commands is not None:
        reconcile_argv += [
            "--actual-commands-json",
            json.dumps(contract.implementation_commands),
        ]
    elif contract and not is_python_runner(
        _resolve(source, root),
        contract.interpreter,
    ):
        raise ValueError(
            "non-Python runner must declare `commands` in runner.yaml for reconciliation"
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
    report = compare_implementations(
        suite,
        _impl_map(args.impl, root),
        root=_suite_execution_root(suite, root),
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
        )
    if args.impl:
        data["ambiguity"] = compare_implementations(
            suite,
            _impl_map(args.impl, root),
            root=_suite_execution_root(suite, root),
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
            interpreter=contract.interpreter if contract else None,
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
        raise ValueError("no metric inputs; pass --runs, --impl, --report, --human-minutes, or --mutants")
    if args.format == "json":
        _write(json.dumps(data, ensure_ascii=False, indent=2) + "\n", args.out, root)
    else:
        _write(_metrics_markdown(data), args.out, root)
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


def cmd_evidence(args) -> int:
    """Record or verify content-addressed verification evidence."""
    from engine.evidence import (
        EvidenceError,
        collect_all_evidence,
        collect_evidence,
        verify_evidence_record,
        write_evidence,
    )
    from sdd.workspace import default_feature, resolve_feature

    root = _root(args)
    try:
        today = date.fromisoformat(args.today) if getattr(args, "today", None) else None
    except ValueError as exc:
        print(f"bp: error: --today: {exc}", file=sys.stderr)
        return 2
    if args.evidence_command == "record":
        if getattr(args, "all", False):
            bad_flags = []
            if args.feature:
                bad_flags.append("--feature")
            if args.out:
                bad_flags.append("--out")
            if args.trace:
                bad_flags.append("--trace")
            if args.behavior:
                bad_flags.append("--behavior")
            if args.limit is not None:
                bad_flags.append("--limit")
            if args.change:
                bad_flags.append("--change")
            if args.allow_proposed:
                bad_flags.append("--allow-proposed")
            if bad_flags:
                print(
                    "bp: error: --all cannot be combined with "
                    + ", ".join(bad_flags),
                    file=sys.stderr,
                )
                return 2
            try:
                summary = collect_all_evidence(
                    root,
                    out_dir=args.out_dir or "ledger/evidence",
                    exceptions_path=args.exceptions,
                    known_deviations_path=args.known_deviations,
                    today=today,
                )
            except (EvidenceError, OSError, ValueError) as exc:
                print(f"bp: error: {exc}", file=sys.stderr)
                return 2
            for item in summary["records"]:
                if item.get("evidence_id"):
                    print(
                        f"recorded {item['feature']} evidence {item['evidence_id']} "
                        f"({item.get('status')}; "
                        f"ordinary={str(bool(item.get('ordinary'))).lower()}) "
                        f"at {item.get('path')}"
                    )
                else:
                    print(
                        f"error: {item.get('feature')}: {item.get('error')}",
                        file=sys.stderr,
                    )
                for error in item.get("errors") or []:
                    print(f"error: {item['feature']}: {error}", file=sys.stderr)
                if item.get("review_required"):
                    print(
                        f"warning: {item['feature']}: mutation survivors require "
                        "human review (advisory, not an automatic gate)",
                        file=sys.stderr,
                    )
            counts = summary["summary"]
            print(
                f"{counts['features']} accepted feature(s): "
                f"{counts['recorded']} recorded, {counts['eligible']} eligible, "
                f"{counts['failed']} failed"
            )
            if summary["ok"]:
                return 0
            return 1 if counts["input_errors"] == 0 else 2
        if args.out_dir:
            print("bp: error: --out-dir is only valid with --all", file=sys.stderr)
            return 2
        try:
            feature = (
                default_feature(root)
                if args.feature is None
                else resolve_feature(root, args.feature)
            )
            out = _resolve(args.out, root) if args.out else (
                root / "ledger" / "evidence" / f"{feature.feature_id}.json"
            )
            record = collect_evidence(
                root,
                feature.feature_id,
                out_path=out,
                trace_ids=args.trace,
                behaviors=args.behavior,
                limit=args.limit,
                change_path=args.change,
                known_deviations_path=args.known_deviations,
                exceptions_path=args.exceptions,
                allow_proposed=args.allow_proposed,
                today=today,
            )
        except (EvidenceError, OSError, ValueError) as exc:
            print(f"bp: error: {exc}", file=sys.stderr)
            return 2
        write_evidence(record, out)
        result = record.get("result") or {}
        print(
            f"recorded {feature.feature_id} evidence {record['evidence_id']} "
            f"({result.get('status')}; ordinary={str(bool(result.get('ordinary'))).lower()}) "
            f"at {out}"
        )
        if result.get("errors"):
            for error in result["errors"]:
                print(f"error: {error}", file=sys.stderr)
        for check in record.get("checks") or []:
            if check.get("advisory") and check.get("status") == "review":
                summary = check.get("summary") or {}
                print(
                    f"warning: {check.get('name')}: "
                    f"{summary.get('survived', 0)} surviving mutant(s) "
                    f"(score {summary.get('mutation_score')}); human review required "
                    "(advisory, not an automatic gate)",
                    file=sys.stderr,
                )
        return 0 if result.get("acceptance_eligible") else 1

    path = _resolve(args.evidence, root) if args.evidence else None
    if path is None:
        if not args.feature:
            print("bp: error: pass --feature or --evidence", file=sys.stderr)
            return 2
        feature = resolve_feature(root, args.feature)
        path = root / "ledger" / "evidence" / f"{feature.feature_id}.json"
    if not path.is_file():
        print(f"bp: error: evidence file not found: {path}", file=sys.stderr)
        return 2
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        verification = verify_evidence_record(
            record,
            root,
            args.feature,
            evidence_path=path,
            exceptions_path=args.exceptions,
            today=today,
        )
    except (EvidenceError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"bp: error: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        _write(
            json.dumps(
                verification.to_dict(), ensure_ascii=False, indent=2, sort_keys=True,
            ) + "\n",
            None,
            root,
        )
    else:
        lines = [
            f"# Evidence verification: {verification.feature}",
            "",
            f"- decision: `{verification.decision}`",
            f"- ordinary: `{str(verification.ordinary).lower()}`",
            f"- evidence: `{verification.evidence_id or '-'}`",
            f"- kind: `{verification.kind}`",
            f"- selection: `{len(verification.selection.get('selected') or [])}/"
            f"{verification.selection.get('total')}` (full={verification.selection.get('full')})",
            "",
            "## Errors",
            "",
        ]
        lines += [f"- {error}" for error in verification.errors] or ["None."]
        _write("\n".join(lines) + "\n", None, root)
    return 0 if verification.ok else 1


def cmd_protect(args) -> int:
    from engine.protection import main as protection_main

    argv = ["--root", str(_root(args)), "--base", args.base, "--head", args.head, "--format", args.format]
    return protection_main(argv)


def cmd_hostcheck(args) -> int:
    from scripts.hostprotection import main as host_main

    argv = ["--root", str(_root(args))]
    if args.repo:
        argv += ["--repo", args.repo]
    if args.branch:
        argv += ["--branch", args.branch]
    if args.environment:
        argv += ["--environment", args.environment]
    if args.state:
        argv += ["--state", str(_resolve(args.state, _root(args)))]
    if args.json:
        argv += ["--json"]
    return host_main(argv)


def cmd_freeze(args) -> int:
    from engine.frozen import generate
    from engine.validate import load_yaml

    root = _root(args)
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
    for warning in _freeze_change_warnings(root, contract):
        print(f"bp: warning: {warning}", file=sys.stderr)
    generate(
        load_yaml(contract.boundary_path),
        load_yaml(contract.path / "behaviors.yaml"),
        contract.corpus_path,
        out,
        root=root,
    )
    print(f"froze {contract.suite_name} at {out}")
    return 0


def _freeze_change_warnings(root: Path, contract) -> list[str]:
    """Warn when live pack changes have no matching change scope."""
    import yaml

    changes_dir = root / "changes"
    if not changes_dir.is_dir() or not contract.pack_id or contract.version is None:
        return []
    live = f"{contract.pack_id}@{contract.version}"
    same_pack: list[str] = []
    matched = False
    for path in sorted(changes_dir.glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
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


def _cmd_spec_gate(args) -> int:
    """Evaluate the acceptance policy for `bp spec gate`."""
    from engine.acceptance import (
        build_acceptance_record,
        evaluate_acceptance,
        evaluate_all_acceptance,
        verify_acceptance_record,
        write_acceptance_record,
    )
    from sdd.check import CheckError
    from sdd.model import ArtifactError

    try:
        today = date.fromisoformat(args.today) if args.today else None
    except ValueError as exc:
        print(f"bp spec: error: --today: {exc}", file=sys.stderr)
        return 2
    if args.all:
        if args.feature or args.evidence:
            print(
                "bp spec: error: --all cannot be combined with FEATURE or --evidence",
                file=sys.stderr,
            )
            return 2
        if args.record and args.verify_record:
            print(
                "bp spec: error: --record and --verify-record cannot be combined",
                file=sys.stderr,
            )
            return 2
        root = Path(args.root).expanduser().resolve()
        if args.verify_record:
            record_path = Path(args.verify_record)
            if not record_path.is_absolute():
                record_path = root / record_path
            try:
                record = json.loads(record_path.read_text(encoding="utf-8"))
                verification = verify_acceptance_record(
                    record,
                    root,
                    evidence_dir=args.evidence_dir,
                    exceptions_path=args.exceptions,
                    record_path=record_path,
                    today=today,
                )
            except (ArtifactError, CheckError, OSError, ValueError, json.JSONDecodeError) as exc:
                print(f"bp spec: error: {exc}", file=sys.stderr)
                return 2
            if args.json:
                sys.stdout.write(
                    json.dumps(
                        verification.to_dict(),
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    ) + "\n"
                )
            else:
                print(
                    f"acceptance record: "
                    f"{'accepted (ordinary)' if verification.ordinary else 'accepted with exceptions' if verification.ok else 'rejected'}"
                )
                print(f"record id: {verification.record_id or '-'}")
                print(f"issuer: {verification.issuer_kind or '-'}")
                for error in verification.errors:
                    print(f"error: {error}", file=sys.stderr)
                print(
                    "authority: local verification only; issuer identity and "
                    "storage trust must be enforced by the repository host"
                )
            return 0 if verification.ok else 1
        try:
            report = evaluate_all_acceptance(
                root,
                evidence_dir=args.evidence_dir or "ledger/evidence",
                exceptions_path=args.exceptions,
                today=today,
            )
        except (ArtifactError, CheckError, ValueError) as exc:
            print(f"bp spec: error: {exc}", file=sys.stderr)
            return 2
        if args.record:
            record_path = Path(args.record)
            if not record_path.is_absolute():
                record_path = root / record_path
            record = build_acceptance_record(
                root,
                report,
                evidence_dir=args.evidence_dir or "ledger/evidence",
                record_path=record_path,
            )
            write_acceptance_record(record, record_path)
            try:
                display = record_path.resolve().relative_to(root).as_posix()
            except ValueError:
                display = str(record_path)
            report["acceptance_record"] = {
                "path": display,
                "record_id": record["record_id"],
                "issuer_kind": record["issuer"]["kind"],
            }
        if args.json:
            sys.stdout.write(
                json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            )
        else:
            summary = report["summary"]
            print(
                f"acceptance gate: {summary['features']} accepted feature(s), "
                f"{summary['accepted']} accepted, "
                f"{summary['accepted_with_exceptions']} accepted with exceptions, "
                f"{summary['rejected']} rejected"
            )
            for item in report["features"]:
                label = (
                    "accepted (ordinary)" if item.get("ordinary")
                    else "accepted with exceptions" if item.get("ok")
                    else "rejected"
                )
                print(
                    f"{item['feature']} [{item.get('kind', 'unknown')}]: {label} "
                    f"(evidence={item.get('evidence_id') or '-'})"
                )
                for error in item.get("errors") or []:
                    print(f"error: {item['feature']}: {error}", file=sys.stderr)
                for check in item.get("checks") or []:
                    if check.get("advisory") and check.get("status") == "review":
                        print(
                            f"warning: {item['feature']}: {check.get('name')} has "
                            "mutation survivors requiring human review (advisory)",
                            file=sys.stderr,
                        )
            print(f"evidence dir: {report['evidence_dir']}")
            if report.get("acceptance_record"):
                record = report["acceptance_record"]
                print(
                    f"acceptance record: {record['path']} "
                    f"({record['record_id']}; issuer={record['issuer_kind']})"
                )
            print(f"authority: {report['authority']}")
        return 0 if report["ok"] else 1
    if not args.feature:
        print("bp spec: error: pass FEATURE or --all", file=sys.stderr)
        return 2
    if args.evidence_dir:
        print(
            "bp spec: error: --evidence-dir is only valid with --all",
            file=sys.stderr,
        )
        return 2
    if args.record or args.verify_record:
        print(
            "bp spec: error: --record/--verify-record are only valid with --all",
            file=sys.stderr,
        )
        return 2
    try:
        decision = evaluate_acceptance(
            Path(args.root).expanduser().resolve(),
            args.feature,
            evidence_path=args.evidence,
            exceptions_path=args.exceptions,
            today=today,
        )
    except (ArtifactError, CheckError, ValueError) as exc:
        print(f"bp spec: error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        sys.stdout.write(
            json.dumps(decision.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        )
    else:
        label = (
            "accepted (ordinary)" if decision.ordinary
            else "accepted with exceptions" if decision.ok
            else "rejected"
        )
        print(f"{decision.feature} [{decision.kind}]: {label}")
        if decision.exceptions:
            for item in decision.exceptions:
                print(
                    f"exception {item.get('kind')}:{item.get('id')} "
                    f"check={item.get('check') or '-'} "
                    f"owner={item.get('owner') or '-'} "
                    f"expires={item.get('expires') or '-'}"
                )
        for error in decision.errors:
            print(f"error: {error}", file=sys.stderr)
        for check in decision.checks:
            if check.get("advisory") and check.get("status") == "review":
                print(
                    f"warning: {check.get('name')} has mutation survivors requiring "
                    "human review (advisory)",
                    file=sys.stderr,
                )
        print(f"policy: {decision.policy}")
        print(f"authority: {decision.authority}")
    return 0 if decision.ok else 1


def cmd_spec(args) -> int:
    """Delegate `bp spec ...` to the SDD CLI and inject acceptance hooks."""
    from engine.acceptance import evaluate_acceptance
    from sdd.cli import main as sdd_main

    argv = list(args.spec_args)
    return sdd_main(
        argv or ["--help"],
        gate_handler=_cmd_spec_gate,
        acceptance_evaluator=evaluate_acceptance,
    )


def _add_behavior_commands(sub) -> None:
    check = sub.add_parser("check", help="run boundary+behavior contract+corpus")
    check.add_argument("--root", default=".", help="project root (default: current directory)")
    check.add_argument("--feature")
    check.add_argument("--boundary")
    check.add_argument("--pack")
    check.add_argument("--corpus")
    check.add_argument("--source")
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
    freeze.set_defaults(func=cmd_freeze)

    metrics = sub.add_parser("metrics", help="flaky / ambiguity / diff-noise / human-minutes")
    metrics.add_argument("--root", default=".", help="project root (default: current directory)")
    metrics.add_argument("--feature")
    metrics.add_argument("--suite")
    metrics.add_argument("--source")
    metrics.add_argument("--runs", type=int, default=0)
    metrics.add_argument("--impl", action="append", default=[], metavar="NAME=PATH")
    metrics.add_argument("--report")
    metrics.add_argument("--human-minutes")
    metrics.add_argument("--mutants", help="mutation YAML; requires --source or runner.yaml")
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

    evidence = sub.add_parser(
        "evidence",
        help="record or verify content-addressed verification evidence",
    )
    evidence_sub = evidence.add_subparsers(dest="evidence_command", required=True)
    record = evidence_sub.add_parser(
        "record",
        help="run built-in checks and bind their results to the exact inputs",
    )
    record.add_argument("--root", default=".", help="project root (default: current directory)")
    record.add_argument("--feature")
    record.add_argument(
        "--all",
        action="store_true",
        help="record full evidence for every feature whose spec status is `accepted`",
    )
    record.add_argument(
        "--out",
        help="evidence JSON output (default: ledger/evidence/<feature>.json)",
    )
    record.add_argument(
        "--out-dir",
        help="per-feature evidence directory for --all (default: ledger/evidence)",
    )
    record.add_argument("--change", help="change scope YAML for the classification preview")
    record.add_argument("--known-deviations", help="known-deviations ledger YAML")
    record.add_argument("--exceptions", help="authorized exception ledger YAML")
    record.add_argument(
        "--allow-proposed",
        action="store_true",
        help="record a non-accepting proposed-scope preview",
    )
    record.add_argument(
        "--trace", action="append", default=[], metavar="TRACE_ID",
        help="filtered inner-loop run (never acceptance evidence)",
    )
    record.add_argument(
        "--behavior", action="append", default=[], metavar="BEHAVIOR_ID",
        help="filtered inner-loop run (never acceptance evidence)",
    )
    record.add_argument(
        "--limit", type=int, metavar="N",
        help="filtered inner-loop run (never acceptance evidence)",
    )
    record.add_argument("--today", help="ISO date for known-deviation/exception expiry review")
    record.set_defaults(func=cmd_evidence)

    verify = evidence_sub.add_parser(
        "verify",
        help="verify freshness, full coverage, and check results without executing prose commands",
    )
    verify.add_argument("--root", default=".", help="project root (default: current directory)")
    verify.add_argument("--feature")
    verify.add_argument("--evidence", help="evidence JSON (default: ledger/evidence/<feature>.json)")
    verify.add_argument("--exceptions", help="authorized exception ledger YAML")
    verify.add_argument("--today", help="ISO date for known-deviation/exception expiry review")
    verify.add_argument("--format", choices=["json", "markdown"], default="json")
    verify.set_defaults(func=cmd_evidence)

    protect = sub.add_parser(
        "protect",
        help="CI guard: audit base→candidate suite changes, deviations, and approval records",
    )
    protect.add_argument("--root", default=".", help="repository root")
    protect.add_argument("--base", required=True, help="trusted base git ref")
    protect.add_argument("--head", default="HEAD", help="candidate git ref")
    protect.add_argument("--format", choices=["json", "markdown"], default="json")
    protect.set_defaults(func=cmd_protect)

    hostcheck = sub.add_parser(
        "hostcheck",
        help="read-only audit of GitHub branch, review, Actions, and environment protection",
    )
    hostcheck.add_argument("--root", default=".", help="repository root")
    hostcheck.add_argument("--repo", help="OWNER/REPO (default: infer from origin)")
    hostcheck.add_argument("--branch", help="protected branch (default: repo default)")
    hostcheck.add_argument(
        "--environment",
        default="release",
        help="protected release environment (default: release)",
    )
    hostcheck.add_argument(
        "--state",
        help="offline normalized host-state JSON instead of calling GitHub",
    )
    hostcheck.add_argument("--json", action="store_true")
    hostcheck.set_defaults(func=cmd_hostcheck)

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
