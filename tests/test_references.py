"""The reference checks catch expectations that contradict their own script."""

from __future__ import annotations

import unittest
from typing import Any

from tools import references
from tools.common import ROOT, load_json, reply_headers


def _scenario(scenario_id: str) -> dict[str, Any]:
    document: dict[str, Any] = load_json(ROOT / "scenarios" / "expanded" / f"{scenario_id}.json")
    return document


def _problems(scenario: dict[str, Any]) -> str:
    return "\n".join(references.check(scenario, "test"))


class ReferencesTest(unittest.TestCase):
    def test_unknown_step_arguments_are_checked(self) -> None:
        from tools import scenarios  # noqa: PLC0415 - jsonschema is a dev dependency

        scenario = _scenario("operations/get-account")
        scenario["steps"][0]["args"] = {"waitTimeoutExtra": {"seconds": 1}}
        checker = scenarios.Checker()
        checker._check_references("x", scenario)  # noqa: SLF001 - the rule under test
        self.assertIn(
            "x: step s1: unknown argument(s) waitTimeoutExtra",
            "\n".join(checker.problems),
        )

    def test_case_level_references_are_checked(self) -> None:
        from tools import scenarios  # noqa: PLC0415 - jsonschema is a dev dependency

        scenario = _scenario("operations/get-account")
        scenario["cases"] = {
            "unknown-step": {"expect": {"steps": {"s9": {}}}},
            "unknown-distinct": {
                "expect": {
                    "steps": scenario["expect"]["steps"],
                    "distinctIdempotencyKeys": ["ghost"],
                }
            },
            "unknown-keyed-exchange": {
                "exchanges": [
                    {
                        "id": "x1",
                        "step": "s1",
                        "request": {"sameIdempotencyKeyAs": "nope"},
                    }
                ],
                "expect": scenario["expect"],
            },
        }
        checker = scenarios.Checker()
        checker._check_case_references("x", scenario)  # noqa: SLF001 - the rule under test
        problems = "\n".join(checker.problems)
        self.assertIn("x case unknown-step: expect.steps names unknown step s9", problems)
        self.assertIn(
            "x case unknown-distinct: distinctIdempotencyKeys names unknown exchange ghost",
            problems,
        )
        self.assertIn(
            "x case unknown-keyed-exchange: exchange x1: sameIdempotencyKeyAs nope "
            "isn't an earlier exchange",
            problems,
        )

    def test_the_committed_scenarios_pass(self) -> None:
        for path in sorted((ROOT / "scenarios" / "expanded").rglob("*.json")):
            with self.subTest(path=path.name):
                self.assertEqual(references.check(load_json(path), path.name), [])

    def test_a_window_off_the_backoff_fails(self) -> None:
        scenario = _scenario("faults/reset-before-write")
        scenario["exchanges"][1]["request"]["window"] = [1, 1.01]
        self.assertIn("timing model gives 0.5", _problems(scenario))

    def test_a_poll_off_the_schedule_fails(self) -> None:
        scenario = _scenario("operations/perform-search-multi-term")
        scenario["exchanges"][3]["request"]["window"] = [30, 30.01]
        self.assertIn("timing model gives 35", _problems(scenario))

    def test_a_409_wait_off_the_formula_fails(self) -> None:
        scenario = _scenario("safety/conflict-until-wait-timeout")
        scenario["exchanges"][2]["request"]["window"] = [2, 2.01]
        self.assertIn("timing model gives 3", _problems(scenario))

    def test_a_meta_request_id_from_another_exchange_fails(self) -> None:
        scenario = _scenario("faults/reset-before-write")
        scenario["expect"]["steps"]["s1"]["meta"]["requestId"] = "req_" + "0" * 31 + "1"
        self.assertIn("meta.requestId", _problems(scenario))

    def test_a_reset_at_that_isnt_the_header_fails(self) -> None:
        scenario = _scenario("operations/get-account")
        scenario["expect"]["steps"]["s1"]["meta"]["rateLimit"]["resetAt"] = "2025-12-01T12:05:00Z"
        self.assertIn("rateLimit.resetAt", _problems(scenario))

    def test_header_integers_above_the_old_caps_are_usable(self) -> None:
        scenario = _scenario("operations/get-account")
        reply = scenario["exchanges"][0]["reply"]
        for pair in reply["headers"]:
            name = pair[0].lower()
            if name == "x-ratelimit-limit":
                pair[1] = str(2**53)
            elif name == "x-ratelimit-remaining":
                pair[1] = str(2**53 - 1)
            elif name == "x-alsoasked-credits":
                pair[1] = str(2**53)
        meta = scenario["expect"]["steps"]["s1"]["meta"]
        meta["credits"] = 2**53
        meta["rateLimit"]["limit"] = 2**53
        meta["rateLimit"]["remaining"] = 2**53 - 1
        self.assertEqual(_problems(scenario), "")

    def test_retry_after_follows_the_header(self) -> None:
        scenario = _scenario("clock/rate-limit-beyond-max-retry-wait")
        scenario["expect"]["steps"]["s1"]["error"]["retryAfter"] = 31
        self.assertIn("error.retryAfter", _problems(scenario))

    def test_present_and_absent_cover_every_name(self) -> None:
        scenario = _scenario("wire/slow-headers")
        scenario["expect"]["steps"]["s1"]["error"]["absent"].remove("rayId")
        self.assertIn("present or absent for rayId", _problems(scenario))

    def test_a_present_name_the_class_lacks_fails(self) -> None:
        scenario = _scenario("safety/conflict-until-wait-timeout")
        contract = references.Contract()
        contract.fields["SearchOutcomeUnknownError"].discard("credits")
        problems = "\n".join(references.check(scenario, "test", contract))
        self.assertIn("SearchOutcomeUnknownError doesn't have", problems)

    def test_a_past_retry_after_date_is_zero_and_a_malformed_one_unusable(self) -> None:
        self.assertEqual(
            references.retry_after_seconds("Tue, 01 Dec 2026 11:59:00 GMT", 1796126400), 0
        )
        self.assertEqual(references.retry_after_seconds("30", 0), 30)
        self.assertIsNone(references.retry_after_seconds("\u0663\u0660", 0))
        self.assertIsNone(references.retry_after_seconds("soon", 0))
        # The standard HTTP-date parser accepts all three RFC 9110 forms.
        self.assertEqual(
            references.retry_after_seconds("Tuesday, 01-Dec-26 12:00:30 GMT", 1796126400), 30
        )
        self.assertEqual(references.retry_after_seconds("Tue Dec  1 12:00:30 2026", 1796126400), 30)

    def test_retries_follow_max_retries_and_max_retry_wait(self) -> None:
        scenario = _scenario("lifecycle/poll-three-typed-500")
        scenario["client"]["options"]["maxRetries"] = 1
        self.assertIn("retry 2 is beyond maxRetries 1", _problems(scenario))
        scenario = _scenario("lifecycle/poll-three-typed-500")
        scenario["client"]["options"]["maxRetries"] = 3
        self.assertIn("the script ends here, but the SDK retries", _problems(scenario))
        scenario = _scenario("clock/rate-limit-within-max-retry-wait")
        scenario["client"]["options"]["maxRetryWait"] = {"seconds": 1}
        self.assertIn("beyond maxRetryWait 1 s", _problems(scenario))

    def test_a_polls_429s_dont_count_against_max_retries(self) -> None:
        scenario = _scenario("rate-limits/429-during-wait")
        case = scenario["cases"]["three-429s-on-one-poll"]
        merged = {**scenario, **{k: v for k, v in case.items() if k != "description"}}
        self.assertEqual(_problems(merged), "")
        merged["steps"][0]["call"] = "op.getSearch"
        self.assertIn("retry 3 is beyond maxRetries 2", _problems(merged))

    def test_a_reply_the_table_never_retries_isnt_retried(self) -> None:
        scenario = _scenario("faults/reset-before-write")
        scenario["exchanges"][0]["reply"] = {"status": 401, "headers": [], "body": None}
        self.assertIn("a 401 is never retried", _problems(scenario))

    def test_no_attempt_starts_past_the_calls_bound(self) -> None:
        scenario = _scenario("idempotency/conflict-exhaustion-start-search")
        extra = {**scenario["exchanges"][-1], "id": "x5"}
        extra["request"] = {**extra["request"], "window": [17, 17.01]}
        scenario["exchanges"].append(extra)
        self.assertIn("past the call's bound at 15", _problems(scenario))

    def test_a_bound_that_cuts_a_retry_sleep_gives_its_class(self) -> None:
        scenario = _scenario("lifecycle/typed-500-deadline-cut")
        scenario["expect"]["steps"]["s1"]["error"]["class"] = "ServerError"
        self.assertIn(
            "a bound that cuts a retry sleep calls for ApiTimeoutError", _problems(scenario)
        )

    def test_a_page_one_200_doesnt_make_the_search_id_known(self) -> None:
        base = _scenario("faults/failures-on-iterate-searches-page-2")
        scenario = references.merge_case(base, base["cases"]["three-typed-500s"])
        scenario.pop("cases", None)
        scenario["steps"][0]["args"]["deadline"] = {"seconds": 0.3}
        scenario["exchanges"] = scenario["exchanges"][:2]
        scenario["expect"] = {
            "steps": {"s1": {"error": {"class": "ApiTimeoutError", "retryable": True}}},
            "elapsed": {"min": 0.3, "max": 0.35},
        }
        self.assertNotIn("calls for", _problems(scenario))
        scenario["expect"]["steps"]["s1"]["error"]["class"] = "SearchWaitTimeoutError"
        self.assertIn("calls for ApiTimeoutError", _problems(scenario))

    def test_a_stalled_2xx_post_doesnt_make_the_search_id_known(self) -> None:
        base = _scenario("faults/post-undecodable-2xx-then-replay")
        scenario = references.merge_case(base, base["cases"]["stalled-body"])
        scenario.pop("cases", None)
        scenario["steps"][0]["args"]["waitTimeout"] = {"seconds": 1.8}
        scenario["exchanges"][1]["reply"] = {
            "status": 500,
            "body": {"fixture": "internal-server"},
        }
        scenario["expect"] = {
            "steps": {"s1": {"error": {"class": "SearchOutcomeUnknownError", "retryable": False}}},
            "elapsed": {"min": 1.8, "max": 1.85},
        }
        self.assertNotIn("calls for", _problems(scenario))
        scenario["expect"]["steps"]["s1"]["error"]["class"] = "SearchWaitTimeoutError"
        self.assertIn("calls for SearchOutcomeUnknownError", _problems(scenario))

    def test_poll_gaps_count_from_the_response_arrival(self) -> None:
        scenario = _scenario("lifecycle/poll-gap-from-slow-response")
        self.assertEqual(_problems(scenario), "")
        scenario["exchanges"][1]["request"]["window"] = [5, 5.01]
        self.assertIn("timing model gives 65", _problems(scenario))

    def test_each_parallel_call_is_checked_against_its_own_lane(self) -> None:
        scenario = _scenario("parallel/concurrent-wait-for-search")
        self.assertEqual(_problems(scenario), "")
        scenario["exchanges"][1]["request"]["window"] = [15, 15.01]
        self.assertIn("exchange x2: window starts at 15", _problems(scenario))
        scenario = _scenario("parallel/concurrent-wait-for-search")
        scenario["expect"]["steps"]["p2"]["meta"]["requestId"] = "req_" + "0" * 31 + "2"
        self.assertIn("expect.steps.p2.meta.requestId", _problems(scenario))

    def test_replayed_and_the_key_follow_the_post(self) -> None:
        scenario = _scenario("rate-limits/429-during-wait")
        self.assertEqual(_problems(scenario), "")
        scenario["expect"]["steps"]["s1"]["meta"]["present"] = ["idempotencyKey"]
        self.assertIn(
            "meta.idempotencyKey is expected, but the call sent no POST", _problems(scenario)
        )
        posted = _scenario("idempotency/replay")
        posted["expect"]["steps"]["s1"]["meta"]["absent"] = ["idempotencyKey"]
        self.assertIn("absent lists idempotencyKey, but the call sent a POST", _problems(posted))

    def test_a_case_merges_its_client_one_level_deep(self) -> None:
        scenario = {
            "client": {"apiKey": "k", "options": {"environment": "sandbox", "maxRetries": 0}},
            "exchanges": ["base"],
            "expect": {"steps": {}},
            "cases": {"c": {}},
        }
        merged = references.merge_case(scenario, {"client": {"options": {"maxRetries": 1}}})
        self.assertEqual(merged["client"], {"apiKey": "k", "options": {"maxRetries": 1}})
        self.assertEqual(merged["exchanges"], ["base"])
        self.assertNotIn("cases", merged)
        replaced = references.merge_case(
            scenario, {"exchanges": [], "expect": {"steps": {"s": {}}}}
        )
        self.assertEqual((replaced["exchanges"], replaced["expect"]), ([], {"steps": {"s": {}}}))

    def test_date_without_a_window_takes_the_last_earlier_window_across_steps(self) -> None:
        scenario = _scenario("decoding/2xx-without-id")
        refs = references.ScenarioReferences(references.Contract(), scenario, "test")
        exchanges = refs.step_exchanges("s2")
        scenario["exchanges"][0]["request"]["window"] = [7, 7.01]
        self.assertEqual(refs.server_time(exchanges, 0), refs.server_start + 7)

    def test_jitter_draws_repeat_the_last_value_and_backoff_counts_the_429(self) -> None:
        scenario = _scenario("clock/jitter-draw-order")
        self.assertEqual(_problems(scenario), "")
        scenario["random"] = [0.5, 0.25, 0.5]
        self.assertIn("timing model gives 5.75", _problems(scenario))

    def test_a_429_without_a_usable_retry_after_backs_off(self) -> None:
        scenario = _scenario("clock/rate-limit-within-max-retry-wait")
        reply = scenario["exchanges"][0]["reply"]
        reply["headers"] = [[n, "soon" if n == "Retry-After" else v] for n, v in reply["headers"]]
        self.assertIn("timing model gives 0.5", _problems(scenario))

    def test_a_poll_failure_counts_only_its_own_attempts(self) -> None:
        scenario = _scenario("operations/perform-search-multi-term")
        last = scenario["exchanges"][-1]
        last["reply"] = {"status": 500, "headers": [], "body": None}
        scenario["expect"]["steps"]["s1"] = {
            "error": {
                "class": "ServerError",
                "retryable": True,
                "attempts": 1,
                "present": [],
                "absent": ["requestId", "rayId", "credits", "rateLimit", "retryAfter"],
            }
        }
        self.assertNotIn("error.attempts", _problems(scenario))

    def test_a_retry_after_date_without_date_uses_the_local_clock(self) -> None:
        scenario = _scenario("rate-limits/http-date-without-date-header")
        scenario["clock"]["serverOffset"] = 120
        self.assertEqual(_problems(scenario), "")
        del scenario["exchanges"][0]["reply"]["omitHeaders"]
        self.assertIn("timing model gives 0", _problems(scenario))

    def test_a_delete_counts_only_its_own_attempts(self) -> None:
        scenario = _scenario("lifecycle/delete-not-found-after-lost-response-unconfirmed")
        self.assertEqual(_problems(scenario), "")
        scenario["expect"]["steps"]["s1"]["error"]["attempts"] = 3
        self.assertIn("error.attempts is 3; the script gives 2", _problems(scenario))
        confirmed = _scenario("lifecycle/delete-not-found-after-lost-response-confirmed")
        confirmed["expect"]["steps"]["s1"]["value"]["requestId"] = "req_" + "0" * 31 + "3"
        self.assertIn("meta.requestId", _problems(confirmed))

    def test_an_error_takes_its_fields_from_the_failing_requests_attempts(self) -> None:
        scenario = _scenario("lifecycle/poll-faults-after-success")
        self.assertEqual(_problems(scenario), "")
        error = scenario["expect"]["steps"]["s1"]["error"]
        error["requestId"] = "req_" + "0" * 31 + "2"
        self.assertIn("error.requestId is expected, but", _problems(scenario))
        error.pop("requestId")
        error["present"], error["absent"] = (
            ["credits"],
            ["requestId", "rayId", "rateLimit", "retryAfter"],
        )
        self.assertIn(
            "present lists credits, which the last response doesn't send", _problems(scenario)
        )

    def test_retry_before_is_the_first_attempt_plus_a_day(self) -> None:
        scenario = _scenario("safety/outcome-unknown-after-ambiguous-post")
        scenario["expect"]["steps"]["s1"]["error"]["retryBefore"] = "2026-12-02T12:00:01Z"
        self.assertIn("retryBefore must be 2026-12-02T12:00:00Z", _problems(scenario))

    def test_attempts_count_the_failing_request(self) -> None:
        scenario = _scenario("safety/outcome-unknown-after-ambiguous-post")
        scenario["expect"]["steps"]["s1"]["error"]["attempts"] = 2
        self.assertIn("error.attempts is 2; the script gives 3", _problems(scenario))


