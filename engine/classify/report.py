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

from collections import Counter
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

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

    def summary(self) -> dict[str, int]:
        counts = Counter(result.klass for result in self.results)
        return {klass: counts.get(klass, 0) for klass in CLASSES}

    def has_regressions(self) -> bool:
        return any(result.klass == REGRESSION for result in self.results)

    @property
    def exit_code(self) -> int:
        return 1 if self.has_regressions() else 0

    def to_dict(self) -> dict:
        return {
            "boundary": self.boundary,
            "pack": self.pack,
            "change": self.change,
            "change_status": self.change_status,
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

    def to_markdown(self) -> str:
        lines = [
            "# Diff report",
            "",
            "| field | value |",
            "|---|---|",
            f"| boundary | `{self.boundary}` |",
            f"| pack | `{self.pack or '-'}` |",
            f"| change | `{self.change or '-'}` ({self.change_status or '-'}) |",
            f"| traces | {len(self.results)} |",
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


def _known_deviations(value: Sequence[dict]) -> dict[str, str]:
    by_behavior: dict[str, str] = {}
    for entry in value:
        kd_id = entry.get("id") if isinstance(entry, dict) else None
        behaviors = entry.get("behaviors") if isinstance(entry, dict) else None
        if not kd_id or not isinstance(behaviors, list) or not behaviors:
            raise ClassificationError("known deviation entries need `id` and `behaviors`")
        for behavior in behaviors:
            by_behavior[behavior] = kd_id
    return by_behavior


def classify(
    traces: Sequence[Trace],
    actuals: Mapping[str, dict],
    comparators: Sequence[dict],
    *,
    change: Change | None = None,
    divergences: Mapping[str, Sequence[Difference]] | None = None,
    known_deviations: Sequence[dict] = (),
    pack: str | None = None,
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
        behaviors = {trace.behavior for trace in traces}
        unknown = change.behaviors - behaviors
        if unknown:
            raise ClassificationError(
                f"change {change.change}: behavior(s) not in the corpus: {sorted(unknown)}"
            )

    kd_by_behavior = _known_deviations(known_deviations)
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
        elif trace.behavior in kd_by_behavior:
            results.append(TraceResult(
                trace.id, trace.behavior, KNOWN_DEVIATION, "record",
                differences, known_deviation=kd_by_behavior[trace.behavior],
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
    )
