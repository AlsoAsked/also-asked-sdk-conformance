"""Scenario expansion: patches, fixtures, reply header defaults and request defaults."""

from __future__ import annotations

import unittest
from typing import Any

from tools import expand

ACCOUNT_REPLY: dict[str, Any] = {"status": 200, "body": {"fixture": "account"}}


def _reply(reply: dict[str, Any], method: str = "GET", path: str = "/account") -> dict[str, Any]:
    return expand.expander().reply(
        reply, method=method, path=path, n=2, server_now=1796126400, where="test"
    )


class PatchTest(unittest.TestCase):
    def test_add_replace_remove(self) -> None:
        value = {"a": [1, 2, 3], "b": {"c": None}}
        patched = expand.apply_patch(
            value,
            [
                {"op": "remove", "path": "/a/0"},
                {"op": "add", "path": "/a/-", "value": 4},
                {"op": "replace", "path": "/b/c", "value": "x"},
                {"op": "add", "path": "/d~1e", "value": None},
            ],
        )
        self.assertEqual(patched, {"a": [2, 3, 4], "b": {"c": "x"}, "d/e": None})
        self.assertEqual(value["a"], [1, 2, 3])

    def test_replace_needs_an_existing_member(self) -> None:
        with self.assertRaises(expand.ExpandError):
            expand.apply_patch({"a": 1}, [{"op": "replace", "path": "/b", "value": 2}])

    def test_move_isnt_supported(self) -> None:
        with self.assertRaises(expand.ExpandError):
            expand.apply_patch({"a": 1}, [{"op": "move", "from": "/a", "path": "/b"}])


class ReplyDefaultsTest(unittest.TestCase):
    def test_a_200_gets_the_declared_headers(self) -> None:
        reply = _reply(ACCOUNT_REPLY)
        self.assertEqual(
            reply["headers"],
            [
                ["Content-Type", "application/json"],
                ["X-Request-Id", expand.request_id(2)],
                # GET /account: the header is the account's own credits (110 in the spec example).
                ["X-AlsoAsked-Credits", "110"],
                ["X-RateLimit-Limit", "200"],
                ["X-RateLimit-Remaining", "199"],
                ["X-RateLimit-Reset", "1796126700"],
                ["CF-Ray", expand.ray_id(2)],
            ],
        )
        self.assertEqual(reply["body"]["json"]["id"], "6G8QgoK9ar0E1pB7Rl0LN5mxljdAvBWb")

    def test_a_429_needs_retry_after_decided(self) -> None:
        with self.assertRaisesRegex(expand.ExpandError, "(?i)retry-after"):
            _reply({"status": 429, "body": {"fixture": "rate-limit-exceeded"}})
        reply = _reply(
            {
                "status": 429,
                "headers": [["Retry-After", "3"]],
                "body": {"fixture": "rate-limit-exceeded"},
            }
        )
        names = [name for name, _ in reply["headers"]]
        self.assertNotIn("X-AlsoAsked-Credits", names)
        self.assertIn(["X-RateLimit-Remaining", "0"], reply["headers"])
        self.assertEqual(reply["headers"][-1], ["Retry-After", "3"])

    def test_a_given_header_replaces_its_default_in_place(self) -> None:
        reply = _reply({**ACCOUNT_REPLY, "headers": [["x-request-id", "req_given"]]})
        self.assertEqual(reply["headers"][1], ["x-request-id", "req_given"])

    def test_omitting_a_header_that_isnt_a_default_fails(self) -> None:
        with self.assertRaisesRegex(expand.ExpandError, "(?i)retry-after"):
            _reply({**ACCOUNT_REPLY, "omitHeaders": ["Retry-After"]})

    def test_date_can_be_omitted(self) -> None:
        reply = _reply({**ACCOUNT_REPLY, "omitHeaders": ["Date"]})
        self.assertNotIn("date", [name.lower() for name, _ in reply["headers"]])
        self.assertEqual(reply["omitHeaders"], ["Date"])

    def test_a_status_outside_the_spec_needs_a_reason(self) -> None:
        with self.assertRaisesRegex(expand.ExpandError, "outsideSpec"):
            _reply({"status": 302, "headers": [["Location", "https://elsewhere.example/"]]})
        reply = _reply({"status": 302, "outsideSpec": "redirect", "body": None})
        self.assertEqual(reply["headers"], [["CF-Ray", expand.ray_id(2)]])


class RequestDefaultsTest(unittest.TestCase):
    def test_a_post_key_is_required_once(self) -> None:
        request = expand.Expander.request(
            {
                "method": "POST",
                "path": "/search",
                "headers": {"required": {"Idempotency-Key": "$uuid4"}},
            }
        )
        self.assertEqual(request["headers"]["exactlyOnce"], ["Idempotency-Key"])
        self.assertEqual(request["headers"]["required"]["Idempotency-Key"], "$uuid4")
        self.assertNotIn("body", request)

    def test_a_get_expects_no_body_and_no_key(self) -> None:
        request = expand.Expander.request({"method": "GET", "path": "/account"})
        self.assertIsNone(request["body"])
        self.assertIn("Idempotency-Key", request["headers"]["forbidden"])


if __name__ == "__main__":
    unittest.main()
