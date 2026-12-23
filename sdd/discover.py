"""Build a brownfield behavior-discovery prompt for an existing repository."""

from __future__ import annotations

import json
import platform
from pathlib import Path

import yaml

from sdd.model import ArtifactError, read_text, safe_load_yaml
from sdd.workspace import resolve_feature

STATUS_ORDER = ("draft", "specified", "planned", "tasked", "implemented", "accepted")


def _source_path(root: Path, feature_dir: Path, value: str | None) -> tuple[str, Path]:
    runner_path = feature_dir / "runner.yaml"
    runner = {}
    if runner_path.is_file():
        try:
            runner = safe_load_yaml(read_text(runner_path)) or {}
        except (OSError, ArtifactError, yaml.YAMLError) as exc:
            raise ArtifactError(f"{runner_path}: {exc}") from exc
        if not isinstance(runner, dict):
            raise ArtifactError(f"{runner_path}: document must be a mapping")

    source = value or runner.get("source")
    if not source:
        raise ArtifactError("pass --source or add `source:` to runner.yaml")
    source = str(source)
    path = Path(source).expanduser()
    if not path.is_absolute():
        path = root / path
    if not path.exists():
        raise ArtifactError(f"source does not exist: {path}")
    try:
        shown = path.resolve().relative_to(root).as_posix()
    except ValueError:
        shown = str(path.resolve())
    return shown, path


