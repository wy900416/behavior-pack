"""SDD command implementation used by `bp spec`.

Commands:
    init      create specs/constitution.md and specs/roadmap.md
    new       scaffold a feature directory
    check     validate artifacts and traceability (0 clean, 1 violations, 2 unusable)
    trace     requirement -> task -> behavior -> trace matrix
    next      the next stage for every unfinished feature
    prompt    emit an agent prompt for one stage
    status    move a feature along the status ladder
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from sdd.check import CheckError, check_root, format_text
from sdd.model import ArtifactError, STATUSES, discover_features, load_feature
from sdd.prompt import STAGE_FOR_STATUS, STAGES, build_prompt
from sdd.scaffold import ScaffoldError, init as scaffold_init, new as scaffold_new, set_status
from sdd.trace import format_text as format_trace, trace_root

DEFAULT_ROOT = "."


def _root(value: str) -> Path:
    return Path(value).expanduser().resolve()


def cmd_init(args) -> int:
    scaffold_init(_root(args.root), force=args.force)
    return 0


def cmd_new(args) -> int:
    scaffold_new(
        _root(args.root),
        title=args.title,
        slug=args.slug,
        phase=args.phase,
        owner=args.owner,
        force=args.force,
    )
    return 0


def cmd_check(args) -> int:
    report = check_root(_root(args.root), args.features)
    if args.json:
        sys.stdout.write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(format_text(report) + "\n")
    if report.errors:
        return 1
    if args.strict and report.warnings:
        return 1
    return 0


def cmd_trace(args) -> int:
    report = trace_root(_root(args.root), args.features)
    if args.json:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(format_trace(report) + "\n")
    return 0


def cmd_next(args) -> int:
    root = _root(args.root)
    directories = discover_features(root)
    if not directories:
        print("no features yet: bp spec new \"Your first feature\"")
        return 0
    actionable = 0
    for directory in directories:
        feature = load_feature(directory)
        status = feature.status or "unknown"
        stage = STAGE_FOR_STATUS.get(status)
        if status in ("accepted", "rejected") and not args.all:
            continue
        if stage is None:
            print(f"{directory.name}: {status} — review the spec front matter")
            actionable += 1
            continue
        command = f"bp spec prompt {stage} {directory.name}"
        print(f"{directory.name}: {status} — {command}")
        actionable += 1
    if not actionable:
        print("all features are accepted; start a new one with `bp spec new`")
    return 0


def cmd_prompt(args) -> int:
    mode = "full" if args.full else "brief"
    sys.stdout.write(
        build_prompt(_root(args.root), args.feature, args.stage, mode=mode) + "\n"
    )
    return 0


def cmd_status(args) -> int:
    today = date.fromisoformat(args.today) if args.today else None
    set_status(
        _root(args.root),
        args.feature,
        args.status,
        force=args.force,
        evidence_path=args.evidence,
        exceptions_path=args.exceptions,
        today=today,
    )
    return 0


def cmd_gate(args) -> int:
    from engine.acceptance import (
        build_acceptance_record,
        evaluate_acceptance,
        evaluate_all_acceptance,
        verify_acceptance_record,
        write_acceptance_record,
    )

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
        root = _root(args.root)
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
            _root(args.root),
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bp spec",
        description="spec-driven development (use `bp spec <command>`)",
    )
    parser.add_argument("--version", action="version", version="bp spec 0.1.0")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create specs/constitution.md and specs/roadmap.md")
    init.add_argument("--root", default=DEFAULT_ROOT)
    init.add_argument("--force", action="store_true", help="overwrite existing templates")
    init.set_defaults(func=cmd_init)

    new = sub.add_parser("new", help="scaffold specs/NNN-slug/")
    new.add_argument("title")
    new.add_argument("--slug")
    new.add_argument("--phase", type=int, default=1)
    new.add_argument("--owner", default="unassigned")
    new.add_argument("--root", default=DEFAULT_ROOT)
    new.add_argument("--force", action="store_true")
    new.set_defaults(func=cmd_new)

    check = sub.add_parser("check", help="validate artifacts and traceability")
    check.add_argument("features", nargs="*", metavar="FEATURE")
    check.add_argument("--root", default=DEFAULT_ROOT)
    check.add_argument("--json", action="store_true")
    check.add_argument("--strict", action="store_true", help="fail on warnings too")
    check.set_defaults(func=cmd_check)

    trace = sub.add_parser("trace", help="requirement -> task -> behavior -> trace matrix")
    trace.add_argument("features", nargs="*", metavar="FEATURE")
    trace.add_argument("--root", default=DEFAULT_ROOT)
    trace.add_argument("--json", action="store_true")
    trace.set_defaults(func=cmd_trace)

    nxt = sub.add_parser("next", help="show the next stage for unfinished features")
    nxt.add_argument("--root", default=DEFAULT_ROOT)
    nxt.add_argument("--all", action="store_true", help="include accepted and rejected features")
    nxt.set_defaults(func=cmd_next)

    prompt = sub.add_parser("prompt", help="emit an agent prompt for one stage")
    prompt.add_argument("stage", choices=STAGES)
    prompt.add_argument("feature", metavar="FEATURE")
    prompt.add_argument("--root", default=DEFAULT_ROOT)
    prompt.add_argument(
        "--full",
        action="store_true",
        help="embed the full constitution and artifact bodies",
    )
    prompt.set_defaults(func=cmd_prompt)

    status = sub.add_parser("status", help="move a feature along the status ladder")
    status.add_argument("feature", metavar="FEATURE")
    status.add_argument("status", choices=STATUSES)
    status.add_argument("--root", default=DEFAULT_ROOT)
    status.add_argument(
        "--force", action="store_true",
        help="allow a backwards move or an accepted status with check errors",
    )
    status.add_argument(
        "--evidence",
        help="verification evidence JSON (default: ledger/evidence/<feature>.json)",
    )
    status.add_argument(
        "--exceptions",
        help="authorized exception ledger YAML (default: ledger/exceptions.yaml)",
    )
    status.add_argument("--today", help="ISO date for exception/known-deviation expiry")
    status.set_defaults(func=cmd_status)

    gate = sub.add_parser(
        "gate",
        help="evaluate the acceptance policy for a feature using bound evidence",
    )
    gate.add_argument("feature", nargs="?", metavar="FEATURE")
    gate.add_argument(
        "--all",
        action="store_true",
        help="evaluate every feature whose spec status is `accepted`",
    )
    gate.add_argument("--root", default=DEFAULT_ROOT)
    gate.add_argument("--evidence", help="verification evidence JSON")
    gate.add_argument(
        "--evidence-dir",
        help="per-feature evidence directory for --all (default: ledger/evidence)",
    )
    gate.add_argument(
        "--record",
        metavar="PATH",
        help="with --all, write a content-addressed acceptance record JSON",
    )
    gate.add_argument(
        "--verify-record",
        metavar="PATH",
        help="with --all, verify a previously issued acceptance record JSON",
    )
    gate.add_argument(
        "--exceptions",
        help="authorized exception ledger YAML (default: ledger/exceptions.yaml)",
    )
    gate.add_argument("--today", help="ISO date for exception/known-deviation expiry")
    gate.add_argument("--json", action="store_true")
    gate.set_defaults(func=cmd_gate)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ArtifactError, ScaffoldError, CheckError, ValueError) as exc:
        print(f"bp spec: error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"bp spec: error: {exc}", file=sys.stderr)
        return 2
