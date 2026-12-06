"""Known-deviation ledger and expiry review (TODO B-024, MODEL.md v1 §4).

`ledger/known-deviations.yaml` is the single source. Every open entry has a
`review_by` date; the CLI exits 1 when at least one review is due.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

REQUIRED = (
    "id", "system", "behaviors", "symptom", "repro", "why_excluded", "risk",
    "owner", "review_by",
)
STATUSES = {"open", "closed"}


class DeviationError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


@dataclass(frozen=True)
class Deviation:
    id: str
    system: str
    symptom: str
    repro: str
    why_excluded: str
    risk: str
    owner: str
    review_by: date
    status: str = "open"
    behaviors: tuple[str, ...] = ()

    def due(self, today: date) -> bool:
        return self.status == "open" and self.review_by <= today


def _as_date(value) -> date:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError(f"not a date: {value!r}")


def load_deviations(path: str | Path) -> list[Deviation]:
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise DeviationError([f"{path}: {exc}"]) from exc
    except yaml.YAMLError as exc:
        raise DeviationError([f"{path}: invalid YAML ({exc})"]) from exc
    if not isinstance(data, list):
        raise DeviationError([f"{path}: expected a list of entries"])

    errors: list[str] = []
    deviations: list[Deviation] = []
    seen: set[str] = set()
    for index, entry in enumerate(data):
        where = f"{path}[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{where}: expected a mapping")
            continue
        missing = [field for field in REQUIRED if not entry.get(field)]
        if missing:
            errors.append(f"{where}: missing {', '.join(missing)}")
            continue
        kd_id = entry["id"]
        if kd_id in seen:
            errors.append(f"{where}: duplicate id {kd_id!r}")
        seen.add(kd_id)
        status = entry.get("status", "open")
        if status not in STATUSES:
            errors.append(f"{where}: status must be one of {sorted(STATUSES)}, got {status!r}")
        behaviors_raw = entry.get("behaviors")
        if not isinstance(behaviors_raw, list) or not behaviors_raw or not all(
            isinstance(item, str) and item for item in behaviors_raw
        ):
            errors.append(f"{where}: behaviors must be a non-empty list of behavior ids")
            continue
        try:
            review_by = _as_date(entry["review_by"])
        except (ValueError, TypeError) as exc:
            errors.append(f"{where}: review_by: {exc}")
            continue
        deviations.append(Deviation(
            id=kd_id,
            system=str(entry["system"]),
            symptom=str(entry["symptom"]),
            repro=str(entry["repro"]),
            why_excluded=str(entry["why_excluded"]),
            risk=str(entry["risk"]),
            owner=str(entry["owner"]),
            review_by=review_by,
            status=status,
            behaviors=tuple(behaviors_raw),
        ))
    if errors:
        raise DeviationError(errors)
    return deviations


def due(deviations: list[Deviation], today: date) -> list[Deviation]:
    return [deviation for deviation in deviations if deviation.due(today)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the known-deviations ledger.")
    parser.add_argument("ledger", nargs="?", default="ledger/known-deviations.yaml")
    parser.add_argument("--today", help="ISO date to evaluate (default: today)")
    args = parser.parse_args(argv)
    try:
        deviations = load_deviations(args.ledger)
    except DeviationError as exc:
        for error in exc.errors:
            print(f"error: {error}", file=sys.stderr)
        return 2
    today = date.fromisoformat(args.today) if args.today else date.today()
    due_entries = due(deviations, today)
    for deviation in deviations:
        marker = "DUE" if deviation in due_entries else deviation.status
        print(f"{marker:<5} {deviation.id} review_by={deviation.review_by} owner={deviation.owner}")
    print(f"{len(deviations)} deviation(s), {len(due_entries)} due on {today}")
    return 1 if due_entries else 0


if __name__ == "__main__":
    sys.exit(main())
