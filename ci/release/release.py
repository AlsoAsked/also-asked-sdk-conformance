"""The release task: check everything plan section 4.3 requires, then push an annotated tag.

Usage, from an SDK repo (what `mise run release vX.Y.Z` runs):
    python3 conformance/ci/release/release.py vX.Y.Z [--urgent-patch] [--yes]

It refuses to tag unless:
- the tag is vX.Y.Z or vX.Y.Z-beta.N and doesn't exist yet;
- the checkout is clean, on main, and its HEAD is the head of origin/main;
- the CI workflow's push run on that commit concluded success;
- the version constant matches the tag (PEP 440 for Python, so 1.0.0b1 for v1.0.0-beta.1);
- the top CHANGELOG entry is `## [<version>] - <today>`;
- for .NET, every PublicAPI.Unshipped.txt holds only `#nullable enable` and blank lines;
- for Go and PHP, the latest weekly memory-budget run of that SDK on the conformance repo's main
  concluded success;
- the conformance submodule is on the latest conformance tag, unless --urgent-patch, which needs a
  CHANGELOG line saying why.

Then it asks before pushing the tag (unsigned for now, plan section 4.5); --yes skips the question
once the owner has said yes. CI never pushes tags.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from ci_green import require_green
from common import API, ORG, ReleaseError, git, parse_tag, pep440, request, top_changelog_heading

HERE = Path(__file__).resolve().parent
CONFORMANCE = "also-asked-sdk-conformance"
HEALTH_WORKFLOW = "sdk-health.yml"


def load_languages() -> dict[str, dict[str, str]]:
    """Return the per-language version-file settings."""
    return json.loads((HERE / "languages.json").read_text(encoding="utf-8"))["languages"]  # type: ignore[no-any-return]


def detect_language(repo: Path) -> str:
    """Return the SDK language from the repo's directory name (also-asked-<lang>)."""
    name = repo.resolve().name
    match = re.fullmatch(r"also-asked-(php|typescript|dotnet|python|rust|go)", name)
    if match is None:
        msg = f"can't tell the SDK language from the directory name {name}; pass --language"
        raise ReleaseError(msg)
    return match.group(1)


def version_constant(repo: Path, settings: dict[str, str]) -> str:
    """Read the SDK's version constant."""
    path = repo / settings["file"]
    if not path.is_file():
        msg = f"the version file {settings['file']} doesn't exist"
        raise ReleaseError(msg)
    match = re.search(settings["pattern"], path.read_text(encoding="utf-8"), re.MULTILINE)
    if match is None:
        msg = f"no version constant matching {settings['pattern']} in {settings['file']}"
        raise ReleaseError(msg)
    return match.group(1)


def check_unshipped(repo: Path) -> None:
    """For .NET: every PublicAPI.Unshipped.txt holds only `#nullable enable` and blank lines."""
    for path in repo.glob("src/**/PublicAPI.Unshipped.txt"):
        extra = [
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() not in {"", "#nullable enable"}
        ]
        if extra:
            msg = (
                f"{path.relative_to(repo)} still lists unshipped APIs; "
                "run the mark-shipped step in the release commit"
            )
            raise ReleaseError(msg)


def check_memory_budget(language: str) -> None:
    """For Go and PHP: the latest weekly memory-budget job of this SDK on main concluded success."""
    runs = request(
        f"{API}/repos/{ORG}/{CONFORMANCE}/actions/workflows/{HEALTH_WORKFLOW}/runs?branch=main&event=schedule&per_page=5"
    )
    for run in runs["workflow_runs"]:
        if run["status"] != "completed":
            continue
        jobs = request(
            f"{API}/repos/{ORG}/{CONFORMANCE}/actions/runs/{run['id']}/jobs?per_page=100"
        )["jobs"]
        job = next((j for j in jobs if j["name"] == f"memory-budget ({language})"), None)
        if job is None:
            continue
        if job["conclusion"] != "success":
            msg = (
                f"the latest weekly memory-budget run for {language} is "
                f"{job['conclusion']} ({job['html_url']})"
            )
            raise ReleaseError(msg)
        return
    msg = f"no weekly memory-budget run for {language} on the conformance repo's main yet"
    raise ReleaseError(msg)


