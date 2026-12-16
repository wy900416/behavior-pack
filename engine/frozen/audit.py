"""Audit a frozen-suite change: authorization + weakening detection (TODO B-022).

A suite may only change when:
  - a `changes/<id>.yaml` exists with status accepted, and
  - every behavior whose cases/expected output/pack definition changed is in
    `change.behaviors`, and
  - no test case was removed and no comparator was removed or loosened.

Everything is data: both suites are loaded through `engine.frozen.suite`, so a
tampered snapshot fails the hash check before the audit starts.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from engine.classify import Change, ChangeError, load_change
from engine.frozen.suite import Suite, SuiteError, canonical_json, load_suite, slug


@dataclass
class AuditResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    changed_behaviors: set[str] = field(default_factory=set)
    comparator_changes: list[str] = field(default_factory=list)

    def ok(self) -> bool:
        return not self.errors


def _case_map(suite: Suite) -> dict[str, tuple[str, object]]:
    return {case.trace: (case.behavior, case.since) for case in suite.cases}


def _trace_map(suite: Suite) -> dict[str, str]:
    return {trace.id: canonical_json(asdict(trace)) for trace in suite.traces}


def _comparator_map(suite: Suite) -> dict[str, str]:
    return {
        spec.get("path"): canonical_json(spec)
        for spec in suite.boundary.get("comparators") or []
        if isinstance(spec, dict) and spec.get("path")
    }


def _behavior_map(suite: Suite) -> dict[str, str]:
    return {
        behavior["id"]: canonical_json(behavior)
        for behavior in suite.pack.get("behaviors") or []
        if isinstance(behavior, dict) and behavior.get("id")
    }


def _pack_suite_name(pack_ref: str) -> str:
    pack, separator, version = str(pack_ref).rpartition("@")
    if not separator or not pack or not version:
        return ""
    return slug(pack, version)


def _is_standard_suite_path(suite: Suite) -> bool:
    return suite.path.parent.name == "frozen" and suite.path.parent.parent.name == "tests"


def _version_alignment_errors(
    old: Suite,
    new: Suite,
    change: Change | None,
) -> list[str]:
    errors: list[str] = []
    if _is_standard_suite_path(new) and new.path.name != new.suite_id:
        errors.append(
            f"new suite at {new.path} is named {new.path.name!r}, but its manifest suite is "
            f"{new.suite_id!r}; freeze to the directory derived from behaviors.yaml version"
        )
    if change is not None and change.pack != new.manifest["pack"]:
        expected_name = _pack_suite_name(change.pack)
        expected = (
            f"expected suite directory {new.path.parent / expected_name}"
            if expected_name
            else "re-freeze to the target pack"
        )
        if old.manifest["pack"] == new.manifest["pack"]:
            state = (
                f"old and new suites both declare {new.manifest['pack']}; "
                "the new suite was not re-frozen after the version change"
            )
        else:
            state = f"old suite is {old.manifest['pack']}, new suite is {new.manifest['pack']}"
        errors.append(
            f"change {change.change} targets pack {change.pack}, but the new suite is "
            f"{new.manifest['pack']} ({new.path.name}); {state}; {expected}. "
            "Align `version` in behaviors.yaml, re-freeze, and update the change's `pack`."
        )
    return errors


def audit_suite_change(old_dir: str | Path, new_dir: str | Path, change: Change | None = None) -> AuditResult:
    old = load_suite(old_dir)
    new = load_suite(new_dir)
    result = AuditResult()
    result.errors.extend(_version_alignment_errors(old, new, change))

    if old.manifest["pack"] != new.manifest["pack"]:
        if change is None or not change.approved or change.pack != new.manifest["pack"]:
            result.errors.append(
                f"pack changed from {old.manifest['pack']} to {new.manifest['pack']} "
                "without an accepted change for the new pack"
            )
    if old.manifest["boundary"] != new.manifest["boundary"]:
        if change is None or not change.approved or change.boundary != new.manifest["boundary"]:
            result.errors.append(
                f"boundary changed from {old.manifest['boundary']} to {new.manifest['boundary']} "
                "without an accepted change for the new boundary"
            )
    old_cases, new_cases = _case_map(old), _case_map(new)
    removed = set(old_cases) - set(new_cases)
    added = set(new_cases) - set(old_cases)
    for trace in sorted(removed):
        behavior = old_cases[trace][0]
        result.changed_behaviors.add(behavior)
        result.errors.append(f"case {trace} ({behavior}) was removed; removing a case is weakening")
    for trace in sorted(added):
        result.changed_behaviors.add(new_cases[trace][0])
        result.warnings.append(f"case {trace} ({new_cases[trace][0]}) was added")

    old_traces, new_traces = _trace_map(old), _trace_map(new)
    for trace in sorted(set(old_cases) & set(new_cases)):
        if old_traces.get(trace) != new_traces.get(trace) or old_cases[trace] != new_cases[trace]:
            result.changed_behaviors.add(old_cases[trace][0])

    old_behaviors, new_behaviors = _behavior_map(old), _behavior_map(new)
    for behavior in sorted(set(old_behaviors) & set(new_behaviors)):
        if old_behaviors[behavior] != new_behaviors[behavior]:
            result.changed_behaviors.add(behavior)
    for behavior in sorted(set(old_behaviors) - set(new_behaviors)):
        result.changed_behaviors.add(behavior)
    for behavior in sorted(set(new_behaviors) - set(old_behaviors)):
        result.changed_behaviors.add(behavior)

    old_comparators, new_comparators = _comparator_map(old), _comparator_map(new)
    for path in sorted(set(old_comparators) - set(new_comparators)):
        result.comparator_changes.append(path)
        result.errors.append(f"comparator {path!r} was removed; that is weakening")
    for path in sorted(set(old_comparators) & set(new_comparators)):
        if old_comparators[path] != new_comparators[path]:
            result.comparator_changes.append(path)
            result.errors.append(
                f"comparator {path!r} changed; comparator changes need a new suite version and manual review"
            )
    for path in sorted(set(new_comparators) - set(old_comparators)):
        result.comparator_changes.append(path)
        result.warnings.append(f"comparator {path!r} was added")

    if result.changed_behaviors:
        if change is None:
            result.errors.append(
                f"suite changed for {sorted(result.changed_behaviors)} without a change record"
            )
        elif not change.approved:
            result.errors.append(f"change {change.change} is {change.status}, not accepted")
        else:
            uncovered = result.changed_behaviors - set(change.behaviors)
            if uncovered:
                result.errors.append(
                    f"change {change.change} does not cover {sorted(uncovered)}"
                )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit a frozen-suite change.")
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--change")
    args = parser.parse_args(argv)
    try:
        change = load_change(args.change) if args.change else None
        result = audit_suite_change(args.old, args.new, change)
    except (SuiteError, ChangeError) as exc:
        for error in getattr(exc, "errors", [str(exc)]):
            print(f"error: {error}", file=sys.stderr)
        return 2
    for warning in result.warnings:
        print(f"warning: {warning}")
    for error in result.errors:
        print(f"error: {error}", file=sys.stderr)
    print(
        f"audit: {len(result.changed_behaviors)} changed behavior(s), "
        f"{len(result.comparator_changes)} comparator change(s), {len(result.errors)} error(s)"
    )
    return 1 if result.errors else 0


if __name__ == "__main__":
    sys.exit(main())
