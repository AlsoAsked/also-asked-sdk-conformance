"""The cross-SDK review artefacts: defaults, errors, verdicts, User-Agents and packages."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tools import check_results, review_artefacts, surface
from tools.common import ROOT, load_json, parse_pairs

MANIFEST = load_json(ROOT / "scenarios" / "manifest.json")


def _write(directory: str, name: str, document: Any) -> Path:  # noqa: ANN401 - a JSON value
    path = Path(directory) / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _surface(language: str, *, drop: tuple[str, ...] = ()) -> dict[str, Any]:
    expected = surface.Expected(language)
    return {
        "language": language,
        "entries": [
            {"owner": list(owner), "symbol": symbol, "kind": entry["kind"]}
            for (owner, symbol), entry in expected.entries.items()
            if symbol not in drop
        ],
        "parents": dict(expected.parents),
    }


def _results(language: str, **overrides: dict[str, Any]) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for key, item in check_results.expected_results(MANIFEST, language).items():
        passes = check_results.required_passes(item["entry"]["tags"], socket_pass=True)
        if "negative-control" in item["entry"]["tags"]:
            results[key] = {"status": "failed", "reason": "the control fails", "pass": passes}
        else:
            results[key] = {"status": "passed", "pass": passes}
    results.update({key.replace("__", "/"): value for key, value in overrides.items()})
    return {
        "sdk": language,
        "sdkVersion": "1.0.0b1",
        "contract": "contract-v1.1.15",
        "contractCommit": "8" * 40,
        "runtime": "test",
        "results": results,
    }


class DefaultsTest(unittest.TestCase):
    def test_the_contract_defaults_equal_the_dump_scenario(self) -> None:
        scenario = load_json(ROOT / "scenarios" / "src" / "requests" / "defaults-dump.json")
        dump = scenario["expect"]["construct"]["value"]["defaults"]
        self.assertEqual(
            {name: value for name, value, _ in review_artefacts.contract_defaults()}, dump
        )

    def test_a_changed_missing_or_unlisted_default_is_a_problem(self) -> None:
        dump = {name: value for name, value, _ in review_artefacts.contract_defaults()}
        with tempfile.TemporaryDirectory() as directory:
            good = _write(directory, "good.json", dump)
            changed = {**dump, "maxRetries": 3, "extra": 1}
            del changed["waitTimeout"]
            bad = _write(directory, "bad.json", changed)
            self.assertEqual(review_artefacts.render_defaults({"php": good})[1], [])
            problems = review_artefacts.render_defaults({"php": bad})[1]
        self.assertEqual(
            sorted(problems),
            [
                "PHP: `maxRetries` is 3, expected 2",
                'PHP: `waitTimeout` is "MISSING", expected 1200',
                "PHP: unlisted default `extra`",
            ],
        )


class ErrorTableTest(unittest.TestCase):
    def test_a_clean_surface_has_no_problems_in_a_class_language_and_a_sentinel_language(
        self,
    ) -> None:
        for language in ("typescript", "go", "rust"):
            with self.subTest(language=language), tempfile.TemporaryDirectory() as directory:
                path = _write(directory, "surface.json", _surface(language))
                text, problems = review_artefacts.render_errors({language: path})
                self.assertEqual(problems, [])
                self.assertNotIn("MISSING", text)

    def test_a_missing_class_shows_in_its_cell_and_the_problems(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = _write(
                directory, "surface.json", _surface("go", drop=("alsoasked.ErrAuthentication",))
            )
            text, problems = review_artefacts.render_errors({"go": path})
        self.assertIn("MISSING `alsoasked.ErrAuthentication`", text)
        self.assertTrue(any("ErrAuthentication" in problem for problem in problems))

    def test_a_wrong_parent_and_a_missing_field_are_problems(self) -> None:
        document = _surface("typescript", drop=("fieldErrors",))
        document["parents"]["AuthenticationError"] = "AlsoAskedError"
        with tempfile.TemporaryDirectory() as directory:
            path = _write(directory, "surface.json", document)
            _, problems = review_artefacts.render_errors({"typescript": path})
        self.assertTrue(any("AuthenticationError extends AlsoAskedError" in p for p in problems))
        self.assertTrue(any("fieldErrors" in problem for problem in problems))

    def test_asserted_retryable_is_read_from_passing_scenarios_and_checked(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            surface_path = _write(directory, "surface.json", _surface("php"))
            results_path = _write(directory, "results.json", _results("php"))
            clean = review_artefacts.render_errors({"php": surface_path}, {"php": results_path})
            self.assertEqual(clean[1], [])
            self.assertIn("asserted retryable true", clean[0])
            wrong = {"php": {"AuthenticationError": {True}}}
            with mock.patch.object(review_artefacts, "_asserted_retryable", return_value=wrong):
                problems = review_artefacts.render_errors(
                    {"php": surface_path}, {"php": results_path}
                )[1]
        message = (
            "PHP: scenarios assert retryable [True] for AuthenticationError, errors.json says "
        )
        self.assertEqual(problems, [message + "False"])


class TracesTest(unittest.TestCase):
    def _render(self, documents: dict[str, dict[str, Any]]) -> tuple[str, list[str]]:
        with tempfile.TemporaryDirectory() as directory:
            paths = {
                lang: _write(directory, f"{lang}.json", doc) for lang, doc in documents.items()
            }
            return review_artefacts.render_traces(paths, socket_pass=True)

    def test_clean_results_have_no_problems(self) -> None:
        self.assertEqual(
            self._render({"php": _results("php"), "python": _results("python")})[1], []
        )

    def test_a_failed_a_missing_and_a_wrongly_passed_result_are_problems(self) -> None:
        keys = sorted(check_results.expected_results(MANIFEST, "php"))
        failed, missing = keys[0], keys[1]
        document = _results(
            "php", **{failed.replace("/", "__"): {"status": "failed", "reason": "x"}}
        )
        del document["results"][missing]
        control = "controls/wrong-outcome-expectation"
        document["results"][control] = {"status": "passed", "pass": ["in-process", "socket"]}
        problems = self._render({"php": document})[1]
        self.assertTrue(any(failed in problem and "failed" in problem for problem in problems))
        self.assertTrue(
            any(missing in problem and "not reported" in problem for problem in problems)
        )
        self.assertTrue(any(control in problem for problem in problems))

    def test_a_file_that_is_another_languages_results_is_a_problem(self) -> None:
        problems = self._render({"php": _results("python")})[1]
        self.assertTrue(any("results file of python" in problem for problem in problems))

    def test_sdks_that_report_different_verdicts_are_a_problem(self) -> None:
        key = "decoding/2xx-json-array"
        other = _results(
            "python", **{key.replace("/", "__"): {"status": "passed", "pass": ["in-process"]}}
        )
        problems = self._render({"php": _results("php"), "python": other})[1]
        self.assertTrue(any(key in problem and "different" in problem for problem in problems))

    def test_a_case_row_shows_only_its_own_window(self) -> None:
        text, _ = self._render({"php": _results("php")})
        row = next(line for line in text.splitlines() if "429-during-wait#three-429s" in line)
        self.assertIn("| 8-8.05 |", row)


class InputTest(unittest.TestCase):
    def test_an_unknown_or_repeated_label_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            parse_pairs(["ts=a.json"])
        with self.assertRaises(ValueError):
            parse_pairs(["php=a.json", "php=b.json"])

    def test_the_command_line_exits_1_when_there_are_problems(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            good = _write(directory, "r.json", _results("php"))
            bad = _write(directory, "bad.json", _results("python"))
            output = Path(directory) / "out.md"
            args = ["traces", "--socket-pass", "--output", str(output), "--results"]
            self.assertEqual(review_artefacts.main([*args, f"php={good}"]), 0)
            self.assertEqual(review_artefacts.main([*args, f"php={bad}"]), 1)


class UserAgentTest(unittest.TestCase):
    def _line(self, agent: str, **extra: str) -> str:
        headers = {
            "User-Agent": agent,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        return json.dumps({"method": "POST", "path": "/search", "headers": {**headers, **extra}})

    def test_the_form_and_the_suffix_rule_are_checked(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            good = Path(directory) / "good.jsonl"
            good.write_text(self._line("also-asked-php/2.0.0 (PHP/8.5.13) my-app/1.2") + "\n")
            bad = Path(directory) / "bad.jsonl"
            bad.write_text(
                self._line("also-asked-php/2.0.0 (PHP/8.5.13)", **{"X-Request-Id": "a"}) + "\n"
            )
            self.assertEqual(
                review_artefacts.render_user_agents({"php": good}, "my-app/1.2")[1], []
            )
            problems = review_artefacts.render_user_agents({"php": bad}, "my-app/1.2")[1]
        self.assertEqual(len(problems), 2)


class PackageContentsTest(unittest.TestCase):
    def test_a_denied_path_is_a_problem(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            listing = Path(directory) / "files.txt"
            listing.write_text("src/a.py\nllms.txt\nconformance-skips.json\npyproject.toml.orig\n")
            problems = review_artefacts.render_package_contents({"python": listing})[1]
        self.assertEqual(len(problems), 3)