def check_conformance_pin(repo: Path, *, urgent: bool, changelog: str, version: str) -> str:
    """Return the pinned conformance tag; require the latest one unless this is an urgent patch."""
    sub = repo / "conformance"
    if not (sub / ".git").exists():
        msg = (
            "the conformance submodule isn't checked out at conformance/; "
            "run `git submodule update --init`"
        )
        raise ReleaseError(msg)
    pinned = git("describe", "--tags", "--exact-match", "--match", "contract-v*", cwd=sub)
    remote = git(
        "ls-remote",
        "--tags",
        "--refs",
        f"https://github.com/{ORG}/{CONFORMANCE}.git",
        "contract-v*",
        cwd=repo,
    )
    tags = [line.split("refs/tags/", 1)[1] for line in remote.splitlines() if "refs/tags/" in line]

    def key(tag: str) -> tuple[int, ...]:
        return tuple(int(part) for part in tag.removeprefix("contract-v").split("."))

    latest = max(tags, key=key) if tags else pinned
    if pinned != latest:
        if not urgent:
            msg = (
                f"the conformance submodule is on {pinned}, not the latest {latest}; "
                "bump it, or pass --urgent-patch"
            )
            raise ReleaseError(msg)
        entry = changelog.split(f"## [{version}]", 1)[-1].split("\n## ", 1)[0]
        if pinned not in entry:
            msg = f"--urgent-patch needs the CHANGELOG entry to say why it releases on {pinned}"
            raise ReleaseError(msg)
    return pinned


def run_checks(repo: Path, tag: str, language: str, *, urgent: bool, today: dt.date) -> str:
    """Run every check; return the commit to tag."""
    version, _, _ = parse_tag(tag)
    if git("status", "--porcelain", cwd=repo):
        msg = "the checkout has uncommitted changes"
        raise ReleaseError(msg)
    branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo)
    if branch != "main":
        msg = f"the checkout is on {branch}, not main"
        raise ReleaseError(msg)
    git("fetch", "--quiet", "origin", "main", "--tags", cwd=repo)
    head = git("rev-parse", "HEAD", cwd=repo)
    if head != git("rev-parse", "origin/main", cwd=repo):
        msg = "HEAD isn't the head of origin/main; push or pull first"
        raise ReleaseError(msg)
    if git("tag", "--list", tag, cwd=repo):
        msg = f"{tag} already exists; a version number is never reused"
        raise ReleaseError(msg)
    require_green(
        f"{ORG}/also-asked-{language}", head, "sandbox smoke" if language in {"go", "php"} else None
    )
    settings = load_languages()[language]
    expected = pep440(tag) if language == "python" else version
    constant = version_constant(repo, settings)
    if constant != expected:
        msg = f"the version constant is {constant}, but {tag} needs {expected}"
        raise ReleaseError(msg)
    changelog = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    wanted = f"## [{version}] - {today.isoformat()}"
    top = top_changelog_heading(changelog)
    if top != wanted:
        msg = f"the top CHANGELOG entry is {top!r}, expected {wanted!r}"
        raise ReleaseError(msg)
    if language == "dotnet":
        check_unshipped(repo)
    if language in {"go", "php"}:
        check_memory_budget(language)
    check_conformance_pin(repo, urgent=urgent, changelog=changelog, version=version)
    return head


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tag")
    parser.add_argument("--repo", type=Path, default=Path())
    parser.add_argument(
        "--language", choices=["php", "typescript", "dotnet", "python", "rust", "go"]
    )
    parser.add_argument(
        "--urgent-patch", action="store_true", help="release on the current conformance tag"
    )
    parser.add_argument("--yes", action="store_true", help="push the tag without asking")
    args = parser.parse_args(argv)
    try:
        language = args.language or detect_language(args.repo)
        head = run_checks(
            args.repo,
            args.tag,
            language,
            urgent=args.urgent_patch,
            today=dt.datetime.now(dt.UTC).date(),
        )
    except ReleaseError as exc:
        print(f"refusing to tag: {exc}", file=sys.stderr)  # noqa: T201
        return 1
    print(f"All release checks passed for {args.tag} on {head[:12]}.")  # noqa: T201
    if not args.yes and input(f"Push the annotated tag {args.tag}? [y/N] ").strip().lower() != "y":
        print("Not tagged.")  # noqa: T201
        return 1
    git("tag", "--annotate", args.tag, "--message", f"Release {args.tag}", head, cwd=args.repo)
    git("push", "origin", f"refs/tags/{args.tag}", cwd=args.repo)
    print(f"Pushed {args.tag}. The release workflow runs on it.")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
