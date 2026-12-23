import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from cli.bp import main as bp_main
from scripts.hostprotection import (
    audit_state,
    required_checks_from_workflow,
)

REPO = Path(__file__).resolve().parents[2]


def compliant_state(required_checks: list[str]) -> dict:
    return {
        "repo": "wy900416/behavior-pack",
        "branch": "master",
        "rulesets": [{
            "name": "protect-master",
            "target": "branch",
            "enforcement": "active",
            "conditions": {
                "ref_name": {"include": ["refs/heads/master"], "exclude": []},
            },
            "bypass_actors": [],
            "rules": [
                {"type": "deletion"},
                {"type": "non_fast_forward"},
                {
                    "type": "pull_request",
                    "parameters": {
                        "required_approving_review_count": 1,
                        "dismiss_stale_reviews_on_push": True,
                        "require_code_owner_review": True,
                        "require_last_push_approval": True,
                        "required_review_thread_resolution": True,
                    },
                },
                {
                    "type": "required_status_checks",
                    "parameters": {
                        "strict_required_status_checks_policy": True,
                        "required_status_checks": [
                            {"context": check} for check in required_checks
                        ],
                    },
                },
            ],
        }],
        "branch_protection": None,
        "actions_workflow": {
            "default_workflow_permissions": "read",
            "can_approve_pull_request_reviews": False,
        },
        "environments": [{
            "name": "release",
            "protection_rules": [{
                "type": "required_reviewers",
                "prevent_self_review": True,
                "reviewers": [{"type": "User", "reviewer": {"login": "wy900416"}}],
            }],
            "deployment_branch_policy": {
                "protected_branches": True,
                "custom_branch_policies": False,
            },
        }],
    }


class HostProtectionAuditTest(unittest.TestCase):
    def setUp(self):
        self.checks = required_checks_from_workflow(REPO)
        self.state = compliant_state(self.checks)

    def test_required_checks_are_derived_from_ci_matrix(self):
        self.assertEqual(len(self.checks), 6)
        self.assertIn("ubuntu-latest / Python 3.10", self.checks)
        self.assertIn("windows-latest / Python 3.13", self.checks)
        self.assertIn("macos-latest / Python 3.10", self.checks)

    def test_compliant_ruleset_passes(self):
        result = audit_state(self.state, REPO)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.errors, [])
        self.assertEqual(result.controls["mechanisms"], ["rulesets"])

    def test_legacy_branch_protection_is_accepted(self):
        state = compliant_state(self.checks)
        state["rulesets"] = []
        state["branch_protection"] = {
            "allow_deletions": {"enabled": False},
            "allow_force_pushes": {"enabled": False},
            "enforce_admins": {"enabled": True},
            "required_conversation_resolution": {"enabled": True},
            "required_pull_request_reviews": {
                "required_approving_review_count": 1,
                "dismiss_stale_reviews": True,
                "require_code_owner_reviews": True,
                "require_last_push_approval": True,
            },
            "required_status_checks": {
                "strict": True,
                "contexts": self.checks,
            },
        }
        result = audit_state(state, REPO)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.controls["mechanisms"], ["branch_protection"])

    def test_missing_protection_and_missing_check_fail(self):
        state = compliant_state(self.checks)
        state["rulesets"] = []
        state["branch_protection"] = None
        result = audit_state(state, REPO)
        self.assertFalse(result.ok)
        self.assertTrue(any("no active ruleset" in error for error in result.errors))

        state = compliant_state(self.checks)
        state["rulesets"][0]["rules"][-1]["parameters"]["required_status_checks"].pop()
        result = audit_state(state, REPO)
        self.assertFalse(result.ok)
        self.assertTrue(
            any("required status checks missing" in error for error in result.errors),
            result.errors,
        )

    def test_review_weakening_is_rejected(self):
        state = compliant_state(self.checks)
        params = state["rulesets"][0]["rules"][2]["parameters"]
        params["require_code_owner_review"] = False
        params["dismiss_stale_reviews_on_push"] = False
        result = audit_state(state, REPO)
        self.assertFalse(result.ok)
        self.assertTrue(any("CODEOWNERS review" in error for error in result.errors))
        self.assertTrue(any("stale approvals" in error for error in result.errors))

    def test_bypass_actors_and_actions_permissions_are_rejected(self):
        state = compliant_state(self.checks)
        state["rulesets"][0]["bypass_actors"] = [{"actor_id": 1, "bypass_mode": "always"}]
        state["actions_workflow"] = {
            "default_workflow_permissions": "write",
            "can_approve_pull_request_reviews": True,
        }
        result = audit_state(state, REPO)
        self.assertFalse(result.ok)
        self.assertTrue(any("bypass actors" in error for error in result.errors))
        self.assertTrue(any("read-only" in error for error in result.errors))
        self.assertTrue(any("create or approve pull requests" in error for error in result.errors))

    def test_release_environment_requires_reviewers_and_branch_restriction(self):
        state = compliant_state(self.checks)
        state["environments"] = []
        result = audit_state(state, REPO)
        self.assertFalse(result.ok)
        self.assertTrue(any("release environment" in error for error in result.errors))

        state = compliant_state(self.checks)
        state["environments"][0]["protection_rules"] = []
        state["environments"][0]["deployment_branch_policy"] = {
            "protected_branches": False,
            "custom_branch_policies": False,
        }
        result = audit_state(state, REPO)
        self.assertFalse(result.ok)
        self.assertTrue(any("at least one required reviewer" in error for error in result.errors))
        self.assertTrue(any("not restricted" in error for error in result.errors))

        state = compliant_state(self.checks)
        state["environments"][0]["protection_rules"][0]["prevent_self_review"] = False
        result = audit_state(state, REPO)
        self.assertTrue(any("prevent self-review" in error for error in result.errors))

    def test_default_branch_selector_is_recognized(self):
        state = compliant_state(self.checks)
        state["rulesets"][0]["conditions"]["ref_name"]["include"] = ["~DEFAULT_BRANCH"]
        result = audit_state(state, REPO)
        self.assertTrue(result.ok, result.errors)

    def test_missing_codeowners_pattern_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".github").mkdir()
            (root / ".github/CODEOWNERS").write_text("/engine/ @owner\n", encoding="utf-8")
            result = audit_state(self.state, root)
        self.assertFalse(result.ok)
        self.assertTrue(
            any("CODEOWNERS is missing critical path" in error for error in result.errors),
            result.errors,
        )

    def test_cli_offline_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "host-state.json"
            state_path.write_text(
                json.dumps(self.state), encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                code = bp_main([
                    "hostcheck",
                    "--root", str(REPO),
                    "--state", str(state_path),
                    "--json",
                ])
        self.assertEqual(code, 0, out.getvalue())
        data = json.loads(out.getvalue())
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["required_checks"]), 6)

        bad = copy.deepcopy(self.state)
        bad["rulesets"] = []
        bad["branch_protection"] = None
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "host-state.json"
            state_path.write_text(json.dumps(bad), encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                code = bp_main([
                    "hostcheck",
                    "--root", str(REPO),
                    "--state", str(state_path),
                    "--json",
                ])
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
