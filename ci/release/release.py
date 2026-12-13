"""The release task: check everything contract requires, then push an annotated tag.

Usage, from an SDK repo (what `mise run release vX.Y.Z` runs):
    python3 conformance/ci/release/release.py vX.Y.Z [--urgent-patch] [--yes]

It refuses to tag unless:
- the tag is vX.Y.Z or vX.Y.Z-beta.N and doesn't exist yet;
- the checkout is clean, on main, and its HEAD is the head of origin/main;
- the CI workflow's push run on that commit concluded success;
- the version constant matches the tag (PEP 440 for Python, so 1.0.0b1 for v1.0.0-beta.1);
- the top CHANGELOG entry is `## [<version>] - <today>`;
- for .NET, every PublicAPI.Unshipped.txt holds only `#nullable enable` and blank lines;
- the conformance submodule is on the latest conformance tag, unless --urgent-patch, which needs a
  CHANGELOG line saying why;
- the version bump since the SDK's previous release is at least the contract's bump between the
  two releases' pins: a contract minor needs at least an SDK minor, a contract major an SDK major
  (a minor before 1.0.0, where a minor is the breaking bump), CONTRACT.md "Versions".

Then it asks before pushing the tag (unsigned for now, contract); --yes skips the question
once the owner has said yes. CI never pushes tags.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import urllib.error
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from ci_green import require_green
from common import ORG, TAG, ReleaseError, git, parse_tag, pep440, top_changelog_heading

HERE = Path(__file__).resolve().parent
CONFORMANCE = "also-asked-sdk-conformance"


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
    tags = [tag for tag in tags if CONTRACT_TAG.fullmatch(tag)]
    latest = max(tags, key=contract_key) if tags else pinned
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


CONTRACT_TAG = re.compile(r"contract-v(\d+)\.(\d+)\.(\d+)")
BUMPS = ("none", "patch", "minor", "major")


def contract_key(tag: str) -> tuple[int, ...]:
    """Return a `contract-vX.Y.Z` tag's version as numbers, for ordering."""
    match = CONTRACT_TAG.fullmatch(tag)
    if match is None:
        msg = f"{tag} isn't contract-vX.Y.Z"
        raise ReleaseError(msg)
    return tuple(int(part) for part in match.groups())


def bump(old: tuple[int, ...], new: tuple[int, ...]) -> str:
    """Return the largest part that went up from `old` to `new`: major, minor, patch or none."""
    if new <= old:
        return "none"
    for name, before, after in zip(("major", "minor", "patch"), old, new, strict=True):
        if after != before:
            return name
    return "none"


def bump_problem(previous_sdk: str, sdk: str, previous_contract: str, contract: str) -> str | None:
    """Return why an SDK release's bump is smaller than its contract's, or None.

    `previous_sdk` and `sdk` are X.Y.Z (the core of a beta), the contracts `contract-vX.Y.Z` tags.
    Before 1.0.0 a minor SDK bump is the breaking one, so it also covers a contract major.
    """
    old = tuple(int(part) for part in previous_sdk.split("."))
    sdk_bump = bump(old, tuple(int(part) for part in sdk.split(".")))
    if old[0] == 0 and sdk_bump == "minor":
        sdk_bump = "major"
    contract_bump = bump(contract_key(previous_contract), contract_key(contract))
    if BUMPS.index(sdk_bump) >= BUMPS.index(contract_bump) or contract_bump == "patch":
        return None
    return (
        f"the contract moved from {previous_contract} to {contract}, a {contract_bump} change, "
        f"but {previous_sdk} to {sdk} is a {sdk_bump} release; a contract {contract_bump} needs "
        f'at least an SDK {contract_bump} (CONTRACT.md, "Versions")'
    )


def previous_release(repo: Path, core: str) -> str | None:
    """Return the newest released (non-beta) `vX.Y.Z` tag below `core`, or None."""
    new = tuple(int(part) for part in core.split("."))
    found: list[tuple[tuple[int, ...], str]] = []
    for tag in git("tag", "--list", "v*", cwd=repo).splitlines():
        match = TAG.fullmatch(tag)
        if match is None or match.group("beta") is not None:
            continue
        version = tuple(int(part) for part in match.group("core").split("."))
        if version < new:
            found.append((version, tag))
    return max(found)[1] if found else None


def pinned_contract_at(repo: Path, tag: str) -> str | None:
    """Return the contract tag the conformance submodule pinned at `tag`, or None without one."""
    entry = git("ls-tree", tag, "conformance", cwd=repo)
    if not entry:
        return None
    sha = entry.split()[2]
    try:
        names = git(
            "tag", "--points-at", sha, "--list", "contract-v*", cwd=repo / "conformance"
        ).split()
    except subprocess.CalledProcessError:
        names = []
    names = [name for name in names if CONTRACT_TAG.fullmatch(name)]
    if not names:
        msg = (
            f"can't tell which contract tag {tag} pinned (conformance at {sha[:12]}); "
            "run `git -C conformance fetch --tags`"
        )
        raise ReleaseError(msg)
    return max(names, key=contract_key)


def check_bump(repo: Path, core: str, pinned: str) -> None:
    """Refuse a release whose version bump is smaller than the contract's since the last release."""
    previous = previous_release(repo, core)
    if previous is None:
        return
    previous_pin = pinned_contract_at(repo, previous)
    if previous_pin is None:
        return
    problem = bump_problem(previous.removeprefix("v"), core, previous_pin, pinned)
    if problem is not None:
        msg = f"since {previous}: {problem}"
        raise ReleaseError(msg)


def run_checks(repo: Path, tag: str, language: str, *, urgent: bool, today: dt.date) -> str:
    """Run every check; return the commit to tag."""
    version, core, _ = parse_tag(tag)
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
    require_green(f"{ORG}/also-asked-{language}", head)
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
    pinned = check_conformance_pin(repo, urgent=urgent, changelog=changelog, version=version)
    check_bump(repo, core, pinned)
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
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip() or f"exit status {exc.returncode}"
        print(f"refusing to tag: `{' '.join(exc.cmd)}` failed: {detail}", file=sys.stderr)  # noqa: T201
        return 1
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"refusing to tag: a GitHub request failed: {exc}", file=sys.stderr)  # noqa: T201
        return 1
    print(f"All release checks passed for {args.tag} on {head[:12]}.")  # noqa: T201
    if not args.yes and input(f"Push the annotated tag {args.tag}? [y/N] ").strip().lower() != "y":
        print("Not tagged.")  # noqa: T201
        return 1
    git("tag", "--annotate", args.tag, "--message", f"Release {args.tag}", head, cwd=args.repo)
    git("push", "origin", f"refs/tags/{args.tag}", cwd=args.repo)
    print(f"Pushed {args.tag}. The release workflow runs on it.")  # noqa: T201
    print(docs_sync_step(language, args.tag))  # noqa: T201
    return 0


def docs_sync_step(language: str, tag: str) -> str:
    """Return the after-release step that copies the examples into the developer docs (2.17)."""
    return (
        "After the release is on its registry, sync the docs pages: in the spec repo, with this "
        f"SDK checked out at {tag}, run\n"
        f"  python3 <conformance>/tools/snippets.py docs --language {language} --sdk <this repo> "
        f"--ref {tag} --pages docs --record tools/sdk-snippets.json\n"
        "CI's docs check on main lists the blocks it changes."
    )


if __name__ == "__main__":
    sys.exit(main())
