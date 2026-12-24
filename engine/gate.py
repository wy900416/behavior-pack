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

import io
import subprocess
import tarfile
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from engine.check import evaluate_check
from engine.classify import ChangeError, ClassificationError
from engine.compare import ComparatorError
from engine.corpus import CorpusError, load_corpus
from engine.frozen import SuiteError, load_suite, run_suite
from engine.http_runner import is_http_boundary
from engine.known import DeviationError
from engine.mutation import MutationError, run_auto_mutations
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
from sdd.workspace import load_contract, resolve_feature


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
    mutation_score: float | None = None

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(check.ok for check in self.checks)

    @property
    def exit_code(self) -> int:
        return 0 if self.ok else 1

    def to_dict(self) -> dict:
        passed = sum(1 for check in self.checks if check.ok)
        data = {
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
        if self.mutation_score is not None:
            data["mutation_score"] = self.mutation_score
        return data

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


def _export_git_tree(repo_root: Path, rev: str, dest: Path) -> None:
    """Export the exact Git tree at `rev` into `dest` (safe against traversal/symlinks)."""
    verify = subprocess.run(
        ["git", "rev-parse", "--verify", rev],
        cwd=repo_root,
        capture_output=True,
        check=False,
    )
    if verify.returncode != 0:
        raise ValueError(f"unknown git revision {rev!r}")
    archive = subprocess.run(
        ["git", "archive", "--format=tar", rev],
        cwd=repo_root,
        capture_output=True,
        check=False,
    )
    if archive.returncode != 0 or not archive.stdout:
        stderr = archive.stderr.decode("utf-8", "replace").strip()
        raise ValueError(f"failed to export git tree for {rev!r}: {stderr or 'empty archive'}")
    dest_resolved = dest.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout), mode="r:") as tf:
        for member in tf.getmembers():
            member_path = PurePosixPath(member.name)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise ValueError(f"unsafe archive member path: {member.name!r}")
            target = (dest_resolved / Path(*member_path.parts)).resolve()
            try:
                target.relative_to(dest_resolved)
            except ValueError as exc:
                raise ValueError(f"archive member escapes destination: {member.name!r}") from exc
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                handle = tf.extractfile(member)
                if handle is None:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(handle.read())
                if member.mode & 0o111:
                    target.chmod(0o755)
            # Symlinks/devices are intentionally skipped for isolation safety.


def _resolve_holdout_file(holdout_arg: Path, feature_id: str, total_features: int) -> Path | None:
    if holdout_arg.is_file():
        return holdout_arg if total_features == 1 else None
    if holdout_arg.is_dir():
        for candidate in (holdout_arg / f"{feature_id}.jsonl", holdout_arg / "holdout.jsonl"):
            if candidate.is_file():
                return candidate
    return None


