"""Unified repository verification gate (`bp gate`).

Runs, in order:
1. Optional `bp protect` check (`--base REF --head REF`).
2. Strict `bp spec check` (`errors == 0` and `warnings == 0`).
3. For every `accepted` feature listed in `specs/roadmap.md` that owns an
   executable contract (`behaviors.yaml` + `corpus.jsonl`):
   - `evaluate_check` (live behavior check)
   - `reconcile` (boundary/pack/source/corpus reconciliation)
   - `engine.frozen.run_suite` (frozen oracle regression check)

Exits `0` only when every check passes, `1` on any violation/regression, and
raises `ValueError` (CLI exit `2`) on unusable configuration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from engine.check import evaluate_check
from engine.classify import ChangeError, ClassificationError
from engine.compare import ComparatorError
from engine.corpus import CorpusError, load_corpus
from engine.frozen import SuiteError, load_suite, run_suite
from engine.http_runner import is_http_boundary
from engine.known import DeviationError
from engine.protection import report as protection_report
from engine.reconcile import (
    reconcile as run_reconcile,
    scan_cli_commands_file,
    scan_http_routes_file,
)
from engine.runner import RunnerError, is_python_runner
from engine.validate import ValidationError, load_yaml, validate
from sdd.check import CheckError, check_root
from sdd.model import ArtifactError, load_feature, parse_tables, read_text, split_front_matter
from sdd.workspace import load_contract


@dataclass(frozen=True)
class GateCheck:
    name: str
    ok: bool
    detail: str
    errors: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "ok": self.ok,
            "detail": self.detail,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class GateReport:
    root: str
    base: str | None
    head: str | None
    features: tuple[str, ...]
    checks: tuple[GateCheck, ...] = field(default_factory=tuple)
    verified_requirements: int = 0
    unverified_requirements: int = 0

    @property
    def ok(self) -> bool:
        return all(check.ok for check in self.checks)

    @property
    def exit_code(self) -> int:
        return 0 if self.ok else 1

    def to_dict(self) -> dict:
        passed = sum(1 for check in self.checks if check.ok)
        return {
            "root": self.root,
            "base": self.base,
            "head": self.head,
            "ok": self.ok,
            "exit_code": self.exit_code,
            "features": list(self.features),
            "summary": {
                "total": len(self.checks),
                "passed": passed,
                "failed": len(self.checks) - passed,
                "verified_requirements": self.verified_requirements,
                "unverified_requirements": self.unverified_requirements,
            },
            "checks": [check.to_dict() for check in self.checks],
        }

    def to_markdown(self) -> str:
        lines = [
            "# Factory gate report",
            "",
            f"- root: `{self.root}`",
            f"- status: {'PASS' if self.ok else 'FAIL'}",
            f"- features: {', '.join(self.features) or '-'}",
            f"- must FR coverage: {self.verified_requirements} verified, {self.unverified_requirements} unverified",
            "",
            "| check | status | detail |",
            "|---|---|---|",
        ]
        for check in self.checks:
            status = "PASS" if check.ok else "FAIL"
            detail = check.detail.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| `{check.name}` | {status} | {detail} |")
        return "\n".join(lines) + "\n"


def _accepted_roadmap_features(root: Path) -> list[str]:
    roadmap = root / "specs" / "roadmap.md"
    if not roadmap.is_file():
        raise ValueError(f"{roadmap}: missing roadmap.md")
    _, body = split_front_matter(read_text(roadmap), where=str(roadmap))
    table = None
    for candidate in parse_tables(body):
        if {"phase", "feature", "status"} <= set(candidate["header"]):
            table = candidate
            break
    if table is None:
        raise ValueError(f"{roadmap}: missing | Phase | Feature | Status | table")
    accepted: list[str] = []
    seen: set[str] = set()
    for row in table["rows"]:
        feature_id = str(row.get("feature", "")).strip("`* ")
        status = str(row.get("status", "")).strip("`* ").casefold()
        if feature_id and status == "accepted" and feature_id not in seen:
            seen.add(feature_id)
            accepted.append(feature_id)
    return accepted


def _resolve_path(value: str | Path, root: Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else root / path


def run_gate(
    root: str | Path = ".",
    *,
    base: str | None = None,
    head: str = "HEAD",
    max_unverified: int | None = None,
    min_verified_ratio: float | None = None,
) -> GateReport:
    if max_unverified is not None and max_unverified < 0:
        raise ValueError(f"--max-unverified must be >= 0, got {max_unverified}")
    if min_verified_ratio is not None and not (0.0 <= min_verified_ratio <= 1.0):
        raise ValueError(f"--min-verified-ratio must be between 0.0 and 1.0, got {min_verified_ratio}")
    project_root = Path(root).expanduser().resolve()
    if not (project_root / "specs").is_dir():
        raise ValueError(f"{project_root}: no specs/ directory")

    checks: list[GateCheck] = []
    if base:
        protect = protection_report(project_root, base, head)
        checks.append(GateCheck(
            name="protect",
            ok=protect.ok(),
            detail=(
                f"{len(protect.errors)} error(s), {len(protect.warnings)} warning(s), "
                f"{len(protect.requires_review)} review path(s)"
            ),
            errors=tuple(protect.errors),
        ))

    try:
        spec_report = check_root(project_root)
    except CheckError as exc:
        raise ValueError(str(exc)) from exc
    spec_errors: list[str] = []
    for issue in list(spec_report.constitution_issues) + list(spec_report.roadmap_issues):
        if issue.level == "error" or issue.level == "warning":
            spec_errors.append(f"{issue.level}: {issue.message}")
    for feat in spec_report.features:
        for issue in feat.issues:
            if issue.level == "error" or issue.level == "warning":
                spec_errors.append(f"{feat.feature.feature_id}: {issue.level}: {issue.message}")
    verified_reqs = spec_report.verified_requirements
    unverified_reqs = spec_report.unverified_requirements
    spec_ok = spec_report.errors == 0 and spec_report.warnings == 0
    checks.append(GateCheck(
        name="spec-check",
        ok=spec_ok,
        detail=(
            f"{len(spec_report.features)} feature(s), "
            f"{spec_report.errors} error(s), {spec_report.warnings} warning(s), "
            f"{verified_reqs} verified / {unverified_reqs} unverified must FR(s)"
        ),
        errors=tuple(spec_errors),
    ))
    if max_unverified is not None:
        ok = unverified_reqs <= max_unverified
        checks.append(GateCheck(
            name="coverage:max-unverified",
            ok=ok,
            detail=f"{unverified_reqs} unverified must FR(s) (limit {max_unverified})",
            errors=() if ok else (
                f"{unverified_reqs} unverified must FR(s) exceeds --max-unverified {max_unverified}",
            ),
        ))
    if min_verified_ratio is not None:
        total_must = verified_reqs + unverified_reqs
        ratio = (verified_reqs / total_must) if total_must > 0 else 1.0
        ok = ratio + 1e-12 >= min_verified_ratio
        checks.append(GateCheck(
            name="coverage:min-verified-ratio",
            ok=ok,
            detail=f"{ratio:.3f} ({verified_reqs}/{total_must}) verified (minimum {min_verified_ratio:.3f})",
            errors=() if ok else (
                f"verified ratio {ratio:.3f} ({verified_reqs}/{total_must}) is below "
                f"--min-verified-ratio {min_verified_ratio:.3f}",
            ),
        ))

    default_ledger = project_root / "ledger/known-deviations.yaml"
    known_path = default_ledger if default_ledger.is_file() else None
    verified_features: list[str] = []
    feature_checks = {fc.feature.feature_id: fc for fc in spec_report.features}

    for feature_id in _accepted_roadmap_features(project_root):
        feature_dir = project_root / "specs" / feature_id
        if not feature_dir.is_dir():
            continue
        cached = feature_checks.get(feature_id)
        if cached is not None:
            feature = cached.feature
            contract = cached.contract
        else:
            try:
                feature = load_feature(feature_dir)
                contract = load_contract(project_root, feature)
            except ArtifactError as exc:
                raise ValueError(str(exc)) from exc
        if contract is None:
            continue

        verified_features.append(feature_id)
        if contract.errors:
            checks.append(GateCheck(
                name=f"contract:{feature_id}",
                ok=False,
                detail=f"{len(contract.errors)} contract error(s)",
                errors=tuple(contract.errors),
            ))
            continue

        if not contract.source:
            checks.append(GateCheck(
                name=f"contract:{feature_id}",
                ok=False,
                detail="missing runner.yaml source",
                errors=(f"{feature_id}: runner.yaml must declare `source`",),
            ))
            continue

        source_path = _resolve_path(contract.source, project_root)
        run_root = _resolve_path(contract.run_root, project_root)
        boundary = (
            contract.boundary
            if contract.boundary is not None
            else load_yaml(contract.boundary_path)
        )
        pack = contract.pack if contract.pack else load_yaml(contract.path / "behaviors.yaml")
        val_errors = validate(boundary, pack)
        if val_errors:
            checks.append(GateCheck(
                name=f"check:{feature_id}",
                ok=False,
                detail=f"validation failed: {len(val_errors)} error(s)",
                errors=tuple(val_errors),
            ))
            continue

        runner_cfg = contract.runner_config()
        outcome = None
        try:
            outcome = evaluate_check(
                boundary,
                pack,
                contract.corpus_path,
                source=source_path,
                interpreter=contract.interpreter,
                runner_config=runner_cfg or None,
                root=run_root,
                known_deviations_path=known_path,
            )
            summary = outcome.report.summary()
            check_ok = outcome.report.exit_code == 0
            detail = (
                f"{summary['clean']} clean, {summary['regression']} regression, "
                f"{summary['known deviation']} known deviation"
            )
            errs = tuple(
                f"{res.trace_id} ({res.behavior}): {res.klass}"
                for res in outcome.report.results
                if res.klass == "regression"
            )
            checks.append(GateCheck(
                name=f"check:{feature_id}",
                ok=check_ok,
                detail=detail,
                errors=errs,
            ))
        except (
            ValidationError,
            CorpusError,
            ChangeError,
            ClassificationError,
            ComparatorError,
            DeviationError,
            RunnerError,
            OSError,
            ValueError,
        ) as exc:
            checks.append(GateCheck(
                name=f"check:{feature_id}",
                ok=False,
                detail=str(exc),
                errors=(str(exc),),
            ))

        try:
            traces = (
                outcome.all_traces
                if outcome is not None
                else load_corpus(
                    contract.corpus_path,
                    boundary=boundary,
                    pack=pack,
                    check_paths=True,
                    root=run_root,
                )
            )
            declared_impl = (
                contract.implementation_routes
                if contract.implementation_routes is not None
                else contract.implementation_commands
            )
            if declared_impl is not None:
                actual_commands = set(declared_impl)
            elif not is_python_runner(source_path, contract.interpreter):
                raise ValueError(
                    "non-Python runner must declare `commands` (or `routes`) in runner.yaml"
                )
            elif is_http_boundary(boundary, runner_cfg):
                actual_commands = scan_http_routes_file(source_path)
            else:
                actual_commands = scan_cli_commands_file(source_path)
            rec = run_reconcile(boundary, pack, traces, actual_commands=actual_commands)
            checks.append(GateCheck(
                name=f"reconcile:{feature_id}",
                ok=rec.ok(),
                detail=(
                    f"{len(traces)} trace(s), {len(rec.errors)} error(s), "
                    f"{len(rec.warnings)} warning(s)"
                ),
                errors=tuple(rec.errors),
            ))
        except (CorpusError, ValueError, OSError) as exc:
            checks.append(GateCheck(
                name=f"reconcile:{feature_id}",
                ok=False,
                detail=str(exc),
                errors=(str(exc),),
            ))

        suite_path = contract.suite_path(project_root)
        suite_label = contract.suite_name or feature_id
        if not suite_path or not suite_path.is_dir():
            checks.append(GateCheck(
                name=f"frozen:{suite_label}",
                ok=False,
                detail=f"missing frozen suite at {suite_path}",
                errors=(f"no frozen suite at {suite_path}",),
            ))
        else:
            try:
                suite = load_suite(suite_path)
                exec_root = None if suite.requires else run_root
                res = run_suite(
                    suite,
                    source_path,
                    exec_root,
                    interpreter=contract.interpreter,
                    runner_config=runner_cfg or None,
                )
                checks.append(GateCheck(
                    name=f"frozen:{suite.suite_id}",
                    ok=res.ok(),
                    detail=f"{res.cases - len(res.failures)}/{res.cases} case(s) pass",
                    errors=tuple(
                        f"{failure.trace} {failure.behavior}: {failure.differences[0].detail}"
                        for failure in res.failures
                    ),
                ))
            except (SuiteError, RunnerError, ValueError, OSError) as exc:
                checks.append(GateCheck(
                    name=f"frozen:{suite_label}",
                    ok=False,
                    detail=str(exc),
                    errors=(str(exc),),
                ))

    return GateReport(
        root=str(project_root),
        base=base,
        head=head if base else None,
        features=tuple(verified_features),
        checks=tuple(checks),
        verified_requirements=verified_reqs,
        unverified_requirements=unverified_reqs,
    )