def build_prompt(
    root: str | Path,
    feature_value: str,
    source: str | None = None,
) -> str:
    root = Path(root).resolve()
    feature = resolve_feature(root, feature_value)
    source, source_path = _source_path(root, feature.directory, source)
    spec = (feature.directory / "spec.md")
    spec_text = read_text(spec) if spec.is_file() else "_spec.md is missing._"
    constitution_path = root / "specs" / "constitution.md"
    constitution = read_text(constitution_path) if constitution_path.is_file() else "_missing_"
    current_status = feature.status or "unknown"
    if current_status in STATUS_ORDER:
        current_index = STATUS_ORDER.index(current_status)
        status_targets = [
            status
            for status in ("specified", "planned", "tasked", "implemented")
            if STATUS_ORDER.index(status) > current_index
        ]
    else:
        status_targets = ["specified", "planned", "tasked", "implemented"]

    lines = [
        f"# Brownfield behavior discovery: {feature.feature_id}",
        "",
        f"You are working in `{root}` on feature `{feature.feature_id}`.",
        f"Current status: `{current_status}`.",
        f"Existing implementation or adapter: `{source}`.",
        f"Source exists: `{source_path.is_file()}`.",
        "",
        "## Mission",
        "",
        "Infer and declare the current externally observable behavior of one seam before",
        "changing its implementation. Produce an executable baseline that another",
        "implementation can be compared against. Do not refactor the source during",
        "discovery.",
        "",
        "The existing implementation is evidence, not automatically the specification.",
        "Review surprising outputs. Record accepted defects as known deviations rather",
        "than silently making them part of correctness.",
        "",
        "Never move a feature backwards. If its baseline is already `implemented` or",
        "`accepted`, do not regenerate that baseline in place; use a new feature or a",
        "declared change scope.",
        "",
        "## Discovery method",
        "",
        "1. Read the feature spec, the source entrypoint, nearby tests, configuration,",
        "   fixtures, and user-facing documentation.",
        "2. Inventory the upstream operations, user-visible outputs, exit codes or status",
        "   codes, downstream calls, persistent state, and relevant environment inputs.",
        "3. Identify every outcome class: success, each expected rejection, and each",
        "   operational failure that the boundary protects.",
        "4. Write or update `spec.md` so requirements are observable and testable. Stable",
        "   FR/SC/US ids must be used; do not infer requirements from prose that is absent",
        "   from the feature. Set each status milestone below only when the feature is",
        "   still before that milestone.",
        "5. Write `plan.md` with technical context and a Constitution check row for every",
        "   principle. Create one shared boundary at",
        "   `specs/systems/<system>.boundary.yaml` and candidate `behaviors.yaml`; move",
        "   the feature to `planned` after the check passes.",
        "6. Write `tasks.md` with exact file paths and FR ids. Create `corpus.jsonl` and",
        "   `runner.yaml`; every behavior links its requirements and trace examples.",
        "   Give each behavior at least one discriminating trace whose expected",
        "   observation would fail a plausible naive implementation; name that wrong",
        "   implementation before choosing the case. Move the feature to `tasked`",
        "   after the check passes.",
        "7. Run each behavior against the existing implementation and compare the observed",
        "   output with the reviewed expectation. Record evidence in `validation.md` and",
        "   move the feature to `implemented` after the check passes.",
        "8. Run the remaining gates below. Stop before acceptance and ask the developer to",
        "   review the baseline and known deviations.",
        "",
        "## Required artifacts",
        "",
        "### `specs/systems/<system>.boundary.yaml`",
        "",
        "Declare the owner, upstream operations, user observables, downstream contracts,",
        "outcome classes, state modes, environment, comparators, exclusions, and",
        "`unknowns`. Use exact comparison by default. A normalization needs a rule, a",
        "reason, and an owner. A non-empty `unknowns` list blocks any equivalence claim.",
        "",
        "- **Upstream protocol**: use `protocol: cli` for command-line entrypoints",
        "  (`observables: [stdout, stderr, exit_code]`) or `protocol: http` for HTTP",
        "  services (`operations: [\"POST /items\", \"GET /items\"]`,",
        "  `observables: [response]`).",
        "- **State modes**: declare immutable input fixtures as `mode: read-only`",
        "  (referenced via `state.paths` per trace) and mutable local stores as",
        "  `mode: inside` with `kind: fs` or `kind: sqlite` and a workspace-relative",
        "  `target` (for example `target: app.db` or `target: data/`). The runner",
        "  materializes `inside` fixtures into an isolated workspace per trace and",
        "  attaches post-run `state.<store>` observations for exact comparison.",
        "- **Downstream HTTP replay**: for external HTTP calls, declare entries under",
        "  `faces.downstream` with `name`, `kind: http`, and `base_url_env` (for example",
        "  `WEBHOOK_BASE_URL`). The runner starts an ephemeral localhost replay server",
        "  per trace, injects `base_url_env`, serves per-trace `downstream` stubs, and",
        "  records outbound requests under `downstream`.",
        "",
        "### `behaviors.yaml`",
        "",
        "Every behavior has a stable `BEH-*` id, `requirements: [FR-*]`, a non-empty",
        "`examples` list, comparators, invariants, and `since`.",
        "",
        "### `corpus.jsonl`",
        "",
        "Record at least 20 complete traces when the seam has enough surface to justify",
        "them. Every line declares `id`, `behavior`, `boundary`, `outcome`, `inbound`,",
        "`state`, `env`, `outbound`, and `source`. Include a non-empty `state` and an",
        "`env` with `clock`. Use sanitized, reproducible fixtures; never include real",
        "credentials or personal data.",
        "",
        "- For CLI seams, `inbound` carries `{\"argv\": [...]}` and `outbound` records",
        "  `exit_code`, `stdout`, and `stderr`.",
        "- For HTTP seams, `inbound` carries `{\"method\", \"path\", \"headers\", \"body\"}`",
        "  (or `{\"requests\": [...]}` for multi-step traces) and `outbound` records",
        "  `response` (plus `responses` for multi-step traces).",
        "- When `mode: inside` stores or `kind: http` downstream faces are declared,",
        "  populate `state.<store>` (`\"empty\"` or a relative fixture/SQL seed path),",
        "  optional `downstream` stub exchanges (`service`, `match`, `respond`), and",
        "  expected `outbound.state` / `outbound.downstream` observations.",
        "",
        "**Discrimination rule.** Every behavior's `examples` must contain at least one",
        "trace that would fail a plausible naive implementation of that behavior. Name",
        "the tempting wrong implementation first, then choose an input whose observable",
        "output separates it from the expected observation. Add reversed, empty,",
        "boundary, duplicate, or partial-failure inputs only when they are relevant to",
        "the behavior; an unrelated edge case or a second happy path does not count. If",
        "no discriminating case can be constructed, record an open question or",
        "explicit exclusion instead of claiming the behavior is protected. Where a",
        "mutation file is available, confirm critical cases with a behavior-changing",
        "mutant and verify that `bp metrics --mutants` kills it.",
        "",
        "### `runner.yaml`",
        "",
        "Point at the existing entrypoint without putting implementation metadata into the",
        "behavior contract:",
        "",
        "```yaml",
        f"source: {json.dumps(source)}",
        "root: .",
        f"python: {json.dumps(platform.python_version())}",
        "# non-Python CLI only:",
        "# interpreter: [node]",
        "# commands: [run, check]",
        "# HTTP service seam only:",
        "# protocol: http",
        "# serve_args: [\"--port\", \"{port}\"]   # or port_env: PORT",
        "# health_path: /health",
        "# startup_timeout: 5",
        "# routes: [\"POST /items\", \"GET /items\"] # required for non-Python HTTP reconciliation",
        "```",
        "",
        "The CLI runner defaults to `sys.executable <source> <argv...>`. For a non-Python",
        "CLI, set `interpreter` (argv prefix) and declare the implemented top-level",
        "`commands` so reconciliation does not try to parse the source as Python. A",
        "non-Python CLI runner without `commands` is not acceptable for reconciliation.",
        "For an HTTP service seam, set `protocol: http` (matching `faces.upstream`),",
        "configure `serve_args` (interpolating `{port}`) or `port_env` (default `PORT`),",
        "optional `health_path` / `startup_timeout`, and explicit `routes` when the",
        "service is non-Python or uses dynamic route registration. Only write a thin",
        "adapter when the seam uses a protocol other than CLI or HTTP (such as a message",
        "queue consumer or raw RPC).",
        "",
        "### `plan.md`, `tasks.md`, and `validation.md`",
        "",
        "Replace every template TODO. The plan checks every Constitution principle, the",
        "tasks cite requirements and exact file paths, and validation records one",
        "re-runnable evidence row per requirement and success criterion.",
        "",
        "## Review rules",
        "",
        "- Do not modify the implementation while discovering its baseline.",
        "- Do not derive expected output from an unreviewed mutation or an unstable clock.",
        "- Cover every declared outcome and ensure every behavior has at least one",
        "  discriminating trace, not merely a happy-path duplicate.",
        "- Preserve `mode: read-only` input files byte-for-byte; declare mutable",
        "  filesystem or SQLite state as `mode: inside` (`kind: fs` or `kind: sqlite`)",
        "  so each trace runs in an isolated workspace.",
        "- Stub external HTTP calls through `faces.downstream` (`kind: http`,",
        "  `base_url_env`) rather than hitting live network endpoints.",
        "- For an implementation face that is not part of this adoption, add an",
        "  explicit `boundary.exclude` entry with `what`, `why`, and `risk_owner`.",
        "  Use the command name or route pattern (for example `write`, `write*`, or",
        "  `GET /health`) in `what`; `bp reconcile` reports the match as a",
        "  warning rather than error.",
        "- Put current output bugs in the known-deviation ledger.",
        "- Stop for developer input when behavior is ambiguous or the current result may",
        "  be unsafe to preserve.",
        "",
        "## Gates",
        "",
        "```bash",
        *[
            f"bp spec status {feature.feature_id} {status} --root ."
            for status in status_targets
        ],
        f"bp spec check {feature.feature_id} --root .",
        f"bp spec trace {feature.feature_id} --root .",
        f"bp check --feature {feature.feature_id} --root .",
        f"bp reconcile --feature {feature.feature_id} --root .",
        f"bp freeze --feature {feature.feature_id} --root .",
        "bp gate --root .",
        "```",
        "",
        "Repair the owning artifact when a gate fails. Do not weaken a comparator, remove",
        "a trace, or edit a frozen suite to make the gate pass.",
        "",
        "## Finish",
        "",
        "Report the operations discovered, outcome coverage, trace count, commands run,",
        "each behavior's discriminating example and the naive implementation it rules",
        "out, and any exclusions or known deviations. Do not mark the feature `accepted`;",
        "request developer review of the frozen baseline first.",
        "",
        "## Current feature spec",
        "",
        spec_text.strip(),
        "",
        "## Constitution",
        "",
        constitution.strip(),
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description="Emit a brownfield behavior-discovery prompt for one feature.",
    )
    parser.add_argument("--root", default=".")
    parser.add_argument("--feature", required=True)
    parser.add_argument("--source")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        prompt = build_prompt(args.root, args.feature, args.source)
    except (ArtifactError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(prompt, encoding="utf-8", newline="\n")
        print(f"wrote {path}")
    else:
        sys.stdout.write(prompt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
