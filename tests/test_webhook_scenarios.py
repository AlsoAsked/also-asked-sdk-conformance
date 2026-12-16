"""The reference checks hold the webhook scenarios to their vectors."""

from __future__ import annotations

import copy
import unittest
from typing import Any

from tools import references
from tools.common import ROOT, load_json


def _mutated(scenario_id: str, change: Any) -> str:  # noqa: ANN401 - a callable on the scenario
    path = ROOT / "scenarios" / "expanded" / f"{scenario_id}.json"
    scenario = copy.deepcopy(load_json(path))
    change(scenario)
    return "\n".join(references.check(scenario, "test"))


class WebhookScenarioChecksTest(unittest.TestCase):
    def test_a_v1_body_expects_the_malformed_error(self) -> None:
        def change(scenario: dict[str, Any]) -> None:
            scenario["expect"]["steps"]["s1"]["error"]["class"] = "WebhookVerificationError"

        self.assertIn(
            "vector v1-full-success-depth-3 expects 'WebhookMalformedBodyError'",
            _mutated("webhooks/v1-full-success-depth-3", change),
        )

    def test_a_call_form_message_phrase_fails(self) -> None:
        def change(scenario: dict[str, Any]) -> None:
            scenario["expect"]["steps"]["s1"]["error"]["messageContains"] = ["{call.waitForSearch}"]

        self.assertIn(
            "per-language call form",
            _mutated("webhooks/v1-full-success-depth-3", change),
        )

    def test_an_error_class_other_than_the_vectors_fails(self) -> None:
        def change(scenario: dict[str, Any]) -> None:
            scenario["expect"]["steps"]["s2"]["error"]["class"] = "WebhookMalformedBodyError"

        self.assertIn(
            "vector request-over-cap-chunked expects 'WebhookBodyTooLargeError'",
            _mutated("webhooks/typescript-request-overload-cap", change),
        )

    def test_a_sample_body_hash_off_the_recorded_file_fails(self) -> None:
        self.assertEqual(_mutated("helpers/sample-webhook-body", lambda _: None), "")

        def change(scenario: dict[str, Any]) -> None:
            scenario["expect"]["steps"]["s1"]["value"]["sha256"] = "0" * 64

        self.assertIn("value.sha256 is", _mutated("helpers/sample-webhook-body", change))


if __name__ == "__main__":
    unittest.main()
