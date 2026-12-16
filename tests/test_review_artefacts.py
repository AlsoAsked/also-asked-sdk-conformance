"""The cross-SDK review artefacts: defaults, errors, verdicts, User-Agents and packages."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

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
            key_name = item["entry"].get("negativeControlKey", "")
            results[key] = {
                "status": "failed",
                "reason": f"s1: {key_name} differs",
                "pass": passes,
            }
        else:
            results[key] = {"status": "passed", "pass": passes}
    for key in check_results.expected_vectors(MANIFEST, language):
        results[key] = {"status": "passed", "pass": ["in-process"]}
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

    def test_asserted_retryable_is_read_from_passing_scenarios_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            surface_path = _write(directory, "surface.json", _surface("php"))
            results_path = _write(directory, "results.json", _results("php"))
            clean = review_artefacts.render_errors({"php": surface_path}, {"php": results_path})
        self.assertEqual(clean[1], [])
        self.assertIn("asserted retryable true", clean[0])
        document = _results("php")
        asserted = review_artefacts.asserted_retryable({"php": document}, MANIFEST)["php"]
        self.assertEqual(asserted[("AuthenticationError", 401)], {False})
        for key in document["results"]:
            document["results"][key] = {"status": "failed", "reason": "x", "pass": []}
        self.assertEqual(
            review_artefacts.asserted_retryable({"php": document}, MANIFEST)["php"], {}
        )

    def test_an_asserted_retryable_that_contradicts_errors_json_is_a_problem(self) -> None:
        classes = {
            entry["name"]: entry
            for entry in load_json(ROOT / "contract" / "errors.json")["classes"]
        }
        problems = review_artefacts.retryable_problems(
            "php",
            {
                ("AuthenticationError", 401): {True},
                ("ApiError", 525): {True},
                ("ApiError", 502): {True},
            },
            classes,
        )
        says = ", errors.json says False"
        self.assertEqual(
            problems,
            [
                "PHP: scenarios assert retryable [True] for ApiError with status 525" + says,
                "PHP: scenarios assert retryable [True] for AuthenticationError with status 401"
                + says,
            ],
        )

    def test_the_problems_of_one_sdk_do_not_depend_on_the_others_in_the_run(self) -> None:
        document = _surface("typescript", drop=("RateLimit",))  # the model, not the error
        with tempfile.TemporaryDirectory() as directory:
            ts = _write(directory, "ts.json", document)
            rust = _write(directory, "rust.json", _surface("rust"))
            alone = review_artefacts.render_errors({"typescript": ts})[1]
            beside = review_artefacts.render_errors({"typescript": ts, "rust": rust})[1]
        self.assertEqual(alone, beside)

    def test_fields_are_listed_on_the_class_that_holds_them(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = _write(directory, "surface.json", _surface("go"))
            text, _ = review_artefacts.render_errors({"go": path})
        row = next(line for line in text.splitlines() if line.startswith("| `AuthenticationError`"))
        self.assertIn("fields on `alsoasked.APIError`: ", row)
        self.assertNotIn("fields: none", row)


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

    def test_traces_are_compared_and_differences_are_advisory_unless_strict(self) -> None:
        key = "decoding/2xx-json-array"
        trace = {
            "elapsed": 5.0,
            "requests": [
                {"request": "GET /account", "at": 0},
                {"request": "GET /account", "at": 5.0},
            ],
            "steps": {"s1": {"ok": True}},
        }
        other = {
            **trace,
            "requests": [
                {"request": "GET /account", "at": 0},
                {"request": "GET /account", "at": 5.2},
            ],
        }
        same = _results(
            "php",
            **{
                key.replace("/", "__"): {
                    "status": "passed",
                    "pass": ["in-process", "socket"],
                    "trace": trace,
                }
            },
        )
        later = _results(
            "python",
            **{
                key.replace("/", "__"): {
                    "status": "passed",
                    "pass": ["in-process", "socket"],
                    "trace": other,
                }
            },
        )
        text, problems = self._render({"php": same, "python": later})
        self.assertEqual(problems, [])
        self.assertIn(f"- {key}: Python against PHP: request times [0, 5.2] against [0, 5.0]", text)
        equal = _results(
            "python",
            **{
                key.replace("/", "__"): {
                    "status": "passed",
                    "pass": ["in-process", "socket"],
                    "trace": trace,
                }
            },
        )
        self.assertIn("No differences.", self._render({"php": same, "python": equal})[0])
        with tempfile.TemporaryDirectory() as directory:
            paths = {
                "php": _write(directory, "php.json", same),
                "python": _write(directory, "python.json", later),
            }
            strict = review_artefacts.render_traces(paths, socket_pass=True, strict_traces=True)[1]
        self.assertEqual(len(strict), 1)
        self.assertTrue(strict[0].startswith("trace: "))

    def test_requests_that_arrive_in_another_order_at_the_same_time_are_the_same_trace(
        self,
    ) -> None:
        first = {"request": "GET /a", "at": 1}
        second = {"request": "GET /b", "at": 1}
        base = {"elapsed": 1.0, "steps": {}}
        traces = {
            "php": {**base, "requests": [first, second]},
            "python": {**base, "requests": [second, first]},
        }
        self.assertEqual(review_artefacts.trace_differences(traces), [])

    def test_a_case_row_shows_only_its_own_window(self) -> None:
        text, _ = self._render({"php": _results("php")})
        row = next(line for line in text.splitlines() if "429-during-wait#three-429s" in line)
        self.assertIn("| 8-8.05 |", row)

    def test_a_key_the_manifest_lacks_is_a_problem_and_does_not_crash(self) -> None:
        document = _results("php")
        document["results"]["rate-limits/429-during-wait#no-such-case"] = {"status": "passed"}
        document["results"]["decoding/2xx-json-array#no-cases-here"] = {"status": "passed"}
        problems = self._render({"php": document})[1]
        self.assertTrue(any("no-such-case: not in the manifest" in p for p in problems))

    def test_an_owed_result_that_is_missing_is_marked_missing_in_its_row(self) -> None:
        key = "cancel/cancel-during-rate-limit-sleep"
        document = _results("php")
        del document["results"][key]
        text, _ = self._render({"php": document, "python": _results("python")})
        row = next(line for line in text.splitlines() if line.startswith(f"| `{key}`"))
        self.assertIn("MISSING (not reported)", row)
        other = next(line for line in text.splitlines() if "requests/use-after-close" in line)
        self.assertIn("not owed (onlyFor", other)

    def test_a_skipped_result_needs_its_reason_in_the_skips_file(self) -> None:
        key = "decoding/2xx-json-array"
        document = _results("php", **{key.replace("/", "__"): {"status": "skipped", "pass": []}})
        with tempfile.TemporaryDirectory() as directory:
            path = _write(directory, "php.json", document)
            bare = review_artefacts.render_traces({"php": path}, socket_pass=True)[1]
            skips = _write(directory, "skips.json", [{"id": key, "reason": "no Brotli here"}])
            listed = review_artefacts.render_traces(
                {"php": path}, {"php": skips}, socket_pass=True
            )[1]
        self.assertTrue(any(key in problem and "skips file" in problem for problem in bare))
        self.assertEqual(listed, [])

    def test_a_contract_tag_other_than_the_one_given_is_a_problem(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = _write(directory, "php.json", _results("php"))
            problems = review_artefacts.render_traces(
                {"php": path}, socket_pass=True, contract="contract-v9.9.9"
            )[1]
        self.assertTrue(
            any("pins contract-v1.1.15, expected contract-v9.9.9" in p for p in problems)
        )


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

    def test_an_unreadable_input_is_a_usage_error_that_names_the_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            broken = Path(directory) / "broken.json"
            broken.write_text("{not json")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                review_artefacts.main(["traces", "--results", f"php={broken}"])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("broken.json", stderr.getvalue())

    def test_a_defaults_run_whose_results_lack_the_unit_scenario_is_a_problem(self) -> None:
        dump = {name: value for name, value, _ in review_artefacts.contract_defaults()}
        document = _results("php")
        del document["results"]["options/duration-wrong-unit"]
        with tempfile.TemporaryDirectory() as directory:
            dump_path = _write(directory, "dump.json", dump)
            results = _write(directory, "results.json", document)
            problems = review_artefacts.render_defaults({"php": dump_path}, {"php": results})[1]
        self.assertEqual(problems, ["PHP: options/duration-wrong-unit isn't reported"])


class UserAgentTest(unittest.TestCase):
    def _line(self, agent: str, **extra: str) -> str:
        headers = {
            "User-Agent": agent,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        return json.dumps({"method": "POST", "path": "/search", "headers": {**headers, **extra}})

    def _problems(self, line: str, suffix: str | None = "my-app/1.2") -> list[str]:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "headers.jsonl"
            path.write_text(line + "\n")
            return review_artefacts.render_user_agents({"php": path}, suffix)[1]

    def test_a_correct_user_agent_and_a_charset_content_type_pass(self) -> None:
        agent = "also-asked-php/2.0.0 (PHP/8.5.13) my-app/1.2"
        self.assertEqual(self._problems(self._line(agent)), [])
        line = self._line(agent, **{"Content-Type": "application/json; charset=utf-8"})
        self.assertEqual(self._problems(line), [])

    def test_the_form_the_suffix_and_the_banned_headers_are_checked(self) -> None:
        missing_suffix = self._line("also-asked-php/2.0.0 (PHP/8.5.13)")
        spaced_runtime = self._line("also-asked-php/2.0.0 (PHP 8.5.13) my-app/1.2")
        other_language = self._line("also-asked-go/2.0.0 (go/1.26)")
        self.assertEqual(len(self._problems(missing_suffix)), 1)
        self.assertEqual(len(self._problems(spaced_runtime)), 1)
        self.assertEqual(len(self._problems(other_language, suffix=None)), 1)
        banned = self._line("also-asked-php/2.0.0 (PHP/8.5.13) my-app/1.2", **{"X-Request-Id": "a"})
        self.assertEqual(self._problems(banned), ["PHP POST: sends x-request-id"])


class PackageContentsTest(unittest.TestCase):
    def test_a_denied_path_is_a_problem(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            listing = Path(directory) / "files.txt"
            listing.write_text(
                "src/a.py\nllms.txt\nconformance-skips.json\npyproject.toml.orig\nexamples/a.py\n"
            )
            problems = review_artefacts.render_package_contents({"python": listing})[1]
        self.assertEqual(len(problems), 3)
