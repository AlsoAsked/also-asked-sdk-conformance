"""tools/check_results.py: silent skips, negative controls, cases, passes and the contract tag."""

from __future__ import annotations

import unittest
from typing import Any

from tools.check_results import check, is_release

MANIFEST: dict[str, Any] = {
    "scenarios": [
        {"id": "operations/get-account", "tags": ["synthetic"], "cases": []},
        {
            "id": "controls/wrong-outcome-expectation",
            "tags": ["synthetic", "negative-control"],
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
    ]
}
PASSED = {"status": "passed", "pass": ["in-process", "socket"]}
WIRE = {"status": "passed", "pass": ["socket"]}


def results(**overrides: dict[str, Any]) -> dict[str, Any]:
    base: dict[str, Any] = {
        "operations/get-account": PASSED,
        "edge/resends-get": PASSED,
        "controls/wrong-outcome-expectation": {
            "status": "failed",
            "pass": ["in-process"],
            "reason": "expected AuthenticationError, got a value",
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

    def test_not_applicable_is_allowed_for_a_scenario_that_requires_a_condition(self) -> None:
        resent = {"status": "not-applicable", "reason": "the HTTP client resends a GET itself"}
        ok = results(**{"edge/resends-get": resent})
        self.assertEqual(run(ok, "python", "1.0.0"), [])
        bad = results(**{"operations/get-account": resent})
        self.assertTrue(run(bad, "python", "1.0.0"))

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


if __name__ == "__main__":
    unittest.main()
