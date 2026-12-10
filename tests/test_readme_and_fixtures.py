"""The README check's statement count, the snippet sync and the fixture check."""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import tempfile
import unittest
from pathlib import Path

from tools import fixtures, readme_check, snippets

GO_QUICKSTART = """package main

import (
\t"context"
\t"fmt"

\talsoasked "github.com/AlsoAsked/also-asked-go"
)

func main() {
\tclient, err := alsoasked.NewClientFromEnv()
\tif err != nil {
\t\tpanic(err)
\t}
\tsearch, err := client.PerformSearch(context.Background(),
\t\t[]string{"how to make cold brew"}, nil)
\tif err != nil {
\t\tpanic(err)
\t}
\tfor _, query := range search.Queries {
\t\tfmt.Println(query.Term)
\t}
}
"""

PYTHON_QUICKSTART = """from alsoasked import AlsoAskedClient

client = AlsoAskedClient.from_env()
search = client.perform_search(["how to make cold brew"])
for query in search.queries:
    print(query.term)
    if not query.is_success:
        print("  status:", query.status)
        continue
    for result in query.results_depth_first():
        print("  ", result.question)
print("credits left:", search.meta.credits)
"""


def python_readme(quickstart: str = PYTHON_QUICKSTART) -> str:
    """Return a Python README in the template: its sections, install block and quick start."""
    sections = json.loads(
        (Path(__file__).resolve().parent.parent / "contract" / "packages.json").read_text(
            encoding="utf-8"
        )
    )["readmeSections"]
    parts = [
        "# AlsoAsked Python SDK\n",
        "The official Python client for the AlsoAsked API.\n",
        "> Version 1 is a pre-release; names may change before 1.0.0.\n",
    ]
    for name in sections:
        parts.append(f"## {name}\n")
        if name == "Install":
            parts.append("```sh\npip install alsoasked\n```\n\nRequires Python 3.11 or later.\n")
        elif name == "Quick start":
            parts.append(
                "Create an API key at <https://alsoasked.com/developer/keys> and set it as\n"
                "`ALSOASKED_API_KEY`.\n\n"
                f"<!-- snippet: quickstart -->\n```python\n{quickstart}```\n"
            )
        else:
            parts.append("Text.\n")
    return "\n".join(parts)


class ReadmeCheckTest(unittest.TestCase):
    def test_a_readme_in_the_template_passes(self) -> None:
        self.assertEqual(readme_check.check(python_readme(), "python", pre_release=True), [])

    def test_a_missing_section_and_a_missing_notice_fail(self) -> None:
        text = python_readme().replace("## Testing\n\nText.\n", "").replace("> Version 1", "> It")
        text = text.replace("names may change before 1.0.0", "expect changes")
        problems = readme_check.check(text, "python", pre_release=True)
        self.assertEqual(len(problems), 2)
        self.assertIn("the H2 sections must be, in order", problems[1])
        self.assertEqual(readme_check.check(text, "python", pre_release=False), problems[1:])

    def test_the_quick_start_needs_the_key_line_and_the_construction(self) -> None:
        text = python_readme().replace("<https://alsoasked.com/developer/keys>", "the website")
        text = text.replace("AlsoAskedClient.from_env()", "AlsoAskedClient('aa-sandbox-...')")
        problems = readme_check.check(text, "python", pre_release=True)
        self.assertEqual(len(problems), 2)
        self.assertIn("from_env(", problems[0])
        self.assertIn("where to create a key", problems[1])

    def test_the_install_block_comes_first_in_its_section(self) -> None:
        text = python_readme().replace("pip install alsoasked", "pip install also-asked")
        problems = readme_check.check(text, "python", pre_release=True)
        self.assertEqual(len(problems), 1)
        self.assertIn("pip install alsoasked", problems[0])

    def test_go_statement_count_leaves_out_the_plumbing(self) -> None:
        self.assertEqual(readme_check.count_statements(GO_QUICKSTART.splitlines(), "go"), 4)

    def test_python_statement_count(self) -> None:
        self.assertEqual(
            readme_check.count_statements(PYTHON_QUICKSTART.splitlines(), "python"), 10
        )

    def test_csharp_braces_and_using_declarations(self) -> None:
        lines = [
            "using AlsoAsked;",
            "using var client = AlsoAskedClient.FromEnvironmentVariables();",
            "foreach (var query in search.Queries)",
            "{",
            "    Console.WriteLine(query.Term);",
            "}",
        ]
        self.assertEqual(readme_check.count_statements(lines, "dotnet"), 3)


class SnippetsTest(unittest.TestCase):
    def test_regions_are_copied_and_differences_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "examples").mkdir()
            (repo / "examples" / "quickstart.py").write_text(
                "# snippet:start quickstart op.performSearch\nprint('hi')\n# snippet:end\n",
                encoding="utf-8",
            )
            (repo / "README.md").write_text(
                "# T\n\n<!-- snippet: quickstart -->\n```python\nold\n```\n", encoding="utf-8"
            )
            problems = snippets.check_or_write(repo, "python", write=False)
            self.assertIn(
                "README.md: a snippet differs from its example region; run `snippets.py write`",
                problems,
            )
            self.assertTrue(any("no example region covers op.getAccount" in p for p in problems))
            snippets.check_or_write(repo, "python", write=True)
            self.assertIn("print('hi')", (repo / "README.md").read_text(encoding="utf-8"))


class FixturesTest(unittest.TestCase):
    def test_repo_fixtures_are_clean(self) -> None:
        root = Path(__file__).resolve().parent.parent
        self.assertEqual(fixtures.scan([root / name for name in fixtures.DEFAULT_PATHS]), [])

    def test_live_key_email_and_signing_key_fail(self) -> None:
        bad = '{"k": "aa-' + 'live-x", "e": "a@alsoasked.com", "s": "' + "ab" * 48 + '"}'
        problems = fixtures.scan_text("x.json", bad, fixtures.synthetic_keys())
        self.assertEqual(len(problems), 3)

    def _vector_file(self, signature: str) -> list[str]:
        document = {
            "headers": [
                ["X-Alsoasked-Signature", signature],
                ["X-Alsoasked-Timestamp", "1796126400"],
            ],
            "body": {"base64": base64.b64encode(b'{"event_id":"x"}').decode()},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vector.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            return fixtures.scan_file(path)

    def test_a_signature_needs_a_synthetic_key(self) -> None:
        key = min(fixtures.synthetic_keys()).encode()
        good = hmac.new(key, b'{"event_id":"x"}.1796126400', hashlib.sha384).hexdigest()
        self.assertEqual(self._vector_file(good), [])
        real_looking = hashlib.sha384(b"not a synthetic key").hexdigest()
        self.assertEqual(len(self._vector_file(real_looking)), 1)

    def test_gzipped_b64_files_are_scanned_decoded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "body.json.gz.b64"
            payload = gzip.compress(b'{"email": "someone@alsoasked.com"}')
            path.write_bytes(base64.b64encode(payload))
            self.assertEqual(len(fixtures.scan_file(path)), 1)


if __name__ == "__main__":
    unittest.main()
