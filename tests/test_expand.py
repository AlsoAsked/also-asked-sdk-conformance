"""Scenario expansion: patches, fixtures, reply header defaults and request defaults."""

from __future__ import annotations

import copy
import unittest
from typing import Any

from tools import derive, expand, references, scenarios
from tools.common import ROOT, load_json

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

    def test_every_method_expects_no_query_unless_given(self) -> None:
        for method in ("GET", "POST", "DELETE"):
            request = expand.Expander.request({"method": method, "path": "/search"})
            self.assertEqual(request["query"], {}, method)
            self.assertEqual(list(request)[:3], ["method", "path", "query"], method)
        given = expand.Expander.request(
            {"method": "GET", "path": "/search", "query": {"page": "2"}}
        )
        self.assertEqual(given["query"], {"page": "2"})

    def test_a_get_expects_no_body_and_no_key(self) -> None:
        request = expand.Expander.request({"method": "GET", "path": "/account"})
        self.assertIsNone(request["body"])
        self.assertIn("Idempotency-Key", request["headers"]["forbidden"])


class DeriveTest(unittest.TestCase):
    def _scenario(self) -> dict[str, Any]:
        document: dict[str, Any] = load_json(
            ROOT / "scenarios" / "expanded" / "errors" / "api-access-disabled.json"
        )
        return document

    def test_an_error_gets_the_values_its_script_gives_it(self) -> None:
        scenario = self._scenario()
        error = scenario["expect"]["steps"]["s1"]["error"]
        expected = {name: error[name] for name in ("rayId", "rateLimit", "requestIds", "attempts")}
        for name in expected:
            del error[name]
        derive.fill(scenario)
        self.assertEqual({name: error[name] for name in expected}, expected)

    def test_a_stated_value_is_left_for_the_check_to_compare(self) -> None:
        scenario = self._scenario()
        error = scenario["expect"]["steps"]["s1"]["error"]
        error["rayId"] = "8f00000000000009-LHR"
        derive.fill(scenario)
        self.assertEqual(error["rayId"], "8f00000000000009-LHR")
        self.assertIn("error.rayId", "\n".join(references.check(scenario, "test")))

    def test_a_succeeding_step_gets_the_meta_its_script_gives_it(self) -> None:
        scenario: dict[str, Any] = load_json(
            ROOT / "scenarios" / "expanded" / "operations" / "get-account.json"
        )
        outcome = scenario["expect"]["steps"]["s1"]
        expected = {
            name: value
            for name, value in outcome["meta"].items()
            if name not in {"present", "absent"}
        }
        del outcome["meta"]
        derive.fill(scenario)
        self.assertEqual(outcome["meta"], expected)
        self.assertEqual(references.check(scenario, "test"), [])

    def test_a_shared_expectation_is_filled_only_when_every_variant_agrees(self) -> None:
        scenario = self._scenario()
        error = scenario["expect"]["steps"]["s1"]["error"]
        del error["rayId"]
        other = copy.deepcopy(scenario["exchanges"])
        other[0]["reply"]["headers"] = [
            [name, "8f00000000000009-LHR" if name == "CF-Ray" else value]
            for name, value in other[0]["reply"]["headers"]
        ]
        scenario["cases"] = {"other-ray": {"exchanges": other}}
        derive.fill(scenario)
        self.assertNotIn("rayId", error)

    def test_a_parallel_call_gets_what_every_lane_it_could_take_gives(self) -> None:
        scenario: dict[str, Any] = load_json(
            ROOT
            / "scenarios"
            / "expanded"
            / "parallel"
            / "concurrent-perform-search-distinct-keys.json"
        )
        for step in ("p1", "p2", "p3"):
            scenario["expect"]["steps"][step]["meta"] = {"idempotencyKey": "$uuid4"}
        derive.fill(scenario)
        meta = scenario["expect"]["steps"]["p1"]["meta"]
        # Each lane sends its own request ID and Ray ID, so neither is derived nor absent.
        self.assertNotIn("requestId", meta)
        self.assertNotIn("rayId", meta)
        self.assertNotIn("absent", meta)
        self.assertEqual((meta["credits"], meta["replayed"]), (995, False))

    def test_a_lane_its_search_id_fixes_gets_its_own_values(self) -> None:
        scenario: dict[str, Any] = load_json(
            ROOT / "scenarios" / "expanded" / "parallel" / "concurrent-wait-for-search.json"
        )
        for step in ("p1", "p2"):
            del scenario["expect"]["steps"][step]["meta"]
        derive.fill(scenario)
        self.assertEqual(
            scenario["expect"]["steps"]["p2"]["meta"]["requestId"],
            "req_00000000000000000000000000000003",
        )

    def test_a_header_given_twice_is_repeated(self) -> None:
        reply = expand.expander().reply(
            {**ACCOUNT_REPLY, "headers": [["X-Request-Id", "req_a"], ["X-Request-Id", "req_b"]]},
            method="GET",
            path="/account",
            n=1,
            server_now=0,
            where="test",
        )
        ids = [value for name, value in reply["headers"] if name == "X-Request-Id"]
        self.assertEqual(ids, ["req_a", "req_b"])

    def test_an_error_gets_the_request_id_sentence(self) -> None:
        scenario = self._scenario()
        error = scenario["expect"]["steps"]["s1"]["error"]
        error["messageContains"] = ["Your API access has been disabled"]
        derive.fill(scenario)
        self.assertEqual(
            error["messageContains"],
            [
                "Your API access has been disabled",
                "Request IDs: req_00000000000000000000000000000001.",
            ],
        )
        self.assertEqual(references.check(scenario, "test"), [])

    def test_a_sentence_whose_time_the_script_doesnt_fix_is_left_out(self) -> None:
        scenario: dict[str, Any] = load_json(
            ROOT / "scenarios" / "expanded" / "edge" / "reset-on-get-search.json"
        )
        error = scenario["expect"]["steps"]["s1"]["error"]
        del error["messageContains"]
        fixed = copy.deepcopy(scenario)
        derive.fill(fixed)
        sentence = (
            "No response; last attempt sent at 2026-12-01T12:00:00Z, "
            "GET /search/9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba."
        )
        self.assertEqual(fixed["expect"]["steps"]["s1"]["error"]["messageContains"], [sentence])
        for window in (None, [0.5, 1.5]):
            loose = copy.deepcopy(scenario)
            request = loose["exchanges"][0]["request"]
            if window is None:
                del request["window"]
            else:
                request["window"] = window
            derive.fill(loose)
            self.assertNotIn("messageContains", loose["expect"]["steps"]["s1"]["error"])

    def test_cause_and_serialisation_keys_on_outcome_unknown_and_reset_errors(self) -> None:
        scenario: dict[str, Any] = load_json(
            ROOT / "scenarios" / "expanded" / "safety" / "safe-resend-from-error.json"
        )
        error = scenario["expect"]["steps"]["s1"]["error"]
        for key in derive.CAUSE_KEYS:
            del error[key]
        derive.fill(scenario)
        self.assertIs(error["hasCause"], True)
        self.assertEqual(error["serialisedDrops"], ["cause"])
        self.assertIn("searchInputs", error["serialisedKeeps"])
        self.assertEqual(error["searchInputsOmit"], [error["idempotencyKey"]])
        reset: dict[str, Any] = load_json(
            ROOT / "scenarios" / "expanded" / "edge" / "reset-on-get-search.json"
        )
        connection = reset["expect"]["steps"]["s1"]["error"]
        self.assertEqual(connection["serialisedKeeps"], ["requestIds", "attempts"])
        self.assertNotIn("searchInputsOmit", connection)

    def test_a_cause_key_on_a_class_without_a_cause_fails_the_check(self) -> None:
        scenario = self._scenario()
        error = scenario["expect"]["steps"]["s1"]["error"]
        error["hasCause"] = True
        error["serialisedKeeps"] = ["searchInputs"]
        problems = "\n".join(references.check(scenario, "test"))
        self.assertIn("hasCause is stated", problems)
        self.assertIn("serialisedKeeps names searchInputs", problems)


if __name__ == "__main__":
    unittest.main()


class PatternSyntaxTest(unittest.TestCase):
    def test_only_the_shared_syntax_passes(self) -> None:
        foreign = ["(?i)wait_?timeout", "(?<name>x)", r"\Aalso", r"x\z", r"\p{L}", "[[:alpha:]]"]
        shared = ["[Ww]ait_?[Tt]imeout", "^also-asked-python/[0-9]+", r"\(python/3\)"]
        for pattern in foreign:
            with self.subTest(pattern=pattern):
                self.assertIsNotNone(scenarios.FOREIGN_PATTERN.search(pattern))
        for pattern in shared:
            with self.subTest(pattern=pattern):
                self.assertIsNone(scenarios.FOREIGN_PATTERN.search(pattern))
