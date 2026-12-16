"""Content-addressed verification evidence (TODO B-071).

An evidence record is not a status label. It binds one verification result to
the exact candidate content and the exact inputs used to produce it:

* the candidate commit and relevant working-tree changes;
* feature artifacts, contract, boundary/comparators, corpus, runner metadata,
  implementation source, fixtures, suite manifest/files/requires, change scope,
  and known-deviation ledger;
* the runner version and environment identity;
* selected cases, raw observations, check results, and any exceptions.

Verification recomputes the identity and re-checks recorded observations
against the current inputs. Changing code, a fixture, a comparator, the
contract, corpus, suite, runner, or environment makes old evidence inapplicable.
A filtered run is recorded as such and can never stand in for required full
coverage.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from engine.check import evaluate_check, known_deviation_entries
from engine.classify import (
    ChangeError,
    ClassificationError,
    KNOWN_DEVIATION,
    REGRESSION,
    classify,
)
from engine.compare import ComparatorError
from engine.corpus import CorpusError, Trace, load_corpus
from engine.exceptions import (
    ExceptionGrant,
    ExceptionLedgerError,
    check_grant,
    find_matching_grant,
    load_exceptions,
)
from engine.frozen import Suite, SuiteError, load_suite
from engine.frozen.generator import (
    collect_required_files,
    sanitize_boundary,
    sanitize_pack,
)
from engine.frozen.runner import run_suite
from engine.frozen.suite import (
    GENERATOR,
    ROOT_MARKER,
    canonical_json,
    sha256_file,
    sha256_text,
)
from engine.known import DeviationError, load_deviations
from engine.mutation import MutationError, load_mutations, run_mutations
from engine.reconcile import reconcile, scan_cli_commands_file
from engine.runner import RUNNER_VERSION, RunnerError, build_env, is_python_runner
from engine.selection import SelectionError, select_traces
from engine.validate import ValidationError, boundary_id, load_yaml, validate
from sdd.check import check_root
from sdd.model import (
    ArtifactError,
    Feature,
    declared_criteria,
    declared_requirements,
    discover_features,
    load_feature,
    parse_criteria_evidence,
    parse_requirement_evidence,
)
from sdd.trace import trace_feature
from sdd.workspace import Contract, load_contract, resolve_feature, requirements

EVIDENCE_SCHEMA = "behavior-pack.evidence/v1"
EXECUTABLE_REQUIRED_CHECKS = (
    "spec-check",
    "requirement-coverage",
    "oracle-reconciliation",
    "behavior-check",
    "reconcile",
    "frozen-suite",
)
DOCS_ONLY_REQUIRED_CHECKS = (
    "spec-check",
    "requirement-coverage",
)
NON_WAIVABLE_CHECKS = {
    "spec-check",
    "requirement-coverage",
    "oracle-reconciliation",
}
DOCS_ONLY_NOT_APPLICABLE = {
    "oracle-reconciliation": "docs-only feature has no executable behavior contract",
    "behavior-check": "docs-only feature has no executable behavior contract",
    "reconcile": "docs-only feature has no runner or declared command face",
    "frozen-suite": "docs-only feature has no frozen behavior suite",
}

EXCLUDED_DIR_NAMES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
}
EXCLUDED_PREFIXES = (
    "ledger/evidence/",
    "ledger/acceptance/",
)
EXCLUDED_EXACT = {"specs/roadmap.md"}


class EvidenceError(ValueError):
    def __init__(self, errors):
        if isinstance(errors, str):
            errors = [errors]
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


@dataclass
class EvidenceVerification:
    ok: bool
    ordinary: bool
    decision: str
    feature: str
    kind: str
    evidence_id: str | None = None
    candidate: dict = field(default_factory=dict)
    selection: dict = field(default_factory=dict)
    exceptions: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    stale_reasons: list[str] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "ordinary": self.ordinary,
            "decision": self.decision,
            "feature": self.feature,
            "kind": self.kind,
            "evidence_id": self.evidence_id,
            "candidate": self.candidate,
            "selection": self.selection,
            "exceptions": self.exceptions,
            "errors": self.errors,
            "stale_reasons": self.stale_reasons,
            "checks": self.checks,
        }


def _resolve(value: str | Path, root: Path) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def _relative(path: str | Path, root: Path) -> str:
    candidate = Path(path).resolve()
    try:
        return candidate.relative_to(root.resolve()).as_posix()
    except ValueError:
        return candidate.as_posix()


def _is_feature_markdown(rel: str) -> bool:
    path = Path(rel)
    return (
        len(path.parts) == 3
        and path.parts[0] == "specs"
        and path.name in {"spec.md", "plan.md", "tasks.md", "validation.md"}
    )


def _normalized_feature_bytes(data: bytes) -> bytes:
    """Ignore local status/update metadata while preserving artifact content.

    `status` is explicitly not identity, and a status transition must not make
    evidence for the same content stale.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return data
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        return data
    kept = [
        line for line in lines[: end + 1]
        if not (line.lstrip().startswith("status:") or line.lstrip().startswith("updated:"))
    ]
    kept.extend(lines[end + 1:])
    return "".join(kept).encode("utf-8")


def _digest_file(path: Path, *, rel: str | None = None) -> str:
    data = path.read_bytes()
    if rel and _is_feature_markdown(rel):
        data = _normalized_feature_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _is_excluded(rel: str, extra_excludes: set[str]) -> bool:
    if rel in EXCLUDED_EXACT:
        return True
    for extra in extra_excludes:
        prefix = str(extra).rstrip("/")
        if prefix and (rel == prefix or rel.startswith(prefix + "/")):
            return True
    if any(rel.startswith(prefix) for prefix in EXCLUDED_PREFIXES):
        return True
    path = Path(rel)
    if any(part in EXCLUDED_DIR_NAMES for part in path.parts[:-1]):
        return True
    if any(part.endswith(".egg-info") for part in path.parts):
        return True
    return path.suffix in {".pyc", ".pyo"}


def _normalize_excludes(root: Path, values) -> set[str]:
    normalized: set[str] = set()
    for value in values or ():
        if not value:
            continue
        candidate = Path(value).expanduser()
        if candidate.is_absolute():
            try:
                rel = candidate.resolve().relative_to(root.resolve()).as_posix()
            except ValueError:
                rel = candidate.as_posix()
        else:
            rel = candidate.as_posix()
        rel = rel.strip("/")
        if rel and rel != ".":
            normalized.add(rel)
    return normalized


def _iter_files(root: Path, extra_excludes: set[str]):
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if _is_excluded(rel, extra_excludes):
            continue
        yield rel, path


def _content_sha256(root: Path, extra_excludes: set[str]) -> str:
    entries = {
        rel: _digest_file(path, rel=rel)
        for rel, path in _iter_files(root, extra_excludes)
    }
    return sha256_text(canonical_json(entries))


def _git(root: Path, *args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=False,
            check=False,
        )
    except OSError:
        return None


def _git_commit(root: Path) -> tuple[bool, str | None]:
    inside = _git(root, "rev-parse", "--is-inside-work-tree")
    if inside is None or inside.returncode != 0 or inside.stdout.strip() != b"true":
        return False, None
    head = _git(root, "rev-parse", "HEAD")
    if head is None or head.returncode != 0:
        return True, None
    return True, head.stdout.decode("utf-8").strip()


def _head_file_bytes(root: Path, rel: str) -> bytes | None:
    proc = _git(root, "show", f"HEAD:{rel}")
    if proc is None or proc.returncode != 0:
        return None
    return proc.stdout


def _parse_status_z(raw: bytes) -> list[tuple[str, str]]:
    tokens = [token for token in raw.split(b"\0") if token]
    entries: list[tuple[str, str]] = []
    index = 0
    while index < len(tokens):
        token = tokens[index].decode("utf-8", "replace")
        index += 1
        if len(token) < 4:
            continue
        code, path = token[:2], token[3:]
        entries.append((code, path))
        if code[:1] in {"R", "C"} and index < len(tokens):
            index += 1
    return entries


def candidate_identity(root: str | Path, extra_excludes=()) -> dict:
    """Return the exact candidate identity used by evidence."""
    root = Path(root).resolve()
    excludes = _normalize_excludes(root, extra_excludes)
    inside_git, commit = _git_commit(root)
    changes: list[dict] = []
    if inside_git:
        status = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
        if status is not None and status.returncode == 0:
            for code, rel in _parse_status_z(status.stdout):
                if _is_excluded(rel, excludes):
                    continue
                path = root / rel
                if _is_feature_markdown(rel) and path.is_file():
                    head = _head_file_bytes(root, rel)
                    if head is not None and _normalized_feature_bytes(head) == _normalized_feature_bytes(path.read_bytes()):
                        continue
                digest = None if not path.is_file() else _digest_file(path, rel=rel)
                changes.append({
                    "path": rel,
                    "status": code.strip() or "??",
                    "sha256": digest,
                })
    else:
        for rel, path in _iter_files(root, excludes):
            changes.append({
                "path": rel,
                "status": "uncommitted",
                "sha256": _digest_file(path, rel=rel),
            })
    return {
        "vcs": "git" if inside_git else "none",
        "commit": commit,
        "working_tree": changes,
        "content_sha256": _content_sha256(root, excludes),
    }


