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


class ShipsTest(unittest.TestCase):
    def test_patterns(self) -> None:
        self.assertTrue(snippets.ships("src/alsoasked/client.py", "src/"))
        self.assertFalse(snippets.ships("examples/src/x.py", "src/"))
        self.assertTrue(snippets.ships("client.go", "*.go"))
        self.assertFalse(snippets.ships("examples/main.go", "*.go"))
        self.assertTrue(snippets.ships("pyproject.toml", "pyproject.toml"))
        self.assertFalse(snippets.ships("README.md", "pyproject.toml"))


class DocsSyncTest(unittest.TestCase):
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
