"""v1 webhook bodies normalise into the v1.1 model (plan 2.11), and the checks catch drift."""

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

    def test_a_query_without_results_empties_the_queries(self) -> None:
        empties: list[list[Any] | None] = [None, []]
        for results in empties:
            with self.subTest(results=results):
                body = _v1_body(
                    [{"term": "t", "results": [B, B1]}, {"term": "u", "results": results}]
                )
                search = _event(body)["search"]
                self.assertEqual(search["queries"], [])
                self.assertEqual(search["resultsDepthFirst"], [])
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

    def test_the_v1_view_drops_the_queries_of_a_partial_failure(self) -> None:
        v11 = normalise.webhook_event((RECORDED / "partial-failure-v1.1.json").read_bytes())
        self.assertEqual(len(v11["search"]["queries"]), 2)
        view = normalise.v1_view_of(v11)
        self.assertEqual(view["search"]["queries"], [])
        self.assertEqual(view["format"], "v1")
        self.assertEqual(v11["format"], "v1.1")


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
