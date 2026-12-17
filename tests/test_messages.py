"""Scenario message expectations are at most one key phrase, filled with each SDK's names."""

from __future__ import annotations

import unittest
from typing import Any

from tools import check_observations, scenarios


class MessagesTest(unittest.TestCase):
    def test_every_committed_message_part_is_one_key_phrase(self) -> None:
        self.assertEqual(scenarios.check_messages(), [])

    def test_a_call_form_placeholder_is_refused(self) -> None:
        symbols = scenarios.message_symbols()
        problems = scenarios.message_part_problems("Call {call.waitForSearch}", symbols)
        self.assertIn("per-language call form", "\n".join(problems))
        problems = scenarios.message_part_problems("Call {arg.nope}", symbols)
        self.assertIn("isn't in names.json", "\n".join(problems))

    def test_concept_placeholders_fill_with_the_languages_name(self) -> None:
        symbols = scenarios.message_symbols()
        scenario = {
            "exchanges": [
                {
                    "request": {
                        "headers": {
                            "required": {"Idempotency-Key": "00000000-0000-4000-8000-000000000001"}
                        }
                    }
                }
            ]
        }
        self.assertEqual(
            check_observations._fill_placeholder("{op.performSearch}", scenario, "go"),  # noqa: SLF001
            symbols["op.performSearch"]["go"],
        )
        self.assertEqual(
            check_observations._fill_placeholder("{arg.searchId}", scenario, "python"),  # noqa: SLF001
            symbols["arg.searchId"]["python"],
        )

    def test_a_scenario_asserts_at_most_one_key_phrase(self) -> None:
        symbols = scenarios.message_symbols()
        two = {"messageContains": ["503", "text/html"]}
        self.assertIn(
            "messageContains must list at most one key phrase",
            "\n".join(scenarios.message_expectation_problems("x", two, symbols)),
        )
        one = {"messageContains": ["text/html"]}
        self.assertEqual(scenarios.message_expectation_problems("x", one, symbols), [])

    def test_message_not_contains_is_refused(self) -> None:
        node = {"messageNotContains": ["Ray ID"]}
        problems = scenarios.message_expectation_problems("x", node)
        self.assertIn("messageNotContains is no longer supported", "\n".join(problems))

    def test_a_message_part_the_checks_reject_fails(self) -> None:
        node = {"messageContains": ["followed a redirect from {sentHost}"]}
        self.assertIn(
            "isn't in names.json",
            "\n".join(scenarios.message_expectation_problems("x", node)),
        )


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
