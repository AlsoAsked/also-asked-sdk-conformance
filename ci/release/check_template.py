"""Diff the shared blocks of a repo's ci.yml and release.yml against the templates (plan 4.3).

Usage, from an SDK repo with this repo at `conformance/`:
    python3 conformance/ci/release/check_template.py .

It checks `.github/workflows/ci.yml` against `ci/ci-template.yml` and, when it exists,
`.github/workflows/release.yml` against `ci/release/template.yml`: every marked block must equal the
template's block of that name once the common indentation is removed, and the required blocks must
be present. It also checks that the template's gh download is the linux-x64 entry of the repo's
mise.lock, and that every `uses:` line of the repo's workflows is one of the template's `# PIN`
lines exactly (one SHA per action across the repos). Standard library only.
"""

from __future__ import annotations

import argparse
import re
import sys
import textwrap
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CI_TEMPLATE = HERE.parent / "ci-template.yml"
RELEASE_TEMPLATE = HERE / "template.yml"
BLOCK = re.compile(
    r"^(?P<indent>[ ]*)# BEGIN template: (?P<name>[a-z-]+)\n"
    r"(?P<body>.*?)^[ ]*# END template: (?P=name)$",
    re.DOTALL | re.MULTILINE,
)
REQUIRED = {
    "ci.yml": {"top", "checkout", "install-mise", "install-tools", "ci-passed"},
    "release.yml": {"top", "tag-form", "install-mise", "ci-green", "finish-notes"},
}


def blocks(text: str) -> dict[str, str]:
    """Return each marked block's body without its common indentation."""
    found: dict[str, str] = {}
    for match in BLOCK.finditer(text):
        name = match.group("name")
        body = textwrap.dedent(match.group("body"))
        if name in found and found[name] != body:
            found[name + "#conflict"] = body
        found.setdefault(name, body)
    return found


def check_file(path: Path, template: Path, required: set[str]) -> list[str]:
    """Return the problems of one workflow file."""
    problems = []
    expected = blocks(template.read_text(encoding="utf-8"))
    actual = blocks(path.read_text(encoding="utf-8"))
    for name in sorted(required - set(actual)):
        problems.append(f"{path}: missing the `{name}` block of {template.name}")
    for name, body in actual.items():
        if name.endswith("#conflict"):
            problems.append(f"{path}: two `{name.removesuffix('#conflict')}` blocks differ")
        elif name not in expected:
            problems.append(f"{path}: `{name}` isn't a block of {template.name}")
        elif body != expected[name]:
            problems.append(
                f"{path}: the `{name}` block differs from {template.name}; "
                "copy it from the conformance submodule"
            )
    return problems


def check_gh_pin(lock: Path) -> list[str]:
    """The release template's gh URL and SHA-256 equal the repo's mise.lock linux-x64 entry."""
    if not lock.exists():
        return [f"{lock} doesn't exist"]
    data = tomllib.loads(lock.read_text(encoding="utf-8"))
    entries = data.get("tools", {}).get("gh", [])
    if not entries:
        return [f"{lock} has no gh entry; the shared mise.toml block pins gh"]
    platform = entries[0].get("platforms.linux-x64") or entries[0].get("platforms", {}).get(
        "linux-x64", {}
    )
    template = RELEASE_TEMPLATE.read_text(encoding="utf-8")
    url = re.search(r"GH_URL: (\S+)", template)
    digest = re.search(r"GH_SHA256: ([0-9a-f]{64})", template)
    problems = []
    if url is None or url.group(1) != platform.get("url"):
        problems.append(f"ci/release/template.yml GH_URL isn't the linux-x64 gh URL in {lock}")
    if digest is None or f"sha256:{digest.group(1)}" != platform.get("checksum"):
        problems.append(
            f"ci/release/template.yml GH_SHA256 isn't the linux-x64 gh checksum in {lock}"
        )
    return problems


PIN = re.compile(r"^# PIN (?P<uses>\S+@[0-9a-f]{40} # v\S+)$", re.MULTILINE)
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(?P<uses>.+?)\s*$", re.MULTILINE)


def pinned_actions() -> set[str]:
    """Return the `action@sha # vX.Y.Z` lines the CI template pins."""
    return {match.group("uses") for match in PIN.finditer(CI_TEMPLATE.read_text(encoding="utf-8"))}


def check_pins(workflows: Path) -> list[str]:
    """Every `uses:` of the repo's workflows is a pinned action, or a local `./` action."""
    pins = pinned_actions()
    problems = []
    for path in sorted(workflows.glob("*.y*ml")):
        for match in USES.finditer(path.read_text(encoding="utf-8")):
            uses = match.group("uses")
            if uses.startswith("./") or uses in pins:
                continue
            problems.append(
                f"{path}: `uses: {uses}` isn't a `# PIN` line of ci/ci-template.yml; "
                "pin the action there first"
            )
    return problems


def check_repo(repo: Path) -> list[str]:
    """Return every problem of a repo's workflows."""
    workflows = repo / ".github" / "workflows"
    problems = check_file(workflows / "ci.yml", CI_TEMPLATE, REQUIRED["ci.yml"])
    release = workflows / "release.yml"
    if release.exists():
        problems += check_file(release, RELEASE_TEMPLATE, REQUIRED["release.yml"])
    problems += check_gh_pin(repo / "mise.lock")
    problems += check_pins(workflows)
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", type=Path, nargs="?", default=Path())
    args = parser.parse_args(argv)
    problems = check_repo(args.repo)
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
