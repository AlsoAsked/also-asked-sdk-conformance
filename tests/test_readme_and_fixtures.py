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


class ReadmeCheckTest(unittest.TestCase):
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
            for name in ("README.md", "llms.txt"):
                (repo / name).write_text(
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
