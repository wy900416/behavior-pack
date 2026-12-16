"""Read-only audit for GitHub host protection (TODO B-075).

Repository files can define CI checks and CODEOWNERS, but GitHub owns the
authority controls: branch protection/rulesets, mandatory code-owner review,
required status checks, Actions workflow permissions, and protected release
environments. This module audits those settings without mutating them.

Live mode uses the GitHub REST API with a token in `GITHUB_TOKEN` or
`GH_TOKEN`. Offline mode accepts a normalized JSON snapshot for tests and
review. The step-by-step setup runbook is `docs/GITHUB_PROTECTION.md`.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

API_VERSION = "2022-11-28"
DEFAULT_BRANCH = "master"
DEFAULT_ENVIRONMENT = "release"
DEFAULT_REQUIRED_CHECKS = (
    "ubuntu-latest / Python 3.10",
    "ubuntu-latest / Python 3.13",
    "windows-latest / Python 3.10",
    "windows-latest / Python 3.13",
    "macos-latest / Python 3.10",
    "macos-latest / Python 3.13",
)
CRITICAL_CODEOWNER_PATTERNS = (
    "/changes/",
    "/ledger/known-deviations.yaml",
    "/ledger/exceptions.yaml",
    "/ledger/acceptance/",
    "/specs/systems/*.boundary.yaml",
    "/specs/*/behaviors.yaml",
    "/specs/*/corpus.jsonl",
    "/specs/*/runner.yaml",
    "/tests/frozen/",
    "/engine/",
    "/sdd/",
    "/cli/",
    "/.github/workflows/",
    "/.github/CODEOWNERS",
)


class HostProtectionError(ValueError):
    """The host state cannot be read or normalized."""


@dataclass
class HostAudit:
    ok: bool
    repo: str | None
    branch: str
    required_checks: list[str]
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    controls: dict = field(default_factory=dict)
    source: str = "state"

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "source": self.source,
            "repo": self.repo,
            "branch": self.branch,
            "required_checks": self.required_checks,
            "errors": self.errors,
            "warnings": self.warnings,
            "controls": self.controls,
            "note": (
                "read-only audit; settings must be changed in GitHub by an "
                "authorized repository administrator"
            ),
        }


def _matrix_values(matrix: dict) -> list[dict[str, Any]]:
    keys = [
        key for key, value in matrix.items()
        if key not in {"include", "exclude"} and isinstance(value, list)
    ]
    if not keys:
        return []
    return [
        dict(zip(keys, combination))
        for combination in itertools.product(*(matrix[key] for key in keys))
    ]


def required_checks_from_workflow(
    root: str | Path,
    workflow: str = ".github/workflows/checks.yml",
) -> list[str]:
    """Derive GitHub check names from the workflow matrix.

    GitHub matches required status checks by the job `name` after matrix
    expansion. Keeping this derived from the checked-in workflow avoids drift
    between the workflow and host settings.
    """
    path = Path(root) / workflow
    if not path.is_file():
        return list(DEFAULT_REQUIRED_CHECKS)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return list(DEFAULT_REQUIRED_CHECKS)
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, dict):
        return list(DEFAULT_REQUIRED_CHECKS)
    names: list[str] = []
    pattern = re.compile(r"\$\{\{\s*matrix\.([A-Za-z0-9_-]+)\s*\}\}")
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        strategy = job.get("strategy") if isinstance(job.get("strategy"), dict) else {}
        matrix = strategy.get("matrix") if isinstance(strategy.get("matrix"), dict) else {}
        combos = _matrix_values(matrix)
        template = str(job.get("name") or job_id)
        if combos:
            for combo in combos:
                value = pattern.sub(
                    lambda match: str(combo.get(match.group(1), match.group(0))),
                    template,
                )
                if value not in names:
                    names.append(value)
        elif template not in names:
            names.append(template)
    return names or list(DEFAULT_REQUIRED_CHECKS)


def _ref_matches(patterns: list[str], branch: str) -> bool:
    ref = f"refs/heads/{branch}"
    for pattern in patterns:
        candidate = str(pattern)
        if candidate in {"~DEFAULT_BRANCH", "~ALL"}:
            return True
        if candidate == ref:
            return True
        regex = re.escape(candidate).replace(r"\*", ".*")
        if re.fullmatch(regex, ref):
            return True
    return False


def _ruleset_covers_branch(ruleset: dict, branch: str) -> bool:
    if not isinstance(ruleset, dict) or ruleset.get("target") != "branch":
        return False
    if ruleset.get("enforcement") not in {"active", "enabled"}:
        return False
    conditions = ruleset.get("conditions") or {}
    ref_name = conditions.get("ref_name") if isinstance(conditions, dict) else {}
    if not isinstance(ref_name, dict):
        return False
    include = ref_name.get("include") or []
    exclude = ref_name.get("exclude") or []
    if not isinstance(include, list) or not isinstance(exclude, list):
        return False
    if any(_ref_matches([str(item)], branch) for item in exclude):
        return False
    return _ref_matches([str(item) for item in include], branch)


def _legacy_profile(protection: dict | None) -> dict:
    protection = protection if isinstance(protection, dict) else {}
    reviews = protection.get("required_pull_request_reviews")
    reviews = reviews if isinstance(reviews, dict) else {}
    checks = protection.get("required_status_checks")
    checks = checks if isinstance(checks, dict) else {}
    status_entries = checks.get("checks") or []
    contexts = checks.get("contexts") or []
    if isinstance(status_entries, list):
        contexts = list(contexts) + [
            item.get("context") for item in status_entries
            if isinstance(item, dict) and item.get("context")
        ]
    allow_deletions = protection.get("allow_deletions")
    allow_force = protection.get("allow_force_pushes")
    enforce_admins = protection.get("enforce_admins")
    conversation = protection.get("required_conversation_resolution")
    return {
        "mechanism": "branch_protection",
        "deletion_blocked": bool(
            isinstance(allow_deletions, dict) and not allow_deletions.get("enabled")
        ),
        "force_push_blocked": bool(
            isinstance(allow_force, dict) and not allow_force.get("enabled")
        ),
        "pull_request_required": bool(reviews),
        "approvals": int(reviews.get("required_approving_review_count") or 0),
        "dismiss_stale": bool(reviews.get("dismiss_stale_reviews")),
        "code_owner_review": bool(reviews.get("require_code_owner_reviews")),
        "last_push_approval": bool(reviews.get("require_last_push_approval")),
        "conversation_resolution": bool(
            isinstance(conversation, dict) and conversation.get("enabled")
        ),
        "status_checks": sorted({str(item) for item in contexts if item}),
        "strict_status_checks": bool(checks.get("strict")),
        "admins_enforced": bool(
            isinstance(enforce_admins, dict) and enforce_admins.get("enabled")
        ),
        "bypass_actors": [] if (
            isinstance(enforce_admins, dict) and enforce_admins.get("enabled")
        ) else ["administrators"],
    }


def _ruleset_profile(rulesets: list[dict]) -> dict:
    profile = {
        "mechanism": "rulesets",
        "deletion_blocked": False,
        "force_push_blocked": False,
        "pull_request_required": False,
        "approvals": 0,
        "dismiss_stale": False,
        "code_owner_review": False,
        "last_push_approval": False,
        "conversation_resolution": False,
        "status_checks": set(),
        "strict_status_checks": False,
        "admins_enforced": True,
        "bypass_actors": [],
    }
    for ruleset in rulesets:
        actors = ruleset.get("bypass_actors") or []
        if isinstance(actors, list):
            profile["bypass_actors"].extend(
                str(
                    actor.get("actor_id")
                    if isinstance(actor, dict)
                    else actor
                )
                for actor in actors
            )
        for rule in ruleset.get("rules") or []:
            if not isinstance(rule, dict):
                continue
            kind = rule.get("type")
            parameters = rule.get("parameters") if isinstance(rule.get("parameters"), dict) else {}
            if kind == "deletion":
                profile["deletion_blocked"] = True
            elif kind == "non_fast_forward":
                profile["force_push_blocked"] = True
            elif kind == "pull_request":
                profile["pull_request_required"] = True
                profile["approvals"] = max(
                    profile["approvals"],
                    int(parameters.get("required_approving_review_count") or 0),
                )
                profile["dismiss_stale"] = profile["dismiss_stale"] or bool(
                    parameters.get("dismiss_stale_reviews_on_push")
                )
                profile["code_owner_review"] = profile["code_owner_review"] or bool(
                    parameters.get("require_code_owner_review")
                )
                profile["last_push_approval"] = profile["last_push_approval"] or bool(
                    parameters.get("require_last_push_approval")
                )
                profile["conversation_resolution"] = profile["conversation_resolution"] or bool(
                    parameters.get("required_review_thread_resolution")
                )
            elif kind == "required_status_checks":
                profile["strict_status_checks"] = profile["strict_status_checks"] or bool(
                    parameters.get("strict_required_status_checks_policy")
                )
                for check in parameters.get("required_status_checks") or []:
                    context = (
                        check.get("context")
                        if isinstance(check, dict)
                        else check
                    )
                    if context:
                        profile["status_checks"].add(str(context))
    profile["status_checks"] = sorted(profile["status_checks"])
    profile["bypass_actors"] = sorted(profile["bypass_actors"])
    return profile


def _codeowners_patterns(root: Path) -> list[str]:
    path = root / ".github" / "CODEOWNERS"
    if not path.is_file():
        return []
    patterns: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        patterns.append(stripped.split()[0])
    return patterns


def _environment_controls(state: dict, name: str) -> dict | None:
    environments = state.get("environments")
    if isinstance(environments, dict):
        environments = environments.get("environments") or []
    if not isinstance(environments, list):
        return None
    for environment in environments:
        if not isinstance(environment, dict) or environment.get("name") != name:
            continue
        rules = environment.get("protection_rules") or []
        reviewers = 0
        prevent_self_review = False
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            if rule.get("type") == "required_reviewers":
                reviewers += len(rule.get("reviewers") or [])
                prevent_self_review = prevent_self_review or bool(
                    rule.get("prevent_self_review")
                )
        branch_policy = environment.get("deployment_branch_policy")
        if not isinstance(branch_policy, dict):
            branch_policy = {}
        policies = environment.get("deployment_branch_policies") or []
        allowed = any(
            isinstance(policy, dict)
            and (
                policy.get("name") in {"master", "main"}
                or (
                    str(policy.get("type") or "") == "tag"
                    and str(policy.get("name") or "").startswith("v")
                )
            )
            for policy in policies
            if isinstance(policies, list)
        )
        return {
            "present": True,
            "reviewers": reviewers,
            "prevent_self_review": prevent_self_review,
            "protected_branches": bool(branch_policy.get("protected_branches")),
            "custom_branch_policies": bool(branch_policy.get("custom_branch_policies")),
            "allowed_policy": allowed,
        }
    return None


def audit_state(
    state: dict,
    root: str | Path = ".",
    *,
    branch: str | None = None,
    environment: str = DEFAULT_ENVIRONMENT,
    required_checks: list[str] | None = None,
    source: str = "state",
) -> HostAudit:
    """Audit a normalized GitHub host snapshot without changing anything."""
    root = Path(root).resolve()
    if not isinstance(state, dict):
        raise HostProtectionError("host state must be a JSON object")
    repo = state.get("repo") or state.get("full_name")
    branch = branch or str(state.get("branch") or DEFAULT_BRANCH)
    checks = list(required_checks or required_checks_from_workflow(root))
    errors: list[str] = []
    warnings: list[str] = []
    controls: dict[str, Any] = {
        "repo": repo,
        "branch": branch,
        "environment": environment,
    }

    rulesets = state.get("rulesets") or []
    if not isinstance(rulesets, list):
        errors.append("rulesets must be a list")
        rulesets = []
    matching_rulesets = [
        ruleset for ruleset in rulesets
        if _ruleset_covers_branch(ruleset, branch)
    ]
    protection = state.get("branch_protection")
    protection = protection if isinstance(protection, dict) else None
    if matching_rulesets and protection:
        warnings.append(
            "both active rulesets and legacy branch protection cover the branch; "
            "keep one authoritative mechanism to avoid drift"
        )

    profiles: list[dict] = []
    if matching_rulesets:
        profiles.append(_ruleset_profile(matching_rulesets))
    if protection:
        profiles.append(_legacy_profile(protection))
    controls["mechanisms"] = [profile["mechanism"] for profile in profiles]
    controls["profiles"] = profiles

    if not profiles:
        errors.append(
            f"default branch {branch!r} has no active ruleset or branch protection"
        )
    else:
        if not any(profile["deletion_blocked"] for profile in profiles):
            errors.append("branch deletion is not blocked")
        if not any(profile["force_push_blocked"] for profile in profiles):
            errors.append("force pushes are not blocked")
        if not any(profile["pull_request_required"] for profile in profiles):
            errors.append("pull requests are not required before merging")
        if not any(profile["approvals"] >= 1 for profile in profiles):
            errors.append("at least one required approving review is not configured")
        if not any(profile["dismiss_stale"] for profile in profiles):
            errors.append("stale approvals are not dismissed on new commits")
        if not any(profile["code_owner_review"] for profile in profiles):
            errors.append("CODEOWNERS review is not required")
        if not any(profile["last_push_approval"] for profile in profiles):
            errors.append("last-push approval is not required")
        if not any(profile["conversation_resolution"] for profile in profiles):
            errors.append("review conversation resolution is not required")
        if not any(profile["strict_status_checks"] for profile in profiles):
            errors.append("required status checks are not required to be up to date")
        available_checks = set()
        for profile in profiles:
            available_checks.update(profile["status_checks"])
        missing_checks = sorted(set(checks) - available_checks)
        if missing_checks:
            errors.append(
                "required status checks missing from host protection: "
                + ", ".join(missing_checks)
            )
        bypass = [
            actor for profile in profiles for actor in profile.get("bypass_actors") or []
        ]
        controls["bypass_actors"] = sorted(set(bypass))
        if bypass:
            errors.append(
                "host protection has bypass actors; ordinary candidates must not "
                "be able to bypass the checks: " + ", ".join(sorted(set(bypass)))
            )

    actions = state.get("actions_workflow")
    if not isinstance(actions, dict):
        errors.append("Actions workflow permissions were not reported")
    else:
        controls["actions_workflow"] = {
            "default_workflow_permissions": actions.get("default_workflow_permissions"),
            "can_approve_pull_request_reviews": actions.get(
                "can_approve_pull_request_reviews"
            ),
        }
        if actions.get("default_workflow_permissions") != "read":
            errors.append("GitHub Actions default workflow token must be read-only")
        if actions.get("can_approve_pull_request_reviews") is not False:
            errors.append(
                "GitHub Actions must not be allowed to create or approve pull requests"
            )

    env_controls = _environment_controls(state, environment)
    controls["environment"] = env_controls
    if env_controls is None:
        errors.append(
            f"required release environment {environment!r} is missing"
        )
    else:
        if env_controls["reviewers"] < 1:
            errors.append(
                f"release environment {environment!r} needs at least one required reviewer"
            )
        if not env_controls["prevent_self_review"]:
            errors.append(
                f"release environment {environment!r} must prevent self-review"
            )
        if not (
            env_controls["protected_branches"]
            or (
                env_controls["custom_branch_policies"]
                and env_controls["allowed_policy"]
            )
        ):
            errors.append(
                f"release environment {environment!r} is not restricted to protected "
                "branches or an explicit master/v* deployment policy"
            )

    codeowners = _codeowners_patterns(root)
    controls["codeowners_patterns"] = len(codeowners)
    missing_codeowners = [
        pattern for pattern in CRITICAL_CODEOWNER_PATTERNS
        if pattern not in codeowners
    ]
    if not codeowners:
        errors.append("repository has no .github/CODEOWNERS file")
    elif missing_codeowners:
        errors.append(
            "CODEOWNERS is missing critical path(s): "
            + ", ".join(missing_codeowners)
        )

    errors = list(dict.fromkeys(errors))
    warnings = list(dict.fromkeys(warnings))
    return HostAudit(
        ok=not errors,
        repo=str(repo) if repo else None,
        branch=branch,
        required_checks=checks,
        errors=errors,
        warnings=warnings,
        controls=controls,
        source=source,
    )


def _infer_repo(root: Path) -> str | None:
    proc = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    url = proc.stdout.strip()
    match = re.search(r"github\.com[:/]([^/]+/[^/.]+)(?:\.git)?$", url)
    return match.group(1) if match else None


def _api_get(
    url: str,
    token: str,
    *,
    allow_404: bool = False,
) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "behavior-pack-hostcheck",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if allow_404 and exc.code == 404:
            return None
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")
        except OSError:
            pass
        raise HostProtectionError(
            f"GitHub API {exc.code} for {url}"
            + (f": {detail}" if detail else "")
        ) from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise HostProtectionError(f"cannot read {url}: {exc}") from exc


def fetch_state(
    repo: str,
    token: str,
    *,
    branch: str | None = None,
    environment: str = DEFAULT_ENVIRONMENT,
    api_base: str = "https://api.github.com",
) -> dict:
    """Fetch the normalized host state via GitHub's read-only REST APIs."""
    base = api_base.rstrip("/")
    repo_data = _api_get(f"{base}/repos/{repo}", token)
    default_branch = str(repo_data.get("default_branch") or DEFAULT_BRANCH)
    branch = branch or default_branch

    ruleset_rows = _api_get(f"{base}/repos/{repo}/rulesets", token) or []
    rulesets: list[dict] = []
    if isinstance(ruleset_rows, list):
        for row in ruleset_rows:
            if not isinstance(row, dict) or row.get("id") is None:
                continue
            detail = _api_get(f"{base}/repos/{repo}/rulesets/{row['id']}", token)
            if isinstance(detail, dict):
                rulesets.append(detail)

    protection = _api_get(
        f"{base}/repos/{repo}/branches/{branch}/protection",
        token,
        allow_404=True,
    )
    actions = _api_get(
        f"{base}/repos/{repo}/actions/permissions/workflow",
        token,
        allow_404=True,
    )
    environments_data = _api_get(
        f"{base}/repos/{repo}/environments",
        token,
        allow_404=True,
    )
    environments: list[dict] = []
    rows = (
        environments_data.get("environments")
        if isinstance(environments_data, dict)
        else []
    )
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        item = dict(row)
        if item.get("name") == environment:
            policies = _api_get(
                f"{base}/repos/{repo}/environments/{environment}/deployment-branch-policies",
                token,
                allow_404=True,
            )
            if isinstance(policies, dict):
                item["deployment_branch_policies"] = policies.get("branch_policies") or []
        environments.append(item)
    return {
        "repo": repo,
        "branch": branch,
        "rulesets": rulesets,
        "branch_protection": protection,
        "actions_workflow": actions,
        "environments": environments,
    }


