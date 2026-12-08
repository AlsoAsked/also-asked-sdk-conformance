"""The SDK names check: an exported surface compared with names.json."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tools import surface

LANGUAGES = ["php", "typescript", "dotnet", "python", "rust", "go"]


def _document(expected: surface.Expected) -> dict[str, Any]:
    return {
        "language": expected.language,
        "entries": [
            {"owner": list(owner), "symbol": symbol, "kind": entry["kind"]}
            for (owner, symbol), entry in expected.entries.items()
        ],
        "parents": dict(expected.parents),
    }


def _problems(document: dict[str, Any]) -> list[str]:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "surface.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        expected = surface.Expected(document["language"])
        actual, parents = surface.load_actual(path, document["language"])
        return surface.compare(expected, actual, parents)


class SurfaceCheckTest(unittest.TestCase):
    def test_the_expected_surface_passes_in_every_language(self) -> None:
        for language in LANGUAGES:
            with self.subTest(language=language):
                self.assertEqual(_problems(_document(surface.Expected(language))), [])

    def test_a_missing_member_fails(self) -> None:
        document = _document(surface.Expected("python"))
        document["entries"] = [
            e
            for e in document["entries"]
            if not (e["owner"] == ["alsoasked.AlsoAskedClient"] and e["symbol"] == "get_account")
        ]
        self.assertIn(
            "missing method alsoasked.AlsoAskedClient -> get_account (op.getAccount)",
            _problems(document),
        )

    def test_an_unlisted_member_fails_but_an_extra_argument_doesnt(self) -> None:
        document = _document(surface.Expected("python"))
        document["entries"].append(
            {"owner": ["alsoasked.AlsoAskedClient"], "symbol": "raw", "kind": "method"}
        )
        document["entries"].append(
            {
                "owner": ["alsoasked.AlsoAskedClient", "get_search"],
                "symbol": "search_id",
                "kind": "parameter",
            }
        )
        self.assertEqual(_problems(document), ["unlisted method alsoasked.AlsoAskedClient -> raw"])

    def test_an_unlisted_keyword_argument_fails(self) -> None:
        document = _document(surface.Expected("python"))
        document["entries"].append(
            {
                "owner": ["alsoasked.AlsoAskedClient", "get_search"],
                "symbol": "raw",
                "kind": "keyword argument",
            }
        )
        self.assertEqual(
            _problems(document),
            ["unlisted keyword argument alsoasked.AlsoAskedClient.get_search -> raw"],
        )

    def test_a_property_exported_as_a_method_fails(self) -> None:
        document = _document(surface.Expected("python"))
        for entry in document["entries"]:
            if entry["owner"] == ["alsoasked.Search"] and entry["symbol"] == "is_complete":
                entry["kind"] = "method"
        self.assertEqual(
            _problems(document),
            [
                (
                    "alsoasked.Search -> is_complete is a method, expected a read-only property "
                    "(helper.Search.isComplete)"
                )
            ],
        )

    def test_inherited_error_fields_count_and_the_parent_is_checked(self) -> None:
        expected = surface.Expected("typescript")
        self.assertNotIn((("RateLimitError",), "requestId"), expected.entries)
        self.assertIn(
            (("RateLimitError",), "requestId"),
            surface.effective(expected.entries, expected.parents),
        )
        document = _document(expected)
        document["parents"]["RateLimitError"] = "AlsoAskedError"
        problems = _problems(document)
        self.assertIn("RateLimitError extends AlsoAskedError, expected APIError", problems)

    def test_go_sentinels_hand_their_fields_to_the_api_error(self) -> None:
        expected = surface.Expected("go")
        for field in ("Page", "FieldErrors", "Allow", "RequestID", "Error"):
            self.assertIn((("alsoasked.APIError",), field), expected.entries)
        self.assertIn((("alsoasked.ConfigurationError",), "Retryable"), expected.entries)

    def test_rust_error_fields_sit_on_the_one_error_struct(self) -> None:
        expected = surface.Expected("rust")
        for field in ("error_type", "page", "search_inputs", "is_retryable"):
            self.assertIn((("alsoasked::Error",), field), expected.entries)
        self.assertNotIn((("alsoasked::Error",), "source"), expected.entries)

    def test_every_enum_value_is_expected(self) -> None:
        expected = surface.Expected("go")
        self.assertIn(((), "alsoasked.RegionGB"), expected.entries)
        self.assertIn(((), "alsoasked.LanguageZhTW"), expected.entries)
        python = surface.Expected("python")
        self.assertIn((("alsoasked.SearchStatus",), "NO_RESULTS"), python.entries)

    def test_the_async_client_mirrors_the_sync_client_without_deadline(self) -> None:
        expected = surface.Expected("python")
        owner = ("alsoasked.AsyncAlsoAskedClient", "perform_search")
        self.assertIn((owner, "idempotency_key"), expected.entries)
        self.assertNotIn((owner, "deadline"), expected.entries)
        self.assertIn(
            (("alsoasked.AlsoAskedClient", "perform_search"), "deadline"), expected.entries
        )

    def test_the_matrix_renders_every_language(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            paths = {}
            for language in LANGUAGES:
                path = Path(directory) / f"{language}.json"
                path.write_text(json.dumps(_document(surface.Expected(language))), "utf-8")
                paths[language] = path
            text = surface.render_matrix(surface.Expected("go").names, paths)
        self.assertIn("| `op.getAccount` | `getAccount` | `getAccount` | `GetAccountAsync`", text)
        self.assertIn("- Rust: 0 problems", text)


if __name__ == "__main__":
    unittest.main()
