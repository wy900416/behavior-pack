"""Declarative mutation runner (TODO B-057).

A mutation is a named textual change to an implementation. The runner applies
each mutation, runs the frozen suite against the mutant, and reports whether the
suite killed it. Mutation score = killed / total; a survivor is an oracle gap
(or a genuinely equivalent change, which the mutation file must document).

The mutations are data, not code. They target the canonical implementation path
recorded in `runner.yaml`; a different implementation needs its own mutation
file.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml

from engine.compare import ComparatorError
from engine.frozen import Suite, SuiteError, load_suite, run_suite
from engine.runner import RunnerError, is_python_runner
from engine.validate import safe_load_yaml


class MutationError(ValueError):
    pass


@dataclass(frozen=True)
class Mutation:
    id: str
    file: str
    find: str
    replace: str
    count: int = 1
    description: str = ""


@dataclass(frozen=True)
class MutationResult:
    mutation: Mutation
    killed: bool
    failing: tuple[str, ...]
    error: str | None = None


def load_mutations(path: str | Path) -> list[Mutation]:
    try:
        data = safe_load_yaml(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise MutationError(f"{path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise MutationError(f"{path}: invalid YAML ({exc})") from exc
    if not isinstance(data, list) or not data:
        raise MutationError(f"{path}: expected a non-empty list of mutations")
    mutations: list[Mutation] = []
    seen: set[str] = set()
    for index, entry in enumerate(data):
        where = f"{path}[{index}]"
        if not isinstance(entry, dict):
            raise MutationError(f"{where}: expected a mapping")
        missing = [key for key in ("id", "file", "find", "replace") if not isinstance(entry.get(key), str) or not entry.get(key)]
        if missing:
            raise MutationError(f"{where}: missing/invalid {', '.join(missing)}")
        count = entry.get("count", 1)
        if not isinstance(count, int) or isinstance(count, bool) or count < 1:
            raise MutationError(f"{where}: count must be a positive integer")
        if entry["find"] == entry["replace"]:
            raise MutationError(f"{where}: find and replace are identical")
        if entry["id"] in seen:
            raise MutationError(f"{where}: duplicate id {entry['id']!r}")
        seen.add(entry["id"])
        mutations.append(Mutation(
            id=str(entry["id"]),
            file=str(entry["file"]),
            find=str(entry["find"]),
            replace=str(entry["replace"]),
            count=count,
            description=str(entry.get("description", "")),
        ))
    return mutations


def apply_mutation(source: str, mutation: Mutation) -> str:
    occurrences = source.count(mutation.find)
    if occurrences != mutation.count:
        raise MutationError(
            f"{mutation.id}: expected {mutation.count} occurrence(s) of "
            f"{mutation.find!r}, found {occurrences}"
        )
    return source.replace(mutation.find, mutation.replace, mutation.count)


def _purge_python_cache(root: Path, keep: set[Path] | None = None) -> None:
    """Remove Python bytecode caches generated inside the isolated mirror.

    `keep` holds `.pyc`/`.pyo` files copied from the project itself (for
    example a vendored compiled module); those files are preserved even when
    they live inside a `__pycache__` directory.
    """
    preserved = keep or set()
    keep_dirs: set[Path] = set()
    for compiled in preserved:
        keep_dirs.update(compiled.parents)

    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        current = Path(dirpath)
        if current.name == "__pycache__":
            if current in keep_dirs:
                for filename in filenames:
                    candidate = current / filename
                    if candidate not in preserved:
                        try:
                            candidate.unlink()
                        except FileNotFoundError:
                            pass
            else:
                shutil.rmtree(current, ignore_errors=True)
            continue
        for filename in filenames:
            if filename.endswith((".pyc", ".pyo")):
                candidate = current / filename
                if candidate not in preserved:
                    try:
                        candidate.unlink()
                    except FileNotFoundError:
                        pass


def run_mutations(
    source: str | Path,
    suite: Suite,
    mutations: list[Mutation],
    root: str | Path | None = None,
    *,
    project_root: str | Path | None = None,
    interpreter: Sequence[str] | None = None,
    runner_config: dict | None = None,
) -> dict:
    path = Path(source).resolve()
    try:
        if not path.is_file():
            raise MutationError(f"{path}: source file not found")
    except OSError as exc:
        raise MutationError(f"{path}: {exc}") from exc
    project = (
        Path(project_root).resolve()
        if project_root is not None
        else Path(root).resolve()
        if root is not None
        else Path.cwd().resolve()
    )
    if not project.is_dir():
        raise MutationError(f"{project}: project root is not a directory")
    if project == Path(project.anchor):
        raise MutationError("project root must not be a filesystem root")
    try:
        source_rel = path.relative_to(project)
    except ValueError as exc:
        raise MutationError(f"{path}: source is outside project root {project}") from exc

    targets: dict[str, Path] = {}
    for mutation in mutations:
        relative = Path(mutation.file)
        if relative.is_absolute() or ".." in relative.parts:
            raise MutationError(
                f"{mutation.id}: mutation file must stay inside the project root: {mutation.file!r}"
            )
        target = (project / relative).resolve()
        try:
            target.relative_to(project)
        except ValueError as exc:
            raise MutationError(
                f"{mutation.id}: mutation file escapes project root: {mutation.file!r}"
            ) from exc
        if not target.is_file():
            raise MutationError(
                f"{mutation.id}: mutation target file not found: {mutation.file!r}"
            )
        targets[mutation.id] = target

    def ignore(directory: str, names: list[str]) -> set[str]:
        ignored: set[str] = set()
        for name in names:
            if name in {
                ".git", "__pycache__", ".venv", "node_modules",
                ".pytest_cache", ".mypy_cache", ".ruff_cache",
            }:
                ignored.add(name)
        rel = Path(directory).resolve().relative_to(project).as_posix()
        if rel == "tests" and "frozen" in names:
            ignored.add("frozen")
        if rel == "ledger":
            ignored.update(name for name in ("evidence", "acceptance") if name in names)
        return ignored

    results: list[MutationResult] = []
    with tempfile.TemporaryDirectory(prefix="bp-mutants-") as tmp, suite.execution_root(root) as exec_base:
        mirror = Path(tmp) / "tree"
        shutil.copytree(project, mirror, ignore=ignore)
        copied_source = mirror / source_rel
        baseline_bytecode = {
            compiled
            for pattern in ("*.pyc", "*.pyo")
            for compiled in mirror.rglob(pattern)
        }
        # Python mutants should not write .pyc caches into the mirror or the
        # caller's execution root at all. Other runners keep their normal
        # environment; the purge below still cleans any cache they create.
        mutation_env = (
            {"PYTHONDONTWRITEBYTECODE": "1"}
            if is_python_runner(copied_source, interpreter)
            else None
        )
        originals: dict[Path, str] = {}
        for mutation in mutations:
            source_target = targets[mutation.id]
            target_rel = source_target.relative_to(project)
            target = mirror / target_rel
            original = originals.get(source_target)
            if original is None:
                original = source_target.read_text(encoding="utf-8")
                originals[source_target] = original
            mutated = apply_mutation(original, mutation)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(mutated, encoding="utf-8", newline="\n")
                try:
                    run = run_suite(
                        suite,
                        copied_source,
                        root=exec_base,
                        interpreter=interpreter,
                        runner_config=runner_config,
                        env=mutation_env,
                    )
                except RunnerError as exc:
                    results.append(MutationResult(mutation, True, (), str(exc)))
                    continue
                failing = tuple(failure.trace for failure in run.failures)
                results.append(MutationResult(mutation, bool(run.failures), failing))
            finally:
                target.write_text(original, encoding="utf-8", newline="\n")
                _purge_python_cache(mirror, keep=baseline_bytecode)
    killed = sum(1 for result in results if result.killed)
    total = len(results)
    return {
        "source": str(path),
        "suite": suite.suite_id,
        "total": total,
        "killed": killed,
        "survived": total - killed,
        "mutation_score": round(killed / total, 4) if total else 0.0,
        "results": [{
            "id": result.mutation.id,
            "file": result.mutation.file,
            "description": result.mutation.description,
            "killed": result.killed,
            "failing": list(result.failing),
            "error": result.error,
        } for result in results],
    }


def to_markdown(data: dict) -> str:
    lines = [
        "# Mutation report",
        "",
        f"- source: `{data['source']}`",
        f"- suite: `{data['suite']}`",
        f"- killed: {data['killed']}/{data['total']}",
        f"- mutation score: {data['mutation_score']}",
        "",
        "| mutation | killed | failing traces |",
        "|---|---|---|",
    ]
    for result in data["results"]:
        failing = ", ".join(result["failing"]) or ("error: " + result["error"] if result["error"] else "-")
        lines.append(f"| {result['id']} | {'yes' if result['killed'] else 'NO'} | {failing} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run declarative mutations against a frozen suite.")
    parser.add_argument("--source", required=True)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--mutations", required=True)
    parser.add_argument(
        "--project-root",
        default=".",
        help="project root used to resolve mutation file paths (default: .)",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="explicit execution root (default: an isolated root materialized from a self-contained suite)",
    )
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    parser.add_argument("--out")
    parser.add_argument(
        "--interpreter-json",
        help="JSON argv prefix placed before the mutated source",
    )
    parser.add_argument(
        "--runner-config-json",
        help="JSON object configuring protocol/HTTP runner settings",
    )
    args = parser.parse_args(argv)
    try:
        suite = load_suite(args.suite)
        mutations = load_mutations(args.mutations)
        interpreter = None
        if args.interpreter_json is not None:
            interpreter = json.loads(args.interpreter_json)
            if not isinstance(interpreter, list) or not all(
                isinstance(item, str) and item for item in interpreter
            ):
                raise ValueError(
                    "--interpreter-json must be a JSON list of non-empty strings"
                )
        runner_config = None
        if args.runner_config_json is not None:
            runner_config = json.loads(args.runner_config_json)
            if not isinstance(runner_config, dict):
                raise ValueError("--runner-config-json must be a JSON object")
        data = run_mutations(
            args.source,
            suite,
            mutations,
            root=args.root,
            project_root=args.project_root,
            interpreter=interpreter,
            runner_config=runner_config,
        )
    except (MutationError, SuiteError, RunnerError, ComparatorError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    rendered = json.dumps(data, ensure_ascii=False, indent=2) + "\n" if args.format == "json" else to_markdown(data)
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8", newline="\n")
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(rendered)
    return 0 if data["survived"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
