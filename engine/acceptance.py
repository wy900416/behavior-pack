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
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from engine.evidence import (
    DOCS_ONLY_REQUIRED_CHECKS,
    EXECUTABLE_REQUIRED_CHECKS,
    EvidenceError,
    EvidenceVerification,
    collect_evidence,
    verify_evidence_record,
)
from sdd.workspace import load_contract, resolve_feature

ACCEPTANCE_POLICY = "behavior-pack.acceptance/v1"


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
        today=today,
    )
    return _from_verification(verification, required)
