import unittest
from datetime import date

from engine.exceptions import ExceptionGrant, check_grant


class ExceptionGrantTest(unittest.TestCase):
    def grant(self, **overrides):
        values = {
            "id": "EX-001",
            "feature": "001-demo",
            "check": "reconcile",
            "reason": "test waiver",
            "owner": "owner",
            "approved_by": "maintainer",
            "scope": {"commits": ["a" * 40]},
            "granted": date(2026, 1, 1),
            "expires": date(2027, 1, 1),
            "status": "active",
        }
        values.update(overrides)
        return ExceptionGrant(**values)

    def test_valid_commit_scoped_grant_applies(self):
        problems = check_grant(
            self.grant(),
            feature="001-demo",
            check="reconcile",
            candidate_commit="a" * 40,
            today=date(2026, 12, 16),
        )
        self.assertEqual(problems, [])

    def test_outside_commit_scope_is_rejected(self):
        problems = check_grant(
            self.grant(),
            feature="001-demo",
            check="reconcile",
            candidate_commit="b" * 40,
            today=date(2026, 12, 16),
        )
        self.assertTrue(any("scoped to commit" in problem for problem in problems), problems)

    def test_expired_revoked_or_wrong_check_is_rejected(self):
        expired = check_grant(
            self.grant(expires=date(2026, 12, 15)),
            feature="001-demo",
            check="reconcile",
            candidate_commit="a" * 40,
            today=date(2026, 12, 16),
        )
        self.assertTrue(any("expired" in problem for problem in expired), expired)
        revoked = check_grant(
            self.grant(status="revoked"),
            feature="001-demo",
            check="reconcile",
            candidate_commit="a" * 40,
            today=date(2026, 12, 16),
        )
        self.assertTrue(any("revoked" in problem for problem in revoked), revoked)
        wrong = check_grant(
            self.grant(),
            feature="001-demo",
            check="frozen-suite",
            candidate_commit="a" * 40,
            today=date(2026, 12, 16),
        )
        self.assertTrue(any("covers check" in problem for problem in wrong), wrong)

    def test_behavior_scope_rejects_uncovered_failures(self):
        matching = self.grant(check="behavior-check", scope={"behaviors": ["BEH-DEMO-001"]})
        inside = check_grant(
            matching,
            feature="001-demo",
            check="behavior-check",
            candidate_commit="a" * 40,
            failing_behaviors={"BEH-DEMO-001"},
            today=date(2026, 12, 16),
        )
        self.assertEqual(inside, [])
        outside = check_grant(
            matching,
            feature="001-demo",
            check="behavior-check",
            candidate_commit="a" * 40,
            failing_behaviors={"BEH-OTHER"},
            today=date(2026, 12, 16),
        )
        self.assertTrue(any("outside its behavior scope" in problem for problem in outside), outside)


if __name__ == "__main__":
    unittest.main()
