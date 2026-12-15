"""tools/check_results.py: silent skips, negative controls, cases, passes and the contract tag."""

from __future__ import annotations

import copy
import json
import unittest
from typing import Any

from tools.check_results import check, expected_results, is_release, required_passes
from tools.common import ROOT

MANIFEST: dict[str, Any] = {
    "conditions": [
        {"requires": "the HTTP client doesn't resend a GET", "passes": ["socket"]},
        {"requires": "Python 3.14 or later", "passes": ["socket"], "languages": ["python"]},
    ],
    "scenarios": [
        {"id": "operations/get-account", "tags": ["synthetic"], "cases": []},
        {
            "id": "controls/wrong-outcome-expectation",
            "tags": ["synthetic", "negative-control"],
            "negativeControlKey": "error",
            "cases": [],
        },
        {
            "id": "edge/resends-get",
            "tags": ["synthetic"],
            "requires": "the HTTP client doesn't resend a GET",
            "cases": [],
        },
        {"id": "edge/rust-only", "tags": ["synthetic"], "onlyFor": ["rust"], "cases": []},
        {
            "id": "wire/compressed-body",
            "tags": ["synthetic", "wire-only"],
            "cases": [
                {"name": "gzip"},
                {"name": "zstd", "onlyFor": ["python"], "requires": "Python 3.14 or later"},
            ],
        },
    ],
}
PASSED = {"status": "passed", "pass": ["in-process"]}
PASSED_SOCKET = {"status": "passed", "pass": ["in-process", "socket"]}
WIRE = {"status": "passed", "pass": ["socket"]}


def results(socket: bool = False, /, **overrides: dict[str, Any]) -> dict[str, Any]:
    passed = PASSED_SOCKET if socket else PASSED
    base: dict[str, Any] = {
        "operations/get-account": passed,
        "edge/resends-get": passed,
        "controls/wrong-outcome-expectation": {
            "status": "failed",
            "pass": ["in-process", "socket"] if socket else ["in-process"],
            "reason": "expected error AuthenticationError, got a value",
        },
        "wire/compressed-body#gzip": WIRE,
        "wire/compressed-body#zstd": WIRE,
    }
    base.update(overrides)
    return {"sdk": "python", "sdkVersion": "1.0.0", "contract": "contract-v1.0.0", "results": base}


def run(
    document: dict[str, Any],
    language: str = "python",
    version: str = "1.0.0",
    skips: list[dict[str, Any]] | None = None,
    **options: Any,  # noqa: ANN401 - check's keyword options
) -> list[str]:
    document = {**document, "sdk": language, "sdkVersion": version}
    options.setdefault("contract", "contract-v1.0.0")
    return check(MANIFEST, document, skips or [], language, version, **options)


