"""Build verification plans from a Git change set, declarations, and a policy.

This module is the first, deliberately small part of verification v2. It
answers one question:

    Does every path changed between two Git objects have the verification
    obligations required by a policy?

It does not execute a method, consume a result, or decide whether a feature is
accepted. A complete plan only says that the mapping is complete; every method
result remains ``not_run`` until another component evaluates it.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

import yaml

from engine.validate import safe_load_yaml


DECLARATION_SCHEMA = "behavior-pack.verification-declaration/v1"
POLICY_SCHEMA = "behavior-pack.policy/v1"
PLAN_SCHEMA = "behavior-pack.plan/v1"

SURFACE_KINDS = frozenset({"documentation", "behavior", "automation"})
UNCLASSIFIED = "unclassified"
_FORBIDDEN_PATH_CHARS = frozenset("*?[]{}")


class ObligationError(ValueError):
    """An input cannot be used to build a verification plan."""


@dataclass(frozen=True)
class Surface:
    id: str
    kind: str
    paths: tuple[str, ...]


@dataclass(frozen=True)
class Obligation:
    id: str
    subject: str
    surface: str
    method_type: str
    method: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Declaration:
    source: str
    feature: str
    surfaces: tuple[Surface, ...]
    obligations: tuple[Obligation, ...]


@dataclass(frozen=True)
class Policy:
    source: str
    name: str
    rules: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class ChangedPath:
    status: str
    path: str


def _mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ObligationError(f"{where}: expected a mapping")
    return value


def _items(value: Any, where: str) -> list[Any]:
    if not isinstance(value, list):
        raise ObligationError(f"{where}: expected a list")
    return value


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ObligationError(f"{where}: expected a non-empty string")
    return value.strip()


def _yaml_mapping(data: bytes, where: str) -> dict[str, Any]:
    try:
        decoded = data.decode("utf-8")
        loaded = safe_load_yaml(decoded)
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ObligationError(f"{where}: invalid UTF-8 YAML ({exc})") from exc
    return _mapping(loaded, where)


def normalize_path(value: Any, where: str) -> str:
    """Return a repository-relative POSIX path, preserving a directory slash."""

    raw = _text(value, where).replace("\\", "/")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:/", raw):
        raise ObligationError(f"{where}: path must be repository-relative: {raw!r}")
    if any(char in _FORBIDDEN_PATH_CHARS for char in raw):
        raise ObligationError(f"{where}: path globs are not allowed: {raw!r}")
    if "//" in raw:
        raise ObligationError(f"{where}: empty path components are not allowed: {raw!r}")

    is_directory = raw.endswith("/")
    raw = raw.rstrip("/")
    if not raw or raw == ".":
        raise ObligationError(f"{where}: path must name a repository path")

    path = PurePosixPath(raw)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ObligationError(f"{where}: path must not contain '.', '..', or empty parts: {raw!r}")

    normalized = path.as_posix()
    return normalized + "/" if is_directory else normalized


def _known_kind(value: Any, where: str) -> str:
    kind = _text(value, where)
    if kind not in SURFACE_KINDS:
        accepted = ", ".join(sorted(SURFACE_KINDS))
        raise ObligationError(f"{where}: unknown surface kind {kind!r}; expected one of {accepted}")
    return kind


def load_declaration(data: bytes, source: str) -> Declaration:
    document = _yaml_mapping(data, source)
    schema = _text(document.get("schema"), f"{source}.schema")
    if schema != DECLARATION_SCHEMA:
        raise ObligationError(
            f"{source}.schema: expected {DECLARATION_SCHEMA!r}, got {schema!r}"
        )
    feature = _text(document.get("feature"), f"{source}.feature")

    surfaces: list[Surface] = []
    surface_ids: set[str] = set()
    for index, raw in enumerate(_items(document.get("surfaces"), f"{source}.surfaces")):
        where = f"{source}.surfaces[{index}]"
        item = _mapping(raw, where)
        surface_id = _text(item.get("id"), f"{where}.id")
        if surface_id in surface_ids:
            raise ObligationError(f"{where}.id: duplicate surface id {surface_id!r}")
        surface_ids.add(surface_id)
        kind = _known_kind(item.get("kind"), f"{where}.kind")
        paths = tuple(
            normalize_path(path, f"{where}.paths[{path_index}]")
            for path_index, path in enumerate(_items(item.get("paths"), f"{where}.paths"))
        )
        if not paths:
            raise ObligationError(f"{where}.paths: at least one path is required")
        surfaces.append(Surface(surface_id, kind, paths))

    obligations: list[Obligation] = []
    obligation_ids: set[str] = set()
    for index, raw in enumerate(
        _items(document.get("obligations"), f"{source}.obligations")
    ):
        where = f"{source}.obligations[{index}]"
        item = _mapping(raw, where)
        obligation_id = _text(item.get("id"), f"{where}.id")
        if obligation_id in obligation_ids:
            raise ObligationError(
                f"{where}.id: duplicate obligation id {obligation_id!r}"
            )
        obligation_ids.add(obligation_id)
        surface = _text(item.get("surface"), f"{where}.surface")
        if surface not in surface_ids:
            raise ObligationError(
                f"{where}.surface: unknown surface {surface!r} in feature {feature!r}"
            )
        method = _mapping(item.get("method"), f"{where}.method")
        method_type = _text(method.get("type"), f"{where}.method.type")
        obligations.append(
            Obligation(
                id=obligation_id,
                subject=_text(item.get("subject"), f"{where}.subject"),
                surface=surface,
                method_type=method_type,
                method=method,
            )
        )

    return Declaration(source, feature, tuple(surfaces), tuple(obligations))


def load_policy(data: bytes, source: str) -> Policy:
    document = _yaml_mapping(data, source)
    schema = _text(document.get("schema"), f"{source}.schema")
    if schema != POLICY_SCHEMA:
        raise ObligationError(
            f"{source}.schema: expected {POLICY_SCHEMA!r}, got {schema!r}"
        )
    name = _text(document.get("profile"), f"{source}.profile")
    raw_rules = _mapping(document.get("surface_rules"), f"{source}.surface_rules")
    rules: dict[str, tuple[str, ...]] = {}
    for raw_kind, raw_rule in raw_rules.items():
        kind = _known_kind(raw_kind, f"{source}.surface_rules key")
        where = f"{source}.surface_rules.{kind}"
        rule = _mapping(raw_rule, where)
        methods: list[str] = []
        seen: set[str] = set()
        for index, raw_method in enumerate(
            _items(rule.get("required_methods"), f"{where}.required_methods")
        ):
            method = _text(raw_method, f"{where}.required_methods[{index}]")
            if method in seen:
                raise ObligationError(
                    f"{where}.required_methods: duplicate method {method!r}"
                )
            seen.add(method)
            methods.append(method)
        rules[kind] = tuple(methods)
    if not rules:
        raise ObligationError(f"{source}.surface_rules: at least one rule is required")
    return Policy(source, name, rules)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        check=False,
    )


def resolve_git_ref(root: Path, ref: str) -> str:
    proc = _git(root, "rev-parse", "--verify", f"{ref}^{{commit}}")
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        suffix = f": {detail}" if detail else ""
        raise ObligationError(f"cannot resolve Git commit {ref!r}{suffix}")
    return proc.stdout.decode("ascii").strip()


def changed_paths(root: Path, base: str, head: str) -> list[ChangedPath]:
    """Return A/M/D/T paths, with renames split into both paths.

    ``--no-renames`` avoids depending on Git's rename heuristic. A move is a
    deletion of the old surface and an addition of the new one; both can change
    what a policy must cover.
    """

    proc = _git(
        root,
        "diff",
        "--name-status",
        "-z",
        "--no-renames",
        base,
        head,
        "--",
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise ObligationError(f"cannot compare {base} with {head}: {detail}")

    tokens = [token for token in proc.stdout.split(b"\0") if token]
    if len(tokens) % 2:
        raise ObligationError("Git returned an incomplete name-status diff")
    changed: list[ChangedPath] = []
    for index in range(0, len(tokens), 2):
        status = tokens[index].decode("ascii", "strict")
        try:
            path = tokens[index + 1].decode("utf-8", "strict")
        except UnicodeDecodeError as exc:
            raise ObligationError(
                "Git returned a changed path that is not valid UTF-8"
            ) from exc
        changed.append(ChangedPath(status, path))
    return sorted(changed, key=lambda item: item.path)


def read_declaration(root: Path, head: str, path: str) -> Declaration:
    candidate_path = normalize_path(path, "declaration path")
    if candidate_path.endswith("/"):
        raise ObligationError(
            f"declaration path must name a file, not a directory: {path!r}"
        )
    proc = _git(root, "show", f"{head}:{candidate_path}")
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        suffix = f": {detail}" if detail else ""
        raise ObligationError(
            f"cannot read declaration {candidate_path!r} at {head}{suffix}"
        )
    return load_declaration(proc.stdout, candidate_path)


def load_policy_file(path: Path) -> Policy:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ObligationError(f"cannot read policy {path}: {exc}") from exc
    return load_policy(data, str(path))


def _matches_path(pattern: str, path: str) -> bool:
    if pattern.endswith("/"):
        return path.startswith(pattern)
    return path == pattern


def _obligation_dict(obligation: Obligation) -> dict[str, Any]:
    return {
        "id": obligation.id,
        "subject": obligation.subject,
        "surface": obligation.surface,
        "method": dict(obligation.method),
        "result": "not_run",
    }


def plan_obligations(
    root: str | Path,
    *,
    base: str,
    head: str,
    policy_path: str | Path,
    declaration_paths: Iterable[str],
) -> dict[str, Any]:
    """Return a complete path-to-obligation plan without executing methods."""

    project = Path(root).expanduser().resolve()
    policy_file = Path(policy_path).expanduser()
    if not policy_file.is_absolute():
        policy_file = project / policy_file
    policy = load_policy_file(policy_file.resolve())

    base_commit = resolve_git_ref(project, base)
    head_commit = resolve_git_ref(project, head)
    declarations = [
        read_declaration(project, head_commit, path)
        for path in declaration_paths
    ]
    if not declarations:
        raise ObligationError("at least one verification declaration is required")

    surfaces_by_key: dict[tuple[str, str], Surface] = {}
    obligations_by_surface: dict[tuple[str, str], list[Obligation]] = {}
    for declaration in declarations:
        for surface in declaration.surfaces:
            key = (declaration.feature, surface.id)
            surfaces_by_key[key] = surface
            obligations_by_surface[key] = []
        for obligation in declaration.obligations:
            key = (declaration.feature, obligation.surface)
            obligations_by_surface[key].append(obligation)

    changes = changed_paths(project, base_commit, head_commit)
    control_paths = {
        normalize_path(path, "declaration path")
        for path in declaration_paths
    }
    control_changes = [
        change for change in changes if change.path in control_paths
    ]
    surface_changes = [
        change for change in changes if change.path not in control_paths
    ]
    rows: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    matched_surfaces: set[tuple[str, str]] = set()

    for change in surface_changes:
        matches: list[tuple[tuple[str, str], Surface]] = []
        for key, surface in surfaces_by_key.items():
            if any(_matches_path(pattern, change.path) for pattern in surface.paths):
                matches.append((key, surface))
                matched_surfaces.add(key)

        if not matches:
            finding = {
                "path": change.path,
                "surface": None,
                "surface_kind": UNCLASSIFIED,
                "reason": "no declared surface matches the changed path",
                "required_methods": [],
                "missing_methods": [],
            }
            missing.append(finding)
            rows.append({
                "path": change.path,
                "status": change.status,
                "mapping_complete": False,
                "mappings": [],
                "missing": [finding],
            })
            continue

        mappings: list[dict[str, Any]] = []
        row_missing: list[dict[str, Any]] = []
        for key, surface in sorted(matches, key=lambda item: item[0]):
            feature, surface_id = key
            display_surface = f"{feature}/{surface_id}"
            required = policy.rules.get(surface.kind)
            obligations = obligations_by_surface[key]
            present_methods = sorted(
                {obligation.method_type for obligation in obligations}
            )
            if required is None:
                finding = {
                    "path": change.path,
                    "surface": display_surface,
                    "surface_kind": surface.kind,
                    "reason": f"profile {policy.name!r} does not allow this surface kind",
                    "required_methods": [],
                    "missing_methods": [],
                }
                row_missing.append(finding)
                mappings.append({
                    "surface": display_surface,
                    "surface_kind": surface.kind,
                    "obligations": [obligation.id for obligation in obligations],
                    "present_methods": present_methods,
                    "required_methods": [],
                    "missing_methods": [],
                    "mapping_complete": False,
                })
                continue

            for method in required:
                if method not in present_methods:
                    row_missing.append({
                        "path": change.path,
                        "surface": display_surface,
                        "surface_kind": surface.kind,
                        "reason": f"no obligation declares required method {method!r}",
                        "required_methods": list(required),
                        "missing_methods": [method],
                    })
            missing_methods = [
                method for method in required if method not in present_methods
            ]
            mappings.append({
                "surface": display_surface,
                "surface_kind": surface.kind,
                "obligations": [obligation.id for obligation in obligations],
                "present_methods": present_methods,
                "required_methods": list(required),
                "missing_methods": missing_methods,
                "mapping_complete": not missing_methods,
            })

        missing.extend(row_missing)
        rows.append({
            "path": change.path,
            "status": change.status,
            "mapping_complete": not row_missing,
            "mappings": mappings,
            "missing": row_missing,
        })

    all_obligations = [
        {
            **_obligation_dict(obligation),
            "selected": (
                declaration.feature,
                obligation.surface,
            ) in matched_surfaces,
        }
        for declaration in declarations
        for obligation in declaration.obligations
    ]

    return {
        "schema": PLAN_SCHEMA,
        "authority": {
            "kind": "local-plan-only",
            "trusted": False,
            "verification_run": False,
        },
        "change_set": {
            "base": base_commit,
            "head": head_commit,
            "paths": [
                {
                    "status": change.status,
                    "path": change.path,
                    "role": (
                        "control" if change.path in control_paths else "surface"
                    ),
                }
                for change in changes
            ],
        },
        "profile": {
            "name": policy.name,
            "source": policy.source,
            "surface_rules": {
                kind: list(methods)
                for kind, methods in sorted(policy.rules.items())
            },
        },
        "declarations": [
            {
                "source": declaration.source,
                "feature": declaration.feature,
                "surfaces": [
                    {
                        "id": surface.id,
                        "kind": surface.kind,
                        "paths": list(surface.paths),
                    }
                    for surface in declaration.surfaces
                ],
            }
            for declaration in declarations
        ],
        "mapping": {
            "complete": not missing,
            "changed_paths": len(surface_changes),
            "mapped_paths": sum(row["mapping_complete"] for row in rows),
            "missing": missing,
        },
        "control_changes": [
            {
                "path": change.path,
                "status": change.status,
                "requires_review": True,
                "reason": "verification declarations control which obligations apply",
            }
            for change in control_changes
        ],
        "paths": rows,
        "obligations": all_obligations,
        "note": (
            "A complete mapping only means every changed path has the declared "
            "obligations required by this profile. No method has run."
        ),
    }


def to_markdown(plan: dict[str, Any]) -> str:
    mapping = plan["mapping"]
    lines = [
        "# Verification obligation plan",
        "",
        f"- Profile: `{plan['profile']['name']}`",
        f"- Base: `{plan['change_set']['base']}`",
        f"- Head: `{plan['change_set']['head']}`",
        f"- Mapping complete: `{str(mapping['complete']).lower()}`",
        "- Methods run: `0`",
        "",
        "A complete mapping does not constitute verification.",
        "",
        "| Status | Path | Mapping |",
        "|---|---|---|",
    ]
    for row in plan["paths"]:
        lines.append(
            f"| `{row['status']}` | `{row['path']}` | "
            f"{'complete' if row['mapping_complete'] else 'missing'} |"
        )
    if mapping["missing"]:
        lines += ["", "## Missing mappings", ""]
        for finding in mapping["missing"]:
            surface = finding["surface"] or "unclassified"
            methods = ", ".join(finding["missing_methods"]) or "none"
            lines.append(
                f"- `{finding['path']}` → `{surface}`: {finding['reason']} "
                f"(missing methods: {methods})"
            )
    return "\n".join(lines) + "\n"


def render(plan: dict[str, Any], output_format: str) -> str:
    if output_format == "markdown":
        return to_markdown(plan)
    return json.dumps(plan, indent=2, sort_keys=True) + "\n"
