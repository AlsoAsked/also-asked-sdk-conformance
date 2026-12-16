"""Webhook bodies: v1.1 decodes; API v1 bodies are malformed; the checks catch drift."""

from __future__ import annotations

import json
import unittest
from typing import Any

from tools import normalise
from tools.common import ROOT

RECORDED = ROOT / "webhooks" / "bodies" / "server-test"
SEARCHES = ("full-success-depth-3", "partial-failure", "failed", "no-results")
EVENT_ID = "4Jk2mQ9xVb7NzR1cT8yHp3LdWs6FgE0a"


def _result(question: str, *children: dict[str, Any]) -> dict[str, Any]:
    return {"question": question, "answer_excerpt": f"About {question}", "results": list(children)}


def _search(queries: object, status: str = "success") -> dict[str, Any]:
    return {"id": "v1-search", "status": status, "queries": queries}


def _event(search: dict[str, Any], **envelope: object) -> dict[str, Any]:
    body = {
        "event_id": EVENT_ID,
        "event_type": "search_succeeded",
        "environment": "live",
        **search,
        **envelope,
    }
    return normalise.webhook_event(json.dumps(body).encode())


def _raw_event(body: dict[str, Any]) -> dict[str, Any]:
    return normalise.webhook_event(json.dumps(body).encode())


A11 = {**_result("a11"), "position": [1, 1, 1]}
A1 = {**_result("a1", A11), "position": [1, 1]}
A2 = {**_result("a2"), "position": [1, 2]}
A = {**_result("a", A1, A2), "position": [1]}
B1 = {**_result("b1"), "position": [2, 1]}
B = {**_result("b", B1), "position": [2]}


class V1BodiesTest(unittest.TestCase):
    """A webhook body without event_id was created through API v1 and is not decoded."""

    def test_a_v1_body_is_malformed_with_the_api_v1_message(self) -> None:
        bodies: list[dict[str, Any]] = [
            {"id": "v1-search", "status": "success", "queries": []},
            {"id": "v1-search", "status": "no_results", "queries": None},
            {"id": "v1-search", "status": "error"},
        ]
        for body in bodies:
            with self.subTest(body=body):
                with self.assertRaises(normalise.MalformedWebhookBodyError) as raised:
                    _raw_event(body)
                self.assertIn("created through API v1", str(raised.exception))

    def test_each_recorded_v1_body_is_malformed_with_the_api_v1_message(self) -> None:
        for search in SEARCHES:
            with self.subTest(search=search):
                raw = (RECORDED / f"{search}-v1.json").read_bytes()
                with self.assertRaises(normalise.MalformedWebhookBodyError) as raised:
                    normalise.webhook_event(raw)
                self.assertIn("created through API v1", str(raised.exception))

    def test_dropping_event_id_from_a_v1_1_body_makes_it_an_api_v1_body(self) -> None:
        body = json.loads((RECORDED / "full-success-depth-3-v1.1.json").read_bytes())
        del body["event_id"]
        with self.assertRaises(normalise.MalformedWebhookBodyError) as raised:
            normalise.webhook_event(json.dumps(body).encode())
        self.assertIn("created through API v1", str(raised.exception))

    def test_the_recorded_v1_1_bodies_decode_with_event_ids(self) -> None:
        for search in SEARCHES:
            with self.subTest(search=search):
                event = normalise.webhook_event((RECORDED / f"{search}-v1.1.json").read_bytes())
                self.assertEqual(event["format"], "v1.1")
                self.assertEqual(event["eventId"], "k3N8y7xBDvJMlXgy19pzKr14jGZamoQg")

    def test_other_malformed_bodies_are_refused(self) -> None:
        bodies: list[bytes] = [
            b"",
            b"[1, 2, 3]",
            b"\xff",
            b"\xef\xbb\xbf" + json.dumps(_search([])).encode(),
            json.dumps({"id": "v1-search"}).encode(),
            json.dumps(
                {
                    "event_id": 7,
                    "event_type": "search_succeeded",
                    "environment": "live",
                    "id": "search",
                }
            ).encode(),
            json.dumps(
                {
                    "event_id": EVENT_ID,
                    "event_type": "search_succeeded",
                    "environment": "live",
                }
            ).encode(),
        ]
        for body in bodies:
            with (
                self.subTest(body=body[:40]),
                self.assertRaises(normalise.MalformedWebhookBodyError),
            ):
                normalise.webhook_event(body)


