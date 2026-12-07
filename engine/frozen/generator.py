"""Generate a frozen suite from a boundary, pack, and corpus (TODO B-020/B-021).

The generator never reads the implementation. Its only inputs are the declared
boundary, the behavior pack, and the corpus; the suite embeds snapshots of all
three so a later diff can tell "the declaration changed" from "the test changed".
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from engine.corpus import CorpusError, load_corpus
from engine.frozen.suite import (
    FILES,
    GENERATOR,
    SuiteError,
    canonical_json,
    sha256_file,
    slug,
    suite_hash,
)
from engine.validate import boundary_id, load_yaml, validate

# A frozen suite is an oracle, not an implementation record. These top-level
# fields are runner/provenance metadata and must never enter the snapshot.
IMPLEMENTATION_KEYS = ("source", "implementation", "runner")


def sanitize_boundary(boundary: dict) -> dict:
    """Return a copy without implementation paths or runner metadata."""
    import copy

    doc = copy.deepcopy(boundary)
    for key in IMPLEMENTATION_KEYS:
        doc.pop(key, None)
    for face in (doc.get("faces") or {}).get("upstream") or []:
        if isinstance(face, dict):
            face.pop("entry", None)
    return doc


def sanitize_pack(pack: dict) -> dict:
    """Return a snapshot without runner metadata or FR-link bookkeeping.

    `requirements` is SDD metadata. It changes whenever the spec link changes,
    but not the behavior the oracle judges; keeping it would make an otherwise
    identical suite un-reproducible.
    """
    import copy

    doc = copy.deepcopy(pack)
    for key in IMPLEMENTATION_KEYS:
        doc.pop(key, None)
    for behavior in doc.get("behaviors") or []:
        if isinstance(behavior, dict):
            behavior.pop("requirements", None)
    return doc


def generate(
    boundary: dict,
    pack: dict,
    corpus_path: str | Path,
    out_dir: str | Path,
    *,
    root: str | Path = ".",
    created_at: str | None = None,
) -> dict:
    errors = validate(boundary, pack)
    if errors:
        raise SuiteError(errors)

    corpus_path = Path(corpus_path)
    try:
        raw_text = corpus_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SuiteError([f"{corpus_path}: {exc}"]) from exc
    traces = load_corpus(
        corpus_path, boundary=boundary, pack=pack,
        check_paths=True, root=root, text=raw_text,
    )
    raw_rows = [json.loads(line) for line in raw_text.splitlines() if line.strip()]
    by_id = {trace.id: trace for trace in traces}
    if len(raw_rows) != len(traces):
        raise SuiteError([f"{corpus_path}: raw row count does not match the loaded traces"])
    for row in raw_rows:
        if row.get("id") not in by_id:
            raise SuiteError([f"{corpus_path}: raw trace {row.get('id')!r} was not loaded"])

    cases: list[dict] = []
    for behavior in pack["behaviors"]:
        for example in behavior["examples"]:
            trace = by_id.get(example)
            if trace is None:
                raise SuiteError([f"behavior {behavior['id']!r}: example {example!r} is not in the corpus"])
            if trace.behavior != behavior["id"]:
                raise SuiteError([
                    f"behavior {behavior['id']!r}: example {example!r} belongs to {trace.behavior!r}"
                ])
            cases.append({
                "behavior": behavior["id"],
                "trace": example,
                "since": behavior.get("since"),
            })

    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SuiteError([f"{out_dir}: suite already exists; refusing to overwrite"])

    boundary_doc = json.loads(canonical_json(sanitize_boundary(boundary)))
    pack_doc = json.loads(canonical_json(sanitize_pack(pack)))
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "boundary.json").write_text(canonical_json(boundary_doc), encoding="utf-8", newline="\n")
    (out_dir / "pack.json").write_text(canonical_json(pack_doc), encoding="utf-8", newline="\n")
    (out_dir / "cases.json").write_text(canonical_json({"cases": cases}), encoding="utf-8", newline="\n")
    (out_dir / "corpus.jsonl").write_text(
        "\n".join(canonical_json(row) for row in raw_rows) + "\n", encoding="utf-8", newline="\n",
    )

    manifest = {
        "suite": slug(pack["pack"], pack["version"]),
        "pack": f"{pack['pack']}@{pack['version']}",
        "boundary": boundary_id(boundary),
        "generator": GENERATOR,
        "created_at": created_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": {name: sha256_file(out_dir / name) for name in FILES},
    }
    manifest["suite_hash"] = suite_hash(manifest)
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Freeze a suite from boundary + pack + corpus.")
    parser.add_argument("--boundary", required=True)
    parser.add_argument("--pack", required=True)
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--root", default=".", help="repository root for relative corpus paths")
    parser.add_argument("--created-at", help="override created_at (tests)")
    args = parser.parse_args(argv)

    try:
        boundary = load_yaml(args.boundary)
        pack = load_yaml(args.pack)
        manifest = generate(
            boundary, pack, args.corpus, args.out,
            root=args.root, created_at=args.created_at,
        )
    except (SuiteError, CorpusError) as exc:
        for error in getattr(exc, "errors", [str(exc)]):
            print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"froze {manifest['suite']}: {len(json.loads((Path(args.out) / 'cases.json').read_text(encoding='utf-8'))['cases'])} "
          f"case(s), sha256:{manifest['suite_hash']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
