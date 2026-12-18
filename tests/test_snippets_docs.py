"""The snippet sync into the docs pages, its record, the SDK docs check and the retry comments."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

from tools import snippets

PAGE = """# Page

<!-- snippet: python/quickstart -->
```python
old python
```

<!-- snippet: typescript/quickstart -->
```ts
console.log('keep me');
```
"""


def git(repo: Path, *args: str) -> None:
    subprocess.run(  # noqa: S603 - fixed test arguments
        ["git", "-C", str(repo), *args],  # noqa: S607
        check=True,
        capture_output=True,
        timeout=60,
    )


def make_sdk(root: Path) -> Path:
    """Create a git repo shaped like an SDK, with a v1.0.0 tag."""
    sdk = root / "sdk"
    (sdk / "examples").mkdir(parents=True)
    (sdk / "src").mkdir()
    (sdk / "src" / "client.py").write_text("x = 1\n", encoding="utf-8")
    (sdk / "examples" / "quickstart.py").write_text(
        "# snippet:start quickstart op.performSearch\nprint('new')\n# snippet:end\n",
        encoding="utf-8",
    )
    git(sdk, "init", "-q", "-b", "main")
    git(sdk, "config", "user.email", "test@example.com")
    git(sdk, "config", "user.name", "Test")
    git(sdk, "add", ".")
    git(sdk, "commit", "-q", "-m", "Start")
    git(sdk, "tag", "v1.0.0")
    return sdk


class ApplyTest(unittest.TestCase):
    regions: ClassVar[dict[str, snippets.Region]] = {
        "quickstart": snippets.Region(
            "quickstart", Path("q.py"), "print('new')", ["op.performSearch"]
        )
    }

    def test_other_languages_keep_their_blocks(self) -> None:
        applied = snippets.apply(PAGE, self.regions, prefix="python/")
        self.assertIn("print('new')", applied.text)
        self.assertIn("console.log('keep me');", applied.text)
        self.assertEqual(applied.used, ["quickstart"])
        self.assertEqual(applied.changed, ["python/quickstart"])
        self.assertEqual(applied.problems, [])

    def test_a_missing_region_keeps_the_block_and_is_reported(self) -> None:
        applied = snippets.apply(PAGE, {}, prefix="python/")
        self.assertIn("old python", applied.text)
        self.assertEqual(applied.problems, ["no region for the marker python/quickstart"])

    def test_indented_and_unclosed_markers_are_reported(self) -> None:
        indented = "1. Step\n\n   <!-- snippet: python/quickstart -->\n   ```python\n   x\n   ```\n"
        self.assertIn("is indented", snippets.apply(indented, self.regions, "python/").problems[0])
        unclosed = "<!-- snippet: python/quickstart -->\n```python\nx\n"
        applied = snippets.apply(unclosed, self.regions, "python/")
        self.assertEqual(applied.text, unclosed)
        self.assertIn("isn't closed", applied.problems[0])

    def test_a_marker_without_a_code_block_is_reported(self) -> None:
        applied = snippets.apply("<!-- snippet: quickstart -->\ntext\n", self.regions)
        self.assertEqual(
            applied.problems, ["the marker quickstart has no code block on the next line"]
        )


class RetryCommentTest(unittest.TestCase):
    def regions(self, code: str) -> dict[str, snippets.Region]:
        return {"r": snippets.Region("r", Path("r"), code, [])}

    def test_turning_retries_off_needs_a_comment(self) -> None:
        cases = {
            "python": "client = AlsoAskedClient.from_env(max_retries=0)",
            "typescript": "const client = AlsoAskedClient.fromEnv({ maxRetryWait: 0 });",
            "php": "$client = AlsoAskedClient::fromEnv(maxRetries: 0);",
            "go": "client, err := alsoasked.NewClientFromEnv(alsoasked.WithMaxRetries(0))",
            "dotnet": "var options = new ClientOptions { MaxRetryWait = TimeSpan.Zero };",
            "rust": "let client = Client::builder().max_retries(0).build()?;",
        }
        for language, code in cases.items():
            with self.subTest(language=language):
                self.assertEqual(len(snippets.retry_off_problems(self.regions(code), language)), 1)

    def test_a_comment_on_the_line_or_the_line_before_is_enough(self) -> None:
        same_line = "client = AlsoAskedClient.from_env(max_retries=0)  # so CI reaches the error"
        line_before = (
            "# max_retries=0 only so CI reaches the error\nclient = from_env(max_retries=0)"
        )
        ts = "// Off so CI reaches the error.\nconst c = fromEnv({ maxRetries: 0 });"
        self.assertEqual(snippets.retry_off_problems(self.regions(same_line), "python"), [])
        self.assertEqual(snippets.retry_off_problems(self.regions(line_before), "python"), [])
        self.assertEqual(snippets.retry_off_problems(self.regions(ts), "typescript"), [])

    def test_other_values_pass(self) -> None:
        code = "client = AlsoAskedClient.from_env(max_retries=3, max_retry_wait=60)"
        self.assertEqual(snippets.retry_off_problems(self.regions(code), "python"), [])

    def test_the_check_runs_without_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "examples").mkdir()
            (repo / "examples" / "errors.py").write_text(
                "# snippet:start errors\nclient = AlsoAskedClient.from_env(max_retries=0)\n"
                "# snippet:end\n",
                encoding="utf-8",
            )
            (repo / "README.md").write_text("# SDK\n", encoding="utf-8")
            problems = snippets.check_or_write(repo, "python", write=False, coverage=False)
        self.assertEqual(len(problems), 1)
        self.assertIn("retries", problems[0])


class ShipsTest(unittest.TestCase):
    def test_patterns(self) -> None:
        self.assertTrue(snippets.ships("src/alsoasked/client.py", "src/"))
        self.assertFalse(snippets.ships("examples/src/x.py", "src/"))
        self.assertTrue(snippets.ships("client.go", "*.go"))
        self.assertFalse(snippets.ships("examples/main.go", "*.go"))
        self.assertTrue(snippets.ships("pyproject.toml", "pyproject.toml"))
        self.assertFalse(snippets.ships("README.md", "pyproject.toml"))


class SyncFixture(unittest.TestCase):
    """An SDK repo with a release, a docs page and a record path; no tests of its own."""

    def start(self) -> None:
        """Create the SDK repo, the docs page and the record path (Python 3.11 has no @override)."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sdk = make_sdk(self.root)
        self.pages = self.root / "docs"
        self.pages.mkdir()
        (self.pages / "page.md").write_text(PAGE, encoding="utf-8")
        self.record = self.root / "record.json"
        self.ci = {"state": "success"}

    def sync(self, ref: str = "v1.0.0") -> list[str]:
        return snippets.docs(
            "python",
            self.sdk,
            ref,
            self.pages,
            self.record,
            "AlsoAsked/also-asked-python",
            ci_status=lambda _repo, _sha: self.ci["state"],
        )


