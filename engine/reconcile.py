"""Declaration vs reality reconciliation (TODO B-014, MODEL.md v1 §1).

Compares what the boundary/pack declares with what the implementation and the
corpus actually expose:

  commands   declared operations vs the CLI's argparse choices (source scan)
  outcomes   declared outcome classes vs trace outcomes
  behaviors  pack behaviors vs trace behaviors
  stores     declared stores vs trace state usage

The source scan is deliberately small: it reads `add_argument("cmd", choices=[...])`,
which is how the specd CLI declares its six commands. A seam that cannot be scanned
must pass `actual_commands` explicitly.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from engine.corpus import Trace, load_corpus
from engine.validate import load_yaml


@dataclass
class Reconciliation:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def ok(self) -> bool:
        return not self.errors


def boundary_id(boundary: dict) -> str:
    return f"{boundary.get('system')}@{boundary.get('version')}"


def declared_commands(boundary: dict) -> set[str]:
    commands: set[str] = set()
    for face in (boundary.get("faces") or {}).get("upstream") or []:
        for operation in face.get("operations") or []:
            token = str(operation).strip().split(" ")[0].strip("[](),")
            if token:
                commands.add(token)
    return commands


COMMAND_SCAN = re.compile(
    r"add_argument\(\s*[\"']cmd[\"']\s*,\s*choices\s*=\s*\[([^\]]*)\]",
    re.S,
)


def scan_cli_commands(source_text: str) -> set[str]:
    match = COMMAND_SCAN.search(source_text)
    if match is None:
        return set()
    return set(re.findall(r"[\"']([^\"']+)[\"']", match.group(1)))


def scan_cli_commands_file(path: str | Path) -> set[str]:
    return scan_cli_commands(Path(path).read_text(encoding="utf-8"))


def reconcile(
    boundary: dict,
    pack: dict,
    traces: list[Trace],
    *,
    actual_commands: set[str] | None = None,
) -> Reconciliation:
    result = Reconciliation()
    expected_boundary = boundary_id(boundary)

    declared = declared_commands(boundary)
    if actual_commands is not None:
        for command in sorted(declared - actual_commands):
            result.errors.append(f"declared command {command!r} is absent from the implementation")
        for command in sorted(actual_commands - declared):
            result.errors.append(f"implementation command {command!r} is not declared")

    declared_outcomes = set(boundary.get("outcomes") or {})
    seen_outcomes = {trace.outcome for trace in traces}
    for outcome in sorted(declared_outcomes - seen_outcomes):
        result.errors.append(f"declared outcome {outcome!r} has no corpus trace")
    for outcome in sorted(seen_outcomes - declared_outcomes):
        result.errors.append(f"corpus outcome {outcome!r} is not declared")

    behavior_ids = {behavior.get("id") for behavior in pack.get("behaviors") or []}
    seen_behaviors = {trace.behavior for trace in traces}
    for behavior in sorted(behavior_ids - seen_behaviors):
        result.errors.append(f"behavior {behavior!r} has no corpus trace")
    for behavior in sorted(seen_behaviors - behavior_ids):
        result.errors.append(f"corpus behavior {behavior!r} is not in the pack")

    stores = boundary.get("state") or {}
    read_only = {
        name for name, decl in stores.items()
        if isinstance(decl, dict) and decl.get("mode") == "read-only"
    }
    used: set[str] = set()
    for trace in traces:
        if trace.boundary != expected_boundary:
            result.errors.append(f"trace {trace.id}: boundary {trace.boundary!r} is not {expected_boundary!r}")
        if "paths" in trace.state:
            if not read_only:
                result.errors.append(f"trace {trace.id}: read-only paths but no read-only store is declared")
            used.update(read_only)
        else:
            for store in trace.state:
                if store not in stores:
                    result.errors.append(f"trace {trace.id}: store {store!r} is not declared")
                else:
                    used.add(store)

    for name in sorted(set(stores) - used):
        result.warnings.append(f"declared store {name!r} has no corpus usage")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reconcile a boundary/pack against the corpus and CLI source.")
    parser.add_argument("boundary")
    parser.add_argument("pack")
    parser.add_argument("corpus")
    parser.add_argument("--source", help="CLI source file to scan for argparse command choices")
    parser.add_argument("--root", default=".", help="repository root for relative corpus paths")
    args = parser.parse_args(argv)

    boundary = load_yaml(args.boundary)
    pack = load_yaml(args.pack)
    traces = load_corpus(
        args.corpus, boundary=boundary, pack=pack,
        check_paths=True, root=args.root,
    )
    actual = scan_cli_commands_file(args.source) if args.source else None
    result = reconcile(boundary, pack, traces, actual_commands=actual)
    for warning in result.warnings:
        print(f"warning: {warning}")
    for error in result.errors:
        print(f"error: {error}", file=sys.stderr)
    print(
        f"reconciled {len(traces)} trace(s): {len(result.errors)} error(s), "
        f"{len(result.warnings)} warning(s)"
    )
    return 1 if result.errors else 0


if __name__ == "__main__":
    sys.exit(main())
