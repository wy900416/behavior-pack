"""Known-deviation ledger and expiry review (TODO B-024, MODEL.md v1 §4).

`ledger/known-deviations.yaml` is the single source. Every open entry has a
`review_by` date; the CLI exits 1 when at least one review is due.

An entry may narrow its excuse in two ways:

- `traces: [TR-...]` limits it to those corpus traces;
- `match: {path, contains|regex|equals}` limits it to differences that actually
  look like the recorded symptom.

Without those fields an entry excuses every difference in its behaviors, which
is exactly the over-broad classification the review called out.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from engine.validate import safe_load_yaml

REQUIRED = (
    "id", "system", "behaviors", "symptom", "repro", "why_excluded", "risk",
    "owner", "review_by",
)
STATUSES = {"open", "closed"}
MATCH_KEYS = {"path", "contains", "regex", "equals"}
MATCH_OPERATORS = ("contains", "regex", "equals")


class DeviationError(ValueError):
    def __init__(self, errors):
        if isinstance(errors, str):
            errors = [errors]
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
    traces: tuple[str, ...] = ()
    match: dict | None = None

    def due(self, today: date) -> bool:
        return self.status == "open" and self.review_by <= today


def _as_date(value) -> date:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError(f"not a date: {value!r}")


def _check_traces(value, where: str) -> tuple[tuple[str, ...], list[str]]:
    if value is None:
        return (), []
    if not isinstance(value, list) or not value or not all(
        isinstance(item, str) and item for item in value
    ):
        return (), [f"{where}: traces must be a non-empty list of trace ids"]
    if len(set(value)) != len(value):
        return (), [f"{where}: traces must not contain duplicates"]
    return tuple(value), []


def _check_match(value, where: str) -> tuple[dict | None, list[str]]:
    if not isinstance(value, dict):
        return None, [f"{where}: match must be a mapping"]
    unknown = sorted(set(value) - MATCH_KEYS)
    errors = [f"{where}: unknown match key(s): {', '.join(unknown)}"] if unknown else []
    path = value.get("path")
    if not isinstance(path, str) or not path:
        errors.append(f"{where}: match needs a non-empty `path`")
    operators = [key for key in MATCH_OPERATORS if key in value]
    if not operators:
        errors.append(f"{where}: match needs one of {', '.join(MATCH_OPERATORS)}")
    for key in ("contains", "regex"):
        if key not in value:
            continue
        if not isinstance(value[key], str) or not value[key]:
            errors.append(f"{where}: match.{key} must be a non-empty string")
        elif key == "regex":
            try:
                re.compile(value[key])
            except re.error as exc:
                errors.append(f"{where}: match.regex is invalid ({exc})")
    return (dict(value) if not errors else None), errors


def load_deviations(path: str | Path) -> list[Deviation]:
    try:
        data = safe_load_yaml(Path(path).read_text(encoding="utf-8"))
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
        traces, trace_errors = _check_traces(entry.get("traces"), where)
        errors.extend(trace_errors)
        match = None
        match_errors: list[str] = []
        if "match" in entry:
            match, match_errors = _check_match(entry["match"], where)
            errors.extend(match_errors)
        if trace_errors or match_errors:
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
            traces=traces,
            match=match,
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
