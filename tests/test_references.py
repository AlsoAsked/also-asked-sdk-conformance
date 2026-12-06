"""The reference checks catch expectations that contradict their own script."""

from __future__ import annotations

import unittest
from typing import Any

from tools import references
from tools.common import ROOT, load_json


def _scenario(scenario_id: str) -> dict[str, Any]:
    document: dict[str, Any] = load_json(ROOT / "scenarios" / "expanded" / f"{scenario_id}.json")
    return document


def _problems(scenario: dict[str, Any]) -> str:
    return "\n".join(references.check(scenario, "test"))


class ReferencesTest(unittest.TestCase):
    def test_the_committed_scenarios_pass(self) -> None:
        for path in sorted((ROOT / "scenarios" / "expanded").rglob("*.json")):
            with self.subTest(path=path.name):
                self.assertEqual(references.check(load_json(path), path.name), [])

    def test_a_window_off_the_backoff_fails(self) -> None:
        scenario = _scenario("faults/reset-before-write")
        scenario["exchanges"][1]["request"]["window"] = [1, 1.01]
        self.assertIn("timing model gives 0.5", _problems(scenario))

    def test_a_poll_off_the_schedule_fails(self) -> None:
        scenario = _scenario("operations/perform-search-multi-term")
        scenario["exchanges"][3]["request"]["window"] = [30, 30.01]
        self.assertIn("timing model gives 35", _problems(scenario))

    def test_a_409_wait_off_the_formula_fails(self) -> None:
        scenario = _scenario("safety/conflict-until-wait-timeout")
        scenario["exchanges"][2]["request"]["window"] = [2, 2.01]
        self.assertIn("timing model gives 3", _problems(scenario))

    def test_a_meta_request_id_from_another_exchange_fails(self) -> None:
        scenario = _scenario("faults/reset-before-write")
        scenario["expect"]["steps"]["s1"]["meta"]["requestId"] = "req_" + "0" * 31 + "1"
        self.assertIn("meta.requestId", _problems(scenario))

    def test_a_reset_at_that_isnt_the_header_fails(self) -> None:
        scenario = _scenario("operations/get-account")
        scenario["expect"]["steps"]["s1"]["meta"]["rateLimit"]["resetAt"] = "2025-12-01T12:05:00Z"
        self.assertIn("rateLimit.resetAt", _problems(scenario))

    def test_retry_after_follows_the_header(self) -> None:
        scenario = _scenario("clock/rate-limit-beyond-max-retry-wait")
        scenario["expect"]["steps"]["s1"]["error"]["retryAfter"] = 31
        self.assertIn("error.retryAfter", _problems(scenario))

    def test_present_and_absent_cover_every_name(self) -> None:
        scenario = _scenario("wire/slow-headers")
        scenario["expect"]["steps"]["s1"]["error"]["absent"].remove("rayId")
        self.assertIn("present or absent for rayId", _problems(scenario))

    def test_a_present_name_the_class_lacks_fails(self) -> None:
        scenario = _scenario("safety/conflict-until-wait-timeout")
        error = scenario["expect"]["steps"]["s1"]["error"]
        error["absent"].remove("credits")
        error["present"].append("credits")
        self.assertIn("SearchOutcomeUnknownError doesn't have", _problems(scenario))

    def test_retry_before_is_the_first_attempt_plus_a_day(self) -> None:
        scenario = _scenario("safety/outcome-unknown-after-ambiguous-post")
        scenario["expect"]["steps"]["s1"]["error"]["retryBefore"] = "2026-12-02T12:00:01Z"
        self.assertIn("retryBefore must be 2026-12-02T12:00:00Z", _problems(scenario))

    def test_attempts_count_the_failing_request(self) -> None:
        scenario = _scenario("safety/outcome-unknown-after-ambiguous-post")
        scenario["expect"]["steps"]["s1"]["error"]["attempts"] = 2
        self.assertIn("error.attempts is 2; the script gives 3", _problems(scenario))


if __name__ == "__main__":
    unittest.main()
