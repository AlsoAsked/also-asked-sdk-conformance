"""The generated CONTRACT.md tables, the version line, the tag check and the cited sections."""

from __future__ import annotations

import copy
import re
import unittest

from tools import contract
from tools.common import ROOT, load_json

DEFAULTS = load_json(ROOT / "contract" / "defaults.json")


class BlockingTimesTest(unittest.TestCase):
    def test_the_defaults(self) -> None:
        times = dict(contract.blocking_times(DEFAULTS))
        self.assertEqual(times["getAccount, listSearches, getSearch, deleteSearch"], 406)
        self.assertEqual(times["startSearch (POST)"], 421)
        self.assertEqual(times["performSearch, one term (POST)"], 406)

    def test_every_attempt_ordering_counts(self) -> None:
        defaults = copy.deepcopy(DEFAULTS)
        next(o for o in defaults["options"] if o["name"] == "maxRetryWait")["default"] = 0
        times = dict(contract.blocking_times(defaults))
        # Three attempts that each time out at 130 s with 0.5 s and 1 s backoff: 138 + 138 + 130.
        self.assertEqual(times["performSearch, one term (POST)"], 406)


class CellTest(unittest.TestCase):
    def test_booleans_are_json_values_and_flags_are_words(self) -> None:
        self.assertEqual(contract.cell(True), "`true`")
        self.assertEqual(contract.flag(False), "no")


class VersionLineTest(unittest.TestCase):
    def test_the_line_must_name_the_newest_changelog_release(self) -> None:
        changelog = "## [Unreleased]\n\n## [contract-v1.2.0] - 2026-12-13\n\n## [contract-v1.1.9]\n"
        self.assertEqual(
            contract.version_problems("Contract version: `contract-v1.2.0`.", changelog), []
        )
        stale = contract.version_problems("Contract version: `contract-v1.1.9`.", changelog)
        self.assertIn("newest CHANGELOG release is contract-v1.2.0", stale[0])
        self.assertTrue(contract.version_problems("no line", changelog))

    def test_this_repos_line_is_current(self) -> None:
        self.assertEqual(contract.check(), [])


class SectionReferenceTest(unittest.TestCase):
    def test_every_section_a_source_cites_is_a_heading(self) -> None:
        # `CONTRACT.md, "Name"` in a scenario, example or checker-vector source must name a heading,
        # or the start of one ("Decoding" for "Decoding (generated)").
        headings = [
            re.sub(r"^#+ ", "", line)
            for line in contract.CONTRACT.read_text(encoding="utf-8").splitlines()
            if line.startswith("#")
        ]
        cited = re.compile(r'CONTRACT\.md,? \\?"([^"\\]+)\\?"')
        sources = [
            *sorted((ROOT / "scenarios" / "src").rglob("*.json")),
            *sorted((ROOT / "examples" / "src").rglob("*.json")),
            ROOT / "scenarios" / "checker-vectors.json",
        ]
        stale = [
            f"{path.relative_to(ROOT)}: {match.group(1)}"
            for path in sources
            for match in cited.finditer(path.read_text(encoding="utf-8"))
            if not any(heading.startswith(match.group(1)) for heading in headings)
        ]
        self.assertEqual(stale, [])


class CheckTagTest(unittest.TestCase):
    CHANGELOG = "## [Unreleased]\n\n## [contract-v1.3.0] - 2026-12-14\n\n## [contract-v1.2.0]\n"

    def test_the_release_commit_passes(self) -> None:
        line = "Contract version: `contract-v1.3.0`."
        self.assertEqual(contract.tag_problems("contract-v1.3.0", line, self.CHANGELOG), [])

    def test_a_tag_on_a_commit_without_its_section_fails(self) -> None:
        # The contract-v1.2.0 slip: the tagged commit still had everything under [Unreleased].
        line = "Contract version: `contract-v1.2.0`."
        problems = contract.tag_problems("contract-v1.4.0", line, self.CHANGELOG)
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("newest release section is contract-v1.3.0, not contract-v1.4.0", problems[0])
        self.assertIn("line is contract-v1.2.0, not contract-v1.4.0", problems[1])

    def test_a_stale_version_line_alone_fails(self) -> None:
        line = "Contract version: `contract-v1.2.0`."
        problems = contract.tag_problems("contract-v1.3.0", line, self.CHANGELOG)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("`Contract version:` line", problems[0])

    def test_only_a_contract_tag_is_checked(self) -> None:
        for bad in ("v1.3.0", "contract-v1.3", "contract-v1.3.0-beta.1"):
            self.assertEqual(
                contract.tag_problems(bad, "", self.CHANGELOG), [f"{bad} isn't contract-vX.Y.Z"]
            )
        self.assertEqual(len(contract.tag_problems("contract-v1.3.0", "", "")), 2)


if __name__ == "__main__":
    unittest.main()
