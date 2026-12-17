"""tools/check_observations.py: raw observations, the central checks, requests and the trace."""

from __future__ import annotations

import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tools import check_observations
from tools.common import ROOT, load_json

SCENARIO: dict[str, Any] = {
    "id": "operations/get-account",
    "tags": ["synthetic"],
    "steps": [{"id": "s1", "call": "op.getAccount"}],
    "exchanges": [],
    "expect": {"steps": {"s1": {"value": {"id": "account-1"}}}},
}


def observation(**overrides: Any) -> dict[str, Any]:  # noqa: ANN401 - JSON observation
    base = {
        "kind": "scenario",
        "pass": "in-process",
        "steps": {
            "s1": {
                "kind": "value",
                "type": "Account",
                "value": {"id": "account-1"},
                "hasMeta": True,
                "meta": {
                    "requestId": "req_1",
                    "replayed": False,
                },
            }
        },
        "requests": [],
        "startedAt": 0,
        "elapsed": 0.5,
    }
    base.update(overrides)
    return base


class ScenarioObservationTest(unittest.TestCase):
    def test_logger_called_must_match(self) -> None:
        scenario = copy.deepcopy(SCENARIO)
        scenario["expect"]["loggerCalled"] = True
        result = check_observations.result_for_scenario(scenario, observation(loggerCalled=True))
        self.assertEqual(result["status"], "passed", result)
        result = check_observations.result_for_scenario(scenario, observation(loggerCalled=False))
        self.assertEqual(result["status"], "failed")
        self.assertIn("loggerCalled", result["reason"])

    def test_real_time_holds_must_stay_between_the_floor_and_ceiling(self) -> None:
        scenario = copy.deepcopy(SCENARIO)
        scenario["expect"]["realTime"] = {"min": 1.5, "max": 4}
        result = check_observations.result_for_scenario(scenario, observation(realTime=1.9))
        self.assertEqual(result["status"], "passed", result)
        result = check_observations.result_for_scenario(scenario, observation(realTime=0.02))
        self.assertEqual(result["status"], "failed")
        self.assertIn("floor", result["reason"])
        self.assertIn("unscaled", result["reason"])
        result = check_observations.result_for_scenario(scenario, observation(realTime=5))
        self.assertEqual(result["status"], "failed")
        self.assertIn("ceiling", result["reason"])
        result = check_observations.result_for_scenario(scenario, observation())
        self.assertEqual(result["status"], "failed")
        self.assertIn("realTime", result["reason"])

    def test_a_matching_value_and_meta_pass(self) -> None:
        scenario = copy.deepcopy(SCENARIO)
        scenario["expect"]["steps"]["s1"]["meta"] = {
            "present": ["requestId"],
            "absent": ["idempotencyKey"],
            "replayed": False,
        }
        result = check_observations.result_for_scenario(scenario, observation())
        self.assertEqual(result["status"], "passed", result)

    def test_a_value_mismatch_names_the_field(self) -> None:
        bad = observation()
        bad["steps"]["s1"]["value"]["id"] = "account-2"
        result = check_observations.result_for_scenario(SCENARIO, bad)
        self.assertEqual(result["status"], "failed")
        self.assertIn("id", result["reason"])

    def test_a_meta_mismatch_uses_the_meta_key(self) -> None:
        scenario = copy.deepcopy(SCENARIO)
        scenario["expect"]["steps"]["s1"]["meta"] = {"replayed": True}
        result = check_observations.result_for_scenario(scenario, observation())
        self.assertEqual(result["status"], "failed")
        self.assertIn("meta.replayed mismatch", result["reason"])

    def test_an_error_expectation_reports_its_key(self) -> None:
        scenario = {
            "client": {"apiKey": "aa-test-key"},
            "steps": [{"id": "s1", "call": "op.getAccount"}],
            "exchanges": [],
            "expect": {
                "steps": {
                    "s1": {
                        "error": {
                            "class": "ApiError",
                            "retryable": True,
                            "attempts": 2,
                            "present": [],
                            "absent": [],
                        }
                    }
                }
            },
        }
        bad = {
            "kind": "scenario",
            "pass": "in-process",
            "steps": {
                "s1": {
                    "kind": "error",
                    "type": "APIError",
                    "error": {
                        "class": "ApiError",
                        "message": "bad gateway",
                        "retryable": True,
                        "attempts": 3,
                    },
                    "cause": None,
                }
            },
            "requests": [],
            "elapsed": 0,
        }
        result = check_observations.result_for_scenario(scenario, bad)
        self.assertEqual(result["status"], "failed")
        self.assertIn("s1: attempts 3 != 2", result["reason"])

    def test_secrets_are_checked_through_the_checker_vectors(self) -> None:
        scenario = {
            "client": {"apiKey": "aa-test-key"},
            "steps": [{"id": "s1", "call": "op.getAccount"}],
            "exchanges": [],
            "expect": {
                "steps": {
                    "s1": {
                        "error": {
                            "class": "ConfigurationError",
                            "retryable": False,
                            "secretsAbsent": True,
                            "present": [],
                            "absent": [],
                        }
                    }
                }
            },
        }
        bad: dict[str, Any] = {
            "kind": "scenario",
            "pass": "in-process",
            "steps": {
                "s1": {
                    "kind": "error",
                    "type": "ConfigurationError",
                    "error": {
                        "class": "ConfigurationError",
                        "message": "bad aa-test-key",
                        "retryable": False,
                    },
                    "strings": ["bad aa-test-key"],
                    "cause": None,
                }
            },
            "requests": [],
            "elapsed": 0,
        }
        result = check_observations.result_for_scenario(scenario, bad)
        self.assertEqual(result["status"], "failed")
        self.assertIn("secretsAbsent", result["reason"])
        good: dict[str, Any] = copy.deepcopy(bad)
        good["steps"]["s1"]["strings"] = ["bad [redacted]"]
        self.assertEqual(check_observations.result_for_scenario(scenario, good)["status"], "passed")

    def test_serialised_and_search_inputs_rules_use_the_reference_matcher(self) -> None:
        scenario = {
            "steps": [{"id": "s1", "call": "op.performSearch"}],
            "exchanges": [],
            "expect": {
                "steps": {
                    "s1": {
                        "error": {
                            "class": "SearchOutcomeUnknownError",
                            "retryable": False,
                            "hasCause": True,
                            "serialisedKeeps": ["searchId"],
                            "serialisedDrops": ["cause"],
                            "searchInputsOmit": ["2b5d3c1e-8f4a-4c6b-9d2e-1a3f5b7c9d0e"],
                            "present": [],
                            "absent": [],
                        }
                    }
                }
            },
        }
        bad = {
            "kind": "scenario",
            "pass": "in-process",
            "steps": {
                "s1": {
                    "kind": "error",
                    "type": "SearchOutcomeUnknownError",
                    "error": {
                        "class": "SearchOutcomeUnknownError",
                        "message": "unknown",
                        "retryable": False,
                        "searchId": "search-1",
                        "searchInputs": {
                            "terms": ["x"],
                            "idempotencyKey": "2b5d3c1e-8f4a-4c6b-9d2e-1a3f5b7c9d0e",
                        },
                    },
                    "cause": None,
                    "serialised": ["cause"],
                }
            },
            "requests": [],
            "elapsed": 0,
        }
        result = check_observations.result_for_scenario(scenario, bad)
        self.assertEqual(result["status"], "failed")
        for key in ("hasCause", "serialisedKeeps", "serialisedDrops", "searchInputsOmit"):
            self.assertIn(key, result["reason"])

    def test_an_argument_placeholder_uses_the_python_name(self) -> None:
        scenario = {
            "steps": [{"id": "s1", "call": "op.getSearch", "args": {"searchId": "bad"}}],
            "exchanges": [],
            "expect": {
                "steps": {
                    "s1": {
                        "error": {
                            "class": "InvalidArgumentError",
                            "retryable": False,
                            "argument": "{arg.searchId}",
                            "present": [],
                            "absent": [],
                        }
                    }
                }
            },
        }
        base: dict[str, Any] = {
            "kind": "scenario",
            "pass": "in-process",
            "steps": {
                "s1": {
                    "kind": "error",
                    "type": "InvalidArgumentError",
                    "error": {
                        "class": "InvalidArgumentError",
                        "message": "bad searchId",
                        "retryable": False,
                        "argument": "search_id",
                    },
                    "cause": None,
                }
            },
            "requests": [],
            "elapsed": 0,
        }
        self.assertEqual(check_observations.result_for_scenario(scenario, base)["status"], "passed")
        base["steps"]["s1"]["error"]["argument"] = "searchId"
        result = check_observations.result_for_scenario(scenario, base)
        self.assertEqual(result["status"], "failed")
        self.assertIn("argument", result["reason"])


