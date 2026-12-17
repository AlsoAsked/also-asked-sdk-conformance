"""The scenario source checks: structural references and the defaults dump."""

from __future__ import annotations

import copy
import unittest
from typing import Any

from tools import scenarios
from tools.common import ROOT, load_json


def _scenario(scenario_id: str) -> dict[str, Any]:
    document: dict[str, Any] = load_json(ROOT / "scenarios" / "expanded" / f"{scenario_id}.json")
    return document


class StructuralReferenceTest(unittest.TestCase):
    def test_unknown_step_arguments_are_checked(self) -> None:
        scenario = _scenario("operations/get-account")
        scenario["steps"][0]["args"] = {"waitTimeoutExtra": {"seconds": 1}}
        checker = scenarios.Checker()
        checker._check_references("x", scenario)  # noqa: SLF001 - the rule under test
        self.assertIn(
            "x: step s1: unknown argument(s) waitTimeoutExtra",
            "\n".join(checker.problems),
        )

    def test_case_level_references_are_checked(self) -> None:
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

    def test_an_error_class_must_be_in_errors_json(self) -> None:
        scenario = _scenario("operations/get-account")
        scenario["expect"]["steps"]["s1"] = {"error": {"class": "NoSuchError"}}
        checker = scenarios.Checker()
        checker._check_references("x", scenario)  # noqa: SLF001 - the rule under test
        self.assertIn(
            "x: expect.steps.s1: NoSuchError isn't in errors.json",
            "\n".join(checker.problems),
        )

    def test_expectation_steps_and_exchanges_must_exist(self) -> None:
        scenario = _scenario("operations/get-account")
        scenario["expect"]["steps"]["ghost"] = {"value": {}}
        scenario["expect"]["distinctSteps"] = ["ghost"]
        checker = scenarios.Checker()
        checker._check_references("x", scenario)  # noqa: SLF001 - the rule under test
        problems = "\n".join(checker.problems)
        self.assertIn("x: expect.steps names unknown step ghost", problems)
        self.assertIn("x: distinctSteps names unknown step ghost", problems)


class DefaultsDumpTest(unittest.TestCase):
    def test_the_defaults_dump_must_equal_defaults_json(self) -> None:
        expect = _scenario("requests/defaults-dump")["expect"]
        checker = scenarios.Checker()
        checker._check_defaults("x", expect)  # noqa: SLF001 - the rule under test
        self.assertEqual(checker.problems, [])
        changed = copy.deepcopy(expect)
        changed["construct"]["value"]["defaults"]["maxRetries"] = 3
        checker = scenarios.Checker()
        checker._check_defaults("x", changed)  # noqa: SLF001 - the rule under test
        self.assertIn(
            "x: expect.construct.value.defaults.maxRetries is 3; defaults.json gives 2",
            "\n".join(checker.problems),
        )


if __name__ == "__main__":
    unittest.main()
