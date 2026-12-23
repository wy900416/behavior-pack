"""Declaration vs reality reconciliation (TODO B-014, MODEL.md v1 §1).

Compares what the boundary/pack declares with what the implementation and the
corpus actually expose:

  commands   declared operations vs the CLI's argparse choices (source scan)
  outcomes   declared outcome classes vs trace outcomes
  behaviors  pack behaviors vs trace behaviors
  stores     declared stores vs trace state usage

The source scan handles the two common static argparse shapes:

  add_argument("cmd", choices=["..."])
  subparsers.add_parser("...")

A seam whose commands are assembled dynamically must pass `actual_commands`
explicitly.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from engine.corpus import Trace, load_corpus
from engine.http_runner import is_http_boundary
from engine.validate import load_yaml


@dataclass
class Reconciliation:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def ok(self) -> bool:
        return not self.errors


def boundary_id(boundary: dict) -> str:
    return f"{boundary.get('system')}@{boundary.get('version')}"


def _normalize_http_op(operation: str) -> str:
    parts = str(operation).strip().split(maxsplit=1)
    if len(parts) == 2:
        return f"{parts[0].upper()} {parts[1].strip()}"
    return str(operation).strip()


def declared_commands(boundary: dict) -> set[str]:
    commands: set[str] = set()
    for face in (boundary.get("faces") or {}).get("upstream") or []:
        is_http = isinstance(face, dict) and str(face.get("protocol") or "").lower() == "http"
        for operation in face.get("operations") or []:
            if is_http:
                normalized = _normalize_http_op(str(operation))
                if normalized:
                    commands.add(normalized)
            else:
                token = str(operation).strip().split(" ")[0].strip("[](),")
                if token:
                    commands.add(token)
    return commands


def command_exclusions(boundary: dict) -> list[dict]:
    """Return exclusions whose `what` names a command/route or pattern."""
    exclusions = []
    for item in boundary.get("exclude") or []:
        if not isinstance(item, dict):
            continue
        what = str(item.get("what") or "").strip()
        if not what:
            continue
        pattern = what.split(maxsplit=1)[0].strip("`'\"(),[]")
        if not pattern:
            continue
        exclusions.append({
            "pattern": pattern,
            "raw": what.strip("`'\""),
            "what": what,
            "why": str(item.get("why") or "").strip(),
            "risk_owner": str(item.get("risk_owner") or "").strip(),
        })
    return exclusions


def _matches_exclusion(command: str, exclusion: dict) -> bool:
    if fnmatchcase(command, exclusion["pattern"]):
        return True
    raw = exclusion.get("raw", "")
    if " " in command and " " in raw:
        return fnmatchcase(command.upper(), raw.upper())
    return False


COMMAND_ARG_NAMES = {"cmd", "command", "action", "subcommand"}


def _string_values(node: ast.AST | None) -> list[str]:
    if not isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return []
    return [
        item.value
        for item in node.elts
        if isinstance(item, ast.Constant) and isinstance(item.value, str)
    ]


def _call_name(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _assigned_names(node: ast.Assign | ast.AnnAssign) -> set[str]:
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    return {
        target.id
        for target in targets
        if isinstance(target, ast.Name)
    }


def _add_parser_name(call: ast.Call) -> str | None:
    if call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
        return call.args[0].value
    for keyword in call.keywords:
        if (
            keyword.arg == "name"
            and isinstance(keyword.value, ast.Constant)
            and isinstance(keyword.value.value, str)
        ):
            return keyword.value.value
    return None


def _add_parser_aliases(call: ast.Call) -> list[str]:
    for keyword in call.keywords:
        if keyword.arg == "aliases":
            return _string_values(keyword.value)
    return []


def scan_cli_commands(source_text: str) -> set[str]:
    """Return statically declared command names from Python source.

    Supports both legacy positional `choices` declarations and argparse
    subparsers. Dynamic names (variables, loops, computed strings) require the
    caller to provide `actual_commands`.
    """
    try:
        tree = ast.parse(source_text)
    except SyntaxError as exc:
        raise ValueError(f"cannot parse CLI source: {exc.msg}") from exc

    commands: set[str] = set()
    subparser_names: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and _call_name(node.value) == "add_subparsers":
            subparser_names.update(_assigned_names(node))

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr == "add_argument":
            destination = node.args[0] if node.args else None
            if (
                isinstance(destination, ast.Constant)
                and isinstance(destination.value, str)
                and not destination.value.startswith("-")
                and destination.value in COMMAND_ARG_NAMES
            ):
                choices = next(
                    (keyword.value for keyword in node.keywords if keyword.arg == "choices"),
                    None,
                )
                commands.update(_string_values(choices))
        elif node.func.attr == "add_parser":
            receiver = node.func.value
            is_subparser = (
                isinstance(receiver, ast.Name) and receiver.id in subparser_names
            ) or _call_name(receiver) == "add_subparsers"
            if not is_subparser:
                continue
            name = _add_parser_name(node)
            if name:
                commands.add(name)
            commands.update(_add_parser_aliases(node))

    return commands


def scan_cli_commands_file(path: str | Path) -> set[str]:
    return scan_cli_commands(Path(path).read_text(encoding="utf-8"))


_HTTP_DECORATOR_METHODS = frozenset({"get", "post", "put", "patch", "delete", "options", "head"})


def _extract_route_entry(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        parts = node.value.strip().split(maxsplit=1)
        if len(parts) == 2 and parts[1].startswith("/"):
            return f"{parts[0].upper()} {parts[1]}"
    if (
        isinstance(node, (ast.Tuple, ast.List))
        and len(node.elts) == 2
        and isinstance(node.elts[0], ast.Constant)
        and isinstance(node.elts[1], ast.Constant)
        and isinstance(node.elts[0].value, str)
        and isinstance(node.elts[1].value, str)
        and node.elts[1].value.startswith("/")
    ):
        return f"{node.elts[0].value.upper()} {node.elts[1].value}"
    return None


def scan_http_routes(source_text: str) -> set[str]:
    """Extract statically declared HTTP routes (`METHOD /path`) from Python source.

    Recognizes module-level `ROUTES = [...]` / `{...}` collections and common
    `@app.route("/path", methods=[...])` or `@app.<method>("/path")` decorators.
    Dynamic dispatch tables must supply explicit `routes:` in `runner.yaml`.
    """
    try:
        tree = ast.parse(source_text)
    except SyntaxError as exc:
        raise ValueError(f"cannot parse HTTP source: {exc.msg}") from exc

    routes: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            names = _assigned_names(node)
            if "ROUTES" in names and node.value is not None:
                if isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                    for item in node.value.elts:
                        entry = _extract_route_entry(item)
                        if entry:
                            routes.add(entry)
                elif isinstance(node.value, ast.Dict):
                    for key in node.value.keys:
                        if key is not None:
                            entry = _extract_route_entry(key)
                            if entry:
                                routes.add(entry)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                    continue
                attr = dec.func.attr.lower()
                if not dec.args or not isinstance(dec.args[0], ast.Constant) or not isinstance(dec.args[0].value, str):
                    continue
                path = dec.args[0].value
                if not path.startswith("/"):
                    continue
                if attr == "route":
                    methods_node = next(
                        (kw.value for kw in dec.keywords if kw.arg == "methods"),
                        None,
                    )
                    methods = _string_values(methods_node) if methods_node is not None else ["GET"]
                    for method in methods:
                        routes.add(f"{method.upper()} {path}")
                elif attr in _HTTP_DECORATOR_METHODS:
                    routes.add(f"{attr.upper()} {path}")
    return routes


def scan_http_routes_file(path: str | Path) -> set[str]:
    return scan_http_routes(Path(path).read_text(encoding="utf-8"))


def _http_op_pattern(operation: str) -> tuple[str, re.Pattern[str]] | None:
    parts = operation.strip().split(maxsplit=1)
    if len(parts) != 2 or not parts[1].startswith("/"):
        return None
    method, template = parts[0].upper(), parts[1]
    escaped = re.escape(template)
    regex = re.sub(r"\\\{[^/}]+\\\}", r"[^/]+", escaped)
    return method, re.compile(f"^{regex}$")


def _trace_http_requests(traces: list[Trace]) -> list[tuple[str, str]]:
    observed: list[tuple[str, str]] = []
    for trace in traces:
        inbound = trace.inbound if isinstance(trace.inbound, dict) else {}
        entries = inbound["requests"] if isinstance(inbound.get("requests"), list) else [inbound]
        for req in entries:
            if not isinstance(req, dict):
                continue
            method = req.get("method")
            path = req.get("path")
            if isinstance(method, str) and method.strip() and isinstance(path, str):
                clean_path = path.split("?", 1)[0]
                observed.append((method.strip().upper(), clean_path))
    return observed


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
        exclusions = command_exclusions(boundary)
        for command in sorted(declared):
            overlaps = [
                exclusion for exclusion in exclusions
                if _matches_exclusion(command, exclusion)
            ]
            if overlaps:
                result.errors.append(
                    f"declared command {command!r} is also excluded by boundary.exclude "
                    f"({overlaps[0]['what']!r})"
                )
        for command in sorted(declared - actual_commands):
            result.errors.append(f"declared command {command!r} is absent from the implementation")
        for command in sorted(actual_commands - declared):
            matches = [
                exclusion for exclusion in exclusions
                if _matches_exclusion(command, exclusion)
            ]
            if matches:
                exclusion = matches[0]
                owner = exclusion["risk_owner"] or "unknown"
                detail = f"risk owner: {owner}"
                if exclusion["why"]:
                    detail += f"; why: {exclusion['why']}"
                result.warnings.append(
                    f"implementation command {command!r} is excluded by boundary.exclude: "
                    f"{exclusion['what']!r} ({detail})"
                )
            else:
                result.errors.append(f"implementation command {command!r} is not declared")

    if is_http_boundary(boundary):
        seen_requests = _trace_http_requests(traces)
        for operation in sorted(declared):
            parsed = _http_op_pattern(operation)
            if parsed is None:
                continue
            method, path_re = parsed
            if not any(
                req_method == method and path_re.fullmatch(req_path)
                for req_method, req_path in seen_requests
            ):
                result.errors.append(
                    f"declared HTTP operation {operation!r} has no corpus trace"
                )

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
        for store in trace.state:
            if store == "paths":
                continue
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
    parser.add_argument(
        "--actual-commands-json",
        help="JSON list of implemented command names (for non-Python runners)",
    )
    parser.add_argument("--root", default=".", help="repository root for relative corpus paths")
    args = parser.parse_args(argv)

    boundary = load_yaml(args.boundary)
    pack = load_yaml(args.pack)
    traces = load_corpus(
        args.corpus, boundary=boundary, pack=pack,
        check_paths=True, root=args.root,
    )
    actual = None
    if args.actual_commands_json is not None:
        try:
            actual = json.loads(args.actual_commands_json)
        except json.JSONDecodeError as exc:
            raise ValueError(f"--actual-commands-json is invalid JSON: {exc}") from exc
        if not isinstance(actual, list) or not all(
            isinstance(item, str) and item for item in actual
        ):
            raise ValueError(
                "--actual-commands-json must be a JSON list of non-empty strings"
            )
        actual = set(actual)
    elif args.source:
        actual = (
            scan_http_routes_file(args.source)
            if is_http_boundary(boundary)
            else scan_cli_commands_file(args.source)
        )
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