def _mutated(scenario_id: str, edit: Any) -> str:  # noqa: ANN401 - a callable that edits in place
    scenario = _scenario(scenario_id)
    edit(scenario)
    return _problems(scenario)


def _set(path: list[Any], value: object) -> Any:  # noqa: ANN401
    def edit(scenario: dict[str, Any]) -> None:
        node: Any = scenario
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return edit


BEYOND_ERROR = ["expect", "steps", "s1", "error"]
UNKNOWN_ERROR = ["expect", "steps", "s1", "error"]


class DecisionsTest(unittest.TestCase):
    def test_the_classification_follows_the_last_reply(self) -> None:
        sid = "clock/rate-limit-beyond-max-retry-wait"
        self.assertIn(
            "retryable is False", _mutated(sid, _set([*BEYOND_ERROR, "retryable"], False))
        )
        self.assertIn(
            "calls for RateLimitError", _mutated(sid, _set([*BEYOND_ERROR, "class"], "ApiError"))
        )
        self.assertIn(
            "type is 'internal_server'",
            _mutated(sid, _set([*BEYOND_ERROR, "type"], "internal_server")),
        )
        self.assertIn("statusCode is 500", _mutated(sid, _set([*BEYOND_ERROR, "statusCode"], 500)))

    def test_an_ambiguous_post_ends_in_outcome_unknown(self) -> None:
        sid = "safety/outcome-unknown-after-ambiguous-post"
        self.assertIn(
            "calls for SearchOutcomeUnknownError",
            _mutated(sid, _set([*UNKNOWN_ERROR, "class"], "ServerError")),
        )
        self.assertIn("retryable is True", _mutated(sid, _set([*UNKNOWN_ERROR, "retryable"], True)))

    def test_retries_after_an_ambiguous_attempt_send_async_and_the_same_key(self) -> None:
        sid = "safety/outcome-unknown-after-ambiguous-post"
        body = ["exchanges", 1, "request", "body", "json", "async"]
        self.assertIn("POST sends async true", _mutated(sid, _set(body, False)))

        def new_key(scenario: dict[str, Any]) -> None:
            request = scenario["exchanges"][2]["request"]
            del request["sameIdempotencyKeyAs"]
            request["headers"]["required"]["Idempotency-Key"] = "$uuid4"

        self.assertIn("must reuse x1's key", _mutated(sid, new_key))

    def test_a_post_cut_by_its_time_to_headers_limit_is_ambiguous(self) -> None:
        sid = "faults/reset-after-write-replay"

        def timed_out_first_post(scenario: dict[str, Any]) -> None:
            first, retry = scenario["exchanges"]
            first["reply"] = {**retry["reply"], "delayHeaders": 200}
            retry["request"]["window"] = [130.5, 130.51]

        self.assertNotIn("sends async", _mutated(sid, timed_out_first_post))

        def retry_without_async(scenario: dict[str, Any]) -> None:
            timed_out_first_post(scenario)
            scenario["exchanges"][1]["request"]["body"]["json"]["async"] = False

        self.assertIn(
            "after an ambiguous attempt, POST sends async true",
            _mutated(sid, retry_without_async),
        )

    def test_a_polls_429_doesnt_advance_the_backoff_of_a_later_retry(self) -> None:
        def retried_after_429(retry_at: float) -> Any:  # noqa: ANN401
            def edit(scenario: dict[str, Any]) -> None:
                _, rate_limited, final = scenario["exchanges"]
                failed = {
                    "id": "x2b",
                    "step": rate_limited["step"],
                    "request": {**rate_limited["request"], "window": [95, 95.01]},
                    "reply": {"status": 500, "body": {"json": {"status": "internal_server"}}},
                }
                final["request"]["window"] = [retry_at, retry_at + 0.01]
                scenario["exchanges"].insert(2, failed)

            return edit

        sid = "rate-limits/429-during-wait"
        self.assertNotIn("timing model", _mutated(sid, retried_after_429(95.5)))
        self.assertIn("the timing model gives 95.5", _mutated(sid, retried_after_429(96)))

    def test_an_expected_field_the_class_lacks_fails(self) -> None:
        sid = "idempotency/outcome-rule-last-validation"
        scenario = _scenario(sid)
        scenario["expect"]["steps"]["s1"]["error"]["fieldErrors"] = []
        scenario["expect"]["steps"]["s1"]["error"]["class"] = "IdempotencyKeyMismatchError"
        self.assertIn("has no such field", _problems(scenario))

    def test_replayed_is_a_value_that_is_false_without_a_post(self) -> None:
        sid = "rate-limits/429-during-wait"
        meta = ["expect", "steps", "s1", "meta", "replayed"]
        self.assertEqual(_mutated(sid, _set(meta, False)), "")
        self.assertIn("replayed is True", _mutated(sid, _set(meta, True)))

    def test_two_exchanges_that_send_one_request_id_fail(self) -> None:
        def same_id(scenario: dict[str, Any]) -> None:
            for exchange in scenario["exchanges"][:2]:
                headers = [
                    h for h in exchange["reply"].get("headers", []) if h[0] != "X-Request-Id"
                ]
                exchange["reply"]["headers"] = [*headers, ["X-Request-Id", "req_" + "0" * 31 + "1"]]

        self.assertIn("repeats exchange x1's", _mutated("faults/failures-on-get-search", same_id))

    def test_a_ray_id_comes_from_the_header_else_a_cloudflare_json_body(self) -> None:
        from tools.messages import reply_ray_id  # noqa: PLC0415

        body = {"json": {"ray_id": "8f0000000000ffff"}}
        self.assertEqual(reply_ray_id({"headers": [], "body": body}), "8f0000000000ffff")
        header = [["CF-Ray", "8f00000000000001-LHR"]]
        self.assertEqual(reply_ray_id({"headers": header, "body": body}), "8f00000000000001-LHR")
        self.assertIsNone(reply_ray_id({"headers": [], "body": {"json": {}}}))

    def test_a_bound_that_cuts_a_sleep_calls_for_the_class_the_id_decides(self) -> None:
        sid = "lifecycle/wait-timeout-cuts-poll-retry-sleep"
        wrong = _mutated(sid, _set(["expect", "steps", "s1", "error", "class"], "ApiTimeoutError"))
        self.assertIn("calls for SearchWaitTimeoutError", wrong)
        sid = "lifecycle/typed-500-wait-timeout-cut"
        wrong = _mutated(
            sid, _set(["expect", "steps", "s1", "error", "class"], "SearchWaitTimeoutError")
        )
        self.assertIn("calls for ApiTimeoutError", wrong)

    def test_a_stated_retryable_is_checked_on_every_path(self) -> None:
        sid = "lifecycle/typed-500-wait-timeout-cut"
        wrong = _mutated(sid, _set(["expect", "steps", "s1", "error", "retryable"], False))
        self.assertIn("retryable is False", wrong)

    def test_an_encoding_nothing_decodes_is_an_unexpected_response(self) -> None:
        sid = "edge/unknown-content-encoding-on-200"
        wrong = _mutated(
            sid, _set(["expect", "steps", "s1", "error", "class"], "ApiConnectionError")
        )
        self.assertIn("calls for UnexpectedResponseError", wrong)

    def test_the_first_post_is_synchronous_only_for_one_term(self) -> None:
        one = ["exchanges", 0, "request", "body", "json", "async"]
        self.assertIn(
            "contract gives False", _mutated("operations/perform-search-one-term", _set(one, True))
        )
        self.assertIn(
            "contract gives True",
            _mutated("operations/perform-search-multi-term", _set(one, False)),
        )

    def test_time_to_headers_follows_the_defaults(self) -> None:
        tth = ["exchanges", 0, "request", "timeToHeaders"]
        self.assertIn("the options give 30", _mutated("operations/get-account", _set(tth, 130)))

    def test_time_to_headers_is_the_remaining_deadline_when_lower(self) -> None:
        sid = "requests/deadline-below-request-timeout"
        poll = ["exchanges", 1, "request", "timeToHeaders"]
        self.assertIn("the options give 15", _mutated(sid, _set(poll, 30)))
        post = ["exchanges", 0, "request", "timeToHeaders"]
        self.assertIn("the options give 20", _mutated(sid, _set(post, 30)))

    def test_time_to_headers_is_the_remaining_wait_timeout_when_lower(self) -> None:
        sid = "safety/conflict-until-wait-timeout"
        last = ["exchanges", 5, "request", "timeToHeaders"]
        self.assertIn("the options give 29", _mutated(sid, _set(last, 30)))
        first = ["exchanges", 0, "request", "timeToHeaders"]
        self.assertIn(
            "the options give 110",
            _mutated("idempotency/async-first-rechecked-on-retry", _set(first, 130)),
        )

    def test_the_async_first_rule_is_rechecked_before_every_post(self) -> None:
        sid = "idempotency/async-first-rechecked-on-retry"
        retry = ["exchanges", 1, "request", "body", "json", "async"]
        self.assertIn("POST attempt 2 sends async False", _mutated(sid, _set(retry, False)))
        # With the whole waitTimeout left the retry after a typed 500 stays synchronous.
        stays = ["exchanges", 1, "request", "body", "json", "async"]
        self.assertIn(
            "the contract gives False",
            _mutated("idempotency/typed-500-then-new-id", _set(stays, True)),
        )

    def test_a_bare_string_counts_as_one_term(self) -> None:
        self.assertEqual(_problems(_scenario("requests/bare-string-terms")), "")
        first = ["exchanges", 0, "request", "body", "json", "async"]
        self.assertIn(
            "contract gives False", _mutated("requests/bare-string-terms", _set(first, True))
        )

    def test_a_defaults_dump_must_equal_defaults_json(self) -> None:
        sid = "requests/defaults-dump"
        retries = ["expect", "construct", "value", "defaults", "maxRetries"]
        self.assertIn("defaults.json gives 2", _mutated(sid, _set(retries, 3)))

        def drop(scenario: dict[str, Any]) -> None:
            del scenario["expect"]["construct"]["value"]["defaults"]["pollInterval"]

        self.assertIn("lacks pollInterval", _mutated(sid, drop))

    def test_values_follow_the_decoded_body(self) -> None:
        plan_credits = ["expect", "steps", "s1", "value", "planCredits"]
        self.assertIn(
            "planCredits is 100", _mutated("operations/get-account", _set(plan_credits, 999))
        )

        def shorter(scenario: dict[str, Any]) -> None:
            del scenario["expect"]["steps"]["s1"]["value"][2:]

        self.assertIn("expected 2 items", _mutated("helpers/iterate-searches", shorter))

    def test_a_history_walk_stops_on_a_short_page_by_its_wire_length(self) -> None:
        sid = "decoding/iterator-page-shift"
        self.assertEqual(_problems(_scenario(sid)), "")

        def stop_after_page_two(scenario: dict[str, Any]) -> None:
            del scenario["exchanges"][2]

        self.assertIn("page 2 is full", _mutated(sid, stop_after_page_two))
        page = ["exchanges", 1, "request", "query", "page"]
        self.assertIn("the walk is at page 2", _mutated(sid, _set(page, "3")))
        self.assertIn(
            "calls for UnexpectedResponseError",
            _mutated(
                "decoding/2xx-without-id",
                _set(["expect", "steps", "s4", "error", "class"], "ApiError"),
            ),
        )

    def test_a_missing_field_decodes_to_the_manifest_value(self) -> None:
        position = ["expect", "steps", "s1", "value", "queries", 0, "resultsDepthFirst", 5]
        self.assertIn(
            "resultsDepthFirst[5] is []",
            _mutated("decoding/missing-fields-result", _set(position, [1, 2])),
        )

    def test_a_2xx_that_doesnt_decode_is_an_unexpected_response(self) -> None:
        error = ["expect", "steps", "s1", "error"]
        retryable = [*error, "retryable"]
        self.assertIn(
            "UnexpectedResponseError gives False",
            _mutated("decoding/2xx-without-id", _set(retryable, True)),
        )
        self.assertIn(
            "the script calls for UnexpectedResponseError",
            _mutated("decoding/2xx-json-array", _set([*error, "class"], "ApiError")),
        )

        def expect_value(scenario: dict[str, Any]) -> None:
            scenario["expect"]["steps"]["s1"] = {
                "value": {"id": "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba"}
            }

        self.assertIn(
            "JSON array, not a Search object", _mutated("decoding/2xx-json-array", expect_value)
        )
        self.assertIn("doesn't decode", _mutated("decoding/2xx-without-id", expect_value))

    def test_an_undecodable_2xx_after_an_ambiguous_post_is_unexpected(self) -> None:
        sid = "idempotency/undecodable-2xx-after-ambiguous"
        self.assertEqual(_problems(_scenario(sid)), "")
        self.assertIn(
            "calls for UnexpectedResponseError",
            _mutated(sid, _set([*UNKNOWN_ERROR, "class"], "SearchOutcomeUnknownError")),
        )

    def test_a_cut_off_error_body_keeps_its_status_and_loses_its_type(self) -> None:
        sid = "edge/truncated-error-body"
        self.assertIn(
            "calls for ApiError",
            _mutated(sid, _set([*BEYOND_ERROR, "class"], "ApiConnectionError")),
        )
        self.assertIn(
            "last reply gives None", _mutated(sid, _set([*BEYOND_ERROR, "type"], "internal_server"))
        )
        # A 2xx body cut off is still a broken transfer.
        self.assertIn(
            "calls for ApiConnectionError",
            _mutated("wire/truncated-json", _set([*BEYOND_ERROR, "class"], "ApiError")),
        )

    def test_an_unknown_type_is_kept_raw(self) -> None:
        sid = "errors/unknown-type-under-known-status"
        self.assertIn(
            "last reply gives 'api_key_expired'", _mutated(sid, _set([*BEYOND_ERROR, "type"], None))
        )
        self.assertIn(
            "calls for ApiError",
            _mutated(sid, _set([*BEYOND_ERROR, "class"], "AuthenticationError")),
        )

    def test_a_2xx_text_body_that_isnt_json_is_unexpected(self) -> None:
        self.assertIn(
            "calls for UnexpectedResponseError",
            _mutated("errors/200-not-json", _set([*BEYOND_ERROR, "class"], "ApiError")),
        )

    def test_a_webhook_event_follows_its_vector(self) -> None:
        event = ["expect", "steps", "s1", "value", "eventId"]
        self.assertIn("eventId", _mutated("helpers/verify-webhook", _set(event, "x")))


