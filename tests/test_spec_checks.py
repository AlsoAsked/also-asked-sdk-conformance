"""The contract files are checked against the pinned spec."""

from __future__ import annotations

import unittest
from typing import Any

from tools import spec
from tools.common import ROOT, load_json


class ContractAgainstSpecTest(unittest.TestCase):
    def setup(self) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        return (
            load_json(ROOT / "spec" / "openapi.json"),
            load_json(ROOT / "contract" / "defaults.json"),
            load_json(ROOT / "contract" / "errors.json"),
        )

    def test_the_committed_files_agree(self) -> None:
        self.assertEqual(spec.check_contract(*self.setup()), [])

    def test_a_server_default_that_differs_fails(self) -> None:
        openapi, defaults, errors = self.setup()
        defaults["serverDefaults"][0]["value"] = "de"
        self.assertIn(
            "the spec says 'en'", "\n".join(spec.check_contract(openapi, defaults, errors))
        )

    def test_the_results_format_default_is_recorded(self) -> None:
        _, defaults, _ = self.setup()
        inputs = {entry["input"]: entry["value"] for entry in defaults["serverDefaults"]}
        self.assertEqual(inputs["getSearch.resultsFormat"], "tree")

    def test_a_base_url_the_spec_doesnt_serve_fails(self) -> None:
        openapi, defaults, errors = self.setup()
        openapi["servers"][1]["url"] = "https://sandbox.alsoaskedapi.com/v2"
        problems = "\n".join(spec.check_contract(openapi, defaults, errors))
        self.assertIn("environments sandbox: baseUrl is", problems)

    def test_a_key_prefix_the_spec_doesnt_name_fails(self) -> None:
        openapi, defaults, errors = self.setup()
        defaults["environments"][0]["keyPrefix"] = "aa-prod-"
        problems = "\n".join(spec.check_contract(openapi, defaults, errors))
        self.assertIn("don't name the key prefix `aa-prod-`", problems)

    def test_an_error_type_without_a_class_or_reason_fails(self) -> None:
        openapi, defaults, errors = self.setup()
        errors["unmapped"] = {}
        problems = "\n".join(spec.check_contract(openapi, defaults, errors))
        self.assertIn("idempotency_key_in_progress", problems)

    def test_the_request_manifest_types_each_body_field(self) -> None:
        openapi, _, _ = self.setup()
        built = spec.build_requests(openapi)
        self.assertEqual(built, load_json(ROOT / "spec" / "requests.json"))
        body = built["operations"]["POST /search"]["body"]
        self.assertEqual(body["/latitude"], "number")
        self.assertEqual(body["/depth"], "integer")
        self.assertEqual(body["/terms/*"], "string")
        self.assertEqual(built["operations"]["GET /search"]["query"]["count"], "integer")

    def test_the_canonical_hash_ignores_key_order(self) -> None:
        self.assertEqual(
            spec.canonical_sha256({"a": 1, "b": 2}), spec.canonical_sha256({"b": 2, "a": 1})
        )


if __name__ == "__main__":
    unittest.main()