def format_text(result: HostAudit) -> str:
    lines = [
        f"GitHub host protection audit: {'PASS' if result.ok else 'FAIL'}",
        f"repository: {result.repo or '-'}",
        f"branch: {result.branch}",
        f"source: {result.source}",
        f"required checks: {len(result.required_checks)}",
    ]
    for check in result.required_checks:
        lines.append(f"  - {check}")
    for warning in result.warnings:
        lines.append(f"warning: {warning}")
    for error in result.errors:
        lines.append(f"error: {error}")
    lines.append(
        "authority: read-only audit; an authorized GitHub repository administrator "
        "must apply settings (see docs/GITHUB_PROTECTION.md)"
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only audit of GitHub host protection settings."
    )
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("--repo", help="OWNER/REPO (default: infer from origin)")
    parser.add_argument("--branch", help="protected branch (default: repo default)")
    parser.add_argument("--environment", default=DEFAULT_ENVIRONMENT)
    parser.add_argument(
        "--state",
        help="offline normalized host-state JSON instead of calling GitHub",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if args.state:
        try:
            state = json.loads(Path(args.state).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"error: cannot read host state: {exc}", file=sys.stderr)
            return 2
        repo = args.repo or state.get("repo")
        result = audit_state(
            state,
            root,
            branch=args.branch or state.get("branch"),
            environment=args.environment,
            source=f"state:{args.state}",
        )
        result.repo = str(repo) if repo else result.repo
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        repo = args.repo or _infer_repo(root)
        if not token:
            print(
                "error: set GITHUB_TOKEN or GH_TOKEN to read host settings; "
                "use docs/GITHUB_PROTECTION.md for the manual checklist",
                file=sys.stderr,
            )
            return 2
        if not repo:
            print("error: pass --repo OWNER/REPO or configure git remote origin", file=sys.stderr)
            return 2
        try:
            state = fetch_state(
                repo,
                token,
                branch=args.branch,
                environment=args.environment,
            )
        except HostProtectionError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        result = audit_state(
            state,
            root,
            branch=state.get("branch"),
            environment=args.environment,
            source="github-api",
        )
    if args.json:
        sys.stdout.write(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)
            + "\n"
        )
    else:
        sys.stdout.write(format_text(result))
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
