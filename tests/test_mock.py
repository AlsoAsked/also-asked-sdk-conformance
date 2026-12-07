"""Mock server helpers: generated bodies, schema-aware comparison and spec-derived names."""

from __future__ import annotations

import importlib.util
import json
import unittest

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


if __name__ == "__main__":
    unittest.main()
