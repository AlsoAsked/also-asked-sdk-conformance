"""v1 webhook bodies normalise into the v1.1 model, and the checks catch drift."""

from __future__ import annotations

import json
import unittest
from typing import Any

from tools import normalise
from tools.common import ROOT

RECORDED = ROOT / "webhooks" / "bodies" / "server-test"
SEARCHES = ("full-success-depth-3", "partial-failure", "failed", "no-results")


def _result(question: str, *children: dict[str, Any]) -> dict[str, Any]:
    return {"question": question, "answer_excerpt": f"About {question}", "results": list(children)}


def _v1_body(queries: object, status: str = "success") -> dict[str, Any]:
    return {"id": "v1-search", "status": status, "queries": queries}


def _event(body: dict[str, Any]) -> dict[str, Any]:
    return normalise.webhook_event(json.dumps(body).encode())


def _positions(results: list[dict[str, Any]]) -> list[tuple[str, list[int]]]:
    out: list[tuple[str, list[int]]] = []
    for result in results:
        out.append((result["question"], result["position"]))
        out.extend(_positions(result["results"]))
    return out


A11 = _result("a11")
A1 = _result("a1", A11)
A2 = _result("a2")
A = _result("a", A1, A2)
B1 = _result("b1")
B = _result("b", B1)


class V1RootsTest(unittest.TestCase):
    def test_top_level_copies_go_and_positions_follow_the_tree(self) -> None:
        roots = normalise.v1_roots([A, A1, A11, A2, B, B1])
        self.assertEqual(
            _positions(roots),
            [
                ("a", [1]),
                ("a1", [1, 1]),
                ("a11", [1, 1, 1]),
                ("a2", [1, 2]),
                ("b", [2]),
                ("b1", [2, 1]),
            ],
        )

    def test_the_order_v1_lists_copies_in_doesnt_matter(self) -> None:
        roots = normalise.v1_roots([A11, A, B1, A2, A1, B])
        self.assertEqual([root["question"] for root in roots], ["a", "b"])
        self.assertEqual(roots[1]["position"], [2])

    def test_a_root_equal_to_a_nested_result_stays(self) -> None:
        # R1 has the content of B's child B1; B1's top-level copy goes, R1 stays (a multiset).
        cases = (
            ([B1, B, B1], ["b1", "b"]),
            ([B, B1, B1], ["b", "b1"]),
            ([B1, B1, B], ["b1", "b"]),
        )
        for listed, expected in cases:
            with self.subTest(listed=[r["question"] for r in listed]):
                self.assertEqual([r["question"] for r in normalise.v1_roots(listed)], expected)

    def test_identical_top_level_results_keep_the_earliest_as_roots(self) -> None:
        roots = normalise.v1_roots([B1, B, B1, B1])
        self.assertEqual(_positions(roots), [("b1", [1]), ("b", [2]), ("b1", [2, 1]), ("b1", [3])])

    def test_a_plain_tree_keeps_every_result(self) -> None:
        roots = normalise.v1_roots([A, B])
        self.assertEqual([root["question"] for root in roots], ["a", "b"])

    def test_a_root_that_only_shares_a_question_with_a_child_stays(self) -> None:
        # Same question as a child, but another answer: a different subtree, so not a copy.
        other = {**A2, "answer_excerpt": "Another answer"}
        roots = normalise.v1_roots([A, A1, A11, A2, other])
        self.assertEqual([root["question"] for root in roots], ["a", "a2"])


