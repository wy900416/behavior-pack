"""Diff report and the four-class classifier (MODEL.md v1 §4).

A report compares each corpus trace's expected observation with the actual one,
classifies every trace, and renders a machine-readable dict and a Markdown view.

Classes:
  clean             no observed difference
  regression        a difference outside the change scope (block)
  declared change   a difference inside an accepted/proposed change scope
  ambiguity         two independent actual runs differ (open a behavior question)
  known deviation   a difference covered by a recorded KD entry

Ambiguity is supplied separately (`divergences`), because it is a statement about
two regenerations, not about expected-vs-actual.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Iterable, Mapping, Sequence

from engine.compare import Difference, compare
from engine.corpus import Trace

from .change import Change

CLEAN = "clean"
REGRESSION = "regression"
DECLARED_CHANGE = "declared change"
AMBIGUITY = "ambiguity"
KNOWN_DEVIATION = "known deviation"
CLASSES = (CLEAN, REGRESSION, DECLARED_CHANGE, AMBIGUITY, KNOWN_DEVIATION)


class ClassificationError(ValueError):
    pass


@dataclass(frozen=True)
class TraceResult:
    trace_id: str
    behavior: str
    klass: str
    action: str
    differences: tuple[Difference, ...] = ()
    change: str | None = None
    known_deviation: str | None = None

    @property
    def clean(self) -> bool:
        return self.klass == CLEAN


@dataclass(frozen=True)
class Report:
    boundary: str
    pack: str | None
    change: str | None
    change_status: str | None
    results: tuple[TraceResult, ...]
    require_accepted: bool = True
    available_traces: int | None = None

    def summary(self) -> dict[str, int]:
        counts = Counter(result.klass for result in self.results)
        return {klass: counts.get(klass, 0) for klass in CLASSES}

    def has_regressions(self) -> bool:
        return any(result.klass == REGRESSION for result in self.results)

    @property
    def has_unapproved_changes(self) -> bool:
        """A declared change is not a pass while its scope is still proposed."""
        return (
            self.change_status is not None
            and self.change_status != "accepted"
            and any(result.klass == DECLARED_CHANGE for result in self.results)
        )

    @property
    def exit_code(self) -> int:
        if self.has_regressions():
            return 1
        if self.require_accepted and self.has_unapproved_changes:
            return 1
        return 0

    def to_dict(self) -> dict:
        data = {
            "boundary": self.boundary,
            "pack": self.pack,
            "change": self.change,
            "change_status": self.change_status,
            "require_accepted": self.require_accepted,
            "unapproved": self.has_unapproved_changes,
            "exit_code": self.exit_code,
            "summary": self.summary(),
            "results": [{
                "trace": result.trace_id,
                "behavior": result.behavior,
                "class": result.klass,
                "action": result.action,
                "change": result.change,
                "known_deviation": result.known_deviation,
                "differences": [asdict(diff) for diff in result.differences],
            } for result in self.results],
        }
        if self.available_traces is not None:
            data["selection"] = {
                "selected": len(self.results),
                "total": self.available_traces,
            }
        return data

    def to_markdown(self) -> str:
        traces = len(self.results)
        if self.available_traces is not None and self.available_traces != traces:
            trace_count = f"{traces}/{self.available_traces} (filtered)"
        else:
            trace_count = str(traces)
        lines = [
            "# Diff report",
            "",
            "| field | value |",
            "|---|---|",
            f"| boundary | `{self.boundary}` |",
            f"| pack | `{self.pack or '-'}` |",
            f"| change | `{self.change or '-'}` ({self.change_status or '-'}) |",
            f"| traces | {trace_count} |",
            f"| unapproved change | {'yes' if self.has_unapproved_changes else 'no'} |",
            f"| exit code | {self.exit_code} |",
            "",
            "## Summary",
            "",
            "| class | count |",
            "|---|---|",
        ]
        for klass, count in self.summary().items():
            lines.append(f"| {klass} | {count} |")
        lines += ["", "## Results", "", "| trace | behavior | class | action | detail |", "|---|---|---|---|---|"]
        for result in self.results:
            detail = result.differences[0].detail if result.differences else "-"
            detail = detail.replace("|", "\\|").replace("\n", " ")
            lines.append(
                f"| {result.trace_id} | {result.behavior} | {result.klass} | "
                f"{result.action} | {detail} |"
            )
        return "\n".join(lines) + "\n"


def _known_deviations(value: Sequence[dict]) -> list[dict]:
    """Normalize ledger entries for difference-level matching.

    `traces` narrows an entry to specific corpus traces; `match` narrows it to
    differences with a given path and shape. Both are optional, so existing
    behavior-wide entries keep working, but a narrowed entry can no longer
    excuse an unrelated difference in the same behavior.
    """
    entries: list[dict] = []
    for entry in value:
        if not isinstance(entry, dict):
            raise ClassificationError("known deviation entries must be objects")
        kd_id = entry.get("id")
        behaviors = entry.get("behaviors")
        if not kd_id or not isinstance(behaviors, list) or not behaviors:
            raise ClassificationError("known deviation entries need `id` and `behaviors`")
        traces = entry.get("traces") or []
        if not isinstance(traces, list) or not all(isinstance(item, str) and item for item in traces):
            raise ClassificationError(f"known deviation {kd_id}: `traces` must be a list of trace ids")
        match = entry.get("match")
        if match is not None:
            if not isinstance(match, dict):
                raise ClassificationError(f"known deviation {kd_id}: `match` must be an object")
            if not isinstance(match.get("path"), str) or not match["path"]:
                raise ClassificationError(f"known deviation {kd_id}: match needs a `path`")
            if not any(key in match for key in ("contains", "regex", "equals")):
                raise ClassificationError(
                    f"known deviation {kd_id}: match needs contains/regex/equals"
                )
            if "regex" in match:
                try:
                    re.compile(str(match["regex"]))
                except re.error as exc:
                    raise ClassificationError(f"known deviation {kd_id}: invalid regex ({exc})") from exc
        entries.append({
            "id": kd_id,
            "behaviors": frozenset(str(item) for item in behaviors),
            "traces": frozenset(traces),
            "match": match,
        })
    return entries


def _difference_matches(difference: Difference, match: dict) -> bool:
    if difference.path != match["path"]:
        return False
    actual = difference.actual
    if "contains" in match and str(match["contains"]) not in str(actual):
        return False
    if "regex" in match and re.search(str(match["regex"]), str(actual)) is None:
        return False
    if "equals" in match and actual != match["equals"]:
        return False
    return True


def _matching_deviation(trace: Trace, differences: Sequence[Difference], entries: Sequence[dict]) -> dict | None:
    """The first entry that covers this trace and every one of its differences."""
    for entry in entries:
        if trace.behavior not in entry["behaviors"]:
            continue
        if entry["traces"] and trace.id not in entry["traces"]:
            continue
        match = entry["match"]
        if match is None or all(_difference_matches(difference, match) for difference in differences):
            return entry
    return None


def classify(
    traces: Sequence[Trace],
    actuals: Mapping[str, dict],
    comparators: Sequence[dict],
    *,
    change: Change | None = None,
    divergences: Mapping[str, Sequence[Difference]] | None = None,
    known_deviations: Sequence[dict] = (),
    pack: str | None = None,
    require_accepted: bool = True,
    known_behaviors: Iterable[str] | None = None,
    total_traces: int | None = None,
) -> Report:
    if not traces:
        raise ClassificationError("no traces to classify")
    trace_ids = [trace.id for trace in traces]
    if len(set(trace_ids)) != len(trace_ids):
        raise ClassificationError("duplicate trace ids in the corpus")
    expected = set(trace_ids)
    supplied = set(actuals)
    if expected - supplied:
        raise ClassificationError(f"missing actual observation(s): {sorted(expected - supplied)}")
    if supplied - expected:
        raise ClassificationError(f"unexpected actual observation(s): {sorted(supplied - expected)}")

    boundary = traces[0].boundary
    for trace in traces:
        if trace.boundary != boundary:
            raise ClassificationError(
                f"trace {trace.id}: boundary {trace.boundary!r} does not match {boundary!r}"
            )
    if change is not None:
        if change.boundary != boundary:
            raise ClassificationError(
                f"change {change.change}: boundary {change.boundary!r} does not match {boundary!r}"
            )
        behaviors = (
            {str(behavior) for behavior in known_behaviors}
            if known_behaviors is not None
            else {trace.behavior for trace in traces}
        )
        unknown = change.behaviors - behaviors
        if unknown:
            raise ClassificationError(
                f"change {change.change}: behavior(s) not in the corpus: {sorted(unknown)}"
            )

    kd_entries = _known_deviations(known_deviations)
    divergences = divergences or {}
    results: list[TraceResult] = []

    for trace in traces:
        differences = tuple(compare(trace.outbound, actuals[trace.id], list(comparators)))
        divergence = tuple(divergences.get(trace.id, ()))

        if divergence:
            results.append(TraceResult(
                trace.id, trace.behavior, AMBIGUITY, "open behavior question",
                divergence, change=change.change if change else None,
            ))
        elif not differences:
            results.append(TraceResult(trace.id, trace.behavior, CLEAN, "none"))
        elif change is not None and trace.behavior in change.behaviors:
            results.append(TraceResult(
                trace.id, trace.behavior, DECLARED_CHANGE,
                "accept" if change.approved else "hold",
                differences, change=change.change,
            ))
        else:
            deviation = _matching_deviation(trace, differences, kd_entries)
            if deviation is not None:
                results.append(TraceResult(
                    trace.id, trace.behavior, KNOWN_DEVIATION, "record",
                    differences, known_deviation=deviation["id"],
                ))
            else:
                results.append(TraceResult(
                    trace.id, trace.behavior, REGRESSION, "block", differences,
                    change=change.change if change else None,
                ))

    return Report(
        boundary=boundary,
        pack=pack or (change.pack if change else None),
        change=change.change if change else None,
        change_status=change.status if change else None,
        results=tuple(results),
        require_accepted=require_accepted,
        available_traces=total_traces,
    )
