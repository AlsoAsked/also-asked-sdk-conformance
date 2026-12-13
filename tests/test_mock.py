"""Mock server helpers: generated bodies, schema-aware comparison and spec-derived names."""

from __future__ import annotations

import importlib.util
import json
import unittest
from typing import Any

from tools import scenarios
from tools.common import ROOT

_SPEC = importlib.util.spec_from_file_location("mock_server", ROOT / "mock" / "server.py")
assert _SPEC is not None
assert _SPEC.loader is not None
server = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(server)


class GeneratedSearchTest(unittest.TestCase):
    def test_a_generated_search_fits_the_overlay(self) -> None:
        body = json.loads(b"".join(server.generated_search(3, 2)))
        checker = scenarios.Checker()
        schema = {"$ref": "#/components/schemas/SearchRequestResults"}
        self.assertEqual(checker.overlay_failures(schema, body), [])
        self.assertEqual(len(body["queries"]), 3)


class ReplyHeaderCheckTest(unittest.TestCase):
    def problems(self, reply: dict[str, object]) -> list[str]:
        checker = scenarios.Checker()
        checker.check_reply("test", ("s", "x"), "GET", "/account", reply)
        return checker.problems

    def test_an_undeclared_header_needs_an_outside_spec_reason(self) -> None:
        reply: dict[str, object] = {
            "status": 500,
            "headers": [["Content-Type", "text/html"], ["CF-Ray", "8f-LHR"], ["Retry-After", "30"]],
            "body": {"text": "<html></html>"},
            "omitHeaders": [
                "X-Request-Id",
                "X-AlsoAsked-Credits",
                "X-RateLimit-Limit",
                "X-RateLimit-Remaining",
                "X-RateLimit-Reset",
            ],
        }
        self.assertIn("Retry-After isn't declared", "\n".join(self.problems(reply)))
        reply["outsideSpec"] = "Cloudflare's Retry-After on its own 500."
        self.assertEqual(self.problems(reply), [])


REPO = server.Repository(ROOT)
SEARCH_BODY = REPO.request_body_schema("POST", "/search")


class RequestBodyComparisonTest(unittest.TestCase):
    def equal(self, actual: object, expected: object) -> bool:
        return bool(server.json_equal(actual, expected, SEARCH_BODY, REPO.resolve))

    def test_number_fields_compare_by_value(self) -> None:
        self.assertTrue(
            self.equal({"terms": ["a"], "latitude": 0}, {"terms": ["a"], "latitude": 0.0})
        )

    def test_integer_fields_must_be_integers(self) -> None:
        self.assertFalse(self.equal({"terms": ["a"], "depth": 2.0}, {"terms": ["a"], "depth": 2}))
        self.assertTrue(self.equal({"terms": ["a"], "depth": 2}, {"terms": ["a"], "depth": 2}))

    def test_without_a_schema_two_isnt_two_point_zero(self) -> None:
        self.assertFalse(server.json_equal(2.0, 2))


class SpecDerivedTest(unittest.TestCase):
    def test_webhook_headers_come_from_the_spec(self) -> None:
        names = REPO.webhook_headers()
        self.assertIn("X-AlsoAsked-Signature", names)
        self.assertIn("X-AlsoAsked-Timestamp", names)

    def test_reference_paths_come_from_operation_ids(self) -> None:
        paths = server.reference_paths(REPO)
        self.assertEqual(paths["op.getSearch"], [("GET", "/search/{searchId}")])

    def test_the_plain_body_of_an_encoded_one(self) -> None:
        self.assertEqual(
            server.plain_body_of("bodies/encoded/search.json.gz.b64"), "bodies/search.json"
        )


