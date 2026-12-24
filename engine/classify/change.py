"""Change scope records (MODEL.md v1 §4).

A change declares which behaviors are allowed to differ. Reads `changes/<id>.yaml`
and validates the fields the diff classifier relies on.
"""

from __future__ import annotations

from dataclasses import dataclass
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
    )


def load_change(path: str | Path) -> Change:
    try:
        data = safe_load_yaml(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ChangeError(f"{path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ChangeError(f"{path}: invalid YAML ({exc})") from exc
    return change_from_dict(data)