ERROR_CLASS = ["expect", "steps", "s1", "error", "class"]


def _window(exchange: int, start: float) -> Any:  # noqa: ANN401 - an edit callable
    return _set(["exchanges", exchange, "request", "window"], [start, start + 0.01])


class TimingModelTest(unittest.TestCase):
    def test_a_sleep_overrun_moves_every_later_window(self) -> None:
        sid = "faults/reset-before-write"
        late = _mutated(
            sid, _set(["clock"], {"start": "2026-12-01T12:00:00Z", "sleepOverrun": 0.005})
        )
        self.assertIn("timing model gives 0.505", late)

    def test_without_the_overrun_a_late_429_sleep_isnt_a_cut(self) -> None:
        sid = "clock/429-sleep-returns-late-past-wait-timeout"
        wrong = _mutated(sid, _set(["clock", "sleepOverrun"], 0))
        self.assertIn("the script ends here, but the SDK retries", wrong)

    def test_a_sleep_cut_at_the_bound_returns_on_time(self) -> None:
        # The overrun applies only to a sleep the bound doesn't cut: the cut one ends at the bound.
        scenario = _scenario("lifecycle/typed-500-wait-timeout-cut")
        scenario["clock"] = {"start": "2026-12-01T12:00:00Z", "sleepOverrun": 0.005}
        steps = references.ScenarioReferences(references.Contract(), scenario, "test")
        model = references._StepModel(steps, "s1", references._Draws([0]), first=True)  # noqa: SLF001
        self.assertEqual(model._lateness(0.0, 10_000.0), 0.0)  # noqa: SLF001
        self.assertEqual(model._lateness(0.0, 0.2), 0.005)  # noqa: SLF001

    def test_an_attempt_that_ends_the_call_draws_nothing(self) -> None:
        # Drawing for s1's last 429 would give s2 the draw 0.5: a 0.75 s backoff.
        wrong = _mutated("clock/no-jitter-draw-for-ending-attempt", _window(3, 1.75))
        self.assertIn("timing model gives 1.5", wrong)

    def test_a_sleep_cut_at_a_bound_takes_its_draw(self) -> None:
        wrong = _mutated("clock/cut-sleep-takes-its-jitter-draw", _window(2, 0.3))
        self.assertIn("timing model gives 0.8", wrong)

    def test_a_sleep_cut_by_a_cancel_takes_its_draw(self) -> None:
        wrong = _mutated("cancel/cancel-during-conflict-sleep", _window(2, 1.0))
        self.assertIn("timing model gives 1.5", wrong)

    def test_a_script_that_ends_on_a_409_must_end_where_the_call_does(self) -> None:
        def truncate(scenario: dict[str, Any]) -> None:
            del scenario["exchanges"][-2:]

        for sid in (
            "idempotency/conflict-exhaustion-start-search",
            "safety/conflict-until-wait-timeout",
        ):
            with self.subTest(sid=sid):
                self.assertIn("the script ends on a 409", _mutated(sid, truncate))

    def test_a_409_without_a_usable_retry_after_counts_it_as_zero(self) -> None:
        # Backoff would retry at 0.5 s; the conflict formula with 0 waits conflictMinimumWait.
        wrong = _mutated("rate-limits/conflict-without-usable-retry-after", _window(1, 0.5))
        self.assertIn("timing model gives 1", wrong)

    def test_the_deadline_of_iterate_searches_counts_from_each_page(self) -> None:
        def drop_last(scenario: dict[str, Any]) -> None:
            scenario["exchanges"].pop()

        sid = "faults/deadline-on-iterate-searches-page"
        self.assertEqual(_mutated(sid, lambda _: None), "")
        self.assertIn("the SDK retries", _mutated(sid, drop_last))