class NormaliseV1Test(unittest.TestCase):
    def test_a_whole_success_keeps_its_queries_as_success(self) -> None:
        event = _event(_v1_body([{"term": "t", "results": [A, A1, A11, A2]}]))
        self.assertEqual(event["format"], "v1")
        self.assertIsNone(event["eventId"])
        self.assertIsNone(event["type"])
        self.assertIsNone(event["environment"])
        query = event["search"]["queries"][0]
        self.assertEqual(query["status"], "success")
        self.assertEqual(query["resultsDepthFirst"], [[1], [1, 1], [1, 1, 1], [1, 2]])

    def test_a_success_keeps_every_query_and_one_without_results_has_no_status(self) -> None:
        empties: list[list[Any] | None] = [None, []]
        for results in empties:
            with self.subTest(results=results):
                body = _v1_body(
                    [{"term": "t", "results": [B, B1]}, {"term": "u", "results": results}]
                )
                search = _event(body)["search"]
                self.assertEqual([q["status"] for q in search["queries"]], ["success", ""])
                self.assertEqual([q["isSuccess"] for q in search["queries"]], [True, False])
                self.assertEqual(search["queries"][1]["results"], [])
                self.assertEqual(search["resultsDepthFirst"], [[1], [1, 1]])
                self.assertTrue(search["isComplete"])

    def test_a_search_that_isnt_success_has_no_queries(self) -> None:
        body = _v1_body([{"term": "t", "results": [B, B1]}], status="error")
        self.assertEqual(_event(body)["search"]["queries"], [])

    def test_queries_null_stays_null_for_completeness(self) -> None:
        search = _event(_v1_body(None, status="some_future_status"))["search"]
        self.assertEqual(search["queries"], [])
        self.assertFalse(search["isComplete"])

    def test_unnormalisable_bodies_are_malformed(self) -> None:
        bodies: list[bytes] = [
            b"",
            b"[1, 2, 3]",
            b"\xff",
            json.dumps(_v1_body("not a list")).encode(),
            json.dumps(_v1_body(["not an object"])).encode(),
            json.dumps(_v1_body([{"term": "t", "results": "x"}])).encode(),
            json.dumps(_v1_body([{"term": "t", "results": [7]}])).encode(),
            json.dumps(_v1_body([{"term": "t", "results": [{"results": {}}]}])).encode(),
            json.dumps({"status": "success", "queries": None}).encode(),
            b"\xef\xbb\xbf" + json.dumps(_v1_body([])).encode(),
        ]
        for body in bodies:
            with (
                self.subTest(body=body[:40]),
                self.assertRaises(normalise.MalformedWebhookBodyError),
            ):
                normalise.webhook_event(body)


class RecordedBodiesTest(unittest.TestCase):
    def test_each_v1_body_is_its_v1_1_body_apart_from_the_v1_differences(self) -> None:
        for search in SEARCHES:
            with self.subTest(search=search):
                v1 = normalise.webhook_event((RECORDED / f"{search}-v1.json").read_bytes())
                v11 = normalise.webhook_event((RECORDED / f"{search}-v1.1.json").read_bytes())
                self.assertEqual(v1, normalise.v1_view_of(v11))

    def test_the_v1_view_keeps_a_partial_failures_queries_without_status(self) -> None:
        v11 = normalise.webhook_event((RECORDED / "partial-failure-v1.1.json").read_bytes())
        self.assertEqual([q["status"] for q in v11["search"]["queries"]], ["success", "error"])
        view = normalise.v1_view_of(v11)
        self.assertEqual([q["status"] for q in view["search"]["queries"]], ["success", ""])
        self.assertEqual(view["search"]["queries"][1]["results"], [])
        self.assertEqual(view["format"], "v1")
        self.assertEqual(v11["format"], "v1.1")

    def test_the_v1_view_of_a_search_that_isnt_success_has_no_queries(self) -> None:
        v11 = normalise.webhook_event((RECORDED / "no-results-v1.1.json").read_bytes())
        self.assertEqual(len(v11["search"]["queries"]), 1)
        self.assertEqual(normalise.v1_view_of(v11)["search"]["queries"], [])


if __name__ == "__main__":
    unittest.main()


class HelpersAndPlaceholdersTest(unittest.TestCase):
    def test_a_results_depth_first_lists_its_descendants_without_itself(self) -> None:
        body = _v1_body([{"term": "t", "results": [A, B]}])
        search = _event(body)["search"]
        root = search["queries"][0]["results"][0]
        self.assertEqual(root["position"], [1])
        self.assertEqual(root["resultsDepthFirst"], [[1, 1], [1, 1, 1], [1, 2]])
        self.assertEqual(root["results"][1]["resultsDepthFirst"], [])
        self.assertEqual(search["resultsDepthFirst"], [[1], [1, 1], [1, 1, 1], [1, 2], [2], [2, 1]])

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
