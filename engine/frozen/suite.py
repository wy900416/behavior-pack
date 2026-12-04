"""Frozen-suite model: hashes, loading, and integrity checks (TODO B-020/B-021)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from engine.corpus import CorpusError, Trace, load_corpus

GENERATOR = "engine.frozen.generator@1"
FILES = ("boundary.json", "pack.json", "cases.json", "corpus.jsonl")


class SuiteError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


def _default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"not JSON-serializable: {type(value).__name__}")


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=_default)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def slug(pack_id: str, version) -> str:
    return f"{pack_id.replace('/', '.')}@{version}"


def suite_hash(manifest: dict) -> str:
    body = {
        "suite": manifest["suite"],
        "pack": manifest["pack"],
        "boundary": manifest["boundary"],
        "generator": manifest["generator"],
        "files": manifest["files"],
    }
    return sha256_text(canonical_json(body))


@dataclass(frozen=True)
class Case:
    behavior: str
    trace: str
    since: int | None = None


@dataclass(frozen=True)
class Suite:
    path: Path
    manifest: dict
    boundary: dict
    pack: dict
    cases: tuple[Case, ...]
    traces: tuple[Trace, ...]

    @property
    def suite_id(self) -> str:
        return self.manifest["suite"]

    def trace(self, trace_id: str) -> Trace:
        for trace in self.traces:
            if trace.id == trace_id:
                return trace
        raise SuiteError([f"trace {trace_id!r} is not in the suite corpus"])

    @property
    def behavior_ids(self) -> set[str]:
        return {case.behavior for case in self.cases}


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SuiteError([f"{path}: {exc}"]) from exc
    except json.JSONDecodeError as exc:
        raise SuiteError([f"{path}: invalid JSON ({exc.msg})"]) from exc
    if not isinstance(value, dict):
        raise SuiteError([f"{path}: expected an object"])
    return value


def load_suite(path: str | Path) -> Suite:
    root = Path(path)
    errors: list[str] = []
    try:
        manifest = _read_json(root / "manifest.json")
    except SuiteError as exc:
        raise SuiteError(exc.errors) from exc

    for key in ("suite", "pack", "boundary", "generator", "created_at", "files", "suite_hash"):
        if key not in manifest:
            errors.append(f"{root}/manifest.json: missing `{key}`")
    if errors:
        raise SuiteError(errors)

    files = manifest["files"]
    if not isinstance(files, dict) or set(files) != set(FILES):
        errors.append(f"{root}/manifest.json: files must list exactly {list(FILES)}")
        raise SuiteError(errors)

    for name in FILES:
        file_path = root / name
        if not file_path.is_file():
            errors.append(f"{root}: missing {name}")
        elif sha256_file(file_path) != files[name]:
            errors.append(f"{root}/{name}: sha256 does not match the manifest")
    if errors:
        raise SuiteError(errors)

    actual = suite_hash(manifest)
    if actual != manifest["suite_hash"]:
        errors.append(f"{root}: suite_hash mismatch (manifest {manifest['suite_hash']}, actual {actual})")
        raise SuiteError(errors)

    boundary = _read_json(root / "boundary.json")
    pack = _read_json(root / "pack.json")
    cases_doc = _read_json(root / "cases.json")
    case_rows = cases_doc.get("cases")
    if not isinstance(case_rows, list) or not case_rows:
        raise SuiteError([f"{root}/cases.json: cases must be a non-empty list"])
    try:
        corpus_text = (root / "corpus.jsonl").read_text(encoding="utf-8")
    except OSError as exc:
        raise SuiteError([f"{root}/corpus.jsonl: {exc}"]) from exc
    try:
        traces = load_corpus(
            f"{root}/corpus.jsonl", boundary=boundary, pack=pack,
            text=corpus_text, check_paths=False,
        )
    except CorpusError as exc:
        raise SuiteError([f"{root}/corpus.jsonl: {e}" for e in exc.errors]) from exc

    behaviors = {behavior["id"]: behavior for behavior in pack.get("behaviors") or []}
    by_id = {trace.id: trace for trace in traces}
    cases: list[Case] = []
    seen: set[str] = set()
    for index, row in enumerate(case_rows):
        where = f"{root}/cases.json[{index}]"
        if not isinstance(row, dict) or not row.get("behavior") or not row.get("trace"):
            errors.append(f"{where}: need behavior and trace")
            continue
        behavior = behaviors.get(row["behavior"])
        if behavior is None:
            errors.append(f"{where}: unknown behavior {row['behavior']!r}")
            continue
        trace = by_id.get(row["trace"])
        if trace is None:
            errors.append(f"{where}: trace {row['trace']!r} is not in the corpus")
            continue
        if trace.behavior != row["behavior"]:
            errors.append(f"{where}: trace {row['trace']!r} belongs to {trace.behavior!r}")
            continue
        if row.get("since") != behavior.get("since"):
            errors.append(f"{where}: since {row.get('since')!r} does not match behavior.since {behavior.get('since')!r}")
        if row["trace"] in seen:
            errors.append(f"{where}: duplicate trace {row['trace']!r}")
        seen.add(row["trace"])
        cases.append(Case(row["behavior"], row["trace"], row.get("since")))

    covered = {case.behavior for case in cases}
    for behavior in behaviors:
        if behavior not in covered:
            errors.append(f"{root}: behavior {behavior!r} has no case")

    if errors:
        raise SuiteError(errors)
    return Suite(root, manifest, boundary, pack, tuple(cases), tuple(traces))