class CheckResultsTest(unittest.TestCase):
    def test_all_good(self) -> None:
        self.assertEqual(run(results(), "python", "1.0.0"), [])

    def test_an_optional_contract_commit_must_be_40_hex(self) -> None:
        self.assertEqual(run({**results(), "contractCommit": "0" * 40}), [])
        problems = run({**results(), "contractCommit": "main"})
        self.assertIn("contractCommit 'main' isn't a 40-hex commit", "\n".join(problems))

    def test_negative_control_reported_passed_fails(self) -> None:
        bad = results(**{"controls/wrong-outcome-expectation": PASSED})
        problems = run(bad, "python", "1.0.0")
        self.assertEqual(len(problems), 1)
        self.assertIn("negative control must be reported as failed", problems[0])

    def test_silent_skip_fails(self) -> None:
        document = results()
        del document["results"]["operations/get-account"]
        problems = run(document, "python", "1.0.0b1")
        self.assertIn("operations/get-account: not reported (a silent skip)", problems)

    def test_an_only_for_scenario_is_expected_for_its_language_only(self) -> None:
        rust = run(results(), "rust", "1.0.0b1")
        self.assertIn("edge/rust-only: not reported (a silent skip)", rust)
        python = run(results(), "python", "1.0.0b1")
        self.assertFalse(any("edge/rust-only" in p for p in python))

    def test_cases_are_reported_one_by_one_with_their_only_for(self) -> None:
        document = results()
        del document["results"]["wire/compressed-body#gzip"]
        self.assertIn(
            "wire/compressed-body#gzip: not reported (a silent skip)",
            run(document, "python", "1.0.0"),
        )
        go = run(results(), "go", "1.0.0")
        self.assertIn(
            "wire/compressed-body#zstd: reported, but it isn't a scenario or case for go", go
        )

    def test_not_applicable_needs_a_runtime_requirement(self) -> None:
        unsupported = {"status": "not-applicable", "reason": "Python 3.11 has no zstd"}
        ok = results(**{"wire/compressed-body#zstd": unsupported})
        self.assertEqual(run(ok, "python", "1.0.0"), [])
        bad = results(**{"wire/compressed-body#gzip": unsupported})
        self.assertTrue(run(bad, "python", "1.0.0"))

    def test_a_socket_condition_never_leaves_out_the_in_process_pass(self) -> None:
        resent = {"status": "not-applicable", "reason": "the HTTP client resends a GET itself"}
        whole = results(**{"edge/resends-get": resent})
        for socket_pass in (False, True):
            problems = run(whole, "python", "1.0.0", socket_pass=socket_pass)
            self.assertIn("can't affect the in-process pass", "\n".join(problems))
        bad = results(**{"operations/get-account": resent})
        self.assertIn("only for a scenario or case with", "\n".join(run(bad, "python", "1.0.0")))

    def test_a_socket_condition_leaves_out_the_socket_pass_with_a_reason(self) -> None:
        partly = {
            "status": "passed",
            "pass": ["in-process"],
            "notApplicable": {"socket": "the HTTP client resends a GET itself"},
        }
        ok = results(True, **{"edge/resends-get": partly})
        self.assertEqual(run(ok, "python", "1.0.0", socket_pass=True), [])
        no_reason = results(
            True, **{"edge/resends-get": {**partly, "notApplicable": {"socket": ""}}}
        )
        self.assertIn(
            "edge/resends-get: notApplicable.socket needs a reason",
            run(no_reason, "python", "1.0.0", socket_pass=True),
        )
        in_process = results(
            True,
            **{
                "edge/resends-get": {
                    "status": "passed",
                    "pass": ["socket"],
                    "notApplicable": {"in-process": "the HTTP client resends a GET itself"},
                }
            },
        )
        self.assertIn(
            "notApplicable leaves out the in-process pass",
            "\n".join(run(in_process, "python", "1.0.0", socket_pass=True)),
        )
        unconditioned = results(True, **{"operations/get-account": partly})
        self.assertIn(
            "notApplicable leaves out the socket pass",
            "\n".join(run(unconditioned, "python", "1.0.0", socket_pass=True)),
        )

    def test_a_wire_only_case_is_wholly_not_applicable_for_the_languages_that_may_claim_it(
        self,
    ) -> None:
        unsupported = {"status": "not-applicable", "reason": "Python 3.11 has no zstd"}
        manifest = copy.deepcopy(MANIFEST)
        manifest["scenarios"][-1]["cases"][1]["onlyFor"] = ["python", "go"]
        document = {
            **results(**{"wire/compressed-body#zstd": unsupported}),
            "sdk": "go",
            "sdkVersion": "1.0.0",
        }
        problems = check(manifest, document, [], "go", "1.0.0", contract="contract-v1.0.0")
        self.assertIn("can't affect the socket pass", "\n".join(problems))

    def test_a_negative_control_is_never_not_applicable(self) -> None:
        manifest = copy.deepcopy(MANIFEST)
        manifest["scenarios"][1]["requires"] = "the HTTP client doesn't resend a GET"
        whole = results(
            **{
                "controls/wrong-outcome-expectation": {
                    "status": "not-applicable",
                    "reason": "the HTTP client resends a GET itself",
                }
            }
        )
        document = {**whole, "sdk": "python", "sdkVersion": "1.0.0"}
        problems = check(manifest, document, [], "python", "1.0.0", contract="contract-v1.0.0")
        self.assertIn(
            "controls/wrong-outcome-expectation: a negative control is never not-applicable",
            problems,
        )
        partly = results(
            True,
            **{
                "controls/wrong-outcome-expectation": {
                    "status": "failed",
                    "pass": ["in-process"],
                    "reason": "expected error AuthenticationError, got a value",
                    "notApplicable": {"socket": "the HTTP client resends a GET itself"},
                }
            },
        )
        document = {**partly, "sdk": "python", "sdkVersion": "1.0.0"}
        problems = check(
            manifest, document, [], "python", "1.0.0", contract="contract-v1.0.0", socket_pass=True
        )
        self.assertIn("a negative control runs every pass it needs", "\n".join(problems))

    def test_a_result_needs_its_passes(self) -> None:
        in_process_only = results(
            **{"operations/get-account": {"status": "passed", "pass": ["in-process"]}}
        )
        self.assertEqual(run(in_process_only, "python", "1.0.0"), [])
        problems = run(in_process_only, "python", "1.0.0", socket_pass=True)
        self.assertIn("operations/get-account: the result lacks the socket pass", problems)
        no_socket = results(**{"wire/compressed-body#gzip": {"status": "passed", "pass": []}})
        self.assertIn(
            "wire/compressed-body#gzip: the result lacks the socket pass",
            run(no_socket, "python", "1.0.0"),
        )

    def test_a_result_has_a_valid_shape(self) -> None:
        cases: dict[str, tuple[dict[str, Any], str]] = {
            "pass is a string": ({"status": "passed", "pass": "in-process"}, "pass must be a list"),
            "unknown pass name": (
                {"status": "passed", "pass": ["in-process", "bogus"]},
                "pass names not known: bogus",
            ),
            "repeated pass": (
                {"status": "passed", "pass": ["in-process", "in-process"]},
                "pass names repeated: in-process",
            ),
            "unknown field": (
                {"status": "passed", "pass": ["in-process"], "unexpected": 1},
                "unknown result fields: unexpected",
            ),
            "bad status": (
                {"status": "banana", "pass": ["in-process"]},
                "status 'banana' isn't one of",
            ),
            "missing pass": ({"status": "passed"}, "a passed result must list its pass"),
            "bad reason type": (
                {"status": "passed", "pass": ["in-process"], "reason": 1},
                "reason must be a string",
            ),
            "bad trace type": (
                {"status": "passed", "pass": ["in-process"], "trace": []},
                "trace must be an object",
            ),
        }
        for label, (bad, message) in cases.items():
            with self.subTest(label=label):
                problems = run(results(**{"operations/get-account": bad}))
                self.assertIn(message, "\n".join(problems), msg=label)

    def test_a_result_cannot_claim_a_pass_the_cell_did_not_run(self) -> None:
        claims_socket = results(
            **{"operations/get-account": {"status": "passed", "pass": ["in-process", "socket"]}}
        )
        self.assertIn(
            "the socket pass is reported in a cell without --socket-pass",
            "\n".join(run(claims_socket)),
        )
        wire_in_process = results(
            **{"wire/compressed-body#gzip": {"status": "passed", "pass": ["in-process"]}}
        )
        self.assertIn(
            "a wire-only scenario cannot report the in-process pass",
            "\n".join(run(wire_in_process)),
        )

    def test_a_wire_only_result_left_out_in_full_is_not_applicable(self) -> None:
        left_out = {
            "status": "passed",
            "pass": [],
            "notApplicable": {"socket": "Python 3.11 has no zstd"},
        }
        problems = run(results(**{"wire/compressed-body#zstd": left_out}), "python", "1.0.0")
        self.assertIn(
            "every pass it needs is not-applicable; report the result as not-applicable",
            "\n".join(problems),
        )

    def test_an_optional_trace_has_a_valid_shape(self) -> None:
        good = {
            "status": "passed",
            "pass": ["in-process"],
            "trace": {
                "elapsed": 1.5,
                "requests": [{"request": "GET /account", "at": 0}],
                "steps": {
                    "s1": {"ok": True},
                    "s2": {"cancelled": True},
                    "s3": {"error": "RateLimitError", "retryable": True, "attempts": None},
                },
            },
        }
        self.assertEqual(run(results(**{"operations/get-account": good})), [])
        bad = [
            ({"elapsed": "0", "requests": [], "steps": {}}, "trace.elapsed must be a number"),
            (
                {"elapsed": 0, "requests": [{"request": "GET /account"}], "steps": {}},
                "trace.requests[0] must be",
            ),
            (
                {"elapsed": 0, "requests": [], "steps": {"s1": {"error": "RateLimitError"}}},
                "trace.steps.s1 must be ok, cancelled, or an error outcome",
            ),
            (
                {"elapsed": 0, "requests": [], "steps": {}, "extra": True},
                "trace has unknown fields: extra",
            ),
        ]
        for trace, message in bad:
            with self.subTest(message=message):
                bad_result = {"status": "passed", "pass": ["in-process"], "trace": trace}
                self.assertIn(
                    message,
                    "\n".join(run(results(**{"operations/get-account": bad_result}))),
                )

    def test_the_contract_must_be_the_pinned_one(self) -> None:
        problems = run(results(), "python", "1.0.0", contract="contract-v1.1.0")
        self.assertIn("contract is 'contract-v1.0.0', expected 'contract-v1.1.0'", problems[0])

    def test_the_results_must_be_this_sdks(self) -> None:
        document = results()
        problems = check(MANIFEST, document, [], "go", "1.0.0", contract="contract-v1.0.0")
        self.assertIn("the results' sdk is 'python', expected 'go'", problems)

    def test_a_negative_control_needs_its_reason(self) -> None:
        bad = results(
            **{"controls/wrong-outcome-expectation": {"status": "failed", "pass": ["in-process"]}}
        )
        self.assertIn(
            "controls/wrong-outcome-expectation: "
            "a failed negative control must give the reason it failed",
            run(bad),
        )

    def test_every_webhook_vector_needs_a_result(self) -> None:
        manifest = {**MANIFEST, "vectors": [{"name": "tolerance-300-past"}]}
        document = {**results(), "sdk": "python", "sdkVersion": "1.0.0"}
        problems = check(manifest, document, [], "python", "1.0.0", contract="contract-v1.0.0")
        self.assertIn("webhook-vector/tolerance-300-past: not reported (a silent skip)", problems)
        document["results"]["webhook-vector/tolerance-300-past"] = {
            "status": "passed",
            "pass": ["in-process"],
        }
        self.assertEqual(
            check(manifest, document, [], "python", "1.0.0", contract="contract-v1.0.0"), []
        )

    def test_a_negative_control_reason_must_name_its_key(self) -> None:
        crashed = results(
            **{
                "controls/wrong-outcome-expectation": {
                    "status": "failed",
                    "pass": ["in-process"],
                    "reason": "KeyError: 'error'",
                }
            }
        )
        self.assertIn(
            "controls/wrong-outcome-expectation: a failed negative control's reason must name "
            "`error`, the expectation it gets wrong, not just fail: \"KeyError: 'error'\"",
            run(crashed),
        )

    def test_a_crash_naming_the_key_is_not_a_catch(self) -> None:
        for reason in (
            "TypeError: error() missing 1 required argument",
            "KeyError: error",
            "error() missing 1 required positional argument",
            "s1: TypeError: error is None",
        ):
            crashed = results(
                **{
                    "controls/wrong-outcome-expectation": {
                        "status": "failed",
                        "pass": ["in-process"],
                        "reason": reason,
                    }
                }
            )
            self.assertTrue(
                any("must name `error`" in problem for problem in run(crashed)), msg=reason
            )

    def test_skips_need_a_reason_and_are_forbidden_at_1_0(self) -> None:
        skipped = results(**{"operations/get-account": {"status": "skipped"}})
        skips = [{"id": "operations/get-account", "reason": "not implemented yet"}]
        self.assertEqual(run(skipped, "python", "1.0.0b1", skips), [])
        self.assertTrue(run(skipped, "python", "1.0.0b1"))
        self.assertTrue(run(skipped, "python", "1.0.0", skips))

    def test_is_release(self) -> None:
        self.assertTrue(is_release("1.0.0"))
        self.assertTrue(is_release("2.0.0"))
        self.assertFalse(is_release("1.0.0b1"))
        self.assertFalse(is_release("1.0.0-beta.1"))
        self.assertFalse(is_release("0.9.0"))


