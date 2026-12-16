"""Scenario message expectations are at most one key phrase, filled with each SDK's names."""

from __future__ import annotations

import unittest
from typing import Any

from tools import check_observations, messages, references
from tools.common import ROOT, load_json


def _scenario(scenario_id: str) -> dict[str, Any]:
    document: dict[str, Any] = load_json(ROOT / "scenarios" / "expanded" / f"{scenario_id}.json")
    return document


def _problems(scenario: dict[str, Any]) -> str:
    return "\n".join(references.check(scenario, "test"))


class MessagesTest(unittest.TestCase):
    def test_every_committed_message_part_is_one_key_phrase(self) -> None:
        self.assertEqual(messages.check(), [])

    def test_a_call_form_placeholder_is_refused(self) -> None:
        problems = messages.Messages().part_problems("Call {call.waitForSearch}")
        self.assertIn("per-language call form", "\n".join(problems))
        problems = messages.Messages().part_problems("Call {arg.nope}")
        self.assertIn("isn't in names.json", "\n".join(problems))

    def test_concept_placeholders_fill_with_the_languages_name(self) -> None:
        go = messages.Messages("go")
        python = messages.Messages()
        self.assertEqual(go.fill("{op.performSearch}", {}), go.symbols["op.performSearch"]["go"])
        self.assertEqual(
            python.fill("{arg.searchId}", {}), python.symbols["arg.searchId"]["python"]
        )

    def test_a_scenario_asserts_at_most_one_key_phrase(self) -> None:
        scenario = _scenario("edge/alb-503")
        scenario["expect"]["steps"]["s1"]["error"]["messageContains"] = ["503", "text/html"]
        self.assertIn("a scenario asserts at most one key phrase", _problems(scenario))
        one = _scenario("edge/alb-503")
        one["expect"]["steps"]["s1"]["error"]["messageContains"] = ["text/html"]
        self.assertEqual(_problems(one), "")

    def test_message_not_contains_is_refused(self) -> None:
        scenario = _scenario("edge/alb-503")
        scenario["expect"]["steps"]["s1"]["error"]["messageNotContains"] = ["Ray ID"]
        self.assertIn("messageNotContains is no longer supported", _problems(scenario))

    def test_a_message_part_the_checks_reject_fails(self) -> None:
        scenario = _scenario("edge/alb-503")
        scenario["expect"]["steps"]["s1"]["error"]["messageContains"] = [
            "followed a redirect from {sentHost}"
        ]
        self.assertIn("isn't in names.json", _problems(scenario))


class ObservationMessageTest(unittest.TestCase):
    def _scenario(self, phrase: str) -> dict[str, Any]:
        return {
            "id": "operations/get-account",
            "steps": [{"id": "s1", "call": "op.performSearch"}],
            "exchanges": [],
            "expect": {
                "steps": {
                    "s1": {
                        "error": {
                            "class": "SearchOutcomeUnknownError",
                            "retryable": False,
                            "messageContains": [phrase],
                            "present": [],
                            "absent": [],
                        }
                    }
                }
            },
        }

    def _observation(self, message: str) -> dict[str, Any]:
        return {
            "kind": "scenario",
            "pass": "in-process",
            "steps": {
                "s1": {
                    "kind": "error",
                    "type": "SearchOutcomeUnknownError",
                    "error": {
                        "class": "SearchOutcomeUnknownError",
                        "message": message,
                        "retryable": False,
                    },
                    "cause": None,
                }
            },
            "requests": [],
            "elapsed": 0,
        }

    def test_the_key_phrase_is_checked_in_the_languages_name(self) -> None:
        scenario = self._scenario("{input.idempotencyKey}")
        good = self._observation("Resend with idempotency_key='k'.")
        self.assertEqual(check_observations.result_for_scenario(scenario, good)["status"], "passed")
        bad = self._observation("Resend with the key.")
        result = check_observations.result_for_scenario(scenario, bad)
        self.assertEqual(result["status"], "failed")
        self.assertIn("message lacks 'idempotency_key'", result["reason"])

    def test_the_language_spelling_is_used(self) -> None:
        scenario = self._scenario("{input.idempotencyKey}")
        php = self._observation("Resend with idempotencyKey='k'.")
        self.assertEqual(
            check_observations.result_for_scenario(scenario, php, language="php")["status"],
            "passed",
        )


if __name__ == "__main__":
    unittest.main()