class RequestAndTraceTest(unittest.TestCase):
    def scenario(self) -> dict[str, Any]:
        return {
            "client": {"apiKey": "$sandboxKey"},
            "steps": [{"id": "s1", "call": "op.getAccount"}],
            "exchanges": [
                {
                    "id": "x1",
                    "step": "s1",
                    "request": {
                        "method": "GET",
                        "path": "/account",
                        "query": {},
                        "window": [0, 1],
                        "timeToHeaders": 5,
                        "headers": {
                            "required": {"X-Api-Key": "$apiKey"},
                            "forbidden": ["Content-Type"],
                            "exactlyOnce": ["X-Api-Key"],
                        },
                    },
                    "reply": {"status": 200, "body": {"json": {}}},
                }
            ],
            "expect": {"steps": {"s1": {"value": {"id": "account-1"}}}},
        }

    def request(self) -> dict[str, Any]:
        return {
            "exchange": "x1",
            "method": "GET",
            "path": "/account",
            "urlPath": "/v1.1/account",
            "query": [],
            "headers": [["X-Api-Key", "aa-sandbox-conformance0000000000000000000000000000"]],
            "body": None,
            "bodyPresent": False,
            "timeToHeaders": 5,
            "at": 0.5,
            "laneStartedAt": None,
        }

    def test_a_matching_trace_passes_and_carries_its_trace(self) -> None:
        observed = observation(
            requests=[self.request()],
            elapsed=0.5,
        )
        result = check_observations.result_for_scenario(self.scenario(), observed)
        self.assertEqual(result["status"], "passed", result)
        self.assertEqual(
            result["trace"],
            {
                "elapsed": 0.5,
                "requests": [{"request": "GET /account", "at": 0.5}],
                "steps": {"s1": {"ok": True}},
            },
        )

    def test_request_problems_name_their_key(self) -> None:
        scenario = self.scenario()
        observed = observation(requests=[self.request()])
        observed["requests"][0]["method"] = "POST"
        result = check_observations.result_for_scenario(scenario, observed)
        self.assertEqual(result["status"], "failed")
        self.assertIn("method POST != GET", result["reason"])
        bad_headers = observation(requests=[self.request()])
        bad_headers["requests"][0]["headers"] = []
        result = check_observations.result_for_scenario(scenario, bad_headers)
        self.assertIn("header X-Api-Key", result["reason"])
        late = observation(requests=[self.request()])
        late["requests"][0]["at"] = 2
        result = check_observations.result_for_scenario(scenario, late)
        self.assertIn("outside window", result["reason"])

    def test_unconsumed_and_unexpected_requests_fail(self) -> None:
        scenario = self.scenario()
        empty = observation(requests=[])
        result = check_observations.result_for_scenario(scenario, empty)
        self.assertIn("unconsumed exchanges: 1", result["reason"])
        extra = self.request()
        extra["exchange"] = None
        extra["method"] = "GET"
        extra["urlPath"] = "/v1.1/extra"
        observed = observation(requests=[self.request(), extra])
        result = check_observations.result_for_scenario(scenario, observed)
        self.assertIn("unexpected request GET /v1.1/extra", result["reason"])

    def test_distinct_keys_and_same_key_as(self) -> None:
        scenario = self.scenario()
        scenario["exchanges"].append(
            {
                **scenario["exchanges"][0],
                "id": "x2",
                "request": {
                    **scenario["exchanges"][0]["request"],
                    "sameIdempotencyKeyAs": "x1",
                    "window": [0, 2],
                },
            }
        )
        scenario["expect"]["distinctIdempotencyKeys"] = ["x1", "x2"]
        first = self.request()
        second = self.request()
        second["exchange"] = "x2"
        second["at"] = 1
        first["headers"].append(["Idempotency-Key", "a"])
        second["headers"].append(["Idempotency-Key", "a"])
        observed = observation(requests=[first, second])
        result = check_observations.result_for_scenario(scenario, observed)
        self.assertEqual(result["status"], "failed")
        self.assertIn("must all differ", result["reason"])
        second["headers"][-1][1] = "b"
        result = check_observations.result_for_scenario(scenario, observed)
        self.assertIn("Idempotency-Key differs from exchange x1's", result["reason"])


