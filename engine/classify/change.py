"""Change scope records (MODEL.md v1 §4).

A change declares which behaviors are allowed to differ. Reads `changes/<id>.yaml`
and validates the fields the diff classifier relies on.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from engine.validate import safe_load_yaml

STATUSES = {"proposed", "accepted", "rejected"}


class ChangeError(ValueError):
    pass


@dataclass(frozen=True)
class Change:
    change: str
    pack: str
    boundary: str
    behaviors: frozenset[str]
    status: str
    reason: str = ""
    owner: str = ""
    declared_at: str | None = None
    feature: str = ""
    unverified_requirements: frozenset[str] = frozenset()
    expires_at: date | None = None
    base_commit: str = ""

    @property
    def approved(self) -> bool:
        """Only an accepted change may update the frozen corpus."""
        return self.status == "accepted"


def change_from_dict(data: dict) -> Change:
    if not isinstance(data, dict):
        raise ChangeError(f"change must be an object, got {type(data).__name__}")
    errors: list[str] = []
    for field in ("change", "pack", "boundary", "behaviors", "status"):
        if not data.get(field):
            errors.append(f"missing `{field}`")
    status = data.get("status")
    if status not in STATUSES:
        errors.append(f"status must be one of {sorted(STATUSES)}, got {status!r}")
    behaviors = data.get("behaviors")
    if not isinstance(behaviors, list) or not behaviors or not all(isinstance(b, str) and b for b in behaviors):
        errors.append("behaviors must be a non-empty list of behavior ids")
        behaviors = []
    if len(set(behaviors)) != len(behaviors):
        errors.append("behaviors must not contain duplicates")
    unverified_raw = data.get("unverified_requirements")
    unverified: list[str] = []
    if unverified_raw is not None:
        if (
            not isinstance(unverified_raw, list)
            or not all(isinstance(item, str) and item.strip() for item in unverified_raw)
        ):
            errors.append("unverified_requirements must be a list of requirement ids")
        else:
            unverified = [item.strip() for item in unverified_raw]
            if len(set(unverified)) != len(unverified):
                errors.append("unverified_requirements must not contain duplicates")
    feature_val = data.get("feature", "")
    if feature_val is not None and not isinstance(feature_val, str):
        errors.append("feature must be a string")
        feature_val = ""
    expires_raw = data.get("expires_at")
    expires_val: date | None = None
    if expires_raw is not None:
        if isinstance(expires_raw, date):
            expires_val = expires_raw
        elif isinstance(expires_raw, str) and expires_raw.strip():
            try:
                expires_val = date.fromisoformat(expires_raw.strip())
            except ValueError:
                errors.append(f"expires_at must be an ISO date (YYYY-MM-DD), got {expires_raw!r}")
        else:
            errors.append(f"expires_at must be an ISO date (YYYY-MM-DD), got {expires_raw!r}")
    base_commit_raw = data.get("base_commit", "")
    base_commit_val = ""
    if base_commit_raw is not None and base_commit_raw != "":
        if not isinstance(base_commit_raw, str) or not base_commit_raw.strip():
            errors.append("base_commit must be a non-empty hex git commit SHA")
        else:
            candidate_sha = base_commit_raw.strip().lower()
            if len(candidate_sha) < 7 or any(ch not in "0123456789abcdef" for ch in candidate_sha):
                errors.append(f"base_commit must be a hex git commit SHA (>=7 chars), got {base_commit_raw!r}")
            else:
                base_commit_val = candidate_sha
    if unverified:
        if not str(data.get("reason") or "").strip():
            errors.append("unverified_requirements requires a non-empty `reason`")
        if not str(data.get("owner") or "").strip():
            errors.append("unverified_requirements requires a non-empty `owner`")
        if expires_val is None:
            errors.append("unverified_requirements requires `expires_at` (YYYY-MM-DD)")
    if errors:
        raise ChangeError("; ".join(errors))
    return Change(
        change=data["change"],
        pack=data["pack"],
        boundary=data["boundary"],
        behaviors=frozenset(behaviors),
        status=status,
        reason=str(data.get("reason", "")),
        owner=str(data.get("owner", "")),
        declared_at=data.get("declared_at"),
        feature=str(feature_val or "").strip(),
        unverified_requirements=frozenset(unverified),
        expires_at=expires_val,
        base_commit=base_commit_val,
    )


def load_change(path: str | Path) -> Change:
    try:
        data = safe_load_yaml(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ChangeError(f"{path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ChangeError(f"{path}: invalid YAML ({exc})") from exc
    return change_from_dict(data)