class ApiPrefixTest(unittest.TestCase):
    def prefix(self, client: dict[str, Any]) -> str:
        return str(server.api_prefix_for("0123456789abcdef", client))

    def test_the_default_is_the_version_path(self) -> None:
        self.assertEqual(self.prefix({}), "/s/0123456789abcdef/v1.1")
        self.assertEqual(
            self.prefix({"options": {"baseUrl": "$mockBaseUrl"}}), "/s/0123456789abcdef/v1.1"
        )
        self.assertEqual(
            self.prefix({"options": {"baseUrl": "$closedPortBaseUrl"}}),
            "/s/0123456789abcdef/v1.1",
        )

    def test_a_base_url_built_on_a_placeholder_serves_its_path(self) -> None:
        self.assertEqual(
            self.prefix({"options": {"baseUrl": "$mockSessionUrl/gateway/v1.1"}}),
            "/s/0123456789abcdef/gateway/v1.1",
        )
        self.assertEqual(
            self.prefix({"options": {"baseUrl": "$mockSessionUrl"}}), "/s/0123456789abcdef"
        )

    def test_one_trailing_slash_is_removed(self) -> None:
        self.assertEqual(
            self.prefix({"options": {"baseUrl": "$mockBaseUrl/"}}), "/s/0123456789abcdef/v1.1"
        )

    def test_the_option_wins_over_the_environment_variable(self) -> None:
        client = {
            "env": {"ALSOASKED_BASE_URL": "$mockSessionUrl"},
            "options": {"baseUrl": "$mockSessionUrl/p/v1.1"},
        }
        self.assertEqual(self.prefix(client), "/s/0123456789abcdef/p/v1.1")
        self.assertEqual(
            self.prefix({"env": {"ALSOASKED_BASE_URL": "$mockSessionUrl"}}), "/s/0123456789abcdef"
        )


class AcceptEncodingTest(unittest.TestCase):
    def test_q_values_and_the_wildcard(self) -> None:
        accepts = server.accepts_encoding
        self.assertTrue(accepts("gzip, br", "gzip"))
        self.assertFalse(accepts("gzip;q=0, br", "gzip"))
        self.assertTrue(accepts("*", "zstd"))
        self.assertFalse(accepts("*, zstd;q=0", "zstd"))
        self.assertFalse(accepts("*;q=0", "gzip"))
        self.assertTrue(accepts("gzip;q=0.5", "gzip"))
        self.assertFalse(accepts("", "gzip"))


class RequestCheckTest(unittest.TestCase):
    def start(self) -> None:
        """Open a session on operations/get-account (Python 3.11 has no @override for setUp)."""
        self.mock = server.MockServer(("127.0.0.1", 0), server.Repository(ROOT))
        self.addCleanup(self.mock.server_close)
        self.session = server.Session(
            self.mock, "0123456789abcdef", {"scenario": "operations/get-account"}
        )

    def failures(self, headers: list[tuple[str, str]], query: dict[str, list[str]]) -> list[str]:
        self.start()
        exchange = self.session.exchanges[0]
        exchange.failures = []
        request = server.Request("GET", "/account", headers, b"")
        self.session.check_request(exchange, request, "/account", query)
        return list(exchange.failures)

    def headers(self) -> list[tuple[str, str]]:
        return [
            ("Accept", "application/json"),
            ("User-Agent", "also-asked-go/1.0.0 (go/1.26)"),
            ("X-Api-Key", server.SANDBOX_KEY),
        ]

    def test_a_correct_request_passes(self) -> None:
        self.assertEqual(self.failures(self.headers(), {}), [])

    def test_an_unexpected_query_fails_and_the_key_is_redacted(self) -> None:
        failures = self.failures(self.headers(), {"api_key": [server.SANDBOX_KEY]})
        self.assertEqual(len(failures), 1)
        self.assertNotIn(server.SANDBOX_KEY, failures[0])

    def test_a_repeated_required_header_fails(self) -> None:
        failures = self.failures([*self.headers(), ("Accept", "application/json")], {})
        self.assertEqual(failures, ["header Accept was sent 2 times, expected once"])

    def test_date_is_the_window_start_or_the_last_earlier_one(self) -> None:
        self.start()
        exchange = self.session.exchanges[0]
        window = exchange.spec["request"].get("window")
        self.assertEqual(self.session.virtual_time(exchange), float(window[0]) if window else 0.0)


if __name__ == "__main__":
    unittest.main()