class DocsSyncTest(SyncFixture):
    def test_sync_records_and_verify_passes(self) -> None:
        self.start()
        self.assertEqual(self.sync(), [])
        text = (self.pages / "page.md").read_text(encoding="utf-8")
        self.assertIn("print('new')", text)
        self.assertIn("console.log('keep me');", text)
        entry = json.loads(self.record.read_text(encoding="utf-8"))["snippets"][0]
        self.assertEqual(entry["release"], "v1.0.0")
        self.assertEqual(entry["region"], "quickstart")
        # Every marker on a recorded page needs an entry: the TypeScript block hasn't been synced.
        problems = snippets.verify_record(self.record)
        self.assertEqual(len(problems), 1)
        self.assertIn("typescript/quickstart isn't in", problems[0])
        page = self.pages / "page.md"
        page.write_text(page.read_text(encoding="utf-8").split("<!-- snippet: typescript")[0])
        self.assertEqual(snippets.verify_record(self.record, self.pages), [])

    def test_verify_finds_edits_removals_and_unrecorded_markers(self) -> None:
        self.start()
        self.assertEqual(self.sync(), [])
        page = self.pages / "page.md"
        page.write_text(
            page.read_text(encoding="utf-8").replace("print('new')", "print('edited')"),
            encoding="utf-8",
        )
        self.assertIn("differs from", snippets.verify_record(self.record)[0])
        # The TypeScript block was never synced, so it has no record entry.
        problems = snippets.verify_record(self.record, self.pages)
        self.assertTrue(any("typescript/quickstart isn't in" in p for p in problems))
        page.write_text("# Page\n", encoding="utf-8")
        self.assertIn("python/quickstart is gone", snippets.verify_record(self.record)[0])

    def test_a_later_commit_that_changes_only_examples_is_accepted(self) -> None:
        self.start()
        (self.sdk / "examples" / "quickstart.py").write_text(
            "# snippet:start quickstart op.performSearch\nprint('later')\n# snippet:end\n",
            encoding="utf-8",
        )
        git(self.sdk, "commit", "-q", "-am", "Change an example")
        self.assertEqual(self.sync("main"), [])
        self.assertIn("print('later')", (self.pages / "page.md").read_text(encoding="utf-8"))

    def test_unreleased_package_changes_are_refused(self) -> None:
        self.start()
        (self.sdk / "src" / "client.py").write_text("x = 2\n", encoding="utf-8")
        git(self.sdk, "commit", "-q", "-am", "Change the client")
        problems = self.sync("main")
        self.assertIn("changes files the package ships since v1.0.0 (src/client.py)", problems[0])

    def test_dirty_wrong_checkout_red_ci_and_no_release_are_refused(self) -> None:
        self.start()
        (self.sdk / "examples" / "quickstart.py").write_text("dirty\n", encoding="utf-8")
        self.assertIn("uncommitted changes", self.sync()[0])
        git(self.sdk, "checkout", "-q", "--", ".")
        git(self.sdk, "commit", "-q", "--allow-empty", "-m", "Later")
        self.assertIn("isn't checked out at v1.0.0", self.sync()[0])
        self.ci["state"] = "failure"
        self.assertIn("is failure, not success", self.sync("main")[0])
        git(self.sdk, "tag", "-d", "v1.0.0")
        self.assertIn("has no release tag", self.sync("main")[-1])
        self.assertEqual((self.pages / "page.md").read_text(encoding="utf-8"), PAGE)

    def test_docs_check_reports_changes_and_missing_regions(self) -> None:
        self.start()
        problems, notices = snippets.docs_check("python", self.sdk, self.pages)
        self.assertEqual((problems, notices), ([], ["page.md: python/quickstart"]))
        (self.pages / "extra.md").write_text(
            "<!-- snippet: python/gone -->\n```python\nx\n```\n", encoding="utf-8"
        )
        problems, _ = snippets.docs_check("python", self.sdk, self.pages)
        self.assertEqual(problems, ["extra.md: no region for the marker python/gone"])


