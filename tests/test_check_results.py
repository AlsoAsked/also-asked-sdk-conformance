"""tools/check_results.py: silent skips fail, and a negative control must be reported as failed."""

from __future__ import annotations

import unittest

from tools.check_results import check, is_release

MANIFEST = {
    "scenarios": [
        {"id": "operations/get-account", "tags": ["synthetic"]},
        {"id": "controls/wrong-outcome-expectation", "tags": ["synthetic", "negative-control"]},
        {"id": "edge/rust-only", "tags": ["synthetic"], "onlyFor": ["rust"]},
    ]
}


def results(**statuses: str) -> dict[str, object]:
    return {
        "results": {
            key.replace("__", "/").replace("_", "-"): {"status": value}
            for key, value in statuses.items()
        }
    }


class CheckResultsTest(unittest.TestCase):
    def test_all_good(self) -> None:
        good = results(
            operations__get_account="passed", controls__wrong_outcome_expectation="failed"
        )
        self.assertEqual(check(MANIFEST, good, [], "python", "1.0.0"), [])

    def test_negative_control_reported_passed_fails(self) -> None:
        bad = results(
            operations__get_account="passed", controls__wrong_outcome_expectation="passed"
        )
        problems = check(MANIFEST, bad, [], "python", "1.0.0")
        self.assertEqual(len(problems), 1)
        self.assertIn("negative control must be reported as failed", problems[0])

    def test_silent_skip_fails(self) -> None:
        problems = check(
            MANIFEST, results(controls__wrong_outcome_expectation="failed"), [], "python", "1.0.0b1"
        )
        self.assertIn("operations/get-account: not reported (a silent skip)", problems)

    def test_only_for_other_language_is_not_expected(self) -> None:
        problems = check(
            MANIFEST, results(controls__wrong_outcome_expectation="failed"), [], "rust", "1.0.0b1"
        )
        self.assertIn("edge/rust-only: not reported (a silent skip)", problems)

    def test_skips_need_a_reason_and_are_forbidden_at_1_0(self) -> None:
        skipped = results(
            operations__get_account="skipped", controls__wrong_outcome_expectation="failed"
        )
        skips = [{"id": "operations/get-account", "reason": "not implemented yet"}]
        self.assertEqual(check(MANIFEST, skipped, skips, "python", "1.0.0b1"), [])
        self.assertTrue(check(MANIFEST, skipped, [], "python", "1.0.0b1"))
        self.assertTrue(check(MANIFEST, skipped, skips, "python", "1.0.0"))

    def test_is_release(self) -> None:
        self.assertTrue(is_release("1.0.0"))
        self.assertTrue(is_release("2.0.0"))
        self.assertFalse(is_release("1.0.0b1"))
        self.assertFalse(is_release("1.0.0-beta.1"))
        self.assertFalse(is_release("0.9.0"))


if __name__ == "__main__":
    unittest.main()
