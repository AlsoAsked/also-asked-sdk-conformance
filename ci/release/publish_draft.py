"""Publish a tag's draft GitHub release with its notes (the finish job).

Usage:
    GH_TOKEN=... python3 conformance/ci/release/publish_draft.py \
        --repo AlsoAsked/also-asked-python --tag v1.0.0 \
        --notes notes.md

Safe to re-run: an already-published release whose body matches is left alone; a published release
with a different body fails, because immutable releases can't be edited.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import API, ReleaseError, parse_tag, request

# A draft created moments ago can be missing from the releases list while GitHub settles it.
FIND_ATTEMPTS = 10
FIND_WAIT_SECONDS = 1.0


def find_release(repo: str, tag: str) -> dict[str, Any] | None:
    """Return the release for `tag`, drafts included (drafts aren't found by tag name)."""
    for page in range(1, 6):
        releases = request(f"{API}/repos/{repo}/releases?per_page=100&page={page}")
        for release in releases:
            if release["tag_name"] == tag:
                return release  # type: ignore[no-any-return]
        if len(releases) < 100:  # noqa: PLR2004 - the page size
            return None
    return None


def wait_for_release(repo: str, tag: str) -> dict[str, Any] | None:
    """Return the release for `tag`, waiting for a just-created draft to appear."""
    for attempt in range(FIND_ATTEMPTS):
        release = find_release(repo, tag)
        if release is not None:
            return release
        if attempt + 1 < FIND_ATTEMPTS:
            time.sleep(FIND_WAIT_SECONDS)
    return None


def release_fields(tag: str, notes: str) -> dict[str, object]:
    """Return the fields that publish a tag's draft: a beta is a pre-release, never the latest."""
    _, _, beta = parse_tag(tag)
    return {
        "body": notes,
        "draft": False,
        "prerelease": beta is not None,
        "make_latest": "false" if beta is not None else "true",
    }


def publish(repo: str, tag: str, notes: str) -> str:
    """Publish the draft, or confirm it was already published with these notes."""
    body = release_fields(tag, notes)
    release = wait_for_release(repo, tag)
    if release is None:
        msg = f"{repo} has no release for {tag} after waiting for the draft"
        raise ReleaseError(msg)
    if not release["draft"]:
        if (release.get("body") or "").strip() == notes.strip():
            return f"{tag} is already published"
        msg = (
            f"{tag} is already published with a different body; immutable releases can't be edited"
        )
        raise ReleaseError(msg)
    request(f"{API}/repos/{repo}/releases/{release['id']}", method="PATCH", body=body)
    return f"published {tag}"


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--notes", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(publish(args.repo, args.tag, args.notes.read_text(encoding="utf-8")))  # noqa: T201
    except (ReleaseError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)  # noqa: T201
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