def _run_gate_on_root(
    git_root: Path,
    exec_root: Path,
    *,
    base: str | None = None,
    head: str | None = None,
    max_unverified: int | None = None,
    min_verified_ratio: float | None = None,
    features: Sequence[str] = (),
    holdout: str | Path | None = None,
    auto_mutants: bool = False,
    min_mutation_score: float | None = None,
) -> GateReport:
    if not (exec_root / "specs").is_dir():
        raise ValueError(f"{exec_root}: no specs/ directory")

    checks: list[GateCheck] = []
    if base:
        protect = protection_report(git_root, base, head or "HEAD")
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
        spec_report = check_root(exec_root)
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

    default_ledger = exec_root / "ledger/known-deviations.yaml"
    known_path = default_ledger if default_ledger.is_file() else None
    verified_features: list[str] = []
    feature_checks = {fc.feature.feature_id: fc for fc in spec_report.features}

    accepted_ids = _accepted_roadmap_features(exec_root)
    explicit_ids: list[str] = []
    for raw_fid in features:
        try:
            resolved_feat = resolve_feature(exec_root, raw_fid)
            fid = resolved_feat.feature_id
        except ArtifactError as exc:
            checks.append(GateCheck(
                name=f"contract:{raw_fid}",
                ok=False,
                detail=f"missing or invalid feature: {exc}",
                errors=(str(exc),),
            ))
            continue
        if fid not in explicit_ids:
            explicit_ids.append(fid)

    target_ids: list[str] = []
    for fid in [*accepted_ids, *explicit_ids]:
        if fid not in target_ids:
            target_ids.append(fid)

    explicit_set = set(explicit_ids)
    holdout_path_arg = Path(holdout).expanduser().resolve() if holdout else None
    if holdout_path_arg is not None and not holdout_path_arg.exists():
        checks.append(GateCheck(
            name="holdout",
            ok=False,
            detail=f"holdout path not found: {holdout_path_arg}",
            errors=("missing required holdout corpus",),
        ))
    elif holdout_path_arg is not None and holdout_path_arg.is_file() and len(explicit_ids) > 1:
        checks.append(GateCheck(
            name="holdout",
            ok=False,
            detail="single holdout file provided with multiple --feature flags",
            errors=("pass a directory containing <feature_id>.jsonl for multiple features",),
        ))

    mutation_scores: list[float] = []
    for feature_id in target_ids:
        feature_dir = exec_root / "specs" / feature_id
        if not feature_dir.is_dir():
            if feature_id in explicit_set:
                checks.append(GateCheck(
                    name=f"contract:{feature_id}",
                    ok=False,
                    detail=f"missing feature directory: specs/{feature_id}",
                    errors=(f"{feature_id}: feature directory not found",),
                ))
            continue
        cached = feature_checks.get(feature_id)
        if cached is not None:
            feature = cached.feature
            contract = cached.contract
        else:
            try:
                feature = load_feature(feature_dir)
                contract = load_contract(exec_root, feature)
            except ArtifactError as exc:
                raise ValueError(str(exc)) from exc
        if contract is None:
            if feature_id in explicit_set:
                checks.append(GateCheck(
                    name=f"contract:{feature_id}",
                    ok=False,
                    detail="missing behaviors.yaml/corpus.jsonl",
                    errors=(f"{feature_id}: no executable contract (behaviors.yaml/corpus.jsonl)",),
                ))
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

        source_path = _resolve_path(contract.source, exec_root)
        run_root = _resolve_path(contract.run_root, exec_root)
        if not source_path.is_file():
            checks.append(GateCheck(
                name=f"contract:{feature_id}",
                ok=False,
                detail=f"missing runner.yaml source file: {contract.source}",
                errors=(f"{feature_id}: source file not found: {contract.source}",),
            ))
            continue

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
            if not outcome.traces:
                checks.append(GateCheck(
                    name=f"check:{feature_id}",
                    ok=False,
                    detail="0 trace(s) executed (fail-closed)",
                    errors=(f"{feature_id}: 0 traces executed",),
                ))
            else:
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

        suite_path = contract.suite_path(exec_root)
        suite_label = contract.suite_name or feature_id
        loaded_suite = None
        if not suite_path or not suite_path.is_dir():
            checks.append(GateCheck(
                name=f"frozen:{suite_label}",
                ok=False,
                detail=f"missing frozen suite at {suite_path}",
                errors=(f"no frozen suite at {suite_path}",),
            ))
        else:
            try:
                loaded_suite = load_suite(suite_path)
                exec_root_suite = None if loaded_suite.requires else run_root
                res = run_suite(
                    loaded_suite,
                    source_path,
                    exec_root_suite,
                    interpreter=contract.interpreter,
                    runner_config=runner_cfg or None,
                )
                ok_suite = res.cases > 0 and res.ok()
                checks.append(GateCheck(
                    name=f"frozen:{loaded_suite.suite_id}",
                    ok=ok_suite,
                    detail=f"{res.cases - len(res.failures)}/{res.cases} case(s) pass",
                    errors=tuple(
                        f"{failure.trace} {failure.behavior}: {failure.differences[0].detail}"
                        for failure in res.failures
                    ) if res.cases > 0 else ("0 frozen cases executed (fail-closed)",),
                ))
            except (SuiteError, RunnerError, ValueError, OSError) as exc:
                checks.append(GateCheck(
                    name=f"frozen:{suite_label}",
                    ok=False,
                    detail=str(exc),
                    errors=(str(exc),),
                ))

        # Private holdout check (zero-leakage error redaction).
        if holdout_path_arg is not None and holdout_path_arg.exists():
            h_targets = explicit_ids if explicit_ids else target_ids
            if feature_id in h_targets:
                h_file = _resolve_holdout_file(holdout_path_arg, feature_id, len(h_targets))
                if h_file is None:
                    if holdout_path_arg.is_dir() or feature_id in explicit_set:
                        checks.append(GateCheck(
                            name=f"holdout:{feature_id}",
                            ok=False,
                            detail=f"holdout corpus not found for {feature_id}",
                            errors=(f"{feature_id}: missing holdout corpus",),
                        ))
                else:
                    try:
                        h_outcome = evaluate_check(
                            boundary,
                            pack,
                            h_file,
                            source=source_path,
                            interpreter=contract.interpreter,
                            runner_config=runner_cfg or None,
                            root=run_root,
                            subset=True,
                        )
                        h_count = len(h_outcome.traces)
                        if h_count == 0:
                            checks.append(GateCheck(
                                name=f"holdout:{feature_id}",
                                ok=False,
                                detail="0 holdout trace(s) executed (fail-closed)",
                                errors=(f"{feature_id}: holdout violation (empty corpus)",),
                            ))
                        else:
                            h_summary = h_outcome.report.summary()
                            h_ok = h_outcome.report.exit_code == 0
                            # Redact all trace IDs, inputs, expected, actuals, and diff details.
                            redacted_errors = tuple(
                                f"{res.behavior}: {res.klass} "
                                f"({', '.join(d.path for d in res.differences) or 'violation'})"
                                for res in h_outcome.report.results
                                if res.klass != "clean"
                            )
                            checks.append(GateCheck(
                                name=f"holdout:{feature_id}",
                                ok=h_ok,
                                detail=f"{h_summary['clean']}/{h_count} holdout trace(s) clean",
                                errors=redacted_errors,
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
                            name=f"holdout:{feature_id}",
                            ok=False,
                            detail=f"holdout execution failed ({type(exc).__name__})",
                            errors=(f"{feature_id}: holdout error ({type(exc).__name__})",),
                        ))

        # Automatic AST mutation testing.
        if auto_mutants and loaded_suite is not None:
            try:
                exec_root_suite = None if loaded_suite.requires else run_root
                mut_res = run_auto_mutations(
                    source_path,
                    loaded_suite,
                    root=exec_root_suite,
                    project_root=exec_root,
                    interpreter=contract.interpreter,
                    runner_config=runner_cfg or None,
                )
                if mut_res.get("skipped"):
                    checks.append(GateCheck(
                        name=f"mutation:{feature_id}",
                        ok=True,
                        detail=f"skipped ({mut_res.get('reason', 'unsupported')})",
                    ))
                else:
                    total_m = int(mut_res.get("total") or 0)
                    killed_m = int(mut_res.get("killed") or 0)
                    score = float(mut_res.get("mutation_score") or 0.0)
                    mutation_scores.append(score)
                    if total_m == 0:
                        m_ok = min_mutation_score is None or min_mutation_score <= 0.0
                        m_errs = () if m_ok else (f"{feature_id}: 0 AST mutants generated",)
                        checks.append(GateCheck(
                            name=f"mutation:{feature_id}",
                            ok=m_ok,
                            detail="0 AST mutant(s) generated",
                            errors=m_errs,
                        ))
                    else:
                        m_ok = (min_mutation_score is None) or (score + 1e-12 >= min_mutation_score)
                        m_errs = () if m_ok else (
                            f"{feature_id}: mutation score {score:.4f} is below "
                            f"--min-mutation-score {min_mutation_score:.4f}",
                        )
                        checks.append(GateCheck(
                            name=f"mutation:{feature_id}",
                            ok=m_ok,
                            detail=f"{killed_m}/{total_m} killed (score {score:.4f})",
                            errors=m_errs,
                        ))
            except (MutationError, SuiteError, RunnerError, ValueError, OSError) as exc:
                checks.append(GateCheck(
                    name=f"mutation:{feature_id}",
                    ok=False,
                    detail=str(exc),
                    errors=(str(exc),),
                ))

    avg_mutation = (
        round(sum(mutation_scores) / len(mutation_scores), 4)
        if mutation_scores
        else None
    )
    return GateReport(
        root=str(git_root),
        base=base,
        head=head if (base or head) else None,
        features=tuple(verified_features),
        checks=tuple(checks),
        verified_requirements=verified_reqs,
        unverified_requirements=unverified_reqs,
        mutation_score=avg_mutation,
    )


