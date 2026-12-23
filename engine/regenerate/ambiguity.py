"""N-version divergence and ambiguity rate (TODO B-023).

Given one frozen suite and two or more implementation paths, run every case
against every implementation, compare the implementations pairwise with the
suite's comparators, and report which behaviors diverge.

Ambiguity rate = diverging behaviors / declared behaviors. Divergence is not a
verdict about which implementation is right; it is a pack question.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from engine.compare import Difference, compare
from engine.frozen.runner import run_suite
from engine.frozen.suite import Suite


class AmbiguityError(ValueError):
    pass


@dataclass(frozen=True)
class PairDiff:
    left: str
    right: str
    differences: tuple[Difference, ...]


@dataclass(frozen=True)
class CaseDivergence:
    trace: str
    behavior: str
    pairs: tuple[PairDiff, ...]


@dataclass(frozen=True)
class AmbiguityReport:
    suite: str
    implementations: tuple[str, ...]
    cases: int
    behaviors: int
    divergences: tuple[CaseDivergence, ...]

    @property
    def divergent_behaviors(self) -> set[str]:
        return {divergence.behavior for divergence in self.divergences}

    @property
    def rate(self) -> float:
        return len(self.divergent_behaviors) / self.behaviors if self.behaviors else 0.0

    def ok(self) -> bool:
        return not self.divergences

    def to_dict(self) -> dict:
        return {
            "suite": self.suite,
            "implementations": list(self.implementations),
            "cases": self.cases,
            "behaviors": self.behaviors,
            "divergent_cases": len(self.divergences),
            "divergent_behaviors": sorted(self.divergent_behaviors),
            "ambiguity_rate": round(self.rate, 4),
            "divergences": [{
                "trace": divergence.trace,
                "behavior": divergence.behavior,
                "pairs": [{
                    "left": pair.left,
                    "right": pair.right,
                    "differences": [diff.detail for diff in pair.differences],
                } for pair in divergence.pairs],
            } for divergence in self.divergences],
        }

    def to_markdown(self) -> str:
        lines = [
            "# Ambiguity report",
            "",
            f"- suite: `{self.suite}`",
            f"- implementations: {', '.join(self.implementations)}",
            f"- cases: {self.cases}",
            f"- behaviors: {self.behaviors}",
            f"- divergent behaviors: {len(self.divergent_behaviors)}",
            f"- ambiguity rate: {self.rate:.3f}",
            "",
            "| trace | behavior | diverging pair | detail |",
            "|---|---|---|---|",
        ]
        for divergence in self.divergences:
            for index, pair in enumerate(divergence.pairs):
                detail = pair.differences[0].detail if pair.differences else "-"
                detail = detail.replace("|", "\\|").replace("\n", " ")
                lines.append(
                    f"| {divergence.trace} | {divergence.behavior} | "
                    f"{pair.left} vs {pair.right} | {detail} |"
                )
        return "\n".join(lines) + "\n"


def compare_implementations(
    suite: Suite,
    implementations: Mapping[str, str | Path],
    root: str | Path | None = None,
    *,
    interpreter: Sequence[str] | None = None,
    interpreters: Mapping[str, Sequence[str] | None] | None = None,
    runner_config: dict | None = None,
) -> AmbiguityReport:
    if len(implementations) < 2:
        raise AmbiguityError("need at least two implementations to measure ambiguity")
    actuals: dict[str, dict] = {}
    with suite.execution_root(root) as base:
        for name, path in implementations.items():
            prefix = (
                interpreters[name]
                if interpreters is not None and name in interpreters
                else interpreter
            )
            actuals[name] = run_suite(
                suite,
                path,
                root=base,
                interpreter=prefix,
                runner_config=runner_config,
            ).actuals
    comparators = suite.boundary["comparators"]
    names = list(implementations)
    divergences: list[CaseDivergence] = []
    for case in suite.cases:
        pairs: list[PairDiff] = []
        for left, right in itertools.combinations(names, 2):
            differences = compare(
                actuals[left][case.trace], actuals[right][case.trace], comparators,
            )
            if differences:
                pairs.append(PairDiff(left, right, tuple(differences)))
        if pairs:
            divergences.append(CaseDivergence(case.trace, case.behavior, tuple(pairs)))
    return AmbiguityReport(
        suite=suite.suite_id,
        implementations=tuple(names),
        cases=len(suite.cases),
        behaviors=len(suite.behavior_ids),
        divergences=tuple(divergences),
    )