if __name__ == "__main__":
    unittest.main()


TABLE_PAGE = """# SDKs

<!-- contract: all/packages -->
old table
<!-- contract:end -->

<!-- contract: python/options -->
keep me
<!-- contract:end -->

<!-- snippet: python/quickstart -->
```python
old python
```
"""


class ApplyTablesTest(unittest.TestCase):
    def test_fills_the_scope_and_keeps_other_scopes(self) -> None:
        applied = snippets.apply_tables(TABLE_PAGE, {"packages": "| A |\n|---|"}, "all/")
        self.assertIn(
            "<!-- contract: all/packages -->\n\n| A |\n|---|\n\n<!-- contract:end -->", applied.text
        )
        self.assertIn("keep me", applied.text)
        self.assertEqual(applied.problems, [])
        self.assertEqual(applied.changed, ["all/packages"])
        again = snippets.apply_tables(applied.text, {"packages": "| A |\n|---|"}, "all/")
        self.assertEqual((again.text, again.changed), (applied.text, []))

    def test_a_missing_end_or_table_is_reported_and_kept(self) -> None:
        no_end = "<!-- contract: all/packages -->\nold\n"
        self.assertEqual(snippets.apply_tables(no_end, {"packages": "x"}, "all/").text, no_end)
        self.assertIn(
            "has no", snippets.apply_tables(no_end, {"packages": "x"}, "all/").problems[0]
        )
        unknown = snippets.apply_tables(TABLE_PAGE, {}, "all/")
        self.assertEqual(unknown.text, TABLE_PAGE)
        self.assertEqual(unknown.problems, ["no table for the marker all/packages"])