RESEND = "the HTTP stack doesn't resend a request after a connection reset"
RAW_RETRY_AFTER = "the HTTP stack gives the raw Retry-After header text"
NO_REDIRECT = "the stack's default HTTP client doesn't follow a redirect"
DEFAULT_REQUIRES = {
    "edge/reset-on-get-search": RESEND,
    "faults/reset-before-write": RESEND,
    "idempotency/first-request-never-arrived": RESEND,
    "lifecycle/poll-faults-after-success": RESEND,
    "requests/secrets-redaction": RESEND,
    "wire/reset-after-write": RESEND,
    "wire/reset-before-write": RESEND,
}
CASE_REQUIRES = {
    "requests/secrets-redaction#sdk": RESEND,
    "requests/secrets-redaction#readme-form": RESEND,
    "requests/secrets-redaction#injected": NO_REDIRECT,
    "rate-limits/malformed-retry-after#asctime": RAW_RETRY_AFTER,
    "rate-limits/malformed-retry-after#rfc850": RAW_RETRY_AFTER,
    "rate-limits/malformed-retry-after#imf-fixdate-without-gmt": RAW_RETRY_AFTER,
}


class DotnetRequirementsTest(unittest.TestCase):
    """The conditions the .NET runner reports not-applicable on are in the real manifest."""

    manifest: dict[str, Any] = json.loads((ROOT / "scenarios" / "manifest.json").read_text("utf-8"))

    def test_the_scenarios_and_cases_carry_their_conditions(self) -> None:
        entries = {entry["id"]: entry for entry in self.manifest["scenarios"]}
        for scenario_id, requirement in DEFAULT_REQUIRES.items():
            self.assertEqual(entries[scenario_id].get("requires"), requirement, scenario_id)
        for key, requirement in CASE_REQUIRES.items():
            scenario_id, name = key.split("#")
            case = next(c for c in entries[scenario_id]["cases"] if c["name"] == name)
            self.assertEqual(case.get("requires"), requirement, key)
        rfc3339 = next(
            c
            for c in entries["rate-limits/malformed-retry-after"]["cases"]
            if c["name"] == "rfc3339"
        )
        self.assertNotIn("requires", rfc3339)

    def test_dotnet_may_leave_out_the_socket_pass_of_each_case_and_no_other(self) -> None:
        keys = expected_results(self.manifest, "dotnet")
        for key in CASE_REQUIRES:
            self.assertIn(key, keys)
        document = {
            "sdk": "dotnet",
            "sdkVersion": "1.0.0",
            "contract": "contract-v1.0.0",
            "results": {
                key: (
                    {
                        "status": "not-applicable",
                        "reason": "the stack does",
                        "pass": [],
                    }
                    if all(
                        name == "socket"
                        for name in required_passes(item["entry"]["tags"], socket_pass=True)
                    )
                    else {
                        "status": "passed",
                        "pass": [
                            name
                            for name in required_passes(item["entry"]["tags"], socket_pass=True)
                            if name != "socket"
                        ],
                        "notApplicable": {"socket": "the stack does"},
                    }
                )
                for key, item in keys.items()
                if "negative-control" not in item["entry"]["tags"]
            },
        }
        problems = check(
            self.manifest,
            document,
            [],
            "dotnet",
            "1.0.0",
            contract="contract-v1.0.0",
            socket_pass=True,
        )
        refused = {problem.split(":")[0] for problem in problems}
        self.assertTrue(refused)
        for key, item in keys.items():
            entry, case = item["entry"], item["case"]
            if "negative-control" in entry["tags"]:
                continue
            allowed = "requires" in entry or (case is not None and "requires" in case)
            if key == "wire/injected-client-timeouts#request-timeout":
                allowed = False  # only PHP may claim its condition
            self.assertEqual(key in refused, not allowed, key)


