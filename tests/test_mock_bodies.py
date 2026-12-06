"""The mock server's generated bodies fit the strict spec overlay."""

from __future__ import annotations

import importlib.util
import json
import unittest

from tools import scenarios
from tools.common import ROOT

_SPEC = importlib.util.spec_from_file_location("mock_server", ROOT / "mock" / "server.py")
assert _SPEC is not None
assert _SPEC.loader is not None
server = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(server)


class GeneratedSearchTest(unittest.TestCase):
    def test_a_generated_search_fits_the_overlay(self) -> None:
        body = json.loads(b"".join(server.generated_search(3, 2)))
        checker = scenarios.Checker()
        schema = {"$ref": "#/components/schemas/SearchRequestResults"}
        self.assertEqual(checker.overlay_failures(schema, body), [])
        self.assertEqual(len(body["queries"]), 3)


if __name__ == "__main__":
    unittest.main()
