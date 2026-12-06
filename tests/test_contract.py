"""The generated CONTRACT.md tables: blocking times and value rendering."""

from __future__ import annotations

import copy
import unittest

from tools import contract
from tools.common import ROOT, load_json

DEFAULTS = load_json(ROOT / "contract" / "defaults.json")


class BlockingTimesTest(unittest.TestCase):
    def test_the_defaults(self) -> None:
        times = dict(contract.blocking_times(DEFAULTS))
        self.assertEqual(times["getAccount, listSearches, getSearch, deleteSearch"], 152)
        self.assertEqual(times["performSearch, one term (POST)"], 252)

    def test_every_attempt_ordering_counts(self) -> None:
        defaults = copy.deepcopy(DEFAULTS)
        next(o for o in defaults["options"] if o["name"] == "maxRetryWait")["default"] = 0
        times = dict(contract.blocking_times(defaults))
        # A synchronous POST that times out, then two async attempts that time out: 138 + 38 + 30.
        self.assertEqual(times["performSearch, one term (POST)"], 206)


class CellTest(unittest.TestCase):
    def test_booleans_are_json_values_and_flags_are_words(self) -> None:
        self.assertEqual(contract.cell(True), "`true`")
        self.assertEqual(contract.flag(False), "no")


if __name__ == "__main__":
    unittest.main()