class DocsTablesTest(unittest.TestCase):
    def test_shared_tables_cover_the_released_sdks_and_the_spec(self) -> None:
        from tools import docs_tables  # noqa: PLC0415

        data = docs_tables.load()
        rendered = docs_tables.render_shared(data)
        self.assertEqual(
            [line.split(" | ")[0] for line in rendered["packages"].splitlines()[2:]],
            ["| Python", "| TypeScript", "| PHP", "| .NET", "| Rust", "| Go"],
        )
        self.assertIn(
            "| `POST /v1.1/search` | `perform_search()`, `start_search()` |", rendered["methods"]
        )
        self.assertIn("`Webhooks::verify()`", rendered["methods"])
        self.assertEqual(
            [s["language"] for s in docs_tables.sdks_json(data)["sdks"]],
            ["Python", "TypeScript", "PHP", ".NET", "Rust", "Go"],
        )
        self.assertIn("`Webhooks.Verify()`", rendered["methods"])
        self.assertIn("[`github.com/AlsoAsked/also-asked-go` on pkg.go.dev]", rendered["packages"])
        self.assertIn("| `validation` |", rendered["errors"])
        self.assertIn("`ErrorKind::Validation` | `ErrValidation` |", rendered["errors"])

    def test_import_lines_match_the_readmes(self) -> None:
        from tools import docs_tables  # noqa: PLC0415

        data = docs_tables.load()
        self.assertEqual(
            {lang: docs_tables.import_line(data, lang) for lang in ("python", "typescript", "php")},
            {
                "python": "from alsoasked import AlsoAskedClient",
                "typescript": "import { AlsoAskedClient } from 'alsoasked';",
                "php": "use AlsoAsked\\Api\\AlsoAskedClient;",
            },
        )

    def test_contract_wording_is_refused(self) -> None:
        from tools import docs_tables  # noqa: PLC0415

        data = docs_tables.load()
        data["packages"]["packages"]["python"]["runtimes"] = "Python 3.11 (p)"
        with self.assertRaisesRegex(ValueError, "contract wording"):
            docs_tables.render_shared(data)


class DocsSharedTest(SyncFixture):
    def start_shared(self) -> None:
        self.start()
        self.conformance = self.root / "conformance"
        run = [
            "git",
            "clone",
            "--quiet",
            "--no-hardlinks",
            str(snippets.HERE),
            str(self.conformance),
        ]
        subprocess.run(run, check=True, capture_output=True)  # noqa: S603
        (self.pages / "sdks.md").write_text(
            TABLE_PAGE.replace("python/options", "all/methods"), encoding="utf-8"
        )
        self.sdks_json = self.root / "sdks.json"

    def shared(self) -> list[str]:
        return snippets.docs_shared(self.pages, self.record, self.sdks_json, self.conformance)

    def test_refuses_an_untagged_or_dirty_checkout(self) -> None:
        self.start_shared()
        for tag in self.tags_at_head():
            git(self.conformance, "tag", "-d", tag)
        self.assertIn("isn't at a contract-v* tag", self.shared()[0])
        git(self.conformance, "tag", "contract-v9.9.9")
        (self.conformance / "contract" / "packages.json").write_text("{}", encoding="utf-8")
        self.assertIn("uncommitted changes", self.shared()[0])

    def tags_at_head(self) -> list[str]:
        done = subprocess.run(  # noqa: S603
            ["git", "-C", str(self.conformance), "tag", "--points-at", "HEAD"],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        )
        return done.stdout.split()

    def test_fills_records_and_keeps_snippets_both_ways(self) -> None:
        self.start_shared()
        git(self.conformance, "tag", "-f", "contract-v9.9.9")
        self.assertEqual(self.sync(), [])
        self.assertEqual(self.shared(), [])
        entries = json.loads(self.record.read_text(encoding="utf-8"))["snippets"]
        kinds = sorted({(e.get("kind", "snippet"), e["region"]) for e in entries})
        self.assertIn(("table", "methods"), kinds)
        self.assertIn(("file", "sdks"), kinds)
        self.assertIn(("snippet", "quickstart"), kinds)
        self.assertTrue(all(e["contract"].startswith("contract-v") for e in entries if "kind" in e))
        # A per-language sync after the shared one keeps the shared entries, and the reverse.
        self.assertEqual(self.sync(), [])
        self.assertEqual(self.shared(), [])
        entries = json.loads(self.record.read_text(encoding="utf-8"))["snippets"]
        self.assertEqual(sorted({(e.get("kind", "snippet"), e["region"]) for e in entries}), kinds)
        # page.md's TypeScript marker was never synced, in this test.
        problems = snippets.verify_record(self.record, self.pages)
        self.assertEqual([p for p in problems if "typescript/quickstart" not in p], [])
        self.assertIn(
            "| `GET /v1.1/account` |", (self.pages / "sdks.md").read_text(encoding="utf-8")
        )

    def test_verify_finds_edited_tables_and_files(self) -> None:
        self.start_shared()
        git(self.conformance, "tag", "-f", "contract-v9.9.9")
        self.assertEqual(self.shared(), [])
        page = self.pages / "sdks.md"
        page.write_text(
            page.read_text(encoding="utf-8").replace("Python", "Ruby", 1), encoding="utf-8"
        )
        self.sdks_json.write_text("{}\n", encoding="utf-8")
        problems = snippets.verify_record(self.record, self.pages)
        self.assertEqual(len([p for p in problems if "differs from contract-v" in p]), 2, problems)


