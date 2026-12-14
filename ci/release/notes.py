"""Write the GitHub release body: the CHANGELOG entry unchanged, then hashes and links.

Plan section 4.3.

Usage:
    python3 conformance/ci/release/notes.py --tag v1.0.0 --repo AlsoAsked/also-asked-python \
        --changelog CHANGELOG.md [--sums SHA256SUMS] [--go-sum h1:...] > notes.md
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import ReleaseError, changelog_entry, parse_tag, read_sums


def render(
    tag: str, repo: str, changelog: str, sums: dict[str, str] | None, go_sum: str | None
) -> str:
    """Return the release body."""
    version, _, _ = parse_tag(tag)
    _, body = changelog_entry(changelog, version)
    parts = [body]
    if sums:
        lines = ["### Files", "", "| File | SHA-256 |", "|---|---|"]
        lines.extend(f"| `{name}` | `{digest}` |" for name, digest in sorted(sums.items()))
        lines += [
            "",
            (
                f"Check a file with `gh attestation verify <file> --repo {repo} "
                f"--signer-workflow {repo}/.github/workflows/release.yml` (gh 2.102.0 or later). "
                f"Attestations: https://github.com/{repo}/attestations."
            ),
        ]
        parts.append("\n".join(lines))
    else:
        parts.append(f"Check the tag with `gh release verify {tag} -R {repo}`.")
    if go_sum:
        parts.append(f"Module hash: `{go_sum}`.")
    return "\n\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tag", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    parser.add_argument("--sums", type=Path)
    parser.add_argument(
        "--go-sum",
        default=os.environ.get("GO_SUM") or None,
        help="the module's h1: hash (Go); defaults to $GO_SUM, which the Go release job sets",
    )
    args = parser.parse_args(argv)
    try:
        text = render(
            args.tag,
            args.repo,
            args.changelog.read_text(encoding="utf-8"),
            read_sums(args.sums) if args.sums and args.sums.exists() else None,
            args.go_sum,
        )
    except ReleaseError as exc:
        print(f"error: {exc}", file=sys.stderr)  # noqa: T201
        return 1
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
