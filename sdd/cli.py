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
    root = _root(args.root)
    report = check_root(root, args.features)
    if args.strict and report.open_questions:
        from sdd.check import Issue

        for feature in report.features:
            for oq in feature.open_questions:
                msg = f"{oq['location']}: unresolved open question ({oq['id']}): {oq['question']}"
                if not any(i.code == "sdd.spec.open_question" and i.message == msg for i in feature.issues):
                    feature.issues.append(Issue("error", "sdd.spec.open_question", msg))
    if getattr(args, "verify_discriminating", False):
        from engine.discriminating import verify_discriminating
        from sdd.check import Issue

        for feature in report.features:
            contract = feature.contract
            if contract is None or contract.errors or not contract.boundary or not contract.corpus_path:
                continue
            disc_errors = verify_discriminating(
                contract.boundary,
                contract.pack,
                contract.corpus_path,
                root=root,
                runner_config=contract.runner_config() or None,
            )
            for err in disc_errors:
                feature.issues.append(Issue("error", "sdd.contract.non_discriminating", err))
    if args.json:
        sys.stdout.write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(format_text(report) + "\n")
    if report.errors:
        return 1
    if args.strict and (report.warnings or report.open_questions):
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
    set_status(
        _root(args.root),
        args.feature,
        args.status,
        force=args.force,
    )
    return 0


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
    check.add_argument("--strict", action="store_true", help="fail on warnings and unresolved open questions too")
    check.add_argument(
        "--verify-discriminating",
        action="store_true",
        help="verify every behavior's public traces kill trivial stubs",
    )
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
    status.set_defaults(func=cmd_status)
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
