"""Protect the oracle and trusted acceptance records in CI (TODO B-074).

This is the semantic half of the protection; host configuration (protected
branches, required checks, required CODEOWNERS review, environment approvals)
is the authority half. The command is deliberately honest about the boundary:

* it can compare the base and candidate Git objects;
* it can run the existing suite-change audit against accepted change scopes
  that already exist on the base branch;
* it can reject candidate edits to acceptance/exception records and widened
  known deviations;
* it cannot itself authenticate a GitHub reviewer. Protected-path changes are
  reported as `requires_review` for the host to enforce.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

import yaml

from engine.classify import Change, ChangeError, change_from_dict
from engine.frozen.audit import audit_suite_change
from engine.frozen.suite import SuiteError, load_suite
from engine.validate import safe_load_yaml
from sdd.model import (
    FEATURE_DIR_RE,
    ArtifactError,
    declared_requirements,
    parse_requirement_evidence,
    parse_unverified_reason,
    split_front_matter,
)


@dataclass
class ProtectionReport:
    base: str
    head: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    requires_review: list[dict] = field(default_factory=list)
    suites: list[dict] = field(default_factory=list)
    known_deviations: list[dict] = field(default_factory=list)
    accepted_change_sources: list[str] = field(default_factory=list)

    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {
            "base": self.base,
            "head": self.head,
            "ok": self.ok(),
            "errors": self.errors,
            "warnings": self.warnings,
            "requires_review": self.requires_review,
            "suites": self.suites,
            "known_deviations": self.known_deviations,
            "accepted_change_sources": self.accepted_change_sources,
        }


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        check=False,
    )


def _verify_ref(root: Path, ref: str) -> str:
    proc = _git(root, "rev-parse", "--verify", ref)
    if proc.returncode != 0:
        raise ValueError(f"unknown git revision {ref!r}")
    return proc.stdout.decode("utf-8").strip()


def _changed_paths(root: Path, base: str, head: str) -> list[tuple[str, str]]:
    proc = _git(root, "diff", "--name-status", "-z", base, head)
    if proc.returncode != 0:
        raise ValueError(proc.stderr.decode("utf-8", "replace").strip())
    tokens = [item for item in proc.stdout.split(b"\0") if item]
    changed: list[tuple[str, str]] = []
    index = 0
    while index < len(tokens):
        status = tokens[index].decode("utf-8", "replace")
        index += 1
        if index >= len(tokens):
            break
        if status[:1] in {"R", "C"} and index < len(tokens):
            path = tokens[index + 1].decode("utf-8", "replace") if index + 1 < len(tokens) else tokens[index].decode("utf-8", "replace")
            index += 2
        else:
            path = tokens[index].decode("utf-8", "replace")
            index += 1
        changed.append((status, path))
    return changed


def _file_at_ref(root: Path, ref: str, path: str) -> bytes | None:
    proc = _git(root, "show", f"{ref}:{path}")
    if proc.returncode != 0:
        return None
    return proc.stdout


def _paths_at_ref(root: Path, ref: str, prefix: str) -> list[str]:
    proc = _git(root, "ls-tree", "-r", "--name-only", "-z", ref, "--", prefix)
    if proc.returncode != 0:
        return []
    return [
        item.decode("utf-8", "replace")
        for item in proc.stdout.split(b"\0")
        if item
    ]


def _materialize_tree(root: Path, ref: str, prefix: str, destination: Path) -> bool:
    proc = _git(root, "archive", "--format=tar", ref, "--", prefix)
    if proc.returncode != 0 or not proc.stdout:
        return False
    prefix_path = PurePosixPath(prefix.rstrip("/"))
    dest_resolved = destination.resolve()
    extracted = False
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            member_path = PurePosixPath(member.name)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise ValueError(f"unsafe archive member path: {member.name!r}")
            try:
                relative = member_path.relative_to(prefix_path)
            except ValueError:
                continue
            target = (destination / Path(*relative.parts)).resolve()
            try:
                target.relative_to(dest_resolved)
            except ValueError as exc:
                raise ValueError(f"archive member escapes destination: {member.name!r}") from exc
            handle = archive.extractfile(member)
            if handle is None:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(handle.read())
            extracted = True
    return extracted


def _suite_dirs_from_paths(paths: list[str]) -> set[str]:
    suites: set[str] = set()
    for path in paths:
        parts = Path(path).parts
        if len(parts) >= 4 and parts[0] == "tests" and parts[1] == "frozen":
            suites.add("/".join(parts[:3]))
    return suites


def _all_suite_dirs(root: Path, ref: str) -> set[str]:
    paths = _paths_at_ref(root, ref, "tests/frozen")
    return _suite_dirs_from_paths(paths)


def _suite_pack_from_ref(root: Path, ref: str, suite_dir: str) -> str | None:
    raw = _file_at_ref(root, ref, f"{suite_dir}/manifest.json")
    if raw is None:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return str(data.get("pack") or "")


def _pack_id(pack_ref: str) -> str:
    pack, separator, _ = pack_ref.rpartition("@")
    return pack if separator else ""


def _suite_sort_key(suite_id: str) -> tuple:
    _, separator, version = suite_id.rpartition("@")
    if not separator:
        return (0, suite_id)
    try:
        return (1, int(version), suite_id)
    except ValueError:
        return (0, version, suite_id)


def _accepted_changes_on_ref(root: Path, ref: str) -> tuple[list[Change], list[str], list[str]]:
    changes: list[Change] = []
    sources: list[str] = []
    warnings: list[str] = []
    for path in _paths_at_ref(root, ref, "changes"):
        if not path.endswith((".yaml", ".yml")):
            continue
        raw = _file_at_ref(root, ref, path)
        if raw is None:
            continue
        try:
            data = safe_load_yaml(raw.decode("utf-8"))
            change = change_from_dict(data)
        except (UnicodeDecodeError, yaml.YAMLError, ChangeError) as exc:
            warnings.append(f"{path}: ignoring invalid change scope on base ({exc})")
            continue
        if change.status == "accepted":
            changes.append(change)
            sources.append(path)
    return changes, sources, warnings


def _authorized_by_base_change(
    behaviors: set[str] | frozenset[str],
    accepted: list[Change],
) -> Change | None:
    for change in accepted:
        if behaviors and set(behaviors) <= set(change.behaviors):
            return change
    return None


def _audit_new_suite(
    root: Path,
    base: str,
    head: str,
    suite_dir: str,
    base_suites: set[str],
    accepted: list[Change],
) -> tuple[list[str], dict]:
    errors: list[str] = []
    detail = {"path": suite_dir, "action": "add", "audit": "blocked"}
    head_manifest = _file_at_ref(root, head, f"{suite_dir}/manifest.json")
    if head_manifest is None:
        return [f"{suite_dir}: new suite has no manifest"], detail
    try:
        head_manifest_doc = json.loads(head_manifest.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"{suite_dir}: invalid candidate manifest ({exc})"], detail
    new_pack = str(head_manifest_doc.get("pack") or "")
    same_pack = [
        candidate for candidate in sorted(base_suites, key=_suite_sort_key)
        if _pack_id(_suite_pack_from_ref(root, base, candidate) or "") == _pack_id(new_pack)
    ]
    if not same_pack:
        matching = [change for change in accepted if change.pack == new_pack]
        if not matching:
            return [
                f"{suite_dir}: new suite requires an accepted change scope for "
                f"{new_pack!r} already present on the base branch"
            ], detail
        detail["audit"] = "new-pack"
        detail["change"] = matching[0].change
        detail["previous"] = None
        return [], detail
    previous = same_pack[-1]
    detail["previous"] = previous
    matching = [change for change in accepted if change.pack == new_pack]
    if not matching:
        return [
            f"{suite_dir}: new suite requires an accepted change scope for {new_pack!r} "
            "already present on the base branch"
        ], detail

    with tempfile.TemporaryDirectory(prefix="bp-protect-") as tmp:
        old_dir = Path(tmp) / "old"
        new_dir = Path(tmp) / "new"
        _materialize_tree(root, base, previous, old_dir)
        _materialize_tree(root, head, suite_dir, new_dir)
        candidates: list[tuple[int, Change, list[str]]] = []
        for change in matching:
            try:
                result = audit_suite_change(old_dir, new_dir, change)
                problems = list(result.errors)
            except SuiteError as exc:
                problems = list(exc.errors)
            candidates.append((len(problems), change, problems))
        candidates.sort(key=lambda item: (item[0], item[1].change))
        _, chosen, problems = candidates[0]
        detail["change"] = chosen.change
        if problems:
            errors.extend(problems)
        else:
            detail["audit"] = "clean"
    return errors, detail


def _audit_changed_suite(
    root: Path,
    base: str,
    head: str,
    suite_dir: str,
    accepted: list[Change],
) -> tuple[list[str], dict]:
    errors: list[str] = []
    detail = {"path": suite_dir, "action": "change", "audit": "blocked"}
    pack = _suite_pack_from_ref(root, head, suite_dir) or ""
    matching = [change for change in accepted if change.pack == pack]
    with tempfile.TemporaryDirectory(prefix="bp-protect-") as tmp:
        old_dir = Path(tmp) / "old"
        new_dir = Path(tmp) / "new"
        if not _materialize_tree(root, base, suite_dir, old_dir):
            errors.append(f"{suite_dir}: cannot materialize base suite")
            return errors, detail
        if not _materialize_tree(root, head, suite_dir, new_dir):
            errors.append(f"{suite_dir}: cannot materialize candidate suite")
            return errors, detail
        if not matching:
            try:
                result = audit_suite_change(old_dir, new_dir, None)
                problems = list(result.errors)
            except SuiteError as exc:
                problems = list(exc.errors)
            detail["audit"] = "clean" if not problems else "blocked"
            errors.extend(problems)
            errors.append(
                f"{suite_dir}: frozen suites are immutable; add a new suite version "
                "instead of modifying a checked-in suite"
            )
            detail["audit"] = "immutable"
            return errors, detail
        candidates: list[tuple[int, Change, list[str]]] = []
        for change in matching:
            try:
                result = audit_suite_change(old_dir, new_dir, change)
                problems = list(result.errors)
            except SuiteError as exc:
                problems = list(exc.errors)
            candidates.append((len(problems), change, problems))
        candidates.sort(key=lambda item: (item[0], item[1].change))
        _, chosen, problems = candidates[0]
        detail["change"] = chosen.change
        if problems:
            errors.extend(problems)
        else:
            detail["audit"] = "clean"
        errors.append(
            f"{suite_dir}: frozen suites are immutable; add a new suite version "
            "instead of modifying a checked-in suite"
        )
        detail["audit"] = "immutable"
    return errors, detail


def _load_raw_deviations(root: Path, ref: str) -> dict[str, dict]:
    raw = _file_at_ref(root, ref, "ledger/known-deviations.yaml")
    if raw is None:
        return {}
    try:
        rows = safe_load_yaml(raw.decode("utf-8")) or []
    except (UnicodeDecodeError, yaml.YAMLError):
        return {}
    return {
        str(row.get("id")): row
        for row in rows
        if isinstance(row, dict) and row.get("id")
    }


def _as_date(value) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _widening_reasons(old: dict, new: dict) -> list[str]:
    reasons: list[str] = []
    old_behaviors = set(old.get("behaviors") or [])
    new_behaviors = set(new.get("behaviors") or [])
    if new_behaviors - old_behaviors:
        reasons.append(
            "adds behaviors " + ", ".join(sorted(new_behaviors - old_behaviors))
        )
    old_traces = set(old.get("traces") or [])
    new_traces = set(new.get("traces") or [])
    if old_traces and (not new_traces or old_traces - new_traces):
        reasons.append("removes trace narrowing")
    if old.get("match") is not None and new.get("match") != old.get("match"):
        if new.get("match") is None:
            reasons.append("removes the symptom match")
        else:
            reasons.append("loosens or changes the symptom match")
    old_review = _as_date(old.get("review_by"))
    new_review = _as_date(new.get("review_by"))
    if old_review and new_review and new_review > old_review:
        reasons.append(f"extends review_by from {old_review} to {new_review}")
    if old.get("status") == "closed" and new.get("status", "open") == "open":
        reasons.append("reopens a closed deviation")
    return reasons


def _load_corpus_ids_at_ref(root: Path, ref: str, feature_dir: str) -> set[str]:
    raw = _file_at_ref(root, ref, f"{feature_dir}/corpus.jsonl")
    if raw is None:
        return set()
    ids: set[str] = set()
    for line in raw.decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and row.get("id"):
            ids.add(str(row["id"]))
    return ids


def _feature_pack_ref_at_ref(root: Path, ref: str, feature_dir: str) -> str:
    beh_raw = _file_at_ref(root, ref, f"{feature_dir}/behaviors.yaml")
    if beh_raw is None:
        return ""
    try:
        pack = safe_load_yaml(beh_raw.decode("utf-8", "replace")) or {}
    except yaml.YAMLError:
        return ""
    if not isinstance(pack, dict):
        return ""
    pack_id = str(pack.get("pack") or "").strip()
    version = pack.get("version")
    if not pack_id or version is None:
        return ""
    return f"{pack_id}@{version}"


def _authorized_unverified_change(
    feature_name: str,
    base_pack_ref: str,
    requirement_id: str,
    accepted: list[Change],
    *,
    today: date | None = None,
) -> Change | None:
    current_day = today or date.today()
    for change in accepted:
        if requirement_id not in change.unverified_requirements:
            continue
        if change.expires_at is None or change.expires_at < current_day:
            continue
        if change.feature:
            if change.feature != feature_name:
                continue
        if not base_pack_ref or change.pack != base_pack_ref:
            continue
        return change
    return None


def _feature_requirement_states_at_ref(
    root: Path,
    ref: str,
    feature_dir: str,
) -> tuple[set[str], set[str]]:
    """Return (tr_verified_must_frs, explicitly_unverified_must_frs) at `ref`."""
    spec_raw = _file_at_ref(root, ref, f"{feature_dir}/spec.md")
    val_raw = _file_at_ref(root, ref, f"{feature_dir}/validation.md")
    if spec_raw is None or val_raw is None:
        return set(), set()
    try:
        _, spec_body = split_front_matter(spec_raw.decode("utf-8", "replace"))
        _, val_body = split_front_matter(val_raw.decode("utf-8", "replace"))
    except ArtifactError:
        return set(), set()
    must_frs = {
        row["id"]
        for row in declared_requirements(spec_body)
        if row["priority"].casefold() == "must"
    }
    unverified_frs = {
        row["requirement"]
        for row in parse_requirement_evidence(val_body)
        if row["requirement"] in must_frs and parse_unverified_reason(row["evidence"])
    }
    beh_raw = _file_at_ref(root, ref, f"{feature_dir}/behaviors.yaml")
    if beh_raw is None:
        return set(), unverified_frs
    try:
        pack = safe_load_yaml(beh_raw.decode("utf-8", "replace")) or {}
    except yaml.YAMLError:
        return set(), unverified_frs
    if not isinstance(pack, dict):
        return set(), unverified_frs
    corpus_ids = _load_corpus_ids_at_ref(root, ref, feature_dir)
    if not corpus_ids:
        return set(), unverified_frs
    verified_frs: set[str] = set()
    for behavior in pack.get("behaviors") or []:
        if not isinstance(behavior, dict):
            continue
        examples = [str(item) for item in (behavior.get("examples") or [])]
        if not any(trace_id in corpus_ids for trace_id in examples):
            continue
        reqs = behavior.get("requirements")
        if isinstance(reqs, str):
            reqs = [reqs]
        if not isinstance(reqs, list):
            continue
        for rid in reqs:
            rid = str(rid).strip()
            if rid in must_frs and rid not in unverified_frs:
                verified_frs.add(rid)
    return verified_frs, unverified_frs


def report(root: str | Path, base: str, head: str) -> ProtectionReport:
    root = Path(root).resolve()
    base_sha = _verify_ref(root, base)
    head_sha = _verify_ref(root, head)
    result = ProtectionReport(base=base_sha, head=head_sha)
    changed = _changed_paths(root, base_sha, head_sha)
    changed_paths = [path for _, path in changed]
    changed_set = set(changed_paths)

    accepted, accepted_sources, change_warnings = _accepted_changes_on_ref(root, base_sha)
    result.accepted_change_sources = accepted_sources
    result.warnings.extend(change_warnings)

    # Candidate edits to trusted approval records never authorize the candidate.
    for path in changed_paths:
        if path.startswith("ledger/acceptance/"):
            result.errors.append(
                f"{path}: acceptance records are trusted data and cannot be edited "
                "by an implementation candidate"
            )
    if "ledger/exceptions.yaml" in changed_set:
        result.errors.append(
            "ledger/exceptions.yaml: exception grants are approval records; merge "
            "them separately before the implementation candidate"
        )

    base_change_paths = set(_paths_at_ref(root, base_sha, "changes"))
    for path in sorted(base_change_paths & changed_set):
        raw_base = _file_at_ref(root, base_sha, path) or b""
        raw_head = _file_at_ref(root, head_sha, path) or b""
        if raw_base != raw_head:
            result.errors.append(
                f"{path}: accepted change scope changed or deleted in candidate; "
                "authorization must come from the base branch"
            )
    for path in sorted(changed_paths):
        if not path.startswith("changes/") or path in base_change_paths:
            continue
        if not path.endswith((".yaml", ".yml")):
            continue
        raw = _file_at_ref(root, head_sha, path)
        if raw is None:
            continue
        try:
            data = safe_load_yaml(raw.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError):
            continue
        if isinstance(data, dict) and str(data.get("status") or "") == "accepted":
            result.errors.append(
                f"{path}: a candidate cannot accept its own change scope; "
                "accepted scopes must already be on the base branch"
            )

    base_suites = _all_suite_dirs(root, base_sha)
    head_suites = _all_suite_dirs(root, head_sha)
    touched_suites = _suite_dirs_from_paths(changed_paths)
    for suite_dir in sorted(touched_suites):
        if suite_dir not in head_suites:
            result.errors.append(f"{suite_dir}: frozen suite cannot be deleted")
            result.suites.append({"path": suite_dir, "action": "delete", "audit": "blocked"})
            continue
        if suite_dir not in base_suites:
            errors, detail = _audit_new_suite(
                root, base_sha, head_sha, suite_dir, base_suites, accepted,
            )
        else:
            errors, detail = _audit_changed_suite(
                root, base_sha, head_sha, suite_dir, accepted,
            )
        result.errors.extend(f"{suite_dir}: {error}" for error in errors)
        result.suites.append(detail)

    base_deviations = _load_raw_deviations(root, base_sha)
    head_deviations = _load_raw_deviations(root, head_sha)
    for kd_id, new in sorted(head_deviations.items()):
        old = base_deviations.get(kd_id)
        if old is None:
            reasons = ["new known-deviation entry"]
        else:
            reasons = _widening_reasons(old, new)
        if not reasons:
            continue
        behaviors = set(new.get("behaviors") or [])
        detail = {
            "id": kd_id,
            "widening": reasons,
            "authorized_by": None,
        }
        result.known_deviations.append(detail)
        result.errors.append(
            f"known deviation {kd_id} widens the oracle ({'; '.join(reasons)}); "
            "known deviations are protected approval records and must be approved "
            "on the base branch before an implementation candidate"
        )

    # Ratchet: a `must` FR that was TR-verified on the base branch cannot be
    # silently downgraded to `unverified` in the candidate unless an accepted
    # change scope already on the base branch authorizes it.
    touched_features: set[str] = set()
    for path in changed_paths:
        parts = Path(path).parts
        if (
            len(parts) == 3
            and parts[0] == "specs"
            and FEATURE_DIR_RE.match(parts[1])
            and parts[2] in {"spec.md", "validation.md", "behaviors.yaml", "corpus.jsonl"}
        ):
            touched_features.add(f"specs/{parts[1]}")
    for feature_dir in sorted(touched_features):
        base_verified, _ = _feature_requirement_states_at_ref(root, base_sha, feature_dir)
        if not base_verified:
            continue
        feature_name = Path(feature_dir).name
        base_pack_ref = _feature_pack_ref_at_ref(root, base_sha, feature_dir)
        _, head_unverified = _feature_requirement_states_at_ref(root, head_sha, feature_dir)
        for rid in sorted(base_verified & head_unverified):
            auth = _authorized_unverified_change(
                feature_name, base_pack_ref, rid, accepted,
            )
            if auth is not None:
                result.warnings.append(
                    f"{feature_dir}: {rid} downgraded from TR-verified to unverified "
                    f"(authorized by {auth.change}, expires {auth.expires_at})"
                )
            else:
                result.errors.append(
                    f"{feature_dir}: {rid} downgraded from TR-verified on base to unverified "
                    f"on candidate; add an accepted, unexpired base-branch change scope for "
                    f"{base_pack_ref or '<pack@version>'} listing `{rid}` under "
                    "`unverified_requirements` with `reason`, `owner`, and `expires_at`"
                )

    reviewed_paths: list[tuple[str, str]] = []
    patterns = (
        ("specs/*/behaviors.yaml", "contract-owner"),
        ("specs/*/corpus.jsonl", "contract-owner"),
        ("specs/*/runner.yaml", "contract-owner"),
        ("specs/systems/*.boundary.yaml", "boundary-owner"),
        ("tests/frozen/", "oracle-owner"),
        ("changes/", "acceptance-owner"),
        ("ledger/known-deviations.yaml", "acceptance-owner"),
        ("ledger/exceptions.yaml", "acceptance-owner"),
        ("ledger/acceptance/", "acceptance-owner"),
        ("engine/", "gate-owner"),
        ("sdd/", "gate-owner"),
        ("cli/", "gate-owner"),
        (".github/workflows/", "ci-owner"),
        (".github/CODEOWNERS", "ci-owner"),
    )
    for path in changed_paths:
        for pattern, role in patterns:
            if pattern.endswith("/") and path.startswith(pattern):
                reviewed_paths.append((path, role))
                break
            if "*" in pattern and re.fullmatch(
                re.escape(pattern).replace(r"\*", r"[^/]+"), path
            ):
                reviewed_paths.append((path, role))
                break
            if path == pattern:
                reviewed_paths.append((path, role))
                break
    seen_review: set[tuple[str, str]] = set()
    for path, role in reviewed_paths:
        if (path, role) in seen_review:
            continue
        seen_review.add((path, role))
        result.requires_review.append({
            "path": path,
            "required_role": role,
            "enforced_by": "host branch protection + CODEOWNERS review",
        })
    return result


_PROTECTED_PREFIXES = (
    "specs/",
    "tests/frozen/",
    "changes/",
    "ledger/",
    "corpus/",
    ".github/",
    "AGENTS.md",
)
_CHG_PATH_RE = re.compile(r"^changes/CHG-[A-Za-z0-9._-]+\.ya?ml$")


def _is_ancestor(root: Path, ancestor: str, descendant: str) -> bool:
    return _git(root, "merge-base", "--is-ancestor", ancestor, descendant).returncode == 0


def _is_protected_path(path: str) -> bool:
    norm = path.replace("\\", "/")
    for prefix in _PROTECTED_PREFIXES:
        if prefix.endswith("/"):
            if norm.startswith(prefix):
                return True
        elif norm == prefix:
            return True
    return False


def report_three_stage(
    root: str | Path,
    *,
    pre_approval: str,
    approval: str,
    contract: str,
    candidate: str | None = None,
) -> ProtectionReport:
    """Three-stage lineage audit:

    1. `pre_approval -> approval`: ONLY `changes/CHG-*.yaml` may be added or
       modified (plus `ledger/known-deviations.yaml` ONLY when an added/modified
       `CHG` on `approval` explicitly sets `allow_known_deviations: true` or a
       non-empty `known_deviations` list).
    2. `approval -> contract`: full `bp protect` audit against accepted change
       scopes already on `approval`.
    3. `contract -> candidate` (optional): zero diff on protected paths.
    """
    repo = Path(root).resolve()
    pre_sha = _verify_ref(repo, pre_approval)
    app_sha = _verify_ref(repo, approval)
    con_sha = _verify_ref(repo, contract)
    cand_sha = _verify_ref(repo, candidate) if candidate else con_sha

    combined = ProtectionReport(base=pre_sha, head=cand_sha)

    # Verify ancestry chain.
    if not _is_ancestor(repo, pre_sha, app_sha):
        combined.errors.append(
            f"approval commit {app_sha[:12]} does not descend from pre-approval commit {pre_sha[:12]}"
        )
        return combined
    if not _is_ancestor(repo, app_sha, con_sha):
        combined.errors.append(
            f"contract commit {con_sha[:12]} does not descend from approval commit {app_sha[:12]}"
        )
        return combined
    if candidate and not _is_ancestor(repo, con_sha, cand_sha):
        combined.errors.append(
            f"candidate commit {cand_sha[:12]} does not descend from contract commit {con_sha[:12]}"
        )
        return combined

    # Segment 1: pre_approval -> approval
    seg1_changed = _changed_paths(repo, pre_sha, app_sha)
    seg1_paths = [p for _, p in seg1_changed]
    allow_kd = False
    for path in seg1_paths:
        if _CHG_PATH_RE.match(path):
            raw = _file_at_ref(repo, app_sha, path)
            if raw is not None:
                try:
                    data = safe_load_yaml(raw.decode("utf-8"))
                except (UnicodeDecodeError, yaml.YAMLError):
                    data = None
                if isinstance(data, dict):
                    kd_list = data.get("known_deviations")
                    if data.get("allow_known_deviations") is True or (
                        isinstance(kd_list, list) and len(kd_list) > 0
                    ):
                        allow_kd = True
    for status, path in seg1_changed:
        if _CHG_PATH_RE.match(path):
            continue
        if path == "ledger/known-deviations.yaml" and allow_kd:
            continue
        combined.errors.append(
            f"approval segment ({pre_sha[:12]}..{app_sha[:12]}): forbidden {status} change to {path}; "
            "approval commit may only modify changes/CHG-*.yaml "
            "(or ledger/known-deviations.yaml when authorized by the CHG)"
        )

    # Segment 2: approval -> contract
    seg2 = report(repo, app_sha, con_sha)
    combined.errors.extend(seg2.errors)
    combined.warnings.extend(seg2.warnings)
    combined.requires_review.extend(seg2.requires_review)
    combined.suites.extend(seg2.suites)
    combined.known_deviations.extend(seg2.known_deviations)
    combined.accepted_change_sources.extend(seg2.accepted_change_sources)

    # Segment 3: contract -> candidate
    if candidate and cand_sha != con_sha:
        seg3_changed = _changed_paths(repo, con_sha, cand_sha)
        for status, path in seg3_changed:
            if _is_protected_path(path):
                combined.errors.append(
                    f"candidate segment ({con_sha[:12]}..{cand_sha[:12]}): forbidden {status} "
                    f"change to protected path {path}"
                )

    return combined


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Protect the oracle, change scopes, and acceptance records in CI."
    )
    parser.add_argument("--pre-approval", help="pre-approval base git ref for three-stage lineage check")
    parser.add_argument("--approval", help="approval commit git ref (Commit 1) for three-stage lineage check")
    parser.add_argument("--base", help="trusted base (or contract) git ref")
    parser.add_argument("--head", default="HEAD", help="candidate git ref (default: HEAD)")
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    args = parser.parse_args(argv)
    try:
        if args.pre_approval:
            if not args.approval:
                raise ValueError("--pre-approval requires --approval <approval_commit>")
            if args.base:
                result = report_three_stage(
                    args.root,
                    pre_approval=args.pre_approval,
                    approval=args.approval,
                    contract=args.base,
                    candidate=args.head,
                )
            else:
                result = report_three_stage(
                    args.root,
                    pre_approval=args.pre_approval,
                    approval=args.approval,
                    contract=args.head,
                    candidate=None,
                )
        else:
            if not args.base:
                raise ValueError("--base is required")
            result = report(args.root, args.base, args.head)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"protect {result.base[:12]}..{result.head[:12]}")
        for item in result.requires_review:
            print(
                f"REVIEW {item['path']} ({item['required_role']}; "
                f"{item['enforced_by']})"
            )
        for suite in result.suites:
            print(f"SUITE {suite['path']}: {suite.get('audit')}")
        for item in result.known_deviations:
            print(f"KD {item['id']}: {'; '.join(item['widening'])}")
        for warning in result.warnings:
            print(f"warning: {warning}")
        for error in result.errors:
            print(f"error: {error}", file=sys.stderr)
        print(
            f"{len(result.errors)} error(s), {len(result.warnings)} warning(s), "
            f"{len(result.requires_review)} protected path(s) requiring host review"
        )
    return 1 if result.errors else 0


if __name__ == "__main__":
    sys.exit(main())
