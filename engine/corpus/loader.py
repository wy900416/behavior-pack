"""Corpus loader and validator (MODEL.md v1 §3).

The engine core stays protocol-agnostic: it takes an already-parsed boundary and
pack, plus a corpus path, and returns validated `Trace` objects. YAML parsing is
the caller's job (B-013 will own boundary/pack validation).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = (
    "id",
    "behavior",
    "boundary",
    "outcome",
    "inbound",
    "state",
    "env",
    "outbound",
    "source",
)
SOURCES = {"prod", "test", "hand"}


class CorpusError(ValueError):
    """Raised with every validation error found in a corpus file."""

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


@dataclass(frozen=True)
class Trace:
    id: str
    behavior: str
    boundary: str
    outcome: str
    inbound: dict
    state: dict
    env: dict
    outbound: dict
    source: str
    sanitized: bool = False
    captured_at: str | None = None
    downstream: list = field(default_factory=list)
    effects: list = field(default_factory=list)

    @property
    def state_paths(self) -> tuple[str, ...]:
        """Read-only state inputs, or an empty tuple for store-shaped state."""
        paths = self.state.get("paths")
        return tuple(paths) if isinstance(paths, list) else ()

    @property
    def state_stores(self) -> dict[str, str]:
        """Named store snapshot references (excluding read-only `paths`)."""
        return {
            str(store): str(ref)
            for store, ref in self.state.items()
            if store != "paths" and isinstance(ref, str)
        }


def boundary_id(boundary: dict) -> str:
    return f"{boundary['system']}@{boundary['version']}"


def _declared_outcomes(boundary: dict) -> set[str]:
    outcomes = boundary.get("outcomes") or {}
    if isinstance(outcomes, dict):
        return set(outcomes)
    return set(outcomes)


def _read_only_stores(boundary: dict) -> set[str]:
    state = boundary.get("state") or {}
    return {
        name
        for name, decl in state.items()
        if isinstance(decl, dict) and decl.get("mode") == "read-only"
    }


def _check_state(raw: dict, boundary: dict, where: str) -> list[str]:
    errors: list[str] = []
    state = raw.get("state")
    if not isinstance(state, dict) or not state:
        return [f"{where}: missing or empty `state`"]
    read_only = _read_only_stores(boundary)
    declared = boundary.get("state") or {}
    if "paths" in state:
        if not read_only:
            errors.append(f"{where}: state.paths used but boundary declares no read-only store")
        paths = state["paths"]
        if not isinstance(paths, list) or not all(isinstance(p, str) and p for p in paths):
            errors.append(f"{where}: state.paths must be a list of paths")
    for store, ref in state.items():
        if store == "paths":
            continue
        if store not in declared:
            errors.append(f"{where}: store {store!r} is not declared in boundary.state")
        if not isinstance(ref, str) or not ref:
            errors.append(f"{where}: state[{store!r}] must be a non-empty snapshot ref")
    return errors


def _check_env(raw: dict, where: str) -> list[str]:
    env = raw.get("env")
    if not isinstance(env, dict) or not env:
        return [f"{where}: missing or empty `env`"]
    if "clock" not in env:
        return [f"{where}: env must declare `clock`"]
    return []


def _check_downstream(raw: dict, boundary: dict, where: str) -> list[str]:
    downstream = raw.get("downstream")
    if downstream is None:
        return []
    if not isinstance(downstream, list):
        return [f"{where}: downstream must be a list"]
    declared_faces = (boundary.get("faces") or {}).get("downstream") or []
    declared_names = {
        str(face["name"])
        for face in declared_faces
        if isinstance(face, dict) and face.get("name")
    }
    errors: list[str] = []
    for index, stub in enumerate(downstream):
        item_where = f"{where}: downstream[{index}]"
        if not isinstance(stub, dict):
            errors.append(f"{item_where} must be an object")
            continue
        service = stub.get("service")
        if not isinstance(service, str) or not service.strip():
            errors.append(f"{item_where}: missing non-empty `service`")
        elif declared_names and service not in declared_names:
            errors.append(
                f"{item_where}: service {service!r} is not declared in boundary.faces.downstream"
            )
        match = stub.get("match")
        if not isinstance(match, dict):
            errors.append(f"{item_where}: `match` must be an object")
        else:
            if "method" in match and (not isinstance(match["method"], str) or not match["method"].strip()):
                errors.append(f"{item_where}: match.method must be a non-empty string")
            if "path" in match and (not isinstance(match["path"], str) or not match["path"].startswith("/")):
                errors.append(f"{item_where}: match.path must be a string starting with '/'")
            if "body" in match and not isinstance(match["body"], str):
                errors.append(f"{item_where}: match.body must be a string")
            if "headers" in match and not isinstance(match["headers"], dict):
                errors.append(f"{item_where}: match.headers must be an object")
        respond = stub.get("respond")
        if not isinstance(respond, dict):
            errors.append(f"{item_where}: `respond` must be an object")
        else:
            fault = respond.get("fault")
            if fault is not None:
                if fault != "close":
                    errors.append(f"{item_where}: respond.fault must be 'close', got {fault!r}")
            else:
                status = respond.get("status")
                if not isinstance(status, int) or isinstance(status, bool) or not (100 <= status <= 599):
                    errors.append(
                        f"{item_where}: respond.status must be an integer between 100 and 599"
                    )
            if "headers" in respond and (
                not isinstance(respond["headers"], dict)
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in respond["headers"].items())
            ):
                errors.append(f"{item_where}: respond.headers must map strings to strings")
            if "body" in respond and not isinstance(respond["body"], str):
                errors.append(f"{item_where}: respond.body must be a string")
            if "delay_ms" in respond:
                delay = respond["delay_ms"]
                if not isinstance(delay, (int, float)) or isinstance(delay, bool) or delay < 0:
                    errors.append(f"{item_where}: respond.delay_ms must be a non-negative number")
    return errors


def load_corpus(
    path: str | Path,
    *,
    boundary: dict,
    pack: dict,
    check_paths: bool = False,
    root: str | Path = ".",
    text: str | None = None,
    subset: bool = False,
) -> list[Trace]:
    """Load and validate one JSONL corpus against its boundary and pack.

    Args:
        path: JSONL file.
        boundary: parsed boundary declaration (MODEL v1 §1).
        pack: parsed behavior pack (MODEL v1 §2).
        check_paths: also require every `state.paths` entry to exist under `root`.
        root: base directory for `check_paths` (usually the repo root).
        subset: when True (e.g. private holdout corpus), skip checking that every
            pack example is present in this file and that every boundary outcome
            is covered here. Still validates every trace and requires >= 1 trace.
    """
    b_id = boundary_id(boundary)
    errors: list[str] = []
    traces: list[Trace] = []

    if boundary.get("unknowns"):
        errors.append(f"{b_id}: boundary.unknowns is non-empty; no equivalence claim is allowed")
    if pack.get("boundary") != b_id:
        errors.append(f"pack.boundary {pack.get('boundary')!r} does not match {b_id!r}")

    behaviors: dict[str, dict] = {}
    for beh in pack.get("behaviors") or []:
        bid = beh.get("id")
        if not bid:
            errors.append("pack: a behavior is missing `id`")
            continue
        if bid in behaviors:
            errors.append(f"pack: duplicate behavior id {bid!r}")
        behaviors[bid] = beh
        if not beh.get("examples"):
            errors.append(f"pack: behavior {bid!r} has no examples")

    outcomes = _declared_outcomes(boundary)
    coverage: dict[str, int] = {o: 0 for o in outcomes}
    seen_ids: dict[str, int] = {}
    raw_by_id: dict[str, dict] = {}

    try:
        text = text if text is not None else Path(path).read_text(encoding="utf-8")
        lines = text.splitlines()
    except OSError as exc:
        raise CorpusError([f"{path}: {exc}"]) from exc

    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        where = f"{path}:{n}"
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"{where}: invalid JSON ({exc.msg})")
            continue
        if not isinstance(raw, dict):
            errors.append(f"{where}: trace must be a JSON object")
            continue

        missing = [f for f in REQUIRED_FIELDS if f not in raw]
        if missing:
            errors.append(f"{where}: missing required field(s): {', '.join(missing)}")
            continue

        tid = raw["id"]
        if not isinstance(tid, str) or not tid:
            errors.append(f"{where}: id must be a non-empty string")
            continue
        if tid in seen_ids:
            errors.append(f"{where}: duplicate trace id {tid!r} (first at line {seen_ids[tid]})")
            continue
        seen_ids[tid] = n
        raw_by_id[tid] = raw

        if raw["boundary"] != b_id:
            errors.append(f"{where}: boundary {raw['boundary']!r} does not match {b_id!r}")
        beh = raw["behavior"]
        if beh not in behaviors:
            errors.append(f"{where}: behavior {beh!r} is not in the pack")
        outcome = raw["outcome"]
        if outcome not in outcomes:
            errors.append(f"{where}: outcome {outcome!r} is not declared in boundary.outcomes")
        else:
            coverage[outcome] += 1
        source = raw["source"]
        if source not in SOURCES:
            errors.append(f"{where}: source must be one of {sorted(SOURCES)}, got {source!r}")
        if source == "prod" and raw.get("sanitized") is not True:
            errors.append(f"{where}: prod trace must set sanitized: true")
        if not isinstance(raw["inbound"], dict):
            errors.append(f"{where}: inbound must be an object")
        if not isinstance(raw["outbound"], dict):
            errors.append(f"{where}: outbound must be an object")
        errors.extend(_check_state(raw, boundary, where))
        errors.extend(_check_env(raw, where))
        errors.extend(_check_downstream(raw, boundary, where))

        traces.append(Trace(
            id=tid,
            behavior=beh,
            boundary=raw["boundary"],
            outcome=outcome,
            inbound=raw["inbound"],
            state=raw["state"],
            env=raw["env"],
            outbound=raw["outbound"],
            source=source,
            sanitized=bool(raw.get("sanitized", False)),
            captured_at=raw.get("captured_at"),
            downstream=list(raw.get("downstream") or []),
            effects=list(raw.get("effects") or []),
        ))

    # Every example must exist and belong to the behavior that lists it.
    if not subset:
        for bid, beh in behaviors.items():
            for example in beh.get("examples") or []:
                if example not in raw_by_id:
                    errors.append(f"pack: behavior {bid!r} example {example!r} is not in the corpus")
                elif raw_by_id[example].get("behavior") != bid:
                    errors.append(
                        f"pack: behavior {bid!r} example {example!r} belongs to "
                        f"{raw_by_id[example].get('behavior')!r}"
                    )

        for outcome, count in coverage.items():
            if count == 0:
                errors.append(f"{b_id}: declared outcome {outcome!r} has no corpus trace")

    if not traces and not errors:
        errors.append(f"{path}: corpus contains 0 traces (fail-closed)")

    if check_paths:
        base = Path(root)
        for trace in traces:
            for rel in trace.state_paths:
                if not (base / rel).exists():
                    errors.append(f"trace {trace.id}: missing fixture: {rel!r} (under {root})")
            for store, ref in trace.state_stores.items():
                if ref == "empty":
                    continue
                ref_path = Path(ref)
                if ref_path.is_absolute() or ".." in ref_path.parts:
                    errors.append(
                        f"trace {trace.id}: state[{store!r}] fixture must be relative inside root: {ref!r}"
                    )
                elif not (base / ref_path).exists():
                    errors.append(f"trace {trace.id}: missing fixture: {ref!r} (under {root})")

    if errors:
        raise CorpusError(errors)
    return traces
