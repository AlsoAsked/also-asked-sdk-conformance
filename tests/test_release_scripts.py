"""The release scripts' pure parts: tags, changelog entries, notes, p2 and the template check."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ci" / "release"))

import check_template  # noqa: E402 - imported after the sys.path insert
import ci_green  # noqa: E402 - imported after the sys.path insert
import common  # noqa: E402 - imported after the sys.path insert
import notes  # noqa: E402 - imported after the sys.path insert
import publish_draft  # noqa: E402 - imported after the sys.path insert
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
            ci_green.conformance_jobs_of("AlsoAsked/also-asked-go"), ["test (Go 1.27)"]
        )
        self.assertEqual(
            ci_green.conformance_jobs_of("AlsoAsked/also-asked-rust"),
            ["conformance results", "coverage"],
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

    def test_a_tag_is_publish_release_needs_its_smoke_job_in_the_verify_job_too(self) -> None:
        self.assertEqual(ci_green.smoke_job_of("AlsoAsked/also-asked-go"), "sandbox smoke")
        self.assertEqual(ci_green.smoke_job_of("AlsoAsked/also-asked-php"), "sandbox smoke")
        self.assertIsNone(ci_green.smoke_job_of("AlsoAsked/also-asked-python"))
        asked: list[str] = []

        def fake(url: str) -> object:
            asked.append(url)
            if "/annotations" in url:
                return []
            if "/jobs" in url:
                names = ["sandbox smoke", "test (Go 1.27)"]
                return {"jobs": [{"name": n, "conclusion": "success", "id": 9} for n in names]}
            run = {"head_sha": "a" * 40, "run_number": 1, "run_attempt": 1, "id": 7}
            return {"workflow_runs": [{**run, "status": "completed", "conclusion": "success"}]}

        # The verify job's ci-green block passes no --smoke-job; languages.json supplies it.
        with mock.patch.object(ci_green, "request", fake):
            ci_green.require_green("AlsoAsked/also-asked-go", "a" * 40)
        self.assertTrue(any("/check-runs/9/annotations" in url for url in asked), asked)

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

    def test_a_tag_is_publish_release_needs_the_pinned_gh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "also-asked-go"
            workflows = repo / ".github" / "workflows"
            workflows.mkdir(parents=True)
            ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
            (workflows / "ci.yml").write_text(ci, encoding="utf-8")
            template = (ROOT / "ci" / "release" / "template.yml").read_text(encoding="utf-8")
            blocks = check_template.blocks(template)
            names = ["top", "tag-form", "install-mise", "ci-green", "finish-notes"]
            release = "".join(
                f"# BEGIN template: {name}\n{blocks[name]}# END template: {name}\n"
                for name in names
            )
            (workflows / "release.yml").write_text(release, encoding="utf-8")
            (repo / "mise.lock").write_text((ROOT / "mise.lock").read_text(encoding="utf-8"))
            problems = check_template.check_repo(repo)
            self.assertTrue(any("missing the `install-gh` block" in p for p in problems), problems)
            other = Path(tmp) / "also-asked-typescript"
            repo.rename(other)
            problems = check_template.check_repo(other)
            self.assertFalse(any("install-gh" in p for p in problems), problems)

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

    def test_an_upload_release_needs_the_attestation_and_finish_sums(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "also-asked-rust"
            workflows = repo / ".github" / "workflows"
            workflows.mkdir(parents=True)
            ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
            (workflows / "ci.yml").write_text(ci, encoding="utf-8")
            template = (ROOT / "ci" / "release" / "template.yml").read_text(encoding="utf-8")
            blocks = check_template.blocks(template)
            names = [
                "top",
                "tag-form",
                "install-mise",
                "ci-green",
                "write-sums",
                "upload-dist",
                "download-dist",
                "verify-attestation",
                "finish-notes",
            ]
            release = "".join(
                f"# BEGIN template: {name}\n{blocks[name]}# END template: {name}\n"
                for name in names
            )
            (workflows / "release.yml").write_text(release, encoding="utf-8")
            (repo / "mise.lock").write_text((ROOT / "mise.lock").read_text(encoding="utf-8"))
            problems = check_template.check_repo(repo)
            self.assertTrue(any("missing the `attest-job` block" in p for p in problems), problems)
            self.assertTrue(any("missing the `finish-sums` block" in p for p in problems), problems)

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

    def test_a_legacy_install_mise_block_is_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ci.yml"
            text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
            legacy = (
                "      # BEGIN template: install-mise\n"
                "      - name: Install mise\n"
                "        run: echo legacy\n"
                "      # END template: install-mise\n"
            )
            text = text.replace(
                "      # BEGIN template: install-tools\n",
                legacy + "      # BEGIN template: install-tools\n",
                1,
            )
            path.write_text(text, encoding="utf-8")
            self.assertEqual(
                check_template.check_file(
                    path, check_template.CI_TEMPLATE, check_template.REQUIRED["ci.yml"]
                ),
                [],
            )

    def test_sync_shared_no_longer_copies_biome_json(self) -> None:
        from tools import sync_shared  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            files = sync_shared.expected_files(repo, "conformance")
            self.assertNotIn(repo / "biome.json", files)
            self.assertIn(repo / ".vale.ini", files)


class ContractVersionTest(unittest.TestCase):
    def test_a_tag_that_isnt_a_contract_version_is_refused_not_crashed_on(self) -> None:
        self.assertEqual(release.contract_key("contract-v1.10.2"), (1, 10, 2))
        with self.assertRaises(common.ReleaseError):
            release.contract_key("contract-v1.2.0-rc.1")


class PublishDraftTest(unittest.TestCase):
    def test_a_beta_is_never_the_latest_release(self) -> None:
        for tag in ("v1.0.0-beta.0", "v1.0.0-beta.3"):
            fields = publish_draft.release_fields(tag, "notes")
            self.assertEqual((fields["prerelease"], fields["make_latest"]), (True, "false"))
        fields = publish_draft.release_fields("v1.0.0", "notes")
        self.assertEqual((fields["prerelease"], fields["make_latest"]), (False, "true"))

    def test_a_freshly_created_draft_is_waited_for(self) -> None:
        release = {"id": 7, "draft": True, "body": ""}
        patches: list[tuple[str, str, object]] = []

        def fake_request(
            url: str, *, method: str = "GET", body: object = None, **_: object
        ) -> dict[str, object]:
            patches.append((url, method, body))
            return {}

        with (
            mock.patch.object(publish_draft, "find_release", side_effect=[None, release]),
            mock.patch.object(time, "sleep") as sleep,
            mock.patch.object(publish_draft, "request", fake_request),
        ):
            result = publish_draft.publish("AlsoAsked/also-asked-php", "v3.0.0", "notes")
        self.assertEqual(result, "published v3.0.0")
        sleep.assert_called_once_with(publish_draft.FIND_WAIT_SECONDS)
        self.assertEqual(
            patches,
            [
                (
                    "https://api.github.com/repos/AlsoAsked/also-asked-php/releases/7",
                    "PATCH",
                    {"body": "notes", "draft": False, "prerelease": False, "make_latest": "true"},
                )
            ],
        )

    def test_a_missing_draft_is_refused_after_waiting(self) -> None:
        with (
            mock.patch.object(publish_draft, "find_release", return_value=None),
            mock.patch.object(time, "sleep"),
            self.assertRaises(common.ReleaseError) as raised,
        ):
            publish_draft.publish("AlsoAsked/also-asked-php", "v3.0.0", "notes")
        self.assertIn("after waiting for the draft", str(raised.exception))


class CiPassedNeedsTest(unittest.TestCase):
    WORKFLOW = """name: CI