SDK_PAGE = """# Python SDK

<!-- contract: python/install -->
<!-- contract:end -->

<!-- contract: python/options -->
<!-- contract:end -->

<!-- snippet: python/quickstart -->
```python
old python
```
"""


class LanguageTablesTest(SyncFixture):
    def start_pinned(self) -> None:
        """An SDK whose v1.0.0 pins a clone of this repo at a contract tag, and an SDK page."""
        self.start()
        self.conformance = self.root / "conformance"
        run = [
            "git",
            "clone",
            "--quiet",
            "--no-hardlinks",
            str(snippets.HERE),
            str(self.conformance),
        ]
        subprocess.run(run, check=True, capture_output=True)  # noqa: S603
        # Drop the tags the clone copied, so a real release tag near HEAD can't change the result.
        for tag in snippets.git(self.conformance, "tag").split():
            git(self.conformance, "tag", "-d", tag)
        git(self.conformance, "tag", "-f", "contract-v9.9.9")
        pinned = snippets.git(self.conformance, "rev-parse", "HEAD")
        (self.sdk / "conformance").mkdir()
        git(self.sdk, "update-index", "--add", "--cacheinfo", f"160000,{pinned},conformance")
        git(self.sdk, "commit", "-q", "-m", "Pin the contract")
        git(self.sdk, "tag", "-f", "v1.0.0")
        (self.pages / "sdk-python.md").write_text(SDK_PAGE, encoding="utf-8")

    def sync_pinned(self) -> list[str]:
        return snippets.docs(
            "python",
            self.sdk,
            "v1.0.0",
            self.pages,
            self.record,
            "AlsoAsked/also-asked-python",
            ci_status=lambda _repo, _sha: "success",
            conformance=self.conformance,
        )

    def entries(self) -> list[dict[str, str]]:
        entries: list[dict[str, str]] = json.loads(self.record.read_text(encoding="utf-8"))[
            "snippets"
        ]
        return entries

    def test_fills_and_records_the_language_tables_with_the_snippets(self) -> None:
        self.start_pinned()
        self.assertEqual(self.sync_pinned(), [])
        text = (self.pages / "sdk-python.md").read_text(encoding="utf-8")
        self.assertIn("pip install alsoasked", text)
        self.assertIn("| `max_retries` | The client, or one call | 2 |", text)
        self.assertIn("print('new')", text)
        tables = sorted(e["region"] for e in self.entries() if e.get("kind") == "table")
        self.assertEqual(tables, ["install", "options"])
        self.assertTrue(
            all(e["contract"].startswith("contract-v") for e in self.entries() if e.get("kind"))
        )
        # Syncing again changes nothing and keeps every entry.
        before = self.entries()
        self.assertEqual(self.sync_pinned(), [])
        self.assertEqual(self.entries(), before)
        problems = snippets.verify_record(self.record, self.pages)
        self.assertEqual([p for p in problems if "typescript/quickstart" not in p], [])

    def test_refuses_an_unreleased_renderer(self) -> None:
        self.start_pinned()
        git(self.conformance, "config", "user.email", "test@example.com")
        git(self.conformance, "config", "user.name", "Test")
        git(self.conformance, "commit", "-q", "--allow-empty", "-m", "Later")
        problems = self.sync_pinned()
        self.assertEqual(len(problems), 1)
        self.assertIn("isn't at a contract-v* tag", problems[0])

    def test_a_later_release_renders_the_pinned_data(self) -> None:
        self.start_pinned()
        pinned = snippets.git(self.conformance, "rev-parse", "HEAD")
        git(self.conformance, "config", "user.email", "test@example.com")
        git(self.conformance, "config", "user.name", "Test")
        defaults = self.conformance / "contract" / "defaults.json"
        data = json.loads(defaults.read_text(encoding="utf-8"))
        for option in data["options"]:
            if option["name"] == "maxRetries":
                option["default"] = 7
        defaults.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        git(self.conformance, "commit", "-q", "-am", "Later data")
        git(self.conformance, "tag", "-f", "contract-v9.9.10")
        self.assertEqual(self.sync_pinned(), [])
        text = (self.pages / "sdk-python.md").read_text(encoding="utf-8")
        self.assertIn("| `max_retries` | The client, or one call | 2 |", text)
        tables = [e for e in self.entries() if e.get("kind") == "table"]
        self.assertTrue(all(e["commit"] == pinned for e in tables))
        self.assertTrue(all(e["contract"] == "contract-v9.9.9" for e in tables))
        self.assertTrue(all(e["renderer"] == "contract-v9.9.10" for e in tables))

    def test_refuses_a_pin_that_is_not_a_release(self) -> None:
        self.start_pinned()
        git(self.conformance, "tag", "-d", "contract-v9.9.9")
        git(self.conformance, "config", "user.email", "test@example.com")
        git(self.conformance, "config", "user.name", "Test")
        git(self.conformance, "commit", "-q", "--allow-empty", "-m", "Later")
        git(self.conformance, "tag", "-f", "contract-v9.9.10")
        problems = self.sync_pinned()
        self.assertEqual(len(problems), 1)
        self.assertIn("isn't a contract-v* tag", problems[0])

    def test_refuses_an_untagged_contract(self) -> None:
        self.start_pinned()
        for tag in snippets.git(self.conformance, "tag", "--points-at", "HEAD").split():
            git(self.conformance, "tag", "-d", tag)
        problems = self.sync_pinned()
        self.assertEqual(len(problems), 1)
        self.assertIn("isn't at a contract-v* tag", problems[0])

    def test_docs_check_lists_a_table_the_next_sync_changes(self) -> None:
        self.start_pinned()
        self.assertEqual(self.sync_pinned(), [])
        problems, notices = snippets.docs_check("python", self.sdk, self.pages)
        self.assertEqual(problems, [])
        self.assertEqual(notices, [])
        page = self.pages / "sdk-python.md"
        page.write_text(
            page.read_text(encoding="utf-8").replace(
                "| `max_retries` | The client, or one call | 2 |",
                "| `max_retries` | The client, or one call | 3 |",
            ),
            encoding="utf-8",
        )
        self.assertEqual(
            snippets.docs_check("python", self.sdk, self.pages)[1],
            ["sdk-python.md: python/options"],
        )

    def test_every_released_sdk_renders_its_tables(self) -> None:
        from tools import docs_tables  # noqa: PLC0415

        data = docs_tables.load()
        for lang, _ in docs_tables.released(data):
            rendered = docs_tables.render_language(data, lang)
            self.assertEqual(
                sorted(rendered), ["blocking", "errors", "install", "methods", "options"]
            )
        options = docs_tables.render_language(data, "typescript")["options"]
        self.assertIn(
            "| `waitTimeout` | `performSearch()` and `waitForSearch()` | 1,200,000 |", options
        )
        self.assertIn("| `httpClient` | The client | The runtime's `fetch` |", options)
        self.assertIn("| `fetch` | The client | The runtime's `fetch` |", options)
        self.assertIn("| `logger` | The client | None |", options)
        self.assertIn("| `dangerouslyAllowBrowser` | The client | `false` |", options)
        self.assertIn("| `maxRetries` | The client, or one call | 2 |", options)
        self.assertIn(
            "| `WithMaxRetries` | The client, or one call with `WithCallMaxRetries` | 2 |",
            docs_tables.render_language(data, "go")["options"],
        )
        self.assertIn(
            "| `max_retries` | The client, or a copy of the client from `with_max_retries()` | 2 |",
            docs_tables.render_language(data, "rust")["options"],
        )
        self.assertIn(
            "| `MaxRetries` | The client, or one call in `RequestOptions` | 2 |",
            docs_tables.render_language(data, "dotnet")["options"],
        )
        self.assertNotIn("logger", docs_tables.render_language(data, "rust")["options"])
        self.assertIn("`Webhooks::verify()`", docs_tables.render_language(data, "php")["methods"])
        errors = docs_tables.render_language(data, "python")["errors"]
        self.assertIn("`rate_limit_exceeded` or any `429` response, whatever its type", errors)
        self.assertIn(
            "| 1,200 seconds (about 20 minutes) |",
            docs_tables.render_language(data, "python")["blocking"],
        )
