"""The cross-SDK review artefacts: defaults, error table and scenario traces."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tools import review_artefacts, surface
from tools.common import ROOT, load_json


def _write(directory: str, name: str, document: Any) -> Path:  # noqa: ANN401 - a JSON value
    path = Path(directory) / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _surface_document(language: str) -> dict[str, Any]:
    expected = surface.Expected(language)
    return {
        "language": language,
        "entries": [
            {"owner": list(owner), "symbol": symbol, "kind": entry["kind"]}
            for (owner, symbol), entry in expected.entries.items()
        ],
        "parents": dict(expected.parents),
    }


class DefaultsTest(unittest.TestCase):
    def test_the_contract_dump_has_no_problems_and_a_changed_value_is_flagged(self) -> None:
        dump = review_artefacts.expected_defaults()
        with tempfile.TemporaryDirectory() as directory:
            good = _write(directory, "good.json", dump)
            bad = _write(directory, "bad.json", {**dump, "maxRetries": 3})
            self.assertTrue(
                review_artefacts.render_defaults({"php": good}).endswith("## Problems\n\nnone\n")
            )
            text = review_artefacts.render_defaults({"php": bad})
        self.assertIn("`maxRetries` is `3`, expected `2`", text)


class ErrorTableTest(unittest.TestCase):
    def test_a_wrong_parent_and_a_missing_field_are_flagged(self) -> None:
        document = _surface_document("typescript")
        document["parents"]["AuthenticationError"] = "AlsoAskedError"
        document["entries"] = [
            entry
            for entry in document["entries"]
            if entry["owner"] != ["ValidationError"] or entry["symbol"] != "fieldErrors"
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = _write(directory, "surface.json", document)
            text = review_artefacts.render_errors({"typescript": path})
        self.assertIn("AuthenticationError extends AlsoAskedError, expected APIError", text)
        self.assertIn("ValidationError lacks fieldErrors", text)


class TracesTest(unittest.TestCase):
    def test_the_elapsed_time_a_scenario_asserts_is_listed(self) -> None:
        self.assertIn(
            "120-120.05",
            review_artefacts.asserted_elapsed("lifecycle/deadline-option-error-carries-key"),
        )

    def test_an_owed_scenario_missing_from_results_is_flagged(self) -> None:
        manifest = load_json(ROOT / "scenarios" / "manifest.json")
        keys = [
            entry["id"]
            for entry in manifest["scenarios"]
            if "onlyFor" not in entry and not entry["cases"]
        ]
        results = {key: {"status": "passed", "pass": ["in-process"]} for key in keys[1:]}
        document = {
            "sdkVersion": "1.0.0",
            "contract": "contract-v1.1.15",
            "runtime": "test",
            "results": results,
        }
        with tempfile.TemporaryDirectory() as directory:
            path = _write(directory, "results.json", document)
            text = review_artefacts.render_traces({"php": path})
        self.assertIn(f"PHP: {keys[0]} owed but not reported", text.replace("`", ""))