class LateSleepClassTest(unittest.TestCase):
    def test_a_late_429_sleep_raises_the_429_without_an_exception(self) -> None:
        sid = "clock/429-sleep-returns-late-past-wait-timeout"
        wrong = _mutated(sid, _set(ERROR_CLASS, "ApiTimeoutError"))
        self.assertIn("calls for RateLimitError", wrong)

    def test_a_late_429_sleep_after_an_ambiguous_post_is_outcome_unknown(self) -> None:
        sid = "clock/429-sleep-returns-late-after-ambiguous-post"
        wrong = _mutated(sid, _set(ERROR_CLASS, "RateLimitError"))
        self.assertIn("calls for SearchOutcomeUnknownError", wrong)

    def test_a_late_429_sleep_with_a_known_search_id_is_a_wait_timeout(self) -> None:
        sid = "clock/429-sleep-returns-late-with-known-search-id"
        wrong = _mutated(sid, _set(ERROR_CLASS, "RateLimitError"))
        self.assertIn("calls for SearchWaitTimeoutError", wrong)

    def test_start_search_cut_by_a_deadline_gives_the_outcome_rule_class(self) -> None:
        scenario = _scenario("lifecycle/start-search-deadline")
        for name, wanted in (
            ("lost-then-typed-500", "SearchOutcomeUnknownError"),
            ("typed-500", "ApiTimeoutError"),
            ("429-sleep", "RateLimitError"),
            ("lost-then-429", "SearchOutcomeUnknownError"),
        ):
            with self.subTest(case=name):
                merged = references.merge_case(scenario, scenario["cases"][name])
                merged["expect"]["steps"]["s1"]["error"]["class"] = "ServerError"
                found = references.ScenarioReferences(references.Contract(), merged, "t").check()
                self.assertIn(f"calls for {wanted}", "\n".join(found))


