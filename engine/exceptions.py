"""Scoped, expiring waivers for required acceptance checks (TODO B-073).

`--force` and `--allow-proposed` are local previews, not approvals. An
authorized exception is data: it names the feature and check it covers, why it
exists, who approved it, the scope it applies to, and when it expires. CI must
never turn a waiver into an ordinary acceptance.

File shape:

    version: 1
    exceptions:
      - id: EX-001
        feature: 002-specd-seam
        check: reconcile
        reason: the command surface is assembled dynamically
        owner: feature-owner
        approved_by: repo-maintainer
        granted: 2026-12-16
        expires: 2027-01-15
        status: active
        scope:
          commits: [<full commit sha>]
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

ALLOWED_SCOPE_KEYS = {"commits", "behaviors", "traces"}
STATUSES = {"active", "revoked"}


class ExceptionLedgerError(ValueError):
    def __init__(self, errors):
        if isinstance(errors, str):
            errors = [errors]
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


@dataclass(frozen=True)
class ExceptionGrant:
    id: str
    feature: str
    check: str
    reason: str
    owner: str
    approved_by: str
    scope: dict
    expires: date
    granted: date | None = None
    status: str = "active"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "feature": self.feature,
            "check": self.check,
            "reason": self.reason,
            "owner": self.owner,
            "approved_by": self.approved_by,
            "granted": self.granted.isoformat() if self.granted else None,
            "expires": self.expires.isoformat(),
            "status": self.status,
            "scope": self.scope,
        }


def _as_date(value, where: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise ExceptionLedgerError(f"{where}: expected an ISO date, got {value!r}") from exc


def _string_list(value, where: str) -> list[str]:
    if not isinstance(value, list) or not value or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ExceptionLedgerError(f"{where}: expected a non-empty list of strings")
    if len(set(value)) != len(value):
        raise ExceptionLedgerError(f"{where}: duplicate entries are not allowed")
    return [item.strip() for item in value]


def _scope(value, where: str) -> dict:
    if not isinstance(value, dict) or not value:
        raise ExceptionLedgerError(f"{where}: scope must be a non-empty mapping")
    unknown = sorted(set(value) - ALLOWED_SCOPE_KEYS)
    if unknown:
        raise ExceptionLedgerError(f"{where}: unknown scope key(s): {', '.join(unknown)}")
    scope: dict = {}
    for key, raw in value.items():
        scope[key] = _string_list(raw, f"{where}.scope.{key}")
    return scope


def load_exceptions(path: str | Path) -> list[ExceptionGrant]:
    """Load and validate the exception ledger."""
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ExceptionLedgerError(f"{path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ExceptionLedgerError(f"{path}: invalid YAML ({exc})") from exc
    if not isinstance(data, dict):
        raise ExceptionLedgerError(f"{path}: document must be a mapping")
    if data.get("version") != 1:
        raise ExceptionLedgerError(f"{path}: version must be 1")
    rows = data.get("exceptions")
    if not isinstance(rows, list):
        raise ExceptionLedgerError(f"{path}: exceptions must be a list")

    errors: list[str] = []
    grants: list[ExceptionGrant] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        where = f"{path}[{index}]"
        if not isinstance(row, dict):
            errors.append(f"{where}: expected a mapping")
            continue
        missing = [
            key for key in (
                "id", "feature", "check", "reason", "owner", "approved_by",
                "scope", "expires",
            )
            if not row.get(key)
        ]
        if missing:
            errors.append(f"{where}: missing {', '.join(missing)}")
            continue
        grant_id = str(row["id"]).strip()
        if grant_id in seen:
            errors.append(f"{where}: duplicate id {grant_id!r}")
            continue
        seen.add(grant_id)
        status = str(row.get("status") or "active").strip()
        if status not in STATUSES:
            errors.append(f"{where}: status must be one of {sorted(STATUSES)}")
            continue
        try:
            scope = _scope(row["scope"], where)
            expires = _as_date(row["expires"], f"{where}.expires")
            granted = (
                _as_date(row["granted"], f"{where}.granted")
                if row.get("granted") is not None
                else None
            )
        except ExceptionLedgerError as exc:
            errors.extend(exc.errors)
            continue
        if granted and expires < granted:
            errors.append(f"{where}: expires must not be before granted")
            continue
        grants.append(ExceptionGrant(
            id=grant_id,
            feature=str(row["feature"]).strip(),
            check=str(row["check"]).strip(),
            reason=str(row["reason"]).strip(),
            owner=str(row["owner"]).strip(),
            approved_by=str(row["approved_by"]).strip(),
            scope=scope,
            expires=expires,
            granted=granted,
            status=status,
        ))
    if errors:
        raise ExceptionLedgerError(errors)
    return grants


def check_grant(
    grant: ExceptionGrant,
    *,
    feature: str,
    check: str,
    candidate_commit: str | None,
    failing_behaviors: set[str] | frozenset[str] = frozenset(),
    failing_traces: set[str] | frozenset[str] = frozenset(),
    today: date | None = None,
) -> list[str]:
    """Return why a grant does or does not apply; an empty list means applicable."""
    day = today or date.today()
    errors: list[str] = []
    if grant.status != "active":
        errors.append(f"exception {grant.id} is {grant.status}, not active")
    if grant.feature != feature:
        errors.append(f"exception {grant.id} covers feature {grant.feature!r}, not {feature!r}")
    if grant.check != check:
        errors.append(f"exception {grant.id} covers check {grant.check!r}, not {check!r}")
    if grant.granted and grant.granted > day:
        errors.append(f"exception {grant.id} is not valid until {grant.granted.isoformat()}")
    if grant.expires < day:
        errors.append(f"exception {grant.id} expired on {grant.expires.isoformat()}")

    scope = grant.scope
    if "commits" in scope:
        if candidate_commit is None:
            errors.append(
                f"exception {grant.id} is scoped to commit(s) "
                f"{', '.join(scope['commits'])}, but the candidate has no commit"
            )
        elif candidate_commit not in scope["commits"]:
            errors.append(
                f"exception {grant.id} is scoped to commit(s) "
                f"{', '.join(scope['commits'])}, not {candidate_commit}"
            )
    if "behaviors" in scope:
        if not failing_behaviors:
            errors.append(
                f"exception {grant.id} is behavior-scoped, but this check has no "
                "behavior failures to bound"
            )
        elif not set(failing_behaviors) <= set(scope["behaviors"]):
            outside = sorted(set(failing_behaviors) - set(scope["behaviors"]))
            errors.append(
                f"exception {grant.id} is outside its behavior scope; uncovered: "
                f"{', '.join(outside)}"
            )
    if "traces" in scope:
        if not failing_traces:
            errors.append(
                f"exception {grant.id} is trace-scoped, but this check has no "
                "trace failures to bound"
            )
        elif not set(failing_traces) <= set(scope["traces"]):
            outside = sorted(set(failing_traces) - set(scope["traces"]))
            errors.append(
                f"exception {grant.id} is outside its trace scope; uncovered: "
                f"{', '.join(outside)}"
            )
    return errors


def find_matching_grant(
    grants: list[ExceptionGrant],
    *,
    feature: str,
    check: str,
    candidate_commit: str | None,
    failing_behaviors: set[str] | frozenset[str] = frozenset(),
    failing_traces: set[str] | frozenset[str] = frozenset(),
    today: date | None = None,
) -> tuple[ExceptionGrant | None, list[str]]:
    """Return the first applicable grant, plus reasons when none applies."""
    rejected: list[str] = []
    for grant in grants:
        if grant.feature != feature:
            continue
        if grant.check != check:
            continue
        problems = check_grant(
            grant,
            feature=feature,
            check=check,
            candidate_commit=candidate_commit,
            failing_behaviors=failing_behaviors,
            failing_traces=failing_traces,
            today=today,
        )
        if not problems:
            return grant, []
        rejected.extend(problems)
    return None, rejected