def run_gate(
    root: str | Path = ".",
    *,
    base: str | None = None,
    head: str | None = None,
    max_unverified: int | None = None,
    min_verified_ratio: float | None = None,
    features: Sequence[str] = (),
    holdout: str | Path | None = None,
    checkout_head: bool | None = None,
    auto_mutants: bool = False,
    min_mutation_score: float | None = None,
) -> GateReport:
    if max_unverified is not None and max_unverified < 0:
        raise ValueError(f"--max-unverified must be >= 0, got {max_unverified}")
    if min_verified_ratio is not None and not (0.0 <= min_verified_ratio <= 1.0):
        raise ValueError(f"--min-verified-ratio must be between 0.0 and 1.0, got {min_verified_ratio}")
    if min_mutation_score is not None and not (0.0 <= min_mutation_score <= 1.0):
        raise ValueError(f"--min-mutation-score must be between 0.0 and 1.0, got {min_mutation_score}")
    project_root = Path(root).expanduser().resolve()
    use_checkout = (checkout_head is True) or (checkout_head is None and head is not None)
    if use_checkout:
        target_rev = head or "HEAD"
        with tempfile.TemporaryDirectory(prefix="bp-gate-head-") as tmp:
            export_dir = Path(tmp) / "tree"
            _export_git_tree(project_root, target_rev, export_dir)
            return _run_gate_on_root(
                project_root,
                export_dir,
                base=base,
                head=target_rev,
                max_unverified=max_unverified,
                min_verified_ratio=min_verified_ratio,
                features=features,
                holdout=holdout,
                auto_mutants=auto_mutants,
                min_mutation_score=min_mutation_score,
            )
    return _run_gate_on_root(
        project_root,
        project_root,
        base=base,
        head=head,
        max_unverified=max_unverified,
        min_verified_ratio=min_verified_ratio,
        features=features,
        holdout=holdout,
        auto_mutants=auto_mutants,
        min_mutation_score=min_mutation_score,
    )