class TimeToHeadersTest(unittest.TestCase):
    def test_the_first_wait_for_search_get_isnt_capped_by_wait_timeout(self) -> None:
        tth = ["exchanges", 0, "request", "timeToHeaders"]
        wrong = _mutated("lifecycle/wait-for-search-zero-timeout", _set(tth, 0))
        self.assertIn("the options give 30", wrong)

    def test_a_later_wait_for_search_get_is_capped(self) -> None:
        scenario = _scenario("lifecycle/wait-for-search-deadline")
        scenario["steps"][0]["args"] = {
            "searchId": scenario["steps"][0]["args"]["searchId"],
            "waitTimeout": {"seconds": 12},
            "deadline": {"seconds": 40},
        }
        scenario["exchanges"][0]["request"]["timeToHeaders"] = 30
        scenario["exchanges"][1]["request"]["timeToHeaders"] = 30
        problems = _problems(scenario)
        self.assertNotIn("exchange x1: timeToHeaders", problems)
        self.assertIn("exchange x2: timeToHeaders is 30; the options give 7", problems)


class HeaderParsingTest(unittest.TestCase):
    NOW = 1796126400

    def test_lenient_number_forms_are_unusable(self) -> None:
        for value in ("+30", "0x1e", "1e1", "3_0", " 30", "30 "):
            with self.subTest(value=value):
                self.assertIsNone(references.retry_after_seconds(value, 0))

    def test_a_delay_is_clamped_to_a_year_without_overflow(self) -> None:
        year = references.MAX_RETRY_AFTER
        self.assertEqual(references.retry_after_seconds("9" * 400, 0), year)
        self.assertEqual(references.retry_after_seconds("0" * 400 + "30", 0), 30)
        self.assertEqual(references.retry_after_seconds(str(year + 1), 0), year)
        self.assertEqual(references.retry_after_seconds(str(year), 0), year)
        self.assertEqual(
            references.retry_after_seconds("Fri, 31 Dec 9999 23:59:59 GMT", self.NOW), year
        )

    def test_a_date_that_doesnt_exist_is_unusable(self) -> None:
        self.assertEqual(
            references.retry_after_seconds("Tue, 01 Dec 2026 12:00:30 GMT", self.NOW), 30
        )
        self.assertIsNone(references.retry_after_seconds("Tue, 31 Feb 2026 12:00:30 GMT", self.NOW))
        self.assertIsNone(references.retry_after_seconds("not a date", self.NOW))

    def test_a_malformed_date_header_counts_as_absent(self) -> None:
        sid = "rate-limits/retry-after-with-malformed-date-header"
        # Read as 12:00:05, the Date would give a 5 s wait; the local clock gives 10 s.
        self.assertIn("timing model gives 10", _mutated(sid, _window(1, 5)))

    def test_a_repeated_header_counts_as_missing(self) -> None:
        reply = {
            "headers": [
                ["Retry-After", "5"],
                ["retry-after", "5"],
                ["X-Request-Id", "req_a, req_b"],
                ["CF-Ray", "8f1-LHR"],
                ["X-AlsoAsked-Credits", "5, 5"],
            ]
        }
        self.assertEqual(reply_headers(reply), {"cf-ray": "8f1-LHR", "x-alsoasked-credits": "5, 5"})
        sid = "rate-limits/repeated-response-headers"
        wrong = _mutated(sid, _set(["expect", "steps", "s1", "meta", "absent"], []))
        self.assertEqual(wrong, "")
        wrong = _mutated(
            sid,
            _set(
                ["expect", "steps", "s1", "meta", "requestId"],
                "req_0000000000000000000000000000000a",
            ),
        )
        self.assertIn("meta.requestId is expected, but the last response doesn't send it", wrong)
        self.assertIn("timing model gives 0.5", _mutated(sid, _window(1, 5)))