class VectorAndDocumentTest(unittest.TestCase):
    def test_a_vector_error_passes_and_a_leaked_key_fails(self) -> None:
        vector = load_json(ROOT / "webhooks" / "vectors" / "wrong-key.json")
        key = check_observations._vector_signing_key(vector)  # noqa: SLF001
        observed: dict[str, Any] = {
            "kind": "vector",
            "pass": "in-process",
            "outcome": {
                "kind": "error",
                "type": "WebhookVerificationError",
                "error": {
                    "class": "WebhookVerificationError",
                    "message": "bad signature",
                    "retryable": False,
                    "reason": "signature_mismatch",
                },
                "strings": ["bad signature"],
                "cause": None,
            },
        }
        result = check_observations.result_for_vector("wrong-key", observed)
        self.assertEqual(result["status"], "passed", result)
        observed["outcome"]["strings"].append(f"key {key}")
        result = check_observations.result_for_vector("wrong-key", observed)
        self.assertEqual(result["status"], "failed")
        self.assertIn("secretsAbsent", result["reason"])

    def test_a_document_is_checked_against_a_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            file = root / "scenarios" / "expanded" / "operations" / "get-account.json"
            file.parent.mkdir(parents=True)
            file.write_text(json.dumps(SCENARIO), encoding="utf-8")
            manifest = {
                "scenarios": [
                    {
                        "id": "operations/get-account",
                        "file": "scenarios/expanded/operations/get-account.json",
                        "tags": ["synthetic"],
                        "cases": [],
                    }
                ],
                "vectors": [],
            }
            document = {
                "format": check_observations.FORMAT,
                "sdk": "python",
                "sdkVersion": "1.0.0",
                "contract": "contract-v1.0.0",
                "contractCommit": "0" * 40,
                "runtime": "CPython 3.15",
                "observations": {"operations/get-account": observation()},
            }
            output = check_observations.check_document(document, manifest, "python", root=root)
            self.assertEqual(output["sdk"], "python")
            self.assertEqual(output["contractCommit"], "0" * 40)
            self.assertEqual(output["results"]["operations/get-account"]["status"], "passed")

    def test_the_schema_is_valid_and_documents_the_format(self) -> None:
        import jsonschema  # noqa: PLC0415 - a locked dev dependency

        schema = load_json(ROOT / "scenarios" / "schema" / "observations.schema.json")
        jsonschema.Draft202012Validator.check_schema(schema)
        document = {
            "format": check_observations.FORMAT,
            "sdk": "python",
            "sdkVersion": "1.0.0",
            "contract": "contract-v1.0.0",
            "observations": {
                "operations/get-account": observation(requests=[RequestAndTraceTest().request()])
            },
        }
        jsonschema.Draft202012Validator(schema).validate(document)

    def test_a_missing_in_process_requests_trace_fails(self) -> None:
        scenario = RequestAndTraceTest().scenario()
        observed = observation(requests=[RequestAndTraceTest().request()])
        del observed["requests"]
        result = check_observations.result_for_scenario(scenario, observed)
        self.assertEqual(result["status"], "failed")
        self.assertIn("requests trace", result["reason"])

    def test_an_unknown_exchange_id_fails(self) -> None:
        scenario = RequestAndTraceTest().scenario()
        request = RequestAndTraceTest().request()
        request["exchange"] = "x9"
        result = check_observations.result_for_scenario(scenario, observation(requests=[request]))
        self.assertEqual(result["status"], "failed")
        self.assertIn("unknown exchange x9", result["reason"])

    def test_an_observation_that_breaks_the_schema_fails(self) -> None:
        observed = observation()
        observed["unexpected"] = True
        result = check_observations.result_for_scenario(SCENARIO, observed)
        self.assertEqual(result["status"], "failed")
        self.assertIn("observation schema", result["reason"])
        bad_outcome = observation()
        bad_outcome["steps"]["s1"]["kind"] = "mystery"
        result = check_observations.result_for_scenario(SCENARIO, bad_outcome)
        self.assertIn("observation schema", result["reason"])

    def test_mistyped_error_expectation_field_names_fail(self) -> None:
        scenario = copy.deepcopy(SCENARIO)
        scenario["expect"]["steps"]["s1"] = {
            "error": {
                "class": "ApiError",
                "retryable": True,
                "present": [],
                "absent": ["requestIdd"],
                "fields": {"searachInputs": "$absent"},
            }
        }
        observed = observation(
            steps={
                "s1": {
                    "kind": "error",
                    "type": "APIError",
                    "error": {"class": "ApiError", "message": "x", "retryable": True},
                    "cause": None,
                }
            }
        )
        result = check_observations.result_for_scenario(scenario, observed)
        self.assertEqual(result["status"], "failed")
        self.assertIn("unknown error field 'requestIdd'", result["reason"])
        self.assertIn("unknown error field 'searachInputs'", result["reason"])

    def test_media_type_is_case_insensitive(self) -> None:
        scenario = RequestAndTraceTest().scenario()
        scenario["exchanges"][0]["request"]["headers"]["required"]["Content-Type"] = {
            "mediaType": "application/json"
        }
        scenario["exchanges"][0]["request"]["headers"]["forbidden"].remove("Content-Type")
        request = RequestAndTraceTest().request()
        request["headers"].append(["Content-Type", "Application/JSON; charset=utf-8"])
        result = check_observations.result_for_scenario(scenario, observation(requests=[request]))
        self.assertEqual(result["status"], "passed", result)

    def test_serve_answers_json_lines_and_keeps_serving_after_errors(self) -> None:
        manifest = load_json(ROOT / "scenarios" / "manifest.json")
        scenario = RequestAndTraceTest().scenario()
        requests = [
            {
                "op": "scenario",
                "scenario": scenario,
                "observation": observation(requests=[RequestAndTraceTest().request()]),
            },
            {"op": "nope"},
            {
                "op": "document",
                "document": {
                    "format": check_observations.FORMAT,
                    "observations": {"operations/get-account": observation()},
                },
            },
            {"op": "quit"},
        ]
        source = io.StringIO("\n".join(json.dumps(item) for item in requests) + "\n")
        output = io.StringIO()
        self.assertEqual(check_observations.serve(source, output, "python", manifest), 0)
        answers = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(len(answers), 4)
        self.assertEqual(answers[0]["status"], "passed")
        self.assertIn("unknown checker operation", answers[1]["error"])
        self.assertIn("results", answers[2])
        self.assertTrue(answers[3]["ok"])