class RequiresRegistryTest(unittest.TestCase):
    """contract/requires.json: every `requires` is a known condition, used, and claimable."""

    def problems(self, scenario: dict[str, Any]) -> list[str]:
        from tools import scenarios  # noqa: PLC0415 - jsonschema is a dev dependency

        checker = scenarios.Checker()
        checker._check_requires("x", scenario)  # noqa: SLF001 - the rule under test
        return checker.problems

    def test_the_registry_and_manifest_agree(self) -> None:
        from tools import scenarios  # noqa: PLC0415 - jsonschema is a dev dependency

        manifest = scenarios.build_manifest()
        self.assertEqual(scenarios._check_conditions(manifest), [])  # noqa: SLF001
        texts = {item["requires"] for item in manifest["conditions"]}
        self.assertIn(RESEND, texts)

    def test_unknown_text_fails(self) -> None:
        problems = self.problems({"tags": [], "requires": "the stack is fast"})
        self.assertIn("isn't a condition of contract/requires.json", "\n".join(problems))

    def test_a_negative_control_has_no_requires(self) -> None:
        problems = self.problems({"tags": ["negative-control"], "requires": RESEND})
        self.assertIn("x: a negative control can't have a `requires`", problems)

    def test_a_condition_must_be_claimable_by_a_language_it_runs_in(self) -> None:
        case: dict[str, Any] = {"requires": "brotli is importable", "onlyFor": ["go"]}
        scenario = {"tags": [], "cases": {"a": case}}
        self.assertIn("none of its languages may claim", "\n".join(self.problems(scenario)))
        case["onlyFor"] = ["python"]
        self.assertEqual(self.problems(scenario), [])


if __name__ == "__main__":
    unittest.main()
