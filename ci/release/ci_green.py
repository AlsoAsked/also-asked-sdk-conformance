"""Confirm through the API that the CI push run on a commit concluded success (plan 4.3).

Usage:
    python3 conformance/ci/release/ci_green.py --repo AlsoAsked/also-asked-python --sha <commit>

The release task calls it before tagging, and each release's verify job calls it again on the tag's
commit, in case the task was skipped or a tag was pushed by hand. CodeQL is a separate workflow and
doesn't count.
"""

from __future__ import annotations

import argparse
import sys
import urllib.parse
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import API, ReleaseError, request


def push_run_conclusion(repo: str, sha: str, workflow: str = "ci.yml") -> str | None:
    """Return the conclusion of the newest push run of `workflow` on `sha`, or None."""
    query = urllib.parse.urlencode({"head_sha": sha, "event": "push", "per_page": 20})
    runs = request(f"{API}/repos/{repo}/actions/workflows/{workflow}/runs?{query}")["workflow_runs"]
    runs = [run for run in runs if run["head_sha"] == sha]
    if not runs:
        return None
    newest = max(runs, key=lambda run: (run["run_number"], run["run_attempt"]))
    state = newest["conclusion"] if newest["status"] == "completed" else newest["status"]
    return str(state) if state is not None else None


def require_green(repo: str, sha: str) -> None:
    """Raise unless the CI push run on `sha` concluded success."""
    conclusion = push_run_conclusion(repo, sha)
    if conclusion != "success":
        msg = f"the CI push run on {sha[:12]} in {repo} is {conclusion or 'missing'}, not success"
        raise ReleaseError(msg)


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--sha", required=True)
    args = parser.parse_args(argv)
    try:
        require_green(args.repo, args.sha)
    except ReleaseError as exc:
        print(f"error: {exc}", file=sys.stderr)  # noqa: T201
        return 1
    print(f"CI push run on {args.sha[:12]} concluded success")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