class HelpersAndPlaceholdersTest(unittest.TestCase):
    def test_a_results_depth_first_lists_its_descendants_without_itself(self) -> None:
        search = _event(_search([{"term": "t", "status": "success", "results": [A, B]}]))["search"]
        root = search["queries"][0]["results"][0]
        self.assertEqual(root["position"], [1])
        self.assertEqual(root["resultsDepthFirst"], [[1, 1], [1, 1, 1], [1, 2]])
        self.assertEqual(root["results"][1]["resultsDepthFirst"], [])
        self.assertEqual(search["resultsDepthFirst"], [[1], [1, 1], [1, 1, 1], [1, 2], [2], [2, 1]])

    def test_the_envelope_becomes_the_event_fields(self) -> None:
        event = _event(_search([]), event_type="search_failed", environment="sandbox")
        self.assertEqual(event["eventId"], EVENT_ID)
        self.assertEqual(event["type"], "search_failed")
        self.assertEqual(event["environment"], "sandbox")
        self.assertEqual(event["format"], "v1.1")

    def test_absent_matches_a_missing_key_and_a_null(self) -> None:
        self.assertEqual(normalise.mismatches({"a": None}, {"a": "$absent"}), [])
        self.assertEqual(normalise.mismatches({}, {"a": "$absent"}), [])
        self.assertEqual(normalise.mismatches({"a": 1}, {"a": "$absent"}), ["value.a is present"])


class StandardDecodingTest(unittest.TestCase):
    """The reference normaliser follows the standard-number and standard-timestamp rules."""

    def _search(self, **wire: object) -> dict[str, Any]:
        return normalise.Normaliser().model("Search", {"id": "search", **wire})

    def test_integer_fields_take_the_standard_decoders_integer_only(self) -> None:
        self.assertEqual(self._search(depth=52)["depth"], 52)
        self.assertEqual(self._search(depth=2147483647)["depth"], 2147483647)
        # Integral floats are optional and not pinned, so the reference treats them as missing.
        self.assertIsNone(self._search(depth=52.0)["depth"])
        self.assertIsNone(self._search(depth=52.5)["depth"])
        self.assertIsNone(self._search(depth="52")["depth"])
        self.assertIsNone(self._search(depth=True)["depth"])
        self.assertIsNone(self._search(depth=2147483648)["depth"])
        account = normalise.Normaliser().model(
            "Account",
            {
                "id": "account",
                "credits": 9223372036854775808,
                "web_credits": 52,
                "api_credits": 52.0,
            },
        )
        self.assertEqual(account["credits"], 0)
        self.assertEqual(account["planCredits"], 52)
        self.assertEqual(account["payAsYouGoCredits"], 0)

    def test_coordinates_accept_finite_standard_numbers(self) -> None:
        coordinates = self._search(latitude=52, longitude=-0.1276)["coordinates"]
        self.assertEqual(coordinates, {"latitude": 52, "longitude": -0.1276})
        self.assertIsNone(self._search(latitude="52", longitude=0)["coordinates"])

    def test_timestamps_use_the_standard_parser_with_an_offset(self) -> None:
        self.assertEqual(
            self._search(created_at="2026-12-01T17:30:00+05:30")["createdAt"],
            "2026-12-01T12:00:00Z",
        )
        self.assertEqual(
            self._search(created_at="2026-12-01T12:00:00.125Z")["createdAt"],
            "2026-12-01T12:00:00.125Z",
        )
        for value in (
            "2026-12-01T12:00:00",
            "2026-12-01",
            "Tue, 01 Dec 2026 12:00:00 GMT",
            "2026-02-30T12:00:00Z",
            1796126400,
        ):
            with self.subTest(value=value):
                self.assertEqual(
                    self._search(created_at=value)["createdAt"], "1970-01-01T00:00:00Z"
                )


if __name__ == "__main__":
    unittest.main()
