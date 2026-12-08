"""Build an implementation prompt from the pack alone (TODO B-023, minimal).

The prompt intentionally omits the old implementation and its path. An external
agent/model can be handed this text, write an implementation, and the frozen
suite + ambiguity runner then measure whether the pack was unambiguous.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from engine.frozen.suite import slug
from engine.validate import boundary_id, load_yaml


def build_prompt(boundary: dict, pack: dict, corpus_path: str) -> str:
    commands = []
    for face in (boundary.get("faces") or {}).get("upstream") or []:
        commands.extend(face.get("operations") or [])
    observables = []
    for face in (boundary.get("faces") or {}).get("user") or []:
        observables.extend(face.get("observables") or [])
    outcomes = list((boundary.get("outcomes") or {}).keys())
    env = boundary.get("env") or {}
    suite = slug(pack["pack"], pack["version"])

    lines = [
        "# Regenerate an implementation from a behavior pack",
        "",
        "You are an independent implementer. Do **not** read an existing implementation of this",
        "system; work from the boundary, the behaviors, and the corpus below. If the pack is",
        "ambiguous, say so instead of guessing.",
        "",
        "## System",
        "",
        f"- boundary: `{boundary_id(boundary)}`",
        f"- upstream operations: {', '.join(f'`{c}`' for c in commands)}",
        f"- user observables: {', '.join(f'`{o}`' for o in observables)}",
        f"- outcome classes: {', '.join(f'`{o}`' for o in outcomes)}",
        "",
        "## Execution environment",
        "",
        "These boundary inputs are part of the oracle. In particular, the process cwd is the",
        "repository root and `.git` is present wherever the boundary says `git: present`.",
        "",
    ]
    for key, value in env.items():
        lines.append(f"- `{key}`: `{json.dumps(value, ensure_ascii=False)}`")
    lines += [
        "",
        "## Behaviors",
        "",
    ]
    for behavior in pack.get("behaviors") or []:
        lines += [
            f"### {behavior['id']} — {behavior.get('title', '')}",
            "",
            f"- given: {behavior.get('given', '')}",
            f"- when: {behavior.get('when', '')}",
            f"- then: {behavior.get('then', '')}",
            f"- invariants: {', '.join(behavior.get('invariants') or []) or '-'}",
            f"- examples: {', '.join(behavior.get('examples') or [])}",
            "",
        ]
    lines += [
        "## Executable examples",
        "",
        f"The corpus is `{corpus_path}`. Each line is one complete input tuple plus the expected",
        "output. Treat it as the oracle; do not edit it.",
        "",
        "## Deliverable",
        "",
        "Write one standalone Python 3 program with the same command-line surface as the upstream",
        "operations. Then run:",
        "",
        "```bash",
        f"python3 -m engine.frozen run tests/frozen/{suite} --source <your-file>",
        "```",
        "",
        "and report every case that does not match, with the smallest explanation of the pack",
        "ambiguity that caused it.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Emit a regeneration prompt from boundary + pack.")
    parser.add_argument("--boundary", required=True)
    parser.add_argument("--pack", required=True)
    parser.add_argument("--corpus", default="specs/002-specd-seam/corpus.jsonl")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        prompt = build_prompt(load_yaml(args.boundary), load_yaml(args.pack), args.corpus)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.out:
        Path(args.out).write_text(prompt, encoding="utf-8", newline="\n")
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(prompt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
