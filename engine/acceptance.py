"""Acceptance policy evaluation (TODO B-070, B-072, B-073).

Acceptance is a decision over evidence, not a status string in `spec.md`:

* docs-only features use the explicit structural/coverage policy;
* executable features require a fresh, full evidence record that proves the
  structural checks, requirement coverage, oracle reconciliation, live behavior
  check, declaration/implementation reconciliation, and the frozen-suite run;
* overrides are never ordinary passes; `--force` remains a local, untrusted
  escape hatch, and proposed-scope previews cannot be acceptance evidence.

The local command can evaluate a candidate checkout. Merge and release
authority still belongs to the repository host (protected branch, required
checks, CODEOWNERS review, and release environment controls).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from engine.evidence import (
    DOCS_ONLY_REQUIRED_CHECKS,
    EXECUTABLE_REQUIRED_CHECKS,
    EvidenceError,
    EvidenceVerification,
    accepted_features,
    candidate_identity,
    collect_evidence,
    verify_evidence_record,
)
from engine.frozen.suite import canonical_json, sha256_text
from sdd.model import ArtifactError
from sdd.workspace import load_contract, resolve_feature

ACCEPTANCE_POLICY = "behavior-pack.acceptance/v1"
ACCEPTANCE_RECORD_SCHEMA = "behavior-pack.acceptance-record/v1"


@dataclass
class AcceptanceDecision:
    ok: bool
    ordinary: bool
    decision: str
    feature: str
    kind: str
    policy: str = ACCEPTANCE_POLICY
    authority: str = "local verification only; merge/release requires host approval"
    evidence_id: str | None = None
    candidate: dict = field(default_factory=dict)
    selection: dict = field(default_factory=dict)
    exceptions: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    stale_reasons: list[str] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    required_checks: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "policy": self.policy,
            "feature": self.feature,
            "kind": self.kind,
            "ok": self.ok,
            "ordinary": self.ordinary,
            "decision": self.decision,
            "evidence_id": self.evidence_id,
            "candidate": self.candidate,
            "selection": self.selection,
            "exceptions": self.exceptions,
            "errors": self.errors,
            "stale_reasons": self.stale_reasons,
            "checks": self.checks,
            "required_checks": self.required_checks,
            "authority": self.authority,
        }


def _from_verification(
    verification: EvidenceVerification,
    required_checks: list[str],
) -> AcceptanceDecision:
    return AcceptanceDecision(
        ok=verification.ok,
        ordinary=verification.ordinary,
        decision=verification.decision,
        feature=verification.feature,
        kind=verification.kind,
        evidence_id=verification.evidence_id,
        candidate=verification.candidate,
        selection=verification.selection,
        exceptions=verification.exceptions,
        errors=verification.errors,
        stale_reasons=verification.stale_reasons,
        checks=verification.checks,
        required_checks=required_checks,
    )


def _rejected(
    feature: str,
    kind: str,
    errors: list[str],
    required_checks: list[str],
) -> AcceptanceDecision:
    return AcceptanceDecision(
        ok=False,
        ordinary=False,
        decision="rejected",
        feature=feature,
        kind=kind,
        errors=list(errors),
        required_checks=required_checks,
    )


def evaluate_acceptance(
    root: str | Path,
    feature_id: str,
    *,
    evidence_path: str | Path | None = None,
    exceptions_path: str | Path | None = None,
    trusted_exceptions=None,
    exclude_paths=(),
    today: date | None = None,
) -> AcceptanceDecision:
    """Evaluate the acceptance policy for one feature."""
    root = Path(root).resolve()
    feature = resolve_feature(root, feature_id)
    contract = load_contract(root, feature)
    if contract is None:
        kind = "docs-only"
        required = list(DOCS_ONLY_REQUIRED_CHECKS)
        if evidence_path:
            path = Path(evidence_path)
            if not path.is_absolute():
                path = root / path
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                return _rejected(
                    feature.feature_id, kind,
                    [f"cannot read docs-only evidence {path}: {exc}"],
                    required,
                )
            verification = verify_evidence_record(
                record,
                root,
                feature.feature_id,
                evidence_path=path,
                exceptions_path=exceptions_path,
                trusted_exceptions=trusted_exceptions,
                exclude_paths=exclude_paths,
                today=today,
            )
        else:
            # Docs-only acceptance has an explicit structural/coverage policy:
            # no behavior, runner, or frozen suite is required. The record is
            # built from built-in checks; prose evidence commands are never run.
            try:
                record = collect_evidence(
                    root,
                    feature.feature_id,
                    exceptions_path=exceptions_path,
                    exclude_paths=exclude_paths,
                    today=today,
                )
            except (EvidenceError, OSError, ValueError) as exc:
                return _rejected(feature.feature_id, kind, [str(exc)], required)
            verification = verify_evidence_record(
                record,
                root,
                feature.feature_id,
                exceptions_path=exceptions_path,
                trusted_exceptions=trusted_exceptions,
                exclude_paths=exclude_paths,
                today=today,
            )
        return _from_verification(verification, required)

    kind = "executable"
    required = list(EXECUTABLE_REQUIRED_CHECKS)
    if contract.errors:
        return _rejected(
            feature.feature_id,
            kind,
            list(contract.errors),
            required,
        )
    if evidence_path is None:
        candidate = root / "ledger" / "evidence" / f"{feature.feature_id}.json"
    else:
        candidate = Path(evidence_path)
        if not candidate.is_absolute():
            candidate = root / candidate
    if not candidate.is_file():
        return _rejected(
            feature.feature_id,
            kind,
            [
                "missing required verification evidence: "
                f"{candidate}; run `bp evidence record --feature {feature.feature_id}`"
            ],
            required,
        )
    try:
        record = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _rejected(
            feature.feature_id,
            kind,
            [f"cannot read verification evidence {candidate}: {exc}"],
            required,
        )
    verification = verify_evidence_record(
        record,
        root,
        feature.feature_id,
        evidence_path=candidate,
        exceptions_path=exceptions_path,
        trusted_exceptions=trusted_exceptions,
        exclude_paths=exclude_paths,
        today=today,
    )
    return _from_verification(verification, required)


def _compact_decision(decision: AcceptanceDecision) -> dict:
    data = decision.to_dict()
    data["checks"] = [
        {
            "name": check.get("name"),
            "required": bool(check.get("required")),
            "advisory": bool(check.get("advisory")),
            "status": check.get("status"),
            "underlying_status": check.get("underlying_status"),
            "exit_code": check.get("exit_code"),
            "summary": check.get("summary") if isinstance(check.get("summary"), dict) else {},
            "errors": list(check.get("errors") or []),
        }
        for check in data.get("checks") or []
        if isinstance(check, dict)
    ]
    data["candidate"] = {
        "commit": (data.get("candidate") or {}).get("commit"),
        "content_sha256": (data.get("candidate") or {}).get("content_sha256"),
    }
    return data


def evaluate_all_acceptance(
    root: str | Path,
    *,
    evidence_dir: str | Path = "ledger/evidence",
    exceptions_path: str | Path | None = None,
    trusted_exceptions=None,
    exclude_paths=(),
    today: date | None = None,
) -> dict:
    """Evaluate the acceptance policy for every feature claiming `accepted`."""
    root = Path(root).resolve()
    if not (root / "specs").is_dir():
        raise ArtifactError(f"{root}: no specs/ directory (run `bp spec init`)")
    evidence_root = Path(evidence_dir)
    if not evidence_root.is_absolute():
        evidence_root = root / evidence_root
    evidence_root = evidence_root.resolve()
    features = accepted_features(root)
    decisions: list[dict] = []
    for feature in features:
        contract = load_contract(root, feature)
        evidence_file = evidence_root / f"{feature.feature_id}.json"
        supplied = evidence_file if (contract is not None or evidence_file.is_file()) else None
        try:
            decision = evaluate_acceptance(
                root,
                feature.feature_id,
                evidence_path=supplied,
                exceptions_path=exceptions_path,
                trusted_exceptions=trusted_exceptions,
                exclude_paths=[evidence_root, *exclude_paths],
                today=today,
            )
            decisions.append(_compact_decision(decision))
        except (ArtifactError, EvidenceError, OSError, ValueError) as exc:
            decisions.append({
                "feature": feature.feature_id,
                "kind": "unknown",
                "ok": False,
                "ordinary": False,
                "decision": "rejected",
                "evidence_id": None,
                "errors": [str(exc)],
                "stale_reasons": [],
                "exceptions": [],
                "required_checks": [],
                "checks": [],
            })
    counts = {
        "accepted": sum(1 for item in decisions if item.get("decision") == "accepted"),
        "accepted_with_exceptions": sum(
            1 for item in decisions if item.get("decision") == "accepted_with_exceptions"
        ),
        "rejected": sum(1 for item in decisions if not item.get("ok")),
    }
    ok = all(item.get("ok") for item in decisions)
    return {
        "policy": ACCEPTANCE_POLICY,
        "scope": "accepted features",
        "evidence_dir": evidence_root.relative_to(root).as_posix()
        if evidence_root.is_relative_to(root)
        else evidence_root.as_posix(),
        "ok": ok,
        "ordinary": ok and all(item.get("ordinary") for item in decisions),
        "summary": {
            "features": len(decisions),
            **counts,
        },
        "features": decisions,
        "authority": "local verification only; merge/release requires host approval",
    }


def issuer_from_env(env: dict | None = None) -> dict:
    """Describe the issuing context without claiming cryptographic identity."""
    values = dict(os.environ if env is None else env)
    kind = "ci" if values.get("GITHUB_ACTIONS") == "true" else "local"
    fields = (
        ("repository", "GITHUB_REPOSITORY"),
        ("workflow", "GITHUB_WORKFLOW"),
        ("workflow_ref", "GITHUB_WORKFLOW_REF"),
        ("run_id", "GITHUB_RUN_ID"),
        ("run_attempt", "GITHUB_RUN_ATTEMPT"),
        ("actor", "GITHUB_ACTOR"),
        ("event", "GITHUB_EVENT_NAME"),
        ("ref", "GITHUB_REF"),
        ("sha", "GITHUB_SHA"),
        ("server_url", "GITHUB_SERVER_URL"),
    )
    issuer = {"kind": kind}
    for target, source in fields:
        value = values.get(source)
        issuer[target] = str(value) if value else None
    return issuer


def acceptance_record_id(record: dict) -> str:
    """Return the deterministic content ID of an acceptance record."""
    body = {
        key: value
        for key, value in record.items()
        if key != "record_id"
    }
    return sha256_text(canonical_json(body))


_RECORD_FEATURE_KEYS = (
    "feature",
    "kind",
    "decision",
    "ok",
    "ordinary",
    "evidence_id",
    "required_checks",
    "exceptions",
    "errors",
    "stale_reasons",
    "checks",
)


def build_acceptance_record(
    root: str | Path,
    gate_report: dict,
    *,
    evidence_dir: str | Path = "ledger/evidence",
    record_path: str | Path | None = None,
    env: dict | None = None,
) -> dict:
    """Build a content-addressed acceptance record from an all-feature gate."""
    root = Path(root).resolve()
    evidence_root = Path(evidence_dir)
    if not evidence_root.is_absolute():
        evidence_root = root / evidence_root
    evidence_root = evidence_root.resolve()
    excludes = [evidence_root]
    if record_path:
        path = Path(record_path)
        if not path.is_absolute():
            path = root / path
        excludes.append(path)
    candidate = candidate_identity(root, excludes)
    features = [
        {
            key: item.get(key)
            for key in _RECORD_FEATURE_KEYS
            if key in item
        }
        for item in gate_report.get("features") or []
        if isinstance(item, dict)
    ]
    record = {
        "schema": ACCEPTANCE_RECORD_SCHEMA,
        "policy": gate_report.get("policy", ACCEPTANCE_POLICY),
        "scope": gate_report.get("scope", "accepted features"),
        "candidate": {
            "commit": candidate.get("commit"),
            "content_sha256": candidate.get("content_sha256"),
        },
        "evidence_dir": evidence_root.relative_to(root).as_posix()
        if evidence_root.is_relative_to(root)
        else evidence_root.as_posix(),
        "decision": {
            "ok": bool(gate_report.get("ok")),
            "ordinary": bool(gate_report.get("ordinary")),
            "summary": dict(gate_report.get("summary") or {}),
        },
        "features": features,
        "issuer": issuer_from_env(env),
        "authority": (
            "verification attestation only; merge/release requires host "
            "approval and a trusted artifact/record store"
        ),
    }
    record["record_id"] = acceptance_record_id(record)
    return record


def write_acceptance_record(record: dict, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


@dataclass
class AcceptanceRecordVerification:
    ok: bool
    ordinary: bool
    decision: str
    record_id: str | None
    issuer_kind: str | None
    summary: dict = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    stale_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "ordinary": self.ordinary,
            "decision": self.decision,
            "record_id": self.record_id,
            "issuer_kind": self.issuer_kind,
            "summary": self.summary,
            "errors": self.errors,
            "stale_reasons": self.stale_reasons,
            "authority": (
                "local verification only; issuer identity and storage trust "
                "must be enforced by the repository host"
            ),
        }


def _exception_signature(item: dict) -> tuple:
    return (
        str(item.get("kind") or ""),
        str(item.get("id") or ""),
        str(item.get("check") or ""),
        str(item.get("trace") or ""),
        str(item.get("behavior") or ""),
        str(item.get("expires") or ""),
    )


def _check_signature(item: dict) -> tuple:
    return tuple(
        (
            str(check.get("name") or ""),
            str(check.get("status") or ""),
            str(check.get("underlying_status") or ""),
            json.dumps(
                check.get("summary") if isinstance(check.get("summary"), dict) else {},
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ),
        )
        for check in item.get("checks") or []
        if isinstance(check, dict)
    )


def _feature_signature(item: dict) -> tuple:
    return (
        str(item.get("kind") or ""),
        str(item.get("decision") or ""),
        bool(item.get("ok")),
        bool(item.get("ordinary")),
        str(item.get("evidence_id") or ""),
        tuple(str(value) for value in item.get("required_checks") or []),
        tuple(sorted(_exception_signature(value) for value in item.get("exceptions") or [])),
        _check_signature(item),
    )


def verify_acceptance_record(
    record: dict,
    root: str | Path,
    *,
    evidence_dir: str | Path | None = None,
    exceptions_path: str | Path | None = None,
    trusted_exceptions=None,
    record_path: str | Path | None = None,
    today: date | None = None,
) -> AcceptanceRecordVerification:
    """Verify a record's content ID, candidate identity, and fresh decisions."""
    root = Path(root).resolve()
    errors: list[str] = []
    stale: list[str] = []
    if not isinstance(record, dict):
        return AcceptanceRecordVerification(
            False, False, "rejected", None, None,
            errors=["acceptance record must be a JSON object"],
        )
    record_id = record.get("record_id")
    if record.get("schema") != ACCEPTANCE_RECORD_SCHEMA:
        errors.append(
            f"unsupported acceptance record schema {record.get('schema')!r}"
        )
    expected_id = acceptance_record_id(record)
    if record_id != expected_id:
        errors.append("record_id does not match the acceptance record contents")

    recorded_evidence = record.get("evidence_dir") or "ledger/evidence"
    recorded_evidence_path = Path(recorded_evidence)
    if not recorded_evidence_path.is_absolute():
        recorded_evidence_path = root / recorded_evidence_path
    recorded_evidence_path = recorded_evidence_path.resolve()
    evidence_root = recorded_evidence_path
    if evidence_dir is not None:
        evidence_root = Path(evidence_dir)
        if not evidence_root.is_absolute():
            evidence_root = root / evidence_root
        evidence_root = evidence_root.resolve()
        if evidence_root != recorded_evidence_path:
            errors.append(
                f"evidence directory {evidence_root} does not match the record's "
                f"{recorded_evidence_path}"
            )

    record_file = None
    if record_path:
        record_file = Path(record_path)
        if not record_file.is_absolute():
            record_file = root / record_file
        record_file = record_file.resolve()
    excludes = [evidence_root]
    if record_file:
        excludes.append(record_file)
    current_candidate = candidate_identity(root, excludes)
    recorded_candidate = record.get("candidate") or {}
    if recorded_candidate.get("commit") != current_candidate.get("commit"):
        stale.append(
            f"candidate commit changed: record has {recorded_candidate.get('commit')!r}, "
            f"current is {current_candidate.get('commit')!r}"
        )
    if recorded_candidate.get("content_sha256") != current_candidate.get("content_sha256"):
        stale.append("candidate content changed since the acceptance record was issued")

    issuer = record.get("issuer") or {}
    issuer_kind = issuer.get("kind")
    if issuer_kind not in {"local", "ci"}:
        errors.append("acceptance record has no valid issuer.kind")

    try:
        fresh = evaluate_all_acceptance(
            root,
            evidence_dir=evidence_root,
            exceptions_path=exceptions_path,
            trusted_exceptions=trusted_exceptions,
            exclude_paths=[record_file] if record_file else (),
            today=today,
        )
    except (ArtifactError, EvidenceError, OSError, ValueError) as exc:
        return AcceptanceRecordVerification(
            False,
            False,
            "rejected",
            str(record_id) if record_id else None,
            str(issuer_kind) if issuer_kind else None,
            errors=errors + [f"cannot recompute acceptance gate: {exc}"],
            stale_reasons=stale,
        )

    recorded_decision = record.get("decision") or {}
    fresh_decision = {
        "ok": bool(fresh.get("ok")),
        "ordinary": bool(fresh.get("ordinary")),
        "summary": dict(fresh.get("summary") or {}),
    }
    if recorded_decision != fresh_decision:
        errors.append("recorded decision does not match the fresh accepted-set gate")
    if not fresh.get("ok"):
        errors.append("fresh accepted-set gate did not pass")

    recorded_features = record.get("features") or []
    if not isinstance(recorded_features, list):
        errors.append("record features must be a list")
        recorded_features = []
    recorded_by_feature: dict[str, dict] = {}
    for item in recorded_features:
        if not isinstance(item, dict) or not item.get("feature"):
            errors.append("record contains an invalid feature entry")
            continue
        name = str(item["feature"])
        if name in recorded_by_feature:
            errors.append(f"record contains duplicate feature {name}")
        recorded_by_feature[name] = item
    fresh_by_feature = {
        str(item.get("feature")): item
        for item in fresh.get("features") or []
        if isinstance(item, dict) and item.get("feature")
    }
    for missing in sorted(set(fresh_by_feature) - set(recorded_by_feature)):
        errors.append(f"record omits accepted feature {missing}")
    for extra in sorted(set(recorded_by_feature) - set(fresh_by_feature)):
        errors.append(f"record lists non-accepted feature {extra}")
    for feature in sorted(set(recorded_by_feature) & set(fresh_by_feature)):
        if _feature_signature(recorded_by_feature[feature]) != _feature_signature(fresh_by_feature[feature]):
            errors.append(
                f"{feature}: recorded acceptance decision does not match the fresh gate"
            )

    all_stale = list(dict.fromkeys(stale))
    all_errors = list(dict.fromkeys([*all_stale, *errors]))
    ok = not all_errors
    ordinary = ok and bool(fresh.get("ordinary"))
    decision = (
        "accepted" if ordinary
        else "accepted_with_exceptions" if ok
        else "rejected"
    )
    return AcceptanceRecordVerification(
        ok=ok,
        ordinary=ordinary,
        decision=decision,
        record_id=str(record_id) if record_id else None,
        issuer_kind=str(issuer_kind) if issuer_kind else None,
        summary=dict(fresh.get("summary") or {}),
        errors=all_errors,
        stale_reasons=all_stale,
    )
