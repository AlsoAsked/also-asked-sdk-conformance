"""The release scripts' pure parts: tags, changelog entries, notes, p2 and the template check."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ci" / "release"))

import check_template  # noqa: E402 - imported after the sys.path insert
import ci_green  # noqa: E402 - imported after the sys.path insert
import common  # noqa: E402 - imported after the sys.path insert
import notes  # noqa: E402 - imported after the sys.path insert
import release  # noqa: E402 - imported after the sys.path insert
import same_bytes  # noqa: E402 - imported after the sys.path insert

CHANGELOG = """# Changelog

## [Unreleased]

## [1.0.0-beta.1] - 2026-12-06

### Added

- The first beta.

## [0.1.0] - 2026-11-01

- Old.
"""


class ReleaseScriptsTest(unittest.TestCase):
    def test_a_release_needs_the_conformance_job_to_have_succeeded(self) -> None:
        self.assertEqual(
            ci_green.conformance_jobs_of("AlsoAsked/also-asked-go"), ["conformance results"]
        )
        self.assertEqual(
            ci_green.conformance_jobs_of("AlsoAsked/also-asked-python"), ["test (3.15.2)"]
        )
        self.assertTrue(ci_green.conformance_jobs_of("AlsoAsked/also-asked-php"))
        self.assertTrue(ci_green.conformance_jobs_of("AlsoAsked/also-asked-dotnet"))
        with self.assertRaises(common.ReleaseError):
            ci_green.conformance_jobs_of("AlsoAsked/also-asked-cobol")

        def fake(url: str) -> dict[str, object]:
            if "/jobs" in url:
                return {"jobs": [{"name": "lint", "conclusion": "success"}]}
            run = {"head_sha": "a" * 40, "run_number": 1, "run_attempt": 1, "id": 7}
            return {"workflow_runs": [run]}

        with mock.patch.object(ci_green, "request", fake):
            with self.assertRaises(common.ReleaseError) as raised:
                ci_green.require_job_succeeded(
                    "AlsoAsked/also-asked-go", "a" * 40, "conformance results"
                )
            self.assertIn("is missing, not success", str(raised.exception))
            ci_green.require_job_succeeded("AlsoAsked/also-asked-go", "a" * 40, "lint")

    def test_tags(self) -> None:
        self.assertEqual(common.parse_tag("v1.2.3"), ("1.2.3", "1.2.3", None))
        self.assertEqual(common.parse_tag("v1.0.0-beta.2"), ("1.0.0-beta.2", "1.0.0", 2))
        self.assertEqual(common.pep440("v1.0.0-beta.1"), "1.0.0b1")
        for bad in ("1.0.0", "v1.0", "v1.0.0-alpha.1", "v1.0.0-beta"):
            with self.assertRaises(common.ReleaseError):
                common.parse_tag(bad)

    def test_changelog(self) -> None:
        heading, body = common.changelog_entry(CHANGELOG, "1.0.0-beta.1")
        self.assertEqual(heading, "## [1.0.0-beta.1] - 2026-12-06")
        self.assertEqual(body, "### Added\n\n- The first beta.")
        self.assertEqual(common.top_changelog_heading(CHANGELOG), heading)

    def test_notes_keep_the_entry_unchanged(self) -> None:
        text = notes.render(
            "v1.0.0-beta.1", "AlsoAsked/also-asked-python", CHANGELOG, {"a.whl": "ab" * 32}, None
        )
        self.assertTrue(text.startswith("### Added\n\n- The first beta.\n\n### Files"))
        self.assertIn("gh attestation verify", text)
        go = notes.render("v1.0.0-beta.1", "AlsoAsked/also-asked-go", CHANGELOG, None, "h1:abc=")
        self.assertIn("gh release verify v1.0.0-beta.1 -R AlsoAsked/also-asked-go", go)

    def test_expand_p2(self) -> None:
        minified = [
            {
                "version": "2.0.0",
                "source": {"url": "u", "reference": "a"},
                "require": {"php": "^8.3"},
            },
            {"version": "1.1.0", "source": {"url": "u", "reference": "b"}, "require": "__unset"},
        ]
        expanded = same_bytes.expand_p2(minified)
        self.assertEqual(expanded[1]["source"]["reference"], "b")
        self.assertNotIn("require", expanded[1])

    def test_this_repo_matches_the_templates(self) -> None:
        self.assertEqual(check_template.check_repo(ROOT), [])

    def test_a_changed_block_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / ".github" / "workflows").mkdir(parents=True)
            ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
            (repo / ".github" / "workflows" / "ci.yml").write_text(
                ci.replace("timeout-minutes: 15", "timeout-minutes: 99", 1)
            )
            (repo / "mise.lock").write_text((ROOT / "mise.lock").read_text(encoding="utf-8"))
            problems = check_template.check_repo(repo)
            self.assertTrue(problems)
            self.assertTrue(any("`runner` block differs" in p for p in problems), problems)

    def test_an_unpinned_action_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workflows = Path(tmp)
            (workflows / "ci.yml").write_text(
                "steps:\n"
                "  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1\n"
                "  - uses: actions/setup-go@v7\n"
                "  - uses: ./.github/actions/local\n",
                encoding="utf-8",
            )
            problems = check_template.check_pins(workflows)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("actions/setup-go@v7", problems[0])


class DocsSyncStepTest(unittest.TestCase):
    def test_the_step_names_the_language_and_tag(self) -> None:
        step = release.docs_sync_step("python", "v1.0.1")
        self.assertIn("--language python", step)
        self.assertIn("--ref v1.0.1", step)


if __name__ == "__main__":
    unittest.main()