jobs:
  lint:
    name: lint
  smoke:
    name: sandbox smoke
# a comment at column 0
  test:
    name: test
  ci-passed:
    name: ci-passed
    needs:
      - lint
      - test
"""

    def test_a_job_ci_passed_doesnt_wait_for_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ci.yml"
            path.write_text(self.WORKFLOW, encoding="utf-8")
            problems = check_template.check_ci_passed_needs(path)
            self.assertEqual(len(problems), 1, problems)
            self.assertIn("doesn't need smoke", problems[0])
            path.write_text(self.WORKFLOW + "      - smoke\n", encoding="utf-8")
            self.assertEqual(check_template.check_ci_passed_needs(path), [])
            flow = self.WORKFLOW.replace(
                "    needs:\n      - lint\n      - test\n", "    needs: [lint, test, smok]\n"
            )
            path.write_text(flow, encoding="utf-8")
            problems = check_template.check_ci_passed_needs(path)
            self.assertEqual(len(problems), 2, problems)
            self.assertIn("needs smok, which isn't a job", problems[1])


class DocsSyncStepTest(unittest.TestCase):
    def test_the_step_names_the_language_and_tag(self) -> None:
        step = release.docs_sync_step("python", "v1.0.1")
        self.assertIn("--language python", step)
        self.assertIn("--ref v1.0.1", step)


if __name__ == "__main__":
    unittest.main()
