#!/usr/bin/env python3
"""Build the isolation kit for the pack@2 regeneration run (B-023 rerun).

Each implementer gets its own directory containing only:
  boundary.yaml (sanitized), pack.yaml (examples filtered), corpus.jsonl (20 traces),
  corpus/fixtures, corpus/views, corpus/baselines, engine/ (copy), training-suite/,
  prompt.md.

Never copied: the old implementation, the held-out traces and their expected outputs,
the full corpus file, and any path that points at the repository.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from engine.frozen import load_suite  # noqa: E402
from engine.frozen.generator import generate  # noqa: E402
from engine.frozen.suite import ROOT_MARKER, slug  # noqa: E402
from engine.regenerate.prompt import build_prompt  # noqa: E402

HELD = ("TR-0011", "TR-0016", "TR-0020")
CORPUS = REPO / "specs/002-specd-seam/corpus.jsonl"
BOUNDARY = REPO / "specs/systems/specd.boundary.yaml"
PACK = REPO / "specs/002-specd-seam/behaviors.yaml"


SCRUBS = (
    ("python3 tools/specd.py", "python3 specd.py"),
    ("tools/specd.py", "specd.py"),
    ("legacy/specd/specd.py", "impl.py"),
    ("legacy/specd", "the reference implementation"),
)


def scrub_text(text: str) -> str:
    for old, new in SCRUBS:
        text = text.replace(old, new)
    return text


def scrub_value(value):
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, list):
        return [scrub_value(v) for v in value]
    if isinstance(value, dict):
        return {k: scrub_value(v) for k, v in value.items()}
    return value


def sanitize_boundary(boundary: dict) -> dict:
    doc = scrub_value(copy.deepcopy(boundary))
    doc.pop("source", None)
    for face in (doc.get("faces") or {}).get("upstream") or []:
        face.pop("entry", None)
    env = doc.get("env") or {}
    if "repo_root" in env:
        env["repo_root"] = "the working directory of every trace (the kit root); no .git is present"
    if "cwd" in env:
        env["cwd"] = "kit root, pinned per trace"
    return doc


def filter_pack(pack: dict, training: set[str]) -> dict:
    doc = copy.deepcopy(pack)
    for behavior in doc["behaviors"]:
        # FR links are SDD metadata, not part of the behavior contract the
        # implementer receives; the frozen snapshot strips them too.
        behavior.pop("requirements", None)
        kept = [e for e in behavior.get("examples") or [] if e in training]
        if not kept:
            raise SystemExit(f"behavior {behavior['id']} would lose every example")
        behavior["examples"] = kept
    return doc


def build(target: Path, suite_path: Path | None = None) -> dict:
    if suite_path is not None:
        suite = load_suite(suite_path)
        boundary = sanitize_boundary(suite.boundary)
        pack = suite.pack
        corpus_path = suite.path / "corpus.jsonl"
    else:
        boundary = sanitize_boundary(yaml.safe_load(BOUNDARY.read_text(encoding="utf-8")))
        pack = yaml.safe_load(PACK.read_text(encoding="utf-8"))
        corpus_path = CORPUS
    rows = [json.loads(line) for line in corpus_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    held_rows = [r for r in rows if r["id"] in HELD]
    train_rows = [r for r in rows if r["id"] not in HELD]
    training = {r["id"] for r in train_rows}
    pack = filter_pack(pack, training)

    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    (target / "corpus").mkdir()

    if suite_path is not None and suite.requires:
        # A self-contained suite declares exactly which fixtures the traces
        # need; copy those instead of relying on a hand-maintained corpus/ copy.
        for relative in sorted(suite.requires):
            if relative == ROOT_MARKER:
                continue
            source = suite.path / relative
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
    else:
        for sub in ("fixtures", "views", "baselines"):
            shutil.copytree(REPO / "corpus" / sub, target / "corpus" / sub)
    (target / "corpus/snapshots").mkdir(exist_ok=True)

    (target / "boundary.yaml").write_text(
        yaml.safe_dump(boundary, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    (target / "pack.yaml").write_text(
        yaml.safe_dump(pack, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    corpus_path = target / "corpus.jsonl"
    corpus_path.write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in train_rows),
        encoding="utf-8",
    )

    engine_dst = target / "engine"
    shutil.copytree(REPO / "engine", engine_dst, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(REPO / "requirements.txt", target / "requirements.txt")

    for path in target.rglob("*"):
        if path.is_file() and path.suffix in {".py", ".md"}:
            text = path.read_text(encoding="utf-8")
            scrubbed = scrub_text(text)
            if scrubbed != text:
                path.write_text(scrubbed, encoding="utf-8")

    suite_dir = target / "training-suite"
    generate(boundary, pack, corpus_path, suite_dir, root=target, created_at="2026-12-04T00:00:00+00:00")
    # The seam resolves repo-relative `source=` labels from the nearest `.git`; without one it
    # falls back to the nearest `specs/` dir inside the fixtures and every label drifts.
    subprocess.run(["git", "init", "-q"], cwd=target, check=True)

    prompt = build_prompt(boundary, pack, "corpus.jsonl")
    prompt = prompt.replace(f"tests/frozen/{slug(pack['pack'], pack['version'])}", "training-suite")
    prompt += (
        "\n## Working rules\n\n"
        "- Work only inside this directory. Do not read `../a`, `../b`, or any repository outside it.\n"
        "- The training suite is `training-suite/` (20 cases). `python3 -m engine.frozen run training-suite"
        " --source impl.py --root .` is the self-check; iterate until it is 20/20 or say what blocked you.\n"
        "- Write only `impl.py`. Do not edit `corpus.jsonl`, `training-suite/`, or `pack.yaml`.\n"
        "- Do not try to recover held-out cases; if the pack is silent about a format, implement the most\n"
        "  literal reading of `then` and record the ambiguity in `notes.md`.\n"
    )
    (target / "prompt.md").write_text(prompt, encoding="utf-8")

    leaks = []
    for path in target.rglob("*"):
        if path.is_file() and path.suffix in {".py", ".md", ".json", ".yaml", ".jsonl", ".txt"}:
            text = path.read_text(encoding="utf-8", errors="replace")
            for token in HELD + ("tools/specd.py", "legacy/specd"):
                if token in text:
                    leaks.append(f"{path.relative_to(target)}: {token}")
    return {
        "target": str(target),
        "training": len(train_rows),
        "held": [r["id"] for r in held_rows],
        "suite_cases": len(json.loads((suite_dir / "cases.json").read_text())["cases"]),
        "leaks": leaks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/tmp/bp-regen-v2")
    parser.add_argument(
        "--suite",
        help="build from a frozen suite snapshot (for example tests/frozen/specd.cli@2); "
             "default: the live feature contract",
    )
    args = parser.parse_args(argv)
    out = Path(args.out)
    suite_path = Path(args.suite) if args.suite else None
    for name in ("a", "b"):
        info = build(out / name, suite_path)
        print(json.dumps({"kit": name, **info}, ensure_ascii=False))
        if info["leaks"]:
            return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
