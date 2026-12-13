"""Confirm through the API that the CI push run on a commit concluded success (contract).

Usage:
    python3 conformance/ci/release/ci_green.py --repo AlsoAsked/also-asked-python --sha <commit>

The release task calls it before tagging, and each release's verify job calls it again on the tag's
commit, in case the task was skipped or a tag was pushed by hand. Both require the language's
conformance jobs and, where `ci/release/languages.json` names one (the SDKs whose tag is the
publish), its smoke job, so the verify job's check is as strict as the task's. CodeQL is a
separate workflow and doesn't count.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import API, ReleaseError, request

HERE = Path(__file__).resolve().parent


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


SMOKE_SKIPPED = "sandbox-smoke-skipped"


def settings_of(repo: str) -> dict[str, Any]:
    """Return the `ci/release/languages.json` entry of an SDK repo, or {} for an unknown one."""
    language = repo.rsplit("/", 1)[-1].removeprefix("also-asked-")
    languages = json.loads((HERE / "languages.json").read_text(encoding="utf-8"))["languages"]
    return dict(languages.get(language, {}))


def conformance_jobs_of(repo: str) -> list[str]:
    """Return the CI jobs that run the SDK's conformance scenarios; none is an error.

    `ci/release/languages.json` names them per language (`conformanceJobs`). A language that names
    none can't release at all.
    """
    language = repo.rsplit("/", 1)[-1].removeprefix("also-asked-")
    jobs = settings_of(repo).get("conformanceJobs")
    if not jobs:
        msg = f"languages.json names no conformanceJobs for {language}, so it can't release"
        raise ReleaseError(msg)
    return [str(job) for job in jobs]


def smoke_job_of(repo: str) -> str | None:
    """Return the CI smoke job a release needs (`smokeJob` in languages.json), or None.

    Only the SDKs whose tag is the publish (Go, PHP) name one; the others run the sandbox smoke
    test against the built artefact in their verify job.
    """
    job = settings_of(repo).get("smokeJob")
    return str(job) if job else None


def require_job_succeeded(repo: str, sha: str, job_name: str, workflow: str = "ci.yml") -> None:
    """Raise unless the named job of the CI push run on `sha` concluded success."""
    query = urllib.parse.urlencode({"head_sha": sha, "event": "push", "per_page": 20})
    runs = request(f"{API}/repos/{repo}/actions/workflows/{workflow}/runs?{query}")["workflow_runs"]
    runs = [run for run in runs if run["head_sha"] == sha]
    if not runs:
        msg = f"no CI push run on {sha[:12]} in {repo}"
        raise ReleaseError(msg)
    newest = max(runs, key=lambda run: (run["run_number"], run["run_attempt"]))
    jobs = request(f"{API}/repos/{repo}/actions/runs/{newest['id']}/jobs?per_page=100")["jobs"]
    job = next((item for item in jobs if item["name"] == job_name), None)
    if job is None or job["conclusion"] != "success":
        state = "missing" if job is None else str(job["conclusion"])
        msg = f"the {job_name!r} job of the CI push run on {sha[:12]} is {state}, not success"
        raise ReleaseError(msg)


def require_smoke_ran(repo: str, sha: str, job_name: str, workflow: str = "ci.yml") -> None:
    """Raise unless the smoke job of the CI push run on `sha` succeeded without skipping its cases.

    A smoke test that finds too few credits or too little rate limit exits 0, so the job reads
    success; it says so in a check-run annotation titled `sandbox-smoke-skipped`, and a skipped
    smoke test doesn't count (contract).
    """
    query = urllib.parse.urlencode({"head_sha": sha, "event": "push", "per_page": 20})
    runs = request(f"{API}/repos/{repo}/actions/workflows/{workflow}/runs?{query}")["workflow_runs"]
    runs = [run for run in runs if run["head_sha"] == sha]
    if not runs:
        msg = f"no CI push run on {sha[:12]} in {repo}"
        raise ReleaseError(msg)
    newest = max(runs, key=lambda run: (run["run_number"], run["run_attempt"]))
    jobs = request(f"{API}/repos/{repo}/actions/runs/{newest['id']}/jobs?per_page=100")["jobs"]
    job = next((item for item in jobs if item["name"] == job_name), None)
    if job is None or job["conclusion"] != "success":
        state = "missing" if job is None else str(job["conclusion"])
        msg = f"the {job_name!r} job of the CI push run on {sha[:12]} is {state}, not success"
        raise ReleaseError(msg)
    annotations = request(f"{API}/repos/{repo}/check-runs/{job['id']}/annotations?per_page=100")
    if any(item.get("title") == SMOKE_SKIPPED for item in annotations):
        msg = (
            f"the {job_name!r} job on {sha[:12]} skipped its cases (too few credits or rate limit)"
        )
        raise ReleaseError(msg)


def require_green(repo: str, sha: str, smoke_job: str | None = None) -> None:
    """Raise unless the CI push run on `sha` concluded success, and its named jobs ran.

    The jobs are the smoke job (`smoke_job`, else the language's `smokeJob` in languages.json, if
    any) and the language's conformance jobs (`conformanceJobs`), so an SDK can't release without
    conformance results, and a tag-is-publish SDK not without a smoke test that ran.
    """
    conclusion = push_run_conclusion(repo, sha)
    if conclusion != "success":
        msg = f"the CI push run on {sha[:12]} in {repo} is {conclusion or 'missing'}, not success"
        raise ReleaseError(msg)
    smoke_job = smoke_job or smoke_job_of(repo)
    if smoke_job is not None:
        require_smoke_ran(repo, sha, smoke_job)
    for job in conformance_jobs_of(repo):
        require_job_succeeded(repo, sha, job)


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument(
        "--smoke-job",
        help="the name of the smoke job, which must not have skipped (default: languages.json)",
    )
    args = parser.parse_args(argv)
    try:
        require_green(args.repo, args.sha, args.smoke_job)
    except ReleaseError as exc:
        print(f"error: {exc}", file=sys.stderr)  # noqa: T201
        return 1
    print(f"CI push run on {args.sha[:12]} concluded success")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