def environment_identity() -> dict:
    """Describe the runner/host environment without exposing raw host paths."""
    env = build_env()
    env_payload = {key: env.get(key) for key in sorted(env)}
    python_payload = {
        "implementation": sys.implementation.name,
        "version": platform.python_version(),
        "cache_tag": sys.implementation.cache_tag,
    }
    platform_payload = {
        "python_platform": sys.platform,
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
    }
    basis = {
        "runner": RUNNER_VERSION,
        "python": python_payload,
        "platform": platform_payload,
        "child_env": env_payload,
    }
    return {
        "identity": sha256_text(canonical_json(basis)),
        "runner": RUNNER_VERSION,
        "python": python_payload,
        "platform": platform_payload,
        "environment_sha256": sha256_text(canonical_json(env_payload)),
    }


def _file_ref(path: Path, root: Path) -> dict:
    rel = _relative(path, root)
    return {"path": rel, "sha256": _digest_file(path, rel=rel)}


def _input_snapshot(
    root: Path,
    feature: Feature,
    contract: Contract | None,
    kind: str,
    *,
    change_path: str | Path | None = None,
    known_deviations_path: str | Path | None = None,
    exceptions_path: str | Path | None = None,
) -> dict:
    feature_refs = {
        name: _file_ref(feature.directory / name, root)
        for name in ("spec.md", "plan.md", "tasks.md", "validation.md")
        if (feature.directory / name).is_file()
    }
    snapshot: dict[str, Any] = {
        "feature_files": feature_refs,
        "boundary": None,
        "behavior_contract": None,
        "corpus": None,
        "runner": None,
        "source": None,
        "suite": None,
        "fixtures": {},
        "change": None,
        "known_deviations": None,
        "exceptions": None,
        "mutants": None,
    }

    if change_path:
        path = _resolve(change_path, root)
        if path.is_file():
            data = load_yaml(path)
            snapshot["change"] = {
                **_file_ref(path, root),
                "change": data.get("change"),
                "pack": data.get("pack"),
                "status": data.get("status"),
            }

    kd_path = (
        _resolve(known_deviations_path, root)
        if known_deviations_path
        else root / "ledger" / "known-deviations.yaml"
    )
    if kd_path.is_file():
        snapshot["known_deviations"] = _file_ref(kd_path, root)

    exception_file = (
        _resolve(exceptions_path, root)
        if exceptions_path
        else root / "ledger" / "exceptions.yaml"
    )
    if exception_file.is_file():
        snapshot["exceptions"] = _file_ref(exception_file, root)

    if kind == "docs-only" or contract is None:
        return snapshot

    boundary_path = Path(contract.boundary_path) if contract.boundary_path else None
    contract_path = contract.path / "behaviors.yaml"
    corpus_path = Path(contract.corpus_path) if contract.corpus_path else None
    runner_path = contract.runner_path
    source = _resolve(contract.source, root) if contract.source else None

    snapshot["boundary"] = _file_ref(boundary_path, root) if boundary_path and boundary_path.is_file() else None
    snapshot["behavior_contract"] = _file_ref(contract_path, root) if contract_path.is_file() else None
    snapshot["corpus"] = _file_ref(corpus_path, root) if corpus_path and corpus_path.is_file() else None
    snapshot["runner"] = _file_ref(runner_path, root) if runner_path and runner_path.is_file() else None
    snapshot["source"] = _file_ref(source, root) if source and source.is_file() else None
    if contract.mutants:
        mutants_path = _resolve(contract.mutants, root)
        if mutants_path.is_file():
            snapshot["mutants"] = _file_ref(mutants_path, root)
        else:
            snapshot["mutants"] = {
                "path": _relative(mutants_path, root),
                "sha256": None,
                "missing": True,
            }

    if boundary_path and boundary_path.is_file() and corpus_path and corpus_path.is_file():
        boundary = load_yaml(boundary_path)
        traces = load_corpus(
            corpus_path,
            boundary=boundary,
            pack=load_yaml(contract_path),
            check_paths=True,
            root=_resolve(contract.run_root, root),
        )
        required = collect_required_files(traces, _resolve(contract.run_root, root))
        snapshot["fixtures"] = {
            rel: sha256_file(path)
            for rel, path in sorted(required.items())
        }

    suite_path = contract.suite_path(root)
    if suite_path and suite_path.is_dir():
        suite = load_suite(suite_path)
        snapshot["suite"] = {
            "path": _relative(suite_path, root),
            "suite": suite.suite_id,
            "pack": suite.manifest.get("pack"),
            "boundary": suite.manifest.get("boundary"),
            "generator": suite.manifest.get("generator"),
            "suite_hash": suite.manifest.get("suite_hash"),
            "manifest_sha256": sha256_file(suite_path / "manifest.json"),
            "files": suite.manifest.get("files"),
            "requires": suite.manifest.get("requires") or {},
        }
    return snapshot


def _feature_contract(root: Path, feature_id: str) -> tuple[Feature, Contract | None, str]:
    feature = resolve_feature(root, feature_id)
    contract = load_contract(root, feature)
    if contract is None:
        return feature, None, "docs-only"
    if contract.errors:
        raise EvidenceError(contract.errors)
    if not contract.behaviors:
        raise EvidenceError(f"{feature.feature_id}: behaviors.yaml has no behaviors")
    return feature, contract, "executable"


def _public_check_problem(result) -> list[str]:
    return [
        issue.message
        for group in (result.constitution_issues, result.roadmap_issues)
        for issue in group
        if issue.level == "error"
    ] + [
        issue.message
        for feature in result.features
        for issue in feature.issues
        if issue.level == "error"
    ]


def _spec_check(root: Path, feature: Feature) -> dict:
    report = check_root(root, [feature.feature_id])
    errors = _public_check_problem(report)
    return {
        "name": "spec-check",
        "required": True,
        "status": "pass" if not errors else "fail",
        "exit_code": 0 if not errors else 1,
        "summary": {
            "errors": report.errors,
            "warnings": report.warnings,
        },
        "errors": errors,
    }


def _coverage_check(feature: Feature, contract: Contract | None, kind: str) -> dict:
    matrix = trace_feature(feature, contract)
    errors: list[str] = []
    for gap in matrix["gaps"]:
        missing = ", ".join(gap["missing"])
        errors.append(f"{gap['requirement']} missing {missing}")
    for row in matrix["criteria"]:
        if not row["covered"]:
            errors.append(f"{row['criterion']} has no evidence")

    if contract is not None:
        requirements_ids = {row["id"] for row in declared_requirements(feature.spec_body)}
        for behavior_id, behavior in contract.behaviors.items():
            linked = requirements(behavior)
            if not linked:
                errors.append(f"{behavior_id} has no requirements")
            for requirement in linked:
                if requirement not in requirements_ids:
                    errors.append(f"{behavior_id} links unknown requirement {requirement}")
            if not behavior.get("examples"):
                errors.append(f"{behavior_id} has no corpus examples")

    rows = parse_requirement_evidence(feature.validation_body)
    seen = {row["requirement"] for row in rows if row["evidence"].strip()}
    for req in declared_requirements(feature.spec_body):
        if req["id"] not in seen:
            errors.append(f"{req['id']} has no validation evidence")
    criteria_rows = parse_criteria_evidence(feature.validation_body)
    criteria_seen = {row["criterion"] for row in criteria_rows if row["evidence"].strip()}
    for criterion in declared_criteria(feature.spec_body):
        if criterion["id"] not in criteria_seen:
            errors.append(f"{criterion['id']} has no validation evidence")

    return {
        "name": "requirement-coverage",
        "required": True,
        "status": "pass" if not errors else "fail",
        "exit_code": 0 if not errors else 1,
        "summary": matrix["coverage"],
        "errors": errors,
    }


