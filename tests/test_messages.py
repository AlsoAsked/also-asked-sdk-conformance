"""The message check renders errors.json's messages and catches message parts they don't hold."""

from __future__ import annotations

import unittest
from typing import Any

from tools import messages, references
from tools.common import ROOT, load_json


def _scenario(scenario_id: str) -> dict[str, Any]:
    document: dict[str, Any] = load_json(ROOT / "scenarios" / "expanded" / f"{scenario_id}.json")
    return document


def _problems(scenario: dict[str, Any]) -> str:
    return "\n".join(references.check(scenario, "test"))


def _rendered(scenario_id: str, step: str = "s1") -> str:
    contract = references.Contract()
    scenario = _scenario(scenario_id)
    refs = references.ScenarioReferences(contract, scenario, scenario_id)
    check = messages.MessageCheck(refs, contract.messages)
    error = scenario["expect"]["steps"][step]["error"]
    exchanges = refs.step_exchanges(step)
    attempts = refs.failing_attempts(exchanges)
    values = check.values(error, exchanges, attempts)
    return f"{check.main(error, exchanges, values)} {check.suffix(values, attempts)}"


class MessagesTest(unittest.TestCase):
    def test_every_call_form_names_its_call_and_input(self) -> None:
        self.assertEqual(messages.check(), [])
        broken = messages.Messages()
        broken.forms["waitForSearch"]["go"] = 'Wait(ctx, "{searchId}")'
        self.assertIn(
            "waitForSearch.go doesn't name WaitForSearch", "\n".join(broken.call_form_problems())
        )

    def test_templates_fill_with_the_languages_call_forms(self) -> None:
        go = messages.Messages("go")
        text = go.fill(go.templates["SearchWaitTimeoutError"], {"searchId": "abc"})
        self.assertIn('Call WaitForSearch(ctx, "abc") to keep waiting', text)
        python = messages.Messages()
        text = python.fill("{call.performSearchWithKey}", {"idempotencyKey": "k"})
        self.assertEqual(text, 'perform_search(terms, idempotency_key="k")')

    def test_the_request_id_sentence_has_three_forms(self) -> None:
        self.assertIn(
            "Request IDs: req_00000000000000000000000000000001, req_", _rendered("edge/html-502")
        )
        self.assertIn(
            "No request ID; Ray ID 8f00000000000003-LHR, last response at 2026-12-01T12:00:01Z, "
            "GET /account.",
            _rendered("edge/alb-503"),
        )
        self.assertIn(
            "No response; last attempt sent at 2026-12-01T12:00:16Z, GET /search/",
            _rendered("lifecycle/poll-faults-after-success"),
        )

    def test_untyped_shapes_follow_the_table(self) -> None:
        self.assertTrue(
            _rendered("edge/cloudflare-json-524").startswith(
                "Cloudflare returned error 524 (524). Ray ID 8f00000000000003-LHR. "
            )
        )
        self.assertTrue(
            _rendered("edge/empty-error-body").startswith(
                "The AlsoAsked API returned 502 with an empty body. "
            )
        )
        self.assertTrue(
            _rendered("errors/unknown-type-under-known-status").startswith(
                "The API key has expired. Create a new API key. "
            )
        )

    def test_the_injected_redirect_message_renders_with_both_hosts(self) -> None:
        scenario = _scenario("requests/secrets-redaction")
        error = scenario["expect"]["steps"]["s4"]["error"]
        error["messageContains"] = [
            "followed a redirect from {sentHost} to elsewhere.example; its API key was sent"
        ]
        self.assertEqual(_problems(scenario), "")
        error["messageContains"] = ["followed a redirect from {sentHost} to {finalHost}; its API"]
        self.assertEqual(_problems(scenario), "")
        error["messageContains"] = ["followed a redirect from {sentHost} to other.example;"]
        self.assertIn("isn't in the message errors.json gives", _problems(scenario))

    def test_a_message_part_the_message_doesnt_hold_fails(self) -> None:
        scenario = _scenario("edge/cloudflare-json-524")
        error = scenario["expect"]["steps"]["s1"]["error"]
        error["messageContains"] = ["before the request reached the AlsoAsked API"]
        self.assertIn("isn't in the message errors.json gives", _problems(scenario))
        error["messageContains"] = []
        error["messageNotContains"] = ["Ray ID"]
        self.assertIn("messageNotContains 'Ray ID' is in the message", _problems(scenario))


if __name__ == "__main__":
    unittest.main()
