"""Feature workspace resolution.

A feature owns one vertical slice:

    specs/<NNN-slug>/
      spec.md plan.md tasks.md validation.md
      behaviors.yaml        # optional: executable behavior contract
      corpus.jsonl          # optional: one complete input tuple per line

The boundary is shared at `specs/systems/<system>.boundary.yaml`.  This module is
the single place that knows the merged layout; the SDD validator, the trace
matrix, and the `bp` CLI all resolve paths through it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from sdd.model import (
    ArtifactError,
    Feature,
    discover_features,
    load_feature,
    read_text,
    safe_load_yaml,
)

SYSTEMS_DIR = "systems"
BEHAVIORS_FILE = "behaviors.yaml"
CORPUS_FILE = "corpus.jsonl"
RUNNER_FILE = "runner.yaml"
VALIDATION_FILE = "validation.md"


@dataclass
class Contract:
    """The executable part of a feature: behaviors, corpus, and its boundary."""

    feature_id: str
    path: Path
    pack: dict = field(default_factory=dict)
    boundary_path: Path | None = None
    boundary: dict | None = None
    corpus_path: Path | None = None
    corpus: dict[str, dict] = field(default_factory=dict)
    runner_path: Path | None = None
    runner: dict = field(default_factory=dict)
    behaviors: dict[str, dict] = field(default_factory=dict)
    trace_behaviors: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def pack_id(self) -> str:
        return str(self.pack.get("pack") or "")

    @property
    def version(self):
        return self.pack.get("version")

    @property
    def source(self) -> str:
        return str(self.runner.get("source") or "")

    @property
    def run_root(self) -> str:
        return str(self.runner.get("root") or ".")

    @property
    def interpreter(self) -> list[str] | None:
        """Optional argv prefix before source; None preserves Python default."""
        if "interpreter" not in self.runner:
            return None
        raw = self.runner.get("interpreter")
        if isinstance(raw, list):
            return [str(value) for value in raw]
        return None

    @property
    def implementation_commands(self) -> list[str] | None:
        """Optional declared CLI command names for non-Python reconciliation."""
        raw = self.runner.get("commands")
        if isinstance(raw, list):
            return [str(value) for value in raw]
        return None

    @property
    def implementation_routes(self) -> list[str] | None:
        """Optional declared HTTP routes (`METHOD /path`) for reconciliation."""
        raw = self.runner.get("routes")
        if isinstance(raw, list):
            return [str(value) for value in raw]
        return None

    @property
    def protocol(self) -> str | None:
        raw = self.runner.get("protocol")
        return str(raw).strip().lower() if isinstance(raw, str) and raw.strip() else None

    @property
    def serve_args(self) -> list[str] | None:
        raw = self.runner.get("serve_args")
        if isinstance(raw, list):
            return [str(value) for value in raw]
        return None

    @property
    def port_env(self) -> str | None:
        raw = self.runner.get("port_env")
        return str(raw).strip() if isinstance(raw, str) and raw.strip() else None

    @property
    def health_path(self) -> str | None:
        raw = self.runner.get("health_path")
        return str(raw).strip() if isinstance(raw, str) and raw.strip() else None

    @property
    def startup_timeout(self) -> float | None:
        raw = self.runner.get("startup_timeout")
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
            return float(raw)
        return None

    def runner_config(self) -> dict:
        """Return optional protocol/HTTP runner settings from runner.yaml."""
        cfg: dict = {}
        if self.protocol is not None:
            cfg["protocol"] = self.protocol
        if self.serve_args is not None:
            cfg["serve_args"] = list(self.serve_args)
        if self.port_env is not None:
            cfg["port_env"] = self.port_env
        if self.health_path is not None:
            cfg["health_path"] = self.health_path
        if self.startup_timeout is not None:
            cfg["startup_timeout"] = self.startup_timeout
        return cfg

    @property
    def mutants(self) -> str | None:
        """Optional repository-relative declarative mutation file."""
        raw = self.runner.get("mutants")
        return str(raw) if isinstance(raw, str) and raw.strip() else None

    @property
    def suite_name(self) -> str:
        if not self.pack_id or self.version is None:
            return ""
        return f"{self.pack_id.replace('/', '.')}@{self.version}"

    def suite_path(self, root: Path) -> Path | None:
        name = self.suite_name
        return root / "tests" / "frozen" / name if name else None

    def behaviors_for_requirement(self, requirement: str) -> list[str]:
        return sorted(
            behavior_id
            for behavior_id, behavior in self.behaviors.items()
            if requirement in _requirements(behavior)
        )

    def to_dict(self) -> dict:
        return {
            "path": str(self.path),
            "pack": self.pack_id or None,
            "version": self.version,
            "boundary": str(self.boundary.get("system")) + f"@{self.boundary.get('version')}"
            if self.boundary else None,
            "behaviors": sorted(self.behaviors),
            "traces": len(self.corpus),
            "source": self.source or None,
            "interpreter": self.interpreter,
            "commands": self.implementation_commands,
            "routes": self.implementation_routes,
            "protocol": self.protocol,
            "mutants": self.mutants,
            "run_root": self.run_root,
            "runner": str(self.runner_path) if self.runner_path else None,
            "suite": self.suite_name or None,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


def _requirements(behavior: dict) -> list[str]:
    raw = behavior.get("requirements")
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    return [str(value) for value in raw if str(value).strip()]


def requirements(behavior: dict) -> list[str]:
    """Public accessor used by check/trace."""
    return _requirements(behavior)


def resolve_feature(root: Path, value: str) -> Feature:
    """Resolve `002`, `002-specd-seam`, or a path to a feature record."""
    root = root.resolve()
    specs = root / "specs"
    if not specs.is_dir():
        raise ArtifactError(f"{root}: no specs/ directory (run `bp spec init`)")
    value = Path(str(value).rstrip("/")).name
    directories = discover_features(root)
    matches = [path for path in directories if path.name == value]
    if not matches:
        matches = [path for path in directories if path.name.startswith(value + "-")]
    if not matches:
        raise ArtifactError(f"{value}: no such feature under {specs}")
    if len(matches) > 1:
        raise ArtifactError(f"{value}: ambiguous feature under {specs}")
    return load_feature(matches[0])


def default_feature(root: Path) -> Feature:
    """The bundled default: the sole executable feature, or `002-specd-seam`."""
    candidates = []
    for directory in discover_features(root):
        if (directory / BEHAVIORS_FILE).is_file() or (directory / CORPUS_FILE).is_file():
            candidates.append(directory)
    if len(candidates) == 1:
        return load_feature(candidates[0])
    if not candidates:
        raise ArtifactError("no feature has behaviors.yaml/corpus.jsonl; pass --feature")
    for path in candidates:
        if path.name == "002-specd-seam":
            return load_feature(path)
    names = ", ".join(path.name for path in candidates)
    raise ArtifactError(f"multiple executable features ({names}); pass --feature")


def _load_boundary(root: Path, boundary_id: str) -> tuple[Path | None, dict | None, str | None]:
    if not boundary_id:
        return None, None, "behaviors.yaml: missing `boundary`"
    systems = root / "specs" / SYSTEMS_DIR
    if not systems.is_dir():
        return None, None, f"missing boundary directory: {systems}"
    wanted = str(boundary_id)
    for path in sorted(systems.glob("*.yaml")):
        try:
            data = safe_load_yaml(read_text(path)) or {}
        except (OSError, ArtifactError, yaml.YAMLError) as exc:
            return None, None, f"{path}: {exc}"
        if not isinstance(data, dict):
            continue
        current = f"{data.get('system')}@{data.get('version')}"
        if current == wanted:
            return path, data, None
    return None, None, f"boundary {wanted!r} not found under {systems}"


def load_contract(root: Path, feature: Feature) -> Contract | None:
    """Load the feature's behaviors/corpus, or None for a docs-only feature."""
    root = root.resolve()
    behaviors_path = feature.directory / BEHAVIORS_FILE
    corpus_path = feature.directory / CORPUS_FILE
    if not behaviors_path.is_file() and not corpus_path.is_file():
        return None
    contract = Contract(feature_id=feature.feature_id, path=feature.directory)
    if not behaviors_path.is_file():
        contract.errors.append(f"{feature.feature_id}: missing `{BEHAVIORS_FILE}`")
        return contract
    if not corpus_path.is_file():
        contract.errors.append(f"{feature.feature_id}: missing `{CORPUS_FILE}`")
        return contract

    try:
        raw = safe_load_yaml(read_text(behaviors_path)) or {}
    except (OSError, ArtifactError, yaml.YAMLError) as exc:
        contract.errors.append(f"{behaviors_path}: {exc}")
        return contract
    if not isinstance(raw, dict):
        contract.errors.append(f"{behaviors_path}: document must be a mapping")
        return contract
    contract.pack = raw
    for key in ("pack", "version", "boundary", "owner", "updated_at", "behaviors"):
        if key not in raw:
            contract.errors.append(f"{behaviors_path}: missing `{key}`")
    if contract.errors:
        return contract

    for index, behavior in enumerate(raw.get("behaviors") or []):
        where = f"{behaviors_path}: behaviors[{index}]"
        if not isinstance(behavior, dict):
            contract.errors.append(f"{where} must be a mapping")
            continue
        bid = str(behavior.get("id") or "").strip()
        if not bid:
            contract.errors.append(f"{where}: missing `id`")
            continue
        if bid in contract.behaviors:
            contract.errors.append(f"{where}: duplicate behavior id {bid}")
            continue
        if not _requirements(behavior):
            contract.errors.append(f"{where}: {bid} has no `requirements` link")
        examples = behavior.get("examples")
        if not isinstance(examples, list) or not examples:
            contract.errors.append(f"{where}: {bid} needs a non-empty `examples` list")
            examples = []
        contract.behaviors[bid] = behavior
        for trace in examples:
            trace = str(trace)
            if trace in contract.trace_behaviors:
                contract.errors.append(f"{where}: trace {trace} is already used by another behavior")
            contract.trace_behaviors[trace] = bid

    try:
        lines = read_text(corpus_path).splitlines()
    except (OSError, ArtifactError) as exc:
        contract.errors.append(f"{corpus_path}: {exc}")
        return contract
    contract.corpus_path = corpus_path
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            contract.errors.append(f"{corpus_path}:{number}: invalid JSON ({exc})")
            continue
        if not isinstance(row, dict) or not row.get("id"):
            contract.errors.append(f"{corpus_path}:{number}: line needs an `id`")
            continue
        trace_id = str(row["id"])
        if trace_id in contract.corpus:
            contract.errors.append(f"{corpus_path}:{number}: duplicate trace {trace_id}")
            continue
        contract.corpus[trace_id] = row
        behavior_id = row.get("behavior")
        if behavior_id:
            contract.trace_behaviors.setdefault(trace_id, str(behavior_id))

    boundary_path, boundary, boundary_error = _load_boundary(root, str(raw.get("boundary") or ""))
    if boundary_error:
        contract.errors.append(f"{behaviors_path}: {boundary_error}")
    else:
        contract.boundary_path = boundary_path
        contract.boundary = boundary

    for trace, behavior_id in sorted(contract.trace_behaviors.items()):
        if trace not in contract.corpus:
            contract.errors.append(f"{behaviors_path}: example {trace} is not in {CORPUS_FILE}")
        elif behavior_id not in contract.behaviors:
            contract.errors.append(f"{behaviors_path}: {trace} points at unknown behavior {behavior_id}")
        else:
            row_behavior = contract.corpus[trace].get("behavior")
            if row_behavior and str(row_behavior) != behavior_id:
                contract.errors.append(
                    f"{corpus_path}: trace {trace} belongs to {row_behavior}, not {behavior_id}"
                )

    for trace in sorted(set(contract.corpus) - set(contract.trace_behaviors)):
        contract.warnings.append(
            f"{corpus_path}: trace {trace} is not an example of any behavior"
        )

    runner_path = feature.directory / RUNNER_FILE
    if runner_path.is_file():
        try:
            runner = safe_load_yaml(read_text(runner_path)) or {}
        except (OSError, ArtifactError, yaml.YAMLError) as exc:
            contract.errors.append(f"{runner_path}: {exc}")
        else:
            if not isinstance(runner, dict):
                contract.errors.append(f"{runner_path}: document must be a mapping")
            else:
                contract.runner_path = runner_path
                contract.runner = runner
                if "interpreter" in runner:
                    interpreter = runner.get("interpreter")
                    if not isinstance(interpreter, list) or not all(
                        isinstance(value, str) and value for value in interpreter
                    ):
                        contract.errors.append(
                            f"{runner_path}: interpreter must be a list of non-empty argv strings"
                        )
                if "commands" in runner:
                    commands = runner.get("commands")
                    if (
                        not isinstance(commands, list)
                        or not commands
                        or not all(isinstance(value, str) and value for value in commands)
                        or len(set(commands)) != len(commands)
                    ):
                        contract.errors.append(
                            f"{runner_path}: commands must be a non-empty list of unique command names"
                        )
                if "mutants" in runner:
                    mutants = runner.get("mutants")
                    if not isinstance(mutants, str) or not mutants.strip():
                        contract.errors.append(
                            f"{runner_path}: mutants must be a non-empty repository-relative path"
                        )
                if "protocol" in runner:
                    proto = runner.get("protocol")
                    if not isinstance(proto, str) or not proto.strip():
                        contract.errors.append(
                            f"{runner_path}: protocol must be a non-empty string"
                        )
                if "serve_args" in runner:
                    serve_args = runner.get("serve_args")
                    if not isinstance(serve_args, list) or not all(
                        isinstance(value, str) for value in serve_args
                    ):
                        contract.errors.append(
                            f"{runner_path}: serve_args must be a list of strings"
                        )
                if "port_env" in runner:
                    port_env = runner.get("port_env")
                    if not isinstance(port_env, str) or not port_env.strip():
                        contract.errors.append(
                            f"{runner_path}: port_env must be a non-empty string"
                        )
                if "health_path" in runner:
                    health_path = runner.get("health_path")
                    if not isinstance(health_path, str) or not health_path.startswith("/"):
                        contract.errors.append(
                            f"{runner_path}: health_path must be a string starting with '/'"
                        )
                if "startup_timeout" in runner:
                    st = runner.get("startup_timeout")
                    if not isinstance(st, (int, float)) or isinstance(st, bool) or st <= 0:
                        contract.errors.append(
                            f"{runner_path}: startup_timeout must be a positive number"
                        )
                if "routes" in runner:
                    routes = runner.get("routes")
                    if (
                        not isinstance(routes, list)
                        or not routes
                        or not all(isinstance(value, str) and value.strip() for value in routes)
                        or len(set(routes)) != len(routes)
                    ):
                        contract.errors.append(
                            f"{runner_path}: routes must be a non-empty list of unique route strings"
                        )
    return contract