def _oracle_reconciliation(
    root: Path,
    feature: Feature,
    contract: Contract,
    boundary: dict,
    pack: dict,
    suite: Suite | None,
    suite_error: str | None = None,
) -> dict:
    errors: list[str] = []
    if suite is None:
        errors.append(suite_error or f"missing frozen suite for {contract.suite_name}")
        return {
            "name": "oracle-reconciliation",
            "required": True,
            "status": "fail",
            "exit_code": 1,
            "summary": {"suite": None},
            "errors": errors,
        }

    expected_boundary = json.loads(canonical_json(sanitize_boundary(boundary)))
    expected_pack = json.loads(canonical_json(sanitize_pack(pack)))
    if suite.boundary != expected_boundary:
        errors.append("frozen boundary/comparators do not match the live boundary")
    if suite.pack != expected_pack:
        errors.append("frozen pack does not match the live behavior contract")
    if suite.manifest.get("generator") != GENERATOR:
        errors.append(
            f"frozen suite generator {suite.manifest.get('generator')!r} is not {GENERATOR!r}"
        )

    corpus_path = Path(contract.corpus_path)
    live_rows = [
        json.loads(line)
        for line in corpus_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    suite_rows = [
        json.loads(line)
        for line in (suite.path / "corpus.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if live_rows != suite_rows:
        errors.append("frozen corpus does not match the live corpus")

    expected_cases = [
        {"behavior": behavior["id"], "trace": trace, "since": behavior.get("since")}
        for behavior in pack.get("behaviors") or []
        for trace in behavior.get("examples") or []
    ]
    actual_cases = [
        {"behavior": case.behavior, "trace": case.trace, "since": case.since}
        for case in suite.cases
    ]
    if actual_cases != expected_cases:
        errors.append("frozen cases do not match the live behavior examples")

    requirement_rows = declared_requirements(feature.spec_body)
    requirement_ids = {row["id"] for row in requirement_rows}
    behavior_ids = {behavior["id"] for behavior in pack.get("behaviors") or []}
    suite_behaviors = {case.behavior for case in suite.cases}
    suite_traces = {case.trace for case in suite.cases}
    example_traces = {
        str(trace)
        for behavior in pack.get("behaviors") or []
        for trace in behavior.get("examples") or []
    }

    for requirement in sorted(requirement_ids):
        mapped = contract.behaviors_for_requirement(requirement)
        if not mapped:
            errors.append(f"{requirement} has no behavior in the live contract")
            continue
        missing_suite = sorted(set(mapped) - suite_behaviors)
        if missing_suite:
            errors.append(
                f"{requirement} maps to behavior(s) absent from the frozen oracle: "
                f"{', '.join(missing_suite)}"
            )

    for behavior in pack.get("behaviors") or []:
        behavior_id = behavior["id"]
        if behavior_id not in suite_behaviors:
            errors.append(f"behavior {behavior_id} has no frozen case")
        for trace in behavior.get("examples") or []:
            if str(trace) not in suite_traces:
                errors.append(f"behavior {behavior_id} example {trace} is not frozen")
    if behavior_ids - suite_behaviors:
        errors.append(
            "frozen suite omits behavior(s): "
            + ", ".join(sorted(behavior_ids - suite_behaviors))
        )
    if suite_behaviors - behavior_ids:
        errors.append(
            "frozen suite contains unknown behavior(s): "
            + ", ".join(sorted(suite_behaviors - behavior_ids))
        )
    for trace in sorted(example_traces - suite_traces):
        errors.append(f"live example {trace} is not in the frozen oracle")
    for trace in sorted(suite_traces - example_traces):
        errors.append(f"frozen trace {trace} is not a live behavior example")

    # The suite verifies its own bundled files. Acceptance also proves those
    # bundled bytes still match the live workspace inputs.
    for rel, expected in sorted((suite.requires or {}).items()):
        if rel == ROOT_MARKER:
            continue
        live = root / rel
        if not live.is_file():
            errors.append(f"live fixture {rel} is missing")
        elif sha256_file(live) != expected:
            errors.append(f"live fixture {rel} differs from the frozen suite")

    return {
        "name": "oracle-reconciliation",
        "required": True,
        "status": "pass" if not errors else "fail",
        "exit_code": 0 if not errors else 1,
        "summary": {
            "requirements": len(requirement_ids),
            "behaviors": len(behavior_ids),
            "suite_behaviors": len(suite_behaviors),
            "suite_cases": len(suite.cases),
            "suite": suite.suite_id,
            "suite_hash": suite.manifest.get("suite_hash"),
        },
        "errors": errors,
    }


def _violations_from_report(report) -> list[dict]:
    return [
        {
            "trace": result.trace_id,
            "behavior": result.behavior,
            "class": result.klass,
        }
        for result in report.results
        if result.klass in {
            "regression",
            "declared change",
            "ambiguity",
            "known deviation",
        }
    ]


def _reconcile_implementation(
    boundary: dict,
    pack: dict,
    traces: list[Trace],
    *,
    source: Path | None,
    interpreter: Sequence[str] | None,
    declared_commands: Sequence[str] | None,
):
    if source is None or not source.is_file():
        raise RunnerError("missing runner: configure `source` in runner.yaml or pass --source")
    if declared_commands is not None:
        actual = set(declared_commands)
    elif is_python_runner(source, interpreter):
        actual = scan_cli_commands_file(source)
    else:
        raise RunnerError(
            "non-Python runner must declare `commands` in runner.yaml for reconciliation"
        )
    return reconcile(boundary, pack, traces, actual_commands=actual)


def _behavior_check(
    boundary: dict,
    pack: dict,
    contract: Contract,
    root: Path,
    *,
    source: Path | None,
    interpreter: Sequence[str] | None,
    change_path: Path | None,
    known_deviations_path: Path | None,
    trace_ids: list[str],
    behaviors: list[str],
    limit: int | None,
    allow_proposed: bool,
    today: date,
) -> dict:
    if source is None or not source.is_file():
        return {
            "name": "behavior-check",
            "required": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": "missing runner"},
            "errors": ["missing runner: configure `source` in runner.yaml or pass --source"],
            "violations": [],
        }
    try:
        outcome = evaluate_check(
            boundary,
            pack,
            contract.corpus_path,
            source=source,
            interpreter=interpreter,
            root=_resolve(contract.run_root, root),
            change_path=change_path,
            known_deviations_path=known_deviations_path,
            allow_proposed=allow_proposed,
            today=today,
            trace_ids=trace_ids,
            behaviors=behaviors,
            limit=limit,
        )
    except (
        CorpusError, ValidationError, ComparatorError, SelectionError,
        ClassificationError, ChangeError, DeviationError, RunnerError,
        ValueError, OSError,
    ) as exc:
        return {
            "name": "behavior-check",
            "required": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": str(exc)},
            "errors": [str(exc)],
            "violations": [],
        }

    report = outcome.report
    summary = report.summary()
    violations = _violations_from_report(report)
    unapproved = report.has_unapproved_changes
    preview = bool(allow_proposed and unapproved)
    has_exception = any(
        result.klass in {"known deviation", "declared change"}
        for result in report.results
    )
    if report.has_regressions():
        status = "fail"
    elif preview:
        status = "preview"
    elif has_exception:
        status = "pass_with_exception"
    else:
        status = "pass"
    errors = []
    if report.has_regressions():
        errors.append(f"{summary['regression']} behavioral regression(s)")
    if unapproved and not allow_proposed:
        errors.append("declared change is not covered by an accepted change scope")
    observations = [
        {
            "trace": trace.id,
            "behavior": trace.behavior,
            "actual": outcome.actuals[trace.id],
        }
        for trace in outcome.traces
    ]
    return {
        "name": "behavior-check",
        "required": True,
        "status": status,
        "exit_code": report.exit_code,
        "summary": summary,
        "errors": errors,
        "violations": violations,
        "selected": [trace.id for trace in outcome.traces],
        "total": len(outcome.all_traces),
        "preview": preview,
        "observations": observations,
        "exceptions": [
            {
                "kind": "known-deviation",
                "id": result.known_deviation,
                "trace": result.trace_id,
                "behavior": result.behavior,
            }
            for result in report.results
            if result.klass == "known deviation" and result.known_deviation
        ] + [
            {
                "kind": "declared-change",
                "id": result.change,
                "trace": result.trace_id,
                "behavior": result.behavior,
            }
            for result in report.results
            if result.klass == "declared change" and result.change
        ],
    }


def _reconcile_check(
    boundary: dict,
    pack: dict,
    traces: list[Trace],
    *,
    source: Path | None,
    interpreter: Sequence[str] | None,
    declared_commands: Sequence[str] | None,
) -> dict:
    if source is None or not source.is_file():
        return {
            "name": "reconcile",
            "required": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": "missing runner"},
            "errors": ["missing runner: configure `source` in runner.yaml or pass --source"],
            "violations": [],
        }
    try:
        result = _reconcile_implementation(
            boundary,
            pack,
            traces,
            source=source,
            interpreter=interpreter,
            declared_commands=declared_commands,
        )
    except (OSError, ValueError) as exc:
        return {
            "name": "reconcile",
            "required": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": str(exc)},
            "errors": [str(exc)],
            "violations": [],
        }
    return {
        "name": "reconcile",
        "required": True,
        "status": "pass" if result.ok() else "fail",
        "exit_code": 0 if result.ok() else 1,
        "summary": {
            "traces": len(traces),
            "errors": len(result.errors),
            "warnings": len(result.warnings),
        },
        "errors": list(result.errors),
        "warnings": list(result.warnings),
        "violations": [],
    }


def _frozen_check(
    suite: Suite | None,
    suite_error: str | None,
    *,
    source: Path | None,
    interpreter: Sequence[str] | None,
    root: Path,
    run_root: Path,
    trace_ids: list[str],
    behaviors: list[str],
    limit: int | None,
    known_deviations_path: Path | None,
    today: date,
) -> dict:
    if source is None or not source.is_file():
        return {
            "name": "frozen-suite",
            "required": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": "missing runner"},
            "errors": ["missing runner: configure `source` in runner.yaml or pass --source"],
            "violations": [],
        }
    if suite is None:
        return {
            "name": "frozen-suite",
            "required": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": "missing suite"},
            "errors": [suite_error or "missing frozen behavior suite"],
            "violations": [],
        }
    execution_root = None if suite.requires else run_root
    try:
        result = run_suite(
            suite,
            source,
            execution_root,
            interpreter=interpreter,
            trace_ids=trace_ids,
            behaviors=behaviors,
            limit=limit,
        )
    except (SuiteError, RunnerError, SelectionError, OSError, ValueError) as exc:
        return {
            "name": "frozen-suite",
            "required": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": str(exc)},
            "errors": [str(exc)],
            "violations": [],
        }
    try:
        known = known_deviation_entries(
            known_deviations_path,
            all_traces=list(suite.traces),
            boundary=suite.boundary,
            behavior_ids=suite.behavior_ids,
            today=today,
        )
        selected_traces = [suite.trace(trace_id) for trace_id in result.selected]
        selected_actuals = {trace_id: result.actuals[trace_id] for trace_id in result.selected}
        report = classify(
            selected_traces,
            selected_actuals,
            suite.boundary.get("comparators") or [],
            known_deviations=known,
            pack=suite.manifest.get("pack"),
            known_behaviors=suite.behavior_ids,
            total_traces=len(suite.cases),
        )
    except (SuiteError, ClassificationError, DeviationError, ComparatorError, ValueError) as exc:
        return {
            "name": "frozen-suite",
            "required": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": str(exc)},
            "errors": [str(exc)],
            "violations": [],
        }
    failures = [item for item in report.results if item.klass == REGRESSION]
    violations = [
        {
            "trace": failure.trace_id,
            "behavior": failure.behavior,
            "class": "regression",
        }
        for failure in failures
    ]
    exceptions = [
        {
            "kind": "known-deviation",
            "id": item.known_deviation,
            "trace": item.trace_id,
            "behavior": item.behavior,
        }
        for item in report.results
        if item.klass == KNOWN_DEVIATION and item.known_deviation
    ]
    status = "fail" if failures else "pass_with_exception" if exceptions else "pass"
    observations = [
        {
            "trace": trace_id,
            "behavior": next(
                case.behavior for case in suite.cases if case.trace == trace_id
            ),
            "actual": result.actuals[trace_id],
        }
        for trace_id in result.selected
    ]
    return {
        "name": "frozen-suite",
        "required": True,
        "status": status,
        "exit_code": 1 if failures else 0,
        "summary": {
            "suite": suite.suite_id,
            "cases": result.cases,
            "failures": len(failures),
            "raw_failures": len(result.failures),
            "total": result.total_cases,
        },
        "errors": [
            f"{failure.trace_id} ({failure.behavior}): {failure.differences[0].detail}"
            for failure in failures
        ],
        "violations": violations,
        "selected": list(result.selected),
        "total": result.total_cases,
        "observations": observations,
        "exceptions": exceptions,
    }


def _mutation_check(
    contract: Contract,
    source: Path | None,
    suite: Suite | None,
    *,
    root: Path,
    run_root: Path,
    interpreter: Sequence[str] | None,
) -> dict | None:
    if not contract.mutants:
        return None
    if source is None or not source.is_file():
        return {
            "name": "mutation-check",
            "required": False,
            "advisory": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": "missing runner"},
            "errors": ["missing runner: configure `source` in runner.yaml or pass --source"],
            "survivors": [],
            "results": [],
        }
    mutants_path = _resolve(contract.mutants, root)
    if not mutants_path.is_file():
        return {
            "name": "mutation-check",
            "required": False,
            "advisory": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": "missing mutations file"},
            "errors": [f"missing mutation file: {contract.mutants}"],
            "survivors": [],
            "results": [],
        }
    if suite is None:
        return {
            "name": "mutation-check",
            "required": False,
            "advisory": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": "missing suite"},
            "errors": ["mutation check needs a frozen behavior suite"],
            "survivors": [],
            "results": [],
        }
    execution_root = None if suite.requires else run_root
    try:
        mutations = load_mutations(mutants_path)
        data = run_mutations(
            source,
            suite,
            mutations,
            root=execution_root,
            project_root=root,
            interpreter=interpreter,
        )
    except (
        MutationError, SuiteError, RunnerError, ComparatorError,
        OSError, ValueError,
    ) as exc:
        return {
            "name": "mutation-check",
            "required": False,
            "advisory": True,
            "status": "fail",
            "exit_code": 2,
            "summary": {"error": str(exc)},
            "errors": [str(exc)],
            "survivors": [],
            "results": [],
        }
    survivors = [
        result["id"]
        for result in data.get("results") or []
        if not result.get("killed")
    ]
    return {
        "name": "mutation-check",
        "required": False,
        "advisory": True,
        "status": "pass" if not survivors else "review",
        "exit_code": 0,
        "summary": {
            "suite": data.get("suite"),
            "total": data.get("total", 0),
            "killed": data.get("killed", 0),
            "survived": data.get("survived", 0),
            "mutation_score": data.get("mutation_score", 0.0),
            "review_required": bool(survivors),
        },
        "errors": [],
        "survivors": survivors,
        "results": [
            {
                "id": result.get("id"),
                "killed": bool(result.get("killed")),
                "failing": list(result.get("failing") or []),
                "error": result.get("error"),
            }
            for result in data.get("results") or []
        ],
    }


def _check_selection(
    checks: list[dict],
    *,
    kind: str,
    all_trace_ids: list[str],
    suite_trace_ids: list[str] | None,
    filters: dict,
    intended_selected: list[str] | None = None,
) -> dict:
    filtered = bool(filters.get("trace") or filters.get("behavior") or filters.get("limit") is not None)
    behavior = next((check for check in checks if check["name"] == "behavior-check"), None)
    frozen = next((check for check in checks if check["name"] == "frozen-suite"), None)
    if kind == "docs-only":
        docs = ["spec.md", "plan.md", "tasks.md", "validation.md"]
        return {
            "full": not filtered,
            "selected": docs if not filtered else [],
            "total": len(docs),
            "filters": filters,
            "cases": docs,
        }
    selected = (
        list(intended_selected)
        if intended_selected is not None
        else list(behavior.get("selected", [])) if behavior else []
    )
    total = behavior.get("total", len(all_trace_ids)) if behavior else len(all_trace_ids)
    frozen_selected = list(frozen.get("selected", [])) if frozen else []
    full = (
        not filtered
        and selected == list(all_trace_ids)
        and total == len(all_trace_ids)
    )
    return {
        "full": full,
        "selected": selected,
        "total": total,
        "filters": filters,
        "cases": selected,
        "frozen_selected": frozen_selected,
    }


def _load_optional_exceptions(path: Path) -> list[ExceptionGrant]:
    if not path.is_file():
        return []
    try:
        return load_exceptions(path)
    except ExceptionLedgerError as exc:
        raise EvidenceError(exc.errors) from exc


def _apply_check_waivers(
    checks: list[dict],
    *,
    grants: list[ExceptionGrant],
    feature: str,
    candidate_commit: str | None,
    today: date,
) -> list[dict]:
    applied: list[dict] = []
    for check in checks:
        if check.get("status") in {"pass", "pass_with_exception", "not_applicable"}:
            continue
        if not check.get("required"):
            continue
        if check.get("name") in NON_WAIVABLE_CHECKS:
            continue
        failing_behaviors = {
            item["behavior"]
            for item in check.get("violations") or []
            if item.get("behavior")
        }
        failing_traces = {
            item["trace"]
            for item in check.get("violations") or []
            if item.get("trace")
        }
        grant, problems = find_matching_grant(
            grants,
            feature=feature,
            check=check["name"],
            candidate_commit=candidate_commit,
            failing_behaviors=failing_behaviors,
            failing_traces=failing_traces,
            today=today,
        )
        if grant is None:
            if problems:
                check.setdefault("waiver_rejections", []).extend(problems)
            continue
        check["underlying_status"] = check.get("status")
        check["status"] = "waived"
        exception = {
            "kind": "check-waiver",
            "id": grant.id,
            "check": check["name"],
            "reason": grant.reason,
            "owner": grant.owner,
            "approved_by": grant.approved_by,
            "granted": grant.granted.isoformat() if grant.granted else None,
            "expires": grant.expires.isoformat(),
            "scope": grant.scope,
        }
        check.setdefault("exceptions", []).append(exception)
        applied.append(exception)
    return applied


def _record_id(record: dict) -> str:
    checks = []
    for check in record.get("checks") or []:
        checks.append({
            "name": check.get("name"),
            "required": bool(check.get("required")),
            "status": check.get("status"),
            "underlying_status": check.get("underlying_status"),
            "exit_code": check.get("exit_code"),
            "summary": check.get("summary") if isinstance(check.get("summary"), dict) else {},
            "violations": sorted(
                (
                    str(item.get("trace") or ""),
                    str(item.get("behavior") or ""),
                    str(item.get("class") or ""),
                )
                for item in check.get("violations") or []
            ),
        })
    basis = {
        "schema": record.get("schema"),
        "feature": record.get("feature"),
        "kind": record.get("kind"),
        "candidate": {
            "commit": (record.get("candidate") or {}).get("commit"),
            "content_sha256": (record.get("candidate") or {}).get("content_sha256"),
        },
        "inputs": record.get("inputs"),
        "runner": record.get("runner"),
        "environment": {
            "identity": (record.get("environment") or {}).get("identity"),
        },
        "selection": {
            "full": (record.get("selection") or {}).get("full"),
            "cases": (record.get("selection") or {}).get("cases"),
            "total": (record.get("selection") or {}).get("total"),
        },
        "checks": checks,
        "exceptions": sorted(
            (
                str(item.get("kind") or ""),
                str(item.get("id") or ""),
                str(item.get("check") or ""),
                str(item.get("trace") or ""),
                str(item.get("behavior") or ""),
            )
            for item in record.get("exceptions") or []
        ),
        "result": {
            "status": (record.get("result") or {}).get("status"),
            "ordinary": (record.get("result") or {}).get("ordinary"),
            "acceptance_eligible": (record.get("result") or {}).get("acceptance_eligible"),
        },
    }
    return sha256_text(canonical_json(basis))


def collect_evidence(
    root: str | Path,
    feature_id: str,
    *,
    out_path: str | Path | None = None,
    trace_ids: list[str] | tuple[str, ...] = (),
    behaviors: list[str] | tuple[str, ...] = (),
    limit: int | None = None,
    change_path: str | Path | None = None,
    known_deviations_path: str | Path | None = None,
    exceptions_path: str | Path | None = None,
    allow_proposed: bool = False,
    today: date | None = None,
    exclude_paths=(),
) -> dict:
    """Run the required checks and build one deterministic evidence record."""
    root = Path(root).resolve()
    day = today or date.today()
    feature, contract, kind = _feature_contract(root, feature_id)
    filters = {
        "trace": [str(item) for item in trace_ids],
        "behavior": [str(item) for item in behaviors],
        "limit": limit,
        "allow_proposed": bool(allow_proposed),
    }
    extra_excludes = list(exclude_paths)
    if out_path:
        extra_excludes.append(str(_resolve(out_path, root)))
    exception_file = (
        _resolve(exceptions_path, root)
        if exceptions_path
        else root / "ledger" / "exceptions.yaml"
    )
    candidate = candidate_identity(root, extra_excludes)
    inputs = _input_snapshot(
        root,
        feature,
        contract,
        kind,
        change_path=change_path,
        known_deviations_path=known_deviations_path,
        exceptions_path=exception_file,
    )
    environment = environment_identity()

    boundary: dict | None = None
    pack: dict | None = None
    suite: Suite | None = None
    suite_error: str | None = None
    all_traces: list[Trace] = []
    all_trace_ids: list[str] = []
    suite_trace_ids: list[str] | None = None
    intended_selected: list[str] = []
    source: Path | None = None
    interpreter: list[str] | None = None
    implementation_commands: list[str] | None = None
    mutants: str | None = None
    run_root = root
    change_file = _resolve(change_path, root) if change_path else None
    kd_path = (
        _resolve(known_deviations_path, root)
        if known_deviations_path
        else root / "ledger" / "known-deviations.yaml"
    )
    kd_file = kd_path if kd_path.is_file() else None

    checks = [_spec_check(root, feature)]
    if kind == "docs-only":
        checks.append(_coverage_check(feature, None, kind))
        for name, reason in DOCS_ONLY_NOT_APPLICABLE.items():
            checks.append({
                "name": name,
                "required": False,
                "status": "not_applicable",
                "exit_code": None,
                "summary": {},
                "errors": [],
                "reason": reason,
            })
    else:
        assert contract is not None
        assert contract.boundary_path and contract.corpus_path
        run_root = _resolve(contract.run_root, root)
        boundary = load_yaml(contract.boundary_path)
        pack = load_yaml(contract.path / "behaviors.yaml")
        errors = validate(boundary, pack)
        if errors:
            raise EvidenceError(errors)
        all_traces = load_corpus(
            contract.corpus_path,
            boundary=boundary,
            pack=pack,
            check_paths=True,
            root=run_root,
        )
        all_trace_ids = [trace.id for trace in all_traces]
        behavior_ids = [behavior["id"] for behavior in pack.get("behaviors") or []]
        selected = select_traces(
            all_traces,
            trace_ids=trace_ids,
            behaviors=behaviors,
            limit=limit,
            known_behaviors=behavior_ids,
        )
        intended_selected = [trace.id for trace in selected]
        suite_path = contract.suite_path(root)
        if suite_path and suite_path.is_dir():
            try:
                suite = load_suite(suite_path)
                suite_trace_ids = [case.trace for case in suite.cases]
            except SuiteError as exc:
                suite_error = "; ".join(exc.errors)
        else:
            suite_error = f"missing frozen suite: {suite_path}"
        source = _resolve(contract.source, root) if contract.source else None
        interpreter = contract.interpreter
        implementation_commands = contract.implementation_commands
        mutants = contract.mutants

        checks.append(_coverage_check(feature, contract, kind))
        checks.append(_oracle_reconciliation(
            root, feature, contract, boundary, pack, suite, suite_error,
        ))
        checks.append(_behavior_check(
            boundary,
            pack,
            contract,
            root,
            source=source,
            interpreter=interpreter,
            change_path=change_file,
            known_deviations_path=kd_file,
            trace_ids=list(trace_ids),
            behaviors=list(behaviors),
            limit=limit,
            allow_proposed=allow_proposed,
            today=day,
        ))
        checks.append(_reconcile_check(
            boundary,
            pack,
            all_traces,
            source=source,
            interpreter=interpreter,
            declared_commands=implementation_commands,
        ))
        checks.append(_frozen_check(
            suite,
            suite_error,
            source=source,
            interpreter=interpreter,
            root=root,
            run_root=run_root,
            trace_ids=list(trace_ids),
            behaviors=list(behaviors),
            limit=limit,
            known_deviations_path=kd_file,
            today=day,
        ))
        mutation_check = _mutation_check(
            contract,
            source,
            suite,
            root=root,
            run_root=run_root,
            interpreter=interpreter,
        )
        if mutation_check is not None:
            checks.append(mutation_check)

    grants = _load_optional_exceptions(exception_file)
    exceptions: list[dict] = []
    for check in checks:
        for exception in check.get("exceptions") or []:
            exceptions.append(exception)
    exceptions.extend(_apply_check_waivers(
        checks,
        grants=grants,
        feature=feature.feature_id,
        candidate_commit=candidate.get("commit"),
        today=day,
    ))

    selection = _check_selection(
        checks,
        kind=kind,
        all_trace_ids=all_trace_ids,
        suite_trace_ids=suite_trace_ids,
        filters=filters,
        intended_selected=intended_selected,
    )

    required = (
        list(DOCS_ONLY_REQUIRED_CHECKS)
        if kind == "docs-only"
        else list(EXECUTABLE_REQUIRED_CHECKS)
    )
    by_name = {check["name"]: check for check in checks}
    errors: list[str] = []
    for name in required:
        check = by_name.get(name)
        if check is None:
            errors.append(f"required check missing: {name}")
            continue
        if check.get("status") not in {"pass", "pass_with_exception", "waived"}:
            if check.get("errors"):
                errors.extend(f"{name}: {error}" for error in check["errors"])
            else:
                errors.append(f"required check {name} is {check.get('status')}")
    if not selection["full"]:
        errors.append(
            "filtered run cannot stand in for required full coverage "
            f"(selected {len(selection.get('selected') or [])}/{selection.get('total')})"
        )
    if any(check.get("preview") for check in checks):
        errors.append("proposed-scope preview is not acceptance evidence")
    mutation = by_name.get("mutation-check")
    if mutation and mutation.get("status") == "fail":
        errors.extend(
            f"mutation-check: {error}"
            for error in mutation.get("errors") or ["failed"]
        )

    deduped: list[dict] = []
    seen_exceptions: set[tuple] = set()
    for item in exceptions:
        key = (
            item.get("kind"),
            item.get("id"),
            item.get("check"),
            item.get("trace"),
            item.get("behavior"),
        )
        if key in seen_exceptions:
            continue
        seen_exceptions.add(key)
        deduped.append(item)
    exceptions = deduped
    ordinary = (
        not errors
        and selection["full"]
        and not exceptions
        and all(by_name.get(name, {}).get("status") == "pass" for name in required)
    )
    eligible = not errors
    if eligible and ordinary:
        result_status = "pass"
    elif eligible:
        result_status = "pass_with_exceptions"
    elif any(check.get("preview") for check in checks):
        result_status = "preview"
    else:
        result_status = "fail"
    review_required = any(
        check.get("advisory") and check.get("status") == "review"
        for check in checks
    )
    advisory = [
        {
            "name": check.get("name"),
            "status": check.get("status"),
            "summary": check.get("summary") if isinstance(check.get("summary"), dict) else {},
        }
        for check in checks
        if check.get("advisory")
    ]

    runner_snapshot = {
        "version": RUNNER_VERSION,
        "source": inputs.get("source"),
        "interpreter": interpreter,
        "implementation_commands": implementation_commands,
        "mutants": mutants,
        "run_root": _relative(run_root, root) if kind == "executable" else None,
        "config": inputs.get("runner"),
    }
    record = {
        "schema": EVIDENCE_SCHEMA,
        "feature": feature.feature_id,
        "kind": kind,
        "candidate": candidate,
        "inputs": inputs,
        "runner": runner_snapshot,
        "environment": environment,
        "selection": selection,
        "checks": checks,
        "exceptions": exceptions,
        "result": {
            "status": result_status,
            "ordinary": ordinary,
            "acceptance_eligible": eligible,
            "review_required": review_required,
            "advisory": advisory,
            "errors": errors,
        },
    }
    record["evidence_id"] = _record_id(record)
    return record


def _observations_map(check: dict) -> dict[str, dict]:
    return {
        item["trace"]: item["actual"]
        for item in check.get("observations") or []
        if isinstance(item, dict) and item.get("trace") and "actual" in item
    }


def _verify_observation_results(
    record: dict,
    root: Path,
    feature: Feature,
    contract: Contract | None,
    kind: str,
    boundary: dict | None,
    pack: dict | None,
    suite: Suite | None,
    *,
    change_path: Path | None,
    known_deviations_path: Path | None,
    today: date,
) -> list[str]:
    errors: list[str] = []
    checks = {check["name"]: check for check in record.get("checks") or []}
    if kind == "docs-only":
        return errors

    assert contract is not None and boundary is not None and pack is not None
    filters = (record.get("selection") or {}).get("filters") or {}
    try:
        behavior = checks["behavior-check"]
        if behavior.get("observations"):
            reconstructed = evaluate_check(
                boundary,
                pack,
                contract.corpus_path,
                actuals=_observations_map(behavior),
                interpreter=contract.interpreter,
                root=_resolve(contract.run_root, root),
                change_path=change_path,
                known_deviations_path=known_deviations_path,
                allow_proposed=bool(filters.get("allow_proposed")),
                today=today,
                trace_ids=list(filters.get("trace") or []),
                behaviors=list(filters.get("behavior") or []),
                limit=filters.get("limit"),
            )
            expected = reconstructed.report
            if behavior.get("exit_code") != expected.exit_code:
                errors.append("behavior-check exit_code does not match its recorded observations")
            if behavior.get("summary") != expected.summary():
                errors.append("behavior-check summary does not match its recorded observations")
            expected_status = (
                "fail" if expected.has_regressions()
                else "preview" if (filters.get("allow_proposed") and expected.has_unapproved_changes)
                else "pass_with_exception" if any(
                    item.klass in {"known deviation", "declared change"}
                    for item in expected.results
                )
                else "pass"
            )
            if behavior.get("underlying_status", behavior.get("status")) != expected_status:
                errors.append("behavior-check status does not match its recorded observations")
    except (
        CorpusError, ValidationError, ComparatorError, SelectionError,
        ValueError, OSError, KeyError,
    ) as exc:
        errors.append(f"behavior-check cannot be reconciled: {exc}")

    try:
        reconcile_check = checks["reconcile"]
        source_input = (record.get("inputs") or {}).get("source") or {}
        source_path = root / source_input["path"] if source_input.get("path") else None
        traces = load_corpus(
            contract.corpus_path,
            boundary=boundary,
            pack=pack,
            check_paths=True,
            root=_resolve(contract.run_root, root),
        )
        if source_path and source_path.is_file():
            try:
                result = _reconcile_implementation(
                    boundary,
                    pack,
                    traces,
                    source=source_path,
                    interpreter=contract.interpreter,
                    declared_commands=contract.implementation_commands,
                )
                expected_status = "pass" if result.ok() else "fail"
                if reconcile_check.get("underlying_status", reconcile_check.get("status")) != expected_status:
                    errors.append(
                        "reconcile status does not match the current declaration and source"
                    )
                if reconcile_check.get("summary", {}).get("errors") != len(result.errors):
                    errors.append("reconcile error count does not match the current inputs")
            except (OSError, ValueError, RunnerError) as exc:
                if reconcile_check.get("underlying_status", reconcile_check.get("status")) != "fail":
                    errors.append(f"reconcile claims success despite a runner error: {exc}")
        elif reconcile_check.get("underlying_status", reconcile_check.get("status")) != "fail":
            errors.append("reconcile claims success without a runner")
    except (CorpusError, OSError, ValueError, KeyError) as exc:
        errors.append(f"reconcile cannot be verified: {exc}")

    try:
        frozen = checks["frozen-suite"]
        if suite is not None and frozen.get("observations"):
            actuals = _observations_map(frozen)
            selected_traces = [
                suite.trace(trace_id) for trace_id in frozen.get("selected") or []
            ]
            known = known_deviation_entries(
                known_deviations_path,
                all_traces=list(suite.traces),
                boundary=suite.boundary,
                behavior_ids=suite.behavior_ids,
                today=today,
            )
            report = classify(
                selected_traces,
                {trace.id: actuals[trace.id] for trace in selected_traces},
                suite.boundary.get("comparators") or [],
                known_deviations=known,
                pack=suite.manifest.get("pack"),
                known_behaviors=suite.behavior_ids,
                total_traces=len(suite.cases),
            )
            failures = sum(1 for item in report.results if item.klass == REGRESSION)
            exceptions = sum(1 for item in report.results if item.klass == KNOWN_DEVIATION)
            expected_status = (
                "fail" if failures
                else "pass_with_exception" if exceptions
                else "pass"
            )
            if frozen.get("underlying_status", frozen.get("status")) != expected_status:
                errors.append("frozen-suite status does not match its recorded observations")
            if (frozen.get("summary") or {}).get("failures") != failures:
                errors.append("frozen-suite failure count does not match its recorded observations")
    except (SuiteError, ComparatorError, ClassificationError, DeviationError, KeyError, ValueError) as exc:
        errors.append(f"frozen-suite cannot be verified: {exc}")

    mutation_check = checks.get("mutation-check")
    if contract.mutants:
        if mutation_check is None:
            errors.append("missing mutation-check evidence for configured mutants")
        elif mutation_check.get("status") == "fail":
            errors.append(
                "mutation-check failed: "
                + "; ".join(mutation_check.get("errors") or ["unusable mutation input"])
            )
        else:
            results = mutation_check.get("results") or []
            total = len(results)
            killed = sum(1 for item in results if item.get("killed"))
            survived = total - killed
            expected_status = "pass" if survived == 0 else "review"
            summary = mutation_check.get("summary") or {}
            if total == 0:
                errors.append("mutation-check has no mutation results")
            if summary.get("total") != total or summary.get("killed") != killed:
                errors.append("mutation-check counts do not match its recorded results")
            if summary.get("survived") != survived:
                errors.append("mutation-check survivor count does not match its results")
            expected_score = round(killed / total, 4) if total else 0.0
            if summary.get("mutation_score") != expected_score:
                errors.append("mutation-check score does not match its results")
            if summary.get("review_required") != bool(survived):
                errors.append("mutation-check review flag does not match its survivors")
            if mutation_check.get("status") != expected_status:
                errors.append("mutation-check status does not match its recorded results")
            actual_survivors = sorted(
                str(item.get("id"))
                for item in results
                if not item.get("killed")
            )
            if sorted(mutation_check.get("survivors") or []) != actual_survivors:
                errors.append("mutation-check survivor list does not match its results")
    elif mutation_check is not None:
        errors.append("mutation-check evidence is present without runner.yaml mutants")
    return errors


def verify_evidence_record(
    record: dict,
    root: str | Path,
    feature_id: str | None = None,
    *,
    evidence_path: str | Path | None = None,
    exceptions_path: str | Path | None = None,
    trusted_exceptions: list[ExceptionGrant] | None = None,
    exclude_paths=(),
    today: date | None = None,
) -> EvidenceVerification:
    """Recompute input identity and validate one evidence record."""
    root = Path(root).resolve()
    day = today or date.today()
    errors: list[str] = []
    stale: list[str] = []
    if not isinstance(record, dict):
        return EvidenceVerification(
            False, False, "rejected", feature_id or "?", "unknown",
            errors=["evidence must be a JSON object"],
        )
    if record.get("schema") != EVIDENCE_SCHEMA:
        errors.append(
            f"unsupported evidence schema {record.get('schema')!r}; expected {EVIDENCE_SCHEMA!r}"
        )
    else:
        expected_id = _record_id(record)
        if record.get("evidence_id") != expected_id:
            errors.append("evidence_id does not match the recorded evidence contents")
    expected_feature = feature_id or str(record.get("feature") or "")
    if not expected_feature:
        errors.append("evidence does not name a feature")
        return EvidenceVerification(False, False, "rejected", "?", "unknown", errors=errors)
    if record.get("feature") != expected_feature:
        errors.append(
            f"evidence is for feature {record.get('feature')!r}, not {expected_feature!r}"
        )
    try:
        feature, contract, kind = _feature_contract(root, expected_feature)
    except (ArtifactError, EvidenceError, OSError) as exc:
        errors.append(str(exc))
        return EvidenceVerification(
            False, False, "rejected", expected_feature, str(record.get("kind") or "unknown"),
            evidence_id=record.get("evidence_id"), errors=errors,
        )
    if record.get("kind") != kind:
        stale.append(f"feature kind changed from {record.get('kind')!r} to {kind!r}")
    if (record.get("result") or {}).get("status") == "preview":
        errors.append("proposed-scope preview is not acceptance evidence")

    extra_excludes = list(exclude_paths)
    if evidence_path:
        extra_excludes.append(str(_resolve(evidence_path, root)))
    current_candidate = candidate_identity(root, extra_excludes)
    recorded_candidate = record.get("candidate") or {}
    if recorded_candidate.get("commit") != current_candidate.get("commit"):
        stale.append(
            f"candidate commit changed: evidence has {recorded_candidate.get('commit')!r}, "
            f"current is {current_candidate.get('commit')!r}"
        )
    if recorded_candidate.get("content_sha256") != current_candidate.get("content_sha256"):
        stale.append("candidate content changed since evidence was recorded")

    change_input = (record.get("inputs") or {}).get("change")
    change_path = root / change_input["path"] if isinstance(change_input, dict) and change_input.get("path") else None
    kd_input = (record.get("inputs") or {}).get("known_deviations")
    kd_path = root / kd_input["path"] if isinstance(kd_input, dict) and kd_input.get("path") else None
    exception_input = (record.get("inputs") or {}).get("exceptions")
    evidence_exceptions_path = (
        root / exception_input["path"]
        if isinstance(exception_input, dict) and exception_input.get("path")
        else None
    )
    try:
        current_inputs = _input_snapshot(
            root,
            feature,
            contract,
            kind,
            change_path=change_path,
            known_deviations_path=kd_path,
            exceptions_path=evidence_exceptions_path,
        )
    except (ValidationError, CorpusError, SuiteError, ArtifactError, OSError) as exc:
        errors.append(f"cannot recompute inputs: {exc}")
        current_inputs = {}
    if current_inputs and record.get("inputs") != current_inputs:
        changed = sorted(
            key
            for key in set(record.get("inputs") or {}) | set(current_inputs)
            if (record.get("inputs") or {}).get(key) != current_inputs.get(key)
        )
        stale.append(
            "verification inputs changed: " + ", ".join(changed)
        )

    current_env = environment_identity()
    recorded_env = record.get("environment") or {}
    if recorded_env.get("identity") != current_env.get("identity"):
        stale.append("environment identity changed since evidence was recorded")
    if (record.get("runner") or {}).get("version") != RUNNER_VERSION:
        stale.append(
            f"runner version changed: evidence has {(record.get('runner') or {}).get('version')!r}, "
            f"current is {RUNNER_VERSION!r}"
        )
    if kind == "executable" and contract is not None:
        recorded_runner = record.get("runner") or {}
        if recorded_runner.get("interpreter") != contract.interpreter:
            stale.append("runner interpreter changed since evidence was recorded")
        if recorded_runner.get("implementation_commands") != contract.implementation_commands:
            stale.append("runner implementation commands changed since evidence was recorded")
        if recorded_runner.get("mutants") != contract.mutants:
            stale.append("runner mutation file changed since evidence was recorded")

    boundary = pack = suite = None
    if kind == "executable":
        assert contract is not None and contract.boundary_path and contract.corpus_path
        try:
            boundary = load_yaml(contract.boundary_path)
            pack = load_yaml(contract.path / "behaviors.yaml")
        except ValidationError as exc:
            errors.append(str(exc))
        suite_path = contract.suite_path(root)
        if suite_path and suite_path.is_dir():
            try:
                suite = load_suite(suite_path)
            except SuiteError as exc:
                errors.append("; ".join(exc.errors))

    checks = list(record.get("checks") or [])
    check_names = [check.get("name") for check in checks if isinstance(check, dict)]
    duplicates = sorted({name for name in check_names if name and check_names.count(name) > 1})
    if duplicates:
        errors.append(f"duplicate check result(s): {', '.join(duplicates)}")
    check_map = {check.get("name"): check for check in checks if isinstance(check, dict)}
    required = (
        DOCS_ONLY_REQUIRED_CHECKS if kind == "docs-only" else EXECUTABLE_REQUIRED_CHECKS
    )

    # Recompute the static checks so an edited check result cannot be believed.
    try:
        expected_spec = _spec_check(root, feature)
        recorded_spec = check_map.get("spec-check") or {}
        if recorded_spec and recorded_spec.get("underlying_status", recorded_spec.get("status")) != expected_spec["status"]:
            errors.append("spec-check result does not match the current feature")
        expected_coverage = _coverage_check(feature, contract, kind)
        recorded_coverage = check_map.get("requirement-coverage") or {}
        if recorded_coverage and recorded_coverage.get("underlying_status", recorded_coverage.get("status")) != expected_coverage["status"]:
            errors.append("requirement-coverage result does not match the current feature")
        if kind == "executable" and boundary and pack:
            expected_oracle = _oracle_reconciliation(
                root, feature, contract, boundary, pack, suite, None,
            )
            recorded_oracle = check_map.get("oracle-reconciliation") or {}
            if recorded_oracle and recorded_oracle.get("underlying_status", recorded_oracle.get("status")) != expected_oracle["status"]:
                errors.append("oracle-reconciliation result does not match the current contract/suite")
    except (ArtifactError, OSError, ValueError) as exc:
        errors.append(f"cannot recompute structural checks: {exc}")

    errors.extend(_verify_observation_results(
        record,
        root,
        feature,
        contract,
        kind,
        boundary,
        pack,
        suite,
        change_path=change_path,
        known_deviations_path=kd_path,
        today=day,
    ))

    # Policy check: the set of required checks is determined by feature kind,
    # never by flags in the evidence file.
    grants = (
        list(trusted_exceptions)
        if trusted_exceptions is not None
        else _load_optional_exceptions(
            _resolve(exceptions_path, root)
            if exceptions_path
            else evidence_exceptions_path
            if evidence_exceptions_path is not None
            else root / "ledger" / "exceptions.yaml"
        )
    )
    candidate_commit = current_candidate.get("commit")
    exceptions: list[dict] = []
    for name in required:
        check = check_map.get(name)
        if check is None:
            grant = None
            if name not in NON_WAIVABLE_CHECKS:
                grant, _ = find_matching_grant(
                    grants,
                    feature=expected_feature,
                    check=name,
                    candidate_commit=candidate_commit,
                    today=day,
                )
            if grant is None:
                errors.append(f"missing required check evidence: {name}")
                continue
            check = {
                "name": name,
                "required": True,
                "status": "waived",
                "underlying_status": "missing",
                "exceptions": [{
                    "kind": "check-waiver",
                    "id": grant.id,
                    "check": name,
                    "reason": grant.reason,
                    "owner": grant.owner,
                    "approved_by": grant.approved_by,
                    "expires": grant.expires.isoformat(),
                    "scope": grant.scope,
                }],
            }
            checks.append(check)
            check_map[name] = check
        if check.get("status") == "not_applicable":
            if check.get("required") or name in required:
                errors.append(f"required check {name} cannot be marked not applicable")
            continue
        if check.get("status") in {"pass", "pass_with_exception"}:
            if check.get("status") == "pass_with_exception" and not check.get("exceptions"):
                errors.append(f"check {name} claims an exception without attribution")
            for exception in check.get("exceptions") or []:
                exceptions.append(exception)
            continue
        if check.get("status") == "waived":
            if name in NON_WAIVABLE_CHECKS:
                errors.append(f"required check {name} cannot be waived")
                continue
            if not check.get("exceptions"):
                errors.append(f"check {name} is waived without an attributable exception")
                continue
            for exception in check.get("exceptions") or []:
                exceptions.append(exception)
                if exception.get("kind") != "check-waiver":
                    errors.append(f"check {name} has an invalid waiver kind")
                    continue
                grant = next((item for item in grants if item.id == exception.get("id")), None)
                if grant is None:
                    errors.append(
                        f"check {name} cites unknown exception {exception.get('id')!r}"
                    )
                    continue
                failing_behaviors = {
                    item.get("behavior")
                    for item in check.get("violations") or []
                    if item.get("behavior")
                }
                failing_traces = {
                    item.get("trace")
                    for item in check.get("violations") or []
                    if item.get("trace")
                }
                problems = check_grant(
                    grant,
                    feature=expected_feature,
                    check=name,
                    candidate_commit=candidate_commit,
                    failing_behaviors=failing_behaviors,
                    failing_traces=failing_traces,
                    today=day,
                )
                errors.extend(problems)
            continue
        errors.append(f"required check {name} is {check.get('status')}")

    # Known-deviation exceptions must still be present, open, and in date.
    deviations = {}
    if kind == "executable" and kd_path and kd_path.is_file():
        try:
            deviations = {item.id: item for item in load_deviations(kd_path)}
        except DeviationError as exc:
            errors.append(str(exc))
    for check in checks:
        for exception in check.get("exceptions") or []:
            if exception.get("kind") != "known-deviation":
                continue
            kd_id = str(exception.get("id") or "")
            if kd_id not in deviations:
                errors.append(f"known deviation {kd_id!r} is not in the current ledger")
                continue
            deviation = deviations[kd_id]
            if deviation.status != "open":
                errors.append(f"known deviation {kd_id} is {deviation.status}")
            if deviation.review_by <= day:
                errors.append(f"known deviation {kd_id} is due for review")
            if exception.get("trace") and deviation.traces and exception["trace"] not in deviation.traces:
                errors.append(
                    f"known deviation {kd_id} does not cover trace {exception['trace']}"
                )
            if exception.get("behavior") and exception["behavior"] not in deviation.behaviors:
                errors.append(
                    f"known deviation {kd_id} does not cover behavior {exception['behavior']}"
                )

    selection = record.get("selection") or {}
    if kind == "docs-only":
        if not selection.get("full"):
            errors.append("docs-only evidence must cover all four feature artifacts")
    else:
        contract_state = contract
        assert contract_state is not None
        try:
            traces = load_corpus(
                contract_state.corpus_path,
                boundary=boundary,
                pack=pack,
                check_paths=True,
                root=_resolve(contract_state.run_root, root),
            )
            current_ids = [trace.id for trace in traces]
        except (CorpusError, ValueError) as exc:
            errors.append(f"cannot load corpus for selection check: {exc}")
            current_ids = []
        filters = selection.get("filters") or {}
        if (
            filters.get("trace")
            or filters.get("behavior")
            or filters.get("limit") is not None
        ):
            errors.append("filtered run cannot stand in for required full coverage")
        if not selection.get("full"):
            errors.append("evidence does not cover the full required suite/corpus")
        if selection.get("selected") != current_ids:
            errors.append("selected case list does not match the full corpus")
        if selection.get("total") != len(current_ids):
            errors.append("selected-case total does not match the corpus")
        if suite is not None:
            suite_ids = [case.trace for case in suite.cases]
            frozen = check_map.get("frozen-suite") or {}
            if (
                frozen.get("underlying_status", frozen.get("status")) == "pass"
                and selection.get("frozen_selected") != suite_ids
            ):
                errors.append("frozen-suite selection does not match the full suite")

    if any(check.get("preview") for check in checks):
        errors.append("proposed-scope preview is not acceptance evidence")
    if any(check.get("status") == "skipped" for check in checks if check.get("required")):
        errors.append("a required check is skipped")
    # De-duplicate exceptions and preserve visibility.
    deduped: list[dict] = []
    seen: set[tuple] = set()
    for item in exceptions:
        key = (
            item.get("kind"),
            item.get("id"),
            item.get("check"),
            item.get("trace"),
            item.get("behavior"),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)

    stale_reasons = list(dict.fromkeys(stale))
    all_errors = list(dict.fromkeys([*stale_reasons, *errors]))
    ok = not all_errors
    ordinary = ok and not deduped
    decision = (
        "accepted" if ordinary
        else "accepted_with_exceptions" if ok
        else "preview" if any(check.get("status") == "preview" for check in checks)
        else "rejected"
    )
    return EvidenceVerification(
        ok=ok,
        ordinary=ordinary,
        decision=decision,
        feature=expected_feature,
        kind=kind,
        evidence_id=record.get("evidence_id"),
        candidate=current_candidate,
        selection=selection,
        exceptions=deduped,
        errors=all_errors,
        stale_reasons=stale_reasons,
        checks=checks,
    )


def write_evidence(record: dict, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def accepted_features(root: str | Path) -> list[Feature]:
    """Return feature records whose local spec status claims acceptance."""
    root = Path(root).resolve()
    features = [
        load_feature(directory)
        for directory in discover_features(root)
    ]
    return [feature for feature in features if feature.status == "accepted"]


def collect_all_evidence(
    root: str | Path,
    *,
    out_dir: str | Path = "ledger/evidence",
    exceptions_path: str | Path | None = None,
    known_deviations_path: str | Path | None = None,
    today: date | None = None,
) -> dict:
    """Record full evidence for every accepted feature.

    The entire output directory is excluded from candidate identity so writing
    one feature's evidence does not invalidate another feature's record.
    """
    root = Path(root).resolve()
    if not (root / "specs").is_dir():
        raise EvidenceError(f"{root}: no specs/ directory (run `bp spec init`)")
    day = today or date.today()
    out = _resolve(out_dir, root)
    records: list[dict] = []
    input_errors = 0
    for feature in accepted_features(root):
        path = out / f"{feature.feature_id}.json"
        try:
            record = collect_evidence(
                root,
                feature.feature_id,
                out_path=path,
                exclude_paths=[out],
                exceptions_path=exceptions_path,
                known_deviations_path=known_deviations_path,
                today=day,
            )
        except (EvidenceError, ArtifactError, OSError, ValueError) as exc:
            input_errors += 1
            records.append({
                "feature": feature.feature_id,
                "ok": False,
                "error": str(exc),
            })
            continue
        write_evidence(record, path)
        result = record.get("result") or {}
        records.append({
            "feature": feature.feature_id,
            "kind": record.get("kind"),
            "ok": bool(result.get("acceptance_eligible")),
            "ordinary": bool(result.get("ordinary")),
            "review_required": bool(result.get("review_required")),
            "status": result.get("status"),
            "evidence_id": record.get("evidence_id"),
            "path": _relative(path, root),
            "errors": list(result.get("errors") or []),
        })

    recorded = sum(1 for item in records if item.get("evidence_id"))
    eligible = sum(1 for item in records if item.get("ok"))
    failed = recorded - eligible
    return {
        "scope": "accepted features",
        "out_dir": _relative(out, root),
        "ok": input_errors == 0 and failed == 0,
        "summary": {
            "features": len(records),
            "recorded": recorded,
            "eligible": eligible,
            "failed": failed,
            "input_errors": input_errors,
            "review_required": sum(
                1 for item in records if item.get("review_required")
            ),
        },
        "records": records,
    }