class CentralCheckerRulesTest(unittest.TestCase):
    def test_serialisation_keys_are_skipped_for_languages_without_a_round_trip(self) -> None:
        scenario = {
            "steps": [{"id": "s1", "call": "op.getAccount"}],
            "exchanges": [],
            "expect": {
                "steps": {
                    "s1": {
                        "error": {
                            "class": "ApiError",
                            "serialisedKeeps": ["searchId"],
                        }
                    }
                }
            },
        }
        observed = observation(
            steps={
                "s1": {
                    "kind": "error",
                    "type": "ApiException",
                    "error": {"class": "ApiError", "message": "x"},
                    "cause": None,
                }
            }
        )
        self.assertEqual(
            check_observations.result_for_scenario(scenario, observed, language="dotnet")["status"],
            "passed",
        )
        self.assertEqual(
            check_observations.result_for_scenario(scenario, observed, language="php")["status"],
            "failed",
        )

    def test_typescript_numbers_compare_as_doubles(self) -> None:
        scenario = copy.deepcopy(SCENARIO)
        scenario["expect"]["steps"]["s1"]["value"] = {"id": 9223372036854775807}
        observed = observation()
        observed["steps"]["s1"]["value"] = {"id": 9223372036854776000}
        self.assertEqual(
            check_observations.result_for_scenario(scenario, observed, language="typescript")[
                "status"
            ],
            "passed",
        )
        self.assertEqual(
            check_observations.result_for_scenario(scenario, observed, language="python")["status"],
            "failed",
        )

    def test_unknown_top_level_expectation_key_fails(self) -> None:
        scenario = copy.deepcopy(SCENARIO)
        scenario["expect"]["extra"] = True
        result = check_observations.result_for_scenario(scenario, observation())
        self.assertEqual(result["status"], "failed")
        self.assertIn("unknown expectation key 'extra'", result["reason"])

    def test_has_cause_false_rejects_a_cause(self) -> None:
        scenario = {
            "steps": [{"id": "s1", "call": "op.getAccount"}],
            "exchanges": [],
            "expect": {"steps": {"s1": {"error": {"class": "ApiError", "hasCause": False}}}},
        }
        observed = observation(
            steps={
                "s1": {
                    "kind": "error",
                    "type": "ApiException",
                    "error": {"class": "ApiError", "message": "x"},
                    "cause": "cause",
                }
            }
        )
        result = check_observations.result_for_scenario(scenario, observed)
        self.assertEqual(result["status"], "failed")
        self.assertIn("hasCause", result["reason"])

    def test_required_header_ref_is_resolved_from_the_step_outcome(self) -> None:
        scenario = {
            "steps": [{"id": "s1", "call": "op.getAccount"}],
            "exchanges": [
                {
                    "id": "x1",
                    "request": {
                        "method": "GET",
                        "path": "/account",
                        "headers": {
                            "required": {"Idempotency-Key": {"$ref": "s1.error.idempotencyKey"}}
                        },
                    },
                }
            ],
            "expect": {"steps": {"s1": {"error": {"class": "ApiError"}}}},
        }
        observed = observation(
            steps={
                "s1": {
                    "kind": "error",
                    "type": "ApiException",
                    "error": {
                        "class": "ApiError",
                        "message": "x",
                        "idempotencyKey": "abc",
                    },
                    "cause": None,
                }
            },
            requests=[
                {
                    "exchange": "x1",
                    "method": "GET",
                    "path": "/account",
                    "urlPath": "/account",
                    "query": [],
                    "headers": [["Idempotency-Key", "abc"]],
                    "body": None,
                    "bodyPresent": False,
                    "timeToHeaders": 30,
                    "at": 0,
                    "laneStartedAt": None,
                }
            ],
        )
        self.assertEqual(
            check_observations.result_for_scenario(scenario, observed)["status"], "passed"
        )
        observed["requests"][0]["headers"] = [["Idempotency-Key", "other"]]
        result = check_observations.result_for_scenario(scenario, observed)
        self.assertEqual(result["status"], "failed")
        self.assertIn("Idempotency-Key", result["reason"])

    def test_request_body_enforces_json_integer_vs_number(self) -> None:
        exchange = {
            "id": "x1",
            "request": {
                "method": "POST",
                "path": "/search",
                "body": {"json": {"depth": 3}},
            },
        }
        scenario = {
            "steps": [],
            "exchanges": [exchange],
            "expect": {},
        }
        request = {
            "exchange": "x1",
            "method": "POST",
            "path": "/search",
            "urlPath": "/search",
            "query": [],
            "headers": [],
            "body": {"depth": 3},
            "bodyPresent": True,
            "timeToHeaders": 130,
            "at": 0,
            "laneStartedAt": None,
        }
        observed = observation(steps={}, requests=[request])
        self.assertEqual(
            check_observations.result_for_scenario(scenario, observed)["status"], "passed"
        )
        observed["requests"][0]["body"] = {"depth": 3.0}
        result = check_observations.result_for_scenario(scenario, observed)
        self.assertEqual(result["status"], "failed")
        self.assertIn("body", result["reason"])

    def test_vector_reads_are_checked(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            vectors = root / "webhooks" / "vectors"
            vectors.mkdir(parents=True)
            (vectors / "read-cap.json").write_text(
                json.dumps(
                    {
                        "id": "read-cap",
                        "expect": {"event": {"id": "s"}},
                        "reads": {"maxChunksRead": 5, "cancelled": True},
                    }
                ),
                encoding="utf-8",
            )
            observed: dict[str, Any] = {
                "kind": "vector",
                "pass": "in-process",
                "outcome": {"kind": "value", "type": "WebhookEvent", "value": {"id": "s"}},
                "reads": {"maxChunksRead": 5, "cancelled": True},
            }
            self.assertEqual(
                check_observations.result_for_vector("read-cap", observed, root=root)["status"],
                "passed",
            )
            observed["reads"]["maxChunksRead"] = 0
            result = check_observations.result_for_vector("read-cap", observed, root=root)
            self.assertEqual(result["status"], "failed")
            self.assertIn("reads.maxChunksRead", result["reason"])


if __name__ == "__main__":
    unittest.main()