class HandAuthoredExpectationsTest(unittest.TestCase):
    def test_field_errors_follow_the_validation_body(self) -> None:
        error = ["expect", "steps", "s1", "error"]
        wrong = _mutated(
            "wire/identity-on-error",
            _set(
                [*error, "fieldErrors"],
                [{"field": "count", "message": "value 101 must be zero."}],
            ),
        )
        self.assertIn("error.fieldErrors", wrong)
        self.assertIn("the last response's validation body gives", wrong)

    def test_content_type_follows_the_response_header(self) -> None:
        wrong = _mutated(
            "edge/html-502",
            _set(["expect", "steps", "s1", "error", "contentType"], "text/plain"),
        )
        self.assertIn("error.contentType is 'text/plain'", wrong)
        self.assertIn("text/html; charset=utf-8", wrong)
        wrong_header = _mutated(
            "edge/html-502",
            _set(["exchanges", 2, "reply", "headers", 1], ["Content-Type", "text/plain"]),
        )
        self.assertIn("error.contentType", wrong_header)
        self.assertIn("the last response's Content-Type is 'text/plain'", wrong_header)

    def test_fields_content_type_absent_is_checked(self) -> None:
        def send_type(scenario: dict[str, Any]) -> None:
            headers = scenario["exchanges"][2]["reply"]["headers"]
            headers.append(["Content-Type", "text/html"])

        wrong = _mutated("edge/empty-error-body", send_type)
        self.assertIn("fields.contentType is $absent", wrong)

    def test_location_follows_the_response_header(self) -> None:
        wrong = _mutated(
            "safety/redirect-not-followed",
            _set(
                ["expect", "steps", "s1", "error", "location"],
                "https://elsewhere.example/v1.1/search",
            ),
        )
        self.assertIn("error.location", wrong)
        self.assertIn("https://elsewhere.example/v1.1/account", wrong)

    def test_body_excerpt_length_follows_the_body_and_the_default_bound(self) -> None:
        wrong = _mutated(
            "edge/html-502",
            _set(["expect", "steps", "s1", "error", "bodyExcerptLength"], 151),
        )
        self.assertIn("error.bodyExcerptLength is 151", wrong)
        self.assertIn("excerpt of length 150", wrong)
        capped = _mutated(
            "requests/html-502-body-excerpt-bound",
            _set(["expect", "steps", "s1", "error", "bodyExcerptLength"], 499),
        )
        self.assertIn("error.bodyExcerptLength is 499", capped)
        self.assertIn("excerpt of length 500", capped)

    def test_search_id_follows_the_call_argument_or_the_post_reply(self) -> None:
        wrong = _mutated(
            "lifecycle/not-found-while-waiting",
            _set(
                ["expect", "steps", "s1", "error", "searchId"],
                "7T1aKjx9Vb8YX2tksUeQwTPn6N0ku2E6",
            ),
        )
        self.assertIn("error.searchId is", wrong)
        self.assertIn("9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba", wrong)
        poll = _mutated(
            "clock/429-sleep-returns-late-with-known-search-id",
            _set(
                ["expect", "steps", "s1", "error", "searchId"],
                "7T1aKjx9Vb8YX2tksUeQwTPn6N0ku2E6",
            ),
        )
        self.assertIn("error.searchId is", poll)
        self.assertIn("9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba", poll)

        def add_search_id(scenario: dict[str, Any]) -> None:
            scenario["expect"]["steps"]["s1"]["error"]["searchId"] = (
                "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba"
            )

        unknown = _mutated("safety/outcome-unknown-after-ambiguous-post", add_search_id)
        self.assertIn("no known search ID", unknown)

    def test_page_follows_the_failing_iteration_request(self) -> None:
        wrong = _mutated(
            "rate-limits/429-on-page-n-beyond",
            _set(["expect", "steps", "s1", "error", "page"], 3),
        )
        self.assertIn("error.page is 3", wrong)
        self.assertIn("asks for page 2", wrong)

    def test_argument_placeholder_names_the_invalid_argument(self) -> None:
        wrong = _mutated(
            "requests/bad-search-ids",
            _set(["expect", "steps", "s1", "error", "argument"], "{input.terms}"),
        )
        self.assertIn("error.argument is {input.terms}", wrong)
        self.assertIn("arg.searchId", wrong)
        unknown = _mutated(
            "requests/bad-search-ids",
            _set(["expect", "steps", "s1", "error", "argument"], "{arg.nope}"),
        )
        self.assertIn("isn't in names.json", unknown)

    def test_argument_literal_must_be_an_sdk_spelling(self) -> None:
        self.assertEqual(
            _mutated(
                "requests/empty-terms",
                _set(["expect", "steps", "s1", "error", "argument"], "terms"),
            ),
            "",
        )
        wrong = _mutated(
            "requests/empty-terms",
            _set(["expect", "steps", "s1", "error", "argument"], "Terms"),
        )
        self.assertIn("error.argument is 'Terms'", wrong)
        self.assertIn("input.terms", wrong)

    def test_argument_pattern_must_match_the_sdk_spellings(self) -> None:
        wrong = _mutated(
            "options/wait-timeout-non-finite",
            _set(
                ["expect", "steps", "s1", "error", "argument"],
                {"pattern": "^waitTimeout$"},
            ),
        )
        self.assertIn("error.argument.pattern", wrong)
        self.assertIn("wait_timeout", wrong)
        bad = _mutated(
            "options/wait-timeout-non-finite",
            _set(["expect", "steps", "s1", "error", "argument"], {"pattern": "[unclosed"}),
        )
        self.assertIn("doesn't compile", bad)

    def test_string_forms_omit_names_a_field_of_the_value(self) -> None:
        wrong = _mutated(
            "requests/account-string-forms",
            _set(["expect", "steps", "s1", "stringFormsOmit"], ["notAField", "name"]),
        )
        self.assertIn("stringFormsOmit names notAField", wrong)
        duplicate = _mutated(
            "requests/account-string-forms",
            _set(["expect", "steps", "s1", "stringFormsOmit"], ["email", "email"]),
        )
        self.assertIn("lists email more than once", duplicate)

    def test_string_forms_omit_needs_a_value_outcome(self) -> None:
        def move(scenario: dict[str, Any]) -> None:
            outcome = scenario["expect"]["steps"]["s1"]
            outcome["stringFormsOmit"] = ["id"]
            outcome["error"] = {
                "class": "ServerError",
                "retryable": True,
                "present": [],
                "absent": ["requestId", "rayId", "credits", "rateLimit", "retryAfter"],
            }
            del outcome["value"]

        self.assertIn("without a value", _mutated("requests/account-string-forms", move))

    def test_secrets_absent_is_a_boolean_on_values_and_errors(self) -> None:
        wrong = _mutated(
            "errors/api-access-disabled",
            _set(["expect", "steps", "s1", "error", "secretsAbsent"], "yes"),
        )
        self.assertIn("error.secretsAbsent is 'yes'; it is a boolean", wrong)
        construct = _mutated(
            "requests/secrets-redaction",
            _set(["expect", "construct", "secretsAbsent"], "yes"),
        )
        self.assertIn("expect.construct.secretsAbsent is 'yes'; it is a boolean", construct)

    def test_secrets_absent_on_an_error_outcome_is_misplaced(self) -> None:
        def misplace(scenario: dict[str, Any]) -> None:
            scenario["expect"]["steps"]["s1"]["secretsAbsent"] = True

        wrong = _mutated("errors/api-access-disabled", misplace)
        self.assertIn("secretsAbsent is on an outcome without a value", wrong)


if __name__ == "__main__":
    unittest.main()
