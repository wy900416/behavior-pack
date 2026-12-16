"""Select a subset of traces for fast inner-loop checks.

Filtering is an execution optimization, not an oracle change: callers validate
the complete corpus or suite first, then execute only the selected traces.
Repeated trace/behavior values are ORed within each filter, the two filters
are ANDed, and ``limit`` takes the first N matches in input order.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from engine.corpus import Trace


class SelectionError(ValueError):
    """The requested trace selection is invalid or empty."""


def _values(items: Iterable[str] | str | None) -> set[str]:
    if items is None:
        return set()
    if isinstance(items, str):
        items = [items]
    return {str(item).strip() for item in items if str(item).strip()}


def select_traces(
    traces: Sequence[Trace],
    *,
    trace_ids: Iterable[str] | str | None = None,
    behaviors: Iterable[str] | str | None = None,
    limit: int | None = None,
    known_behaviors: Iterable[str] | None = None,
) -> list[Trace]:
    """Return selected traces in input order.

    Unknown ids are errors rather than silent misses so a typo cannot make a
    filtered run look healthier than it is.
    """
    if limit is not None and (
        not isinstance(limit, int) or isinstance(limit, bool) or limit < 1
    ):
        raise SelectionError("--limit must be a positive integer")

    ordered = list(traces)
    wanted_traces = _values(trace_ids)
    wanted_behaviors = _values(behaviors)
    available_traces = {trace.id for trace in ordered}
    available_behaviors = (
        {str(value) for value in known_behaviors}
        if known_behaviors is not None
        else {trace.behavior for trace in ordered}
    )

    unknown_traces = sorted(wanted_traces - available_traces)
    if unknown_traces:
        raise SelectionError(f"unknown trace(s): {', '.join(unknown_traces)}")
    unknown_behaviors = sorted(wanted_behaviors - available_behaviors)
    if unknown_behaviors:
        raise SelectionError(f"unknown behavior(s): {', '.join(unknown_behaviors)}")

    selected = ordered
    if wanted_traces:
        selected = [trace for trace in selected if trace.id in wanted_traces]
    if wanted_behaviors:
        selected = [trace for trace in selected if trace.behavior in wanted_behaviors]
    if limit is not None:
        selected = selected[:limit]
    if not selected:
        raise SelectionError("trace selection matched no traces")
    return selected
