"""The names table check: generated rows, cell rules, coverage and case names."""

from __future__ import annotations

import unittest
from typing import Any
from unittest import mock

from tools import names
from tools.common import load_json


def _row(document: dict[str, Any], row_id: str) -> dict[str, Any]:
    return next(row for row in document["rows"] if row["id"] == row_id)


def _problems(document: dict[str, Any]) -> str:
    return "\n".join(names.check(document))


class NamesCheckTest(unittest.TestCase):
    def test_the_committed_table_passes(self) -> None:
        document = load_json(names.NAMES)
        self.assertEqual(names.check(document), [])

    def test_an_edited_field_row_is_drift(self) -> None:
        document = load_json(names.NAMES)
        _row(document, "field.Search.id")["cells"]["go"]["symbol"] = "Id"
        self.assertIn("generated rows", _problems(document))

    def test_a_field_exception_changes_the_generated_row(self) -> None:
        document = load_json(names.NAMES)
        document["fieldRules"]["exceptions"] = []
        rows = names.regenerate(document)
        cell = next(r for r in rows if r["id"] == "field.WebhookEvent.type")["cells"]["rust"]
        self.assertEqual(cell["symbol"], "type")

    def test_a_cell_needs_a_symbol_or_a_note(self) -> None:
        document = load_json(names.NAMES)
        _row(document, "op.getAccount")["cells"]["go"] = {"kind": "method"}
        self.assertIn("only a note", _problems(document))

    def test_an_owner_must_have_a_symbol_in_that_language(self) -> None:
        document = load_json(names.NAMES)
        cell = _row(document, "option.environment")["cells"]["php"]
        cell["owner"] = "type.ClientBuilder"
        self.assertIn("has no php symbol", _problems(document))

    def test_a_top_level_symbol_must_be_qualified(self) -> None:
        document = load_json(names.NAMES)
        _row(document, "model.Search")["cells"]["python"]["symbol"] = "Search"
        self.assertIn("isn't qualified", _problems(document))

    def test_two_alike_symbols_under_one_owner_fail(self) -> None:
        document = load_json(names.NAMES)
        _row(document, "op.listSearches")["cells"]["python"]["symbol"] = "get_account"
        self.assertIn("appears 2 times", _problems(document))

    def test_a_missing_error_field_row_fails(self) -> None:
        document = load_json(names.NAMES)
        document["rows"] = [r for r in document["rows"] if r["id"] != "errorField.argument"]
        self.assertIn("missing errorField.argument", _problems(document))

    def test_two_values_with_one_constant_name_fail(self) -> None:
        document = load_json(names.NAMES)
        enums = {"WebhookFormat": ["v1.1", "v11"]}
        with mock.patch.object(names, "all_enums", return_value=enums):
            problems = names.check_case_clashes(document)
        self.assertIn("caseRules: dotnet WebhookFormat values clash as V11", problems)
        self.assertNotIn("caseRules: python WebhookFormat values clash", "\n".join(problems))

    def test_case_styles(self) -> None:
        self.assertEqual(names.case_name("zh-CN", "pascal"), "ZhCN")
        self.assertEqual(names.case_name("zh-CN", "rustCamel"), "ZhCn")
        self.assertEqual(names.case_name("zh-CN", "upperSnake"), "ZH_CN")
        self.assertEqual(names.case_name("gb", "upper"), "GB")
        self.assertEqual(names.case_name("v1.1", "pascal"), "V1_1")
        self.assertEqual(names.case_name("v1.1", "pascal", ""), "V11")

    def test_field_casing(self) -> None:
        go = {"id": "ID", "ids": "IDs"}
        self.assertEqual(names.cased("requestIds", "pascal", go), "RequestIDs")
        self.assertEqual(names.cased("aiOverviewHrefs", "snake"), "ai_overview_hrefs")
        self.assertEqual(names.cased("payAsYouGoCredits", "pascal"), "PayAsYouGoCredits")


if __name__ == "__main__":
    unittest.main()
