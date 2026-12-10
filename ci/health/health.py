"""Checks of the weekly "SDK health" workflow (plan section 4.2).

Each prints Markdown for the job summary.

Usage:
    python3 ci/health/health.py visibility    # which SDK repos are public, as JSON
    python3 ci/health/health.py spec-drift    # the spec pin against the spec repo's main
    python3 ci/health/health.py lookalikes    # registry lookups of our names and lookalikes
    python3 ci/health/health.py packagist     # every version's source.url and reference
    python3 ci/health/health.py reminder      # fails 50 days after the last commit
    python3 ci/health/health.py sdk-table [--write README.md]
    python3 ci/health/health.py pin-report    # monthly: newer pins; never fails

A check exits 1 only for the failures the plan lists: spec drift, a lookalike under another owner, a
Packagist mismatch and the 50-day reminder. Everything else goes to the summary. Standard library
only; GH_TOKEN is the job's own token, which reads public repos only, so private SDK repos are
skipped and the summary says so.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tomllib
import urllib.error
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "ci" / "release"))

from common import API, ORG, request  # noqa: E402
from same_bytes import expand_p2  # noqa: E402

SDKS = ("php", "typescript", "dotnet", "python", "rust", "go")
SPEC_REPO = f"{ORG}/also-asked-api-specification"
REMINDER_DAYS = 50
COOLDOWN = dt.timedelta(days=7)
TABLE_BEGIN = "<!-- BEGIN generated: sdk-table -->"
TABLE_END = "<!-- END generated: sdk-table -->"


def repo_status(lang: str) -> tuple[str, dict[str, Any] | None]:
    """Return ("public", data) or ("private", None) for an SDK repo, as this token sees it."""
    try:
        data = request(f"{API}/repos/{ORG}/also-asked-{lang}")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:  # noqa: PLR2004
            return "private", None
        raise
    return ("public" if not data["private"] else "private"), data


def visibility() -> int:
    """Print the public and the skipped SDK repos as JSON."""
    public: list[str] = []
    skipped: list[str] = []
    for lang in SDKS:
        status, _ = repo_status(lang)
        (public if status == "public" else skipped).append(lang)
    print(json.dumps({"public": public, "skipped": skipped}))  # noqa: T201
    return 0


def spec_drift() -> int:
    """Fail when the spec repo's main changed a pinned file after the pinned commit."""
    source = json.loads((ROOT / "spec" / "SOURCE.json").read_text(encoding="utf-8"))
    pinned = source["commit"]
    drifted = []
    for path in ("openapi/openapi.yaml", "style/termbase.yaml", "vale"):
        latest = request(f"{API}/repos/{SPEC_REPO}/commits?sha=main&path={path}&per_page=1")
        if not latest:
            continue
        sha = latest[0]["sha"]
        compare = request(f"{API}/repos/{SPEC_REPO}/compare/{sha}...{pinned}")
        if compare["status"] not in {"identical", "ahead"}:
            drifted.append(f"`{path}` changed in {sha[:12]} after the pin {pinned[:12]}")
    print("## Spec pin\n")  # noqa: T201
    if drifted:
        print("Spec drift: " + "; ".join(drifted) + ". Re-pin with `python tools/spec.py pin`.\n")  # noqa: T201
        return 1
    print(f"The pin {pinned[:12]} matches the spec repo's main.\n")  # noqa: T201
    return 0


def _registries() -> dict[str, Any]:
    return json.loads((HERE / "registries.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _owners(registry: str, name: str) -> list[str] | None:  # noqa: PLR0911 - one return per case
    """Return a package's owners, [] when the registry hides them, or None when it's free."""
    try:
        if registry == "pypi":
            data = request(f"https://pypi.org/pypi/{name}/json", auth=False)
            roles = data.get("ownership", {}).get("roles", [])
            return [role["user"] for role in roles]
        if registry == "npm":
            data = request(f"https://registry.npmjs.org/{name.replace('/', '%2F')}", auth=False)
            return [m["name"] for m in data.get("maintainers", [])]
        if registry == "crates":
            request(f"https://crates.io/api/v1/crates/{name}", auth=False)
            data = request(f"https://crates.io/api/v1/crates/{name}/owners", auth=False)
            return [user["login"] for user in data.get("users", [])]
        if registry == "nuget":
            data = request(
                f"https://azuresearch-usnc.nuget.org/query?q=packageid:{name}&prerelease=true",
                auth=False,
            )
            hits = [d for d in data.get("data", []) if d["id"].lower() == name.lower()]
            if not hits:
                return None
            owners = hits[0].get("owners", [])
            return owners if isinstance(owners, list) else [owners]
    except urllib.error.HTTPError as exc:
        if exc.code == 404:  # noqa: PLR2004
            return None
        raise
    return None


def lookalikes() -> int:
    """Fail when one of our names or a lookalike exists under an owner that isn't ours."""
    config = _registries()
    rows, failed = [], False
    for registry, entry in config["registries"].items():
        ours = set(entry["owners"])
        for name in [*entry["ours"], *entry["lookalikes"]]:
            owners = _owners(registry, name)
            if owners is None:
                rows.append(f"| {registry} | `{name}` | free |")
                continue
            foreign = [o for o in owners if o not in ours]
            if foreign or not owners:
                failed = True
                shown = ", ".join(foreign) or "owners not listed"
                rows.append(f"| {registry} | `{name}` | **taken by {shown}** |")
            else:
                rows.append(f"| {registry} | `{name}` | ours |")
    print("## Registry names\n\n| Registry | Name | State |\n|---|---|---|")  # noqa: T201
    print("\n".join(rows) + "\n")  # noqa: T201
    return 1 if failed else 0


def packagist() -> int:
    """Fail when a version's source.url isn't our repo or its reference isn't its tag commit."""
    package = "alsoasked/also-asked-php"
    data = request(f"https://repo.packagist.org/p2/{package}.json", auth=False)
    versions = expand_p2(data["packages"][package])
    tags = subprocess.run(  # noqa: S603
        ["git", "ls-remote", "--tags", f"https://github.com/{ORG}/also-asked-php.git"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout
    peeled: dict[str, str] = {}
    for line in tags.splitlines():
        sha, ref = line.split("\t")
        name = ref.removeprefix("refs/tags/")
        if name.endswith("^{}"):
            peeled[name[:-3]] = sha
        else:
            peeled.setdefault(name, sha)
    problems = []
    for item in versions:
        source = item.get("source", {})
        if source.get("url") != "https://github.com/AlsoAsked/also-asked-php.git":
            problems.append(f"{item['version']}: source.url {source.get('url')}")
        tag = item.get("version", "")
        commit = peeled.get(tag) or peeled.get(f"v{tag}")
        if commit and source.get("reference") != commit:
            problems.append(
                f"{tag}: source.reference {source.get('reference')} isn't the tag commit {commit}"
            )
    print("## Packagist\n")  # noqa: T201
    summary = (
        "\n".join(f"- {p}" for p in problems) or f"{len(versions)} versions point at our tags."
    )
    print(summary + "\n")  # noqa: T201
    return 1 if problems else 0


def reminder() -> int:
    """Fail 50 days after the last commit, before GitHub disables the schedule at 60."""
    last = int(
        subprocess.run(
            ["git", "log", "-1", "--format=%ct"],  # noqa: S607 - git, uv and gh come from PATH (mise)
            capture_output=True,
            text=True,
            check=True,
            cwd=ROOT,
        ).stdout
    )
    age = (dt.datetime.now(dt.UTC) - dt.datetime.fromtimestamp(last, dt.UTC)).days
    print("## Schedule\n")  # noqa: T201
    if age >= REMINDER_DAYS:
        print(  # noqa: T201
            f"The last commit to this repo is {age} days old. GitHub disables a public repo's "
            "schedule after 60 quiet days: push a dated commit (for example to "
            "INTERNAL_CHANGELOG.md in an SDK repo) now.\n"
        )
        return 1
    print(f"The last commit is {age} days old; the reminder fires at {REMINDER_DAYS}.\n")  # noqa: T201
    return 0


def _contract_tags() -> dict[str, str]:
    out = subprocess.run(  # noqa: S603
        [  # noqa: S607 - git, uv and gh come from PATH (mise)
            "git",
            "ls-remote",
            "--tags",
            f"https://github.com/{ORG}/also-asked-sdk-conformance.git",
            "contract-v*",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout
    tags: dict[str, str] = {}
    for line in out.splitlines():
        sha, ref = line.split("\t")
        name = ref.removeprefix("refs/tags/").removesuffix("^{}")
        if ref.endswith("^{}") or name not in tags:
            tags[name] = sha
    return {sha: name for name, sha in tags.items()}


def sdk_table(write: Path | None) -> int:
    """Print (or write into the README) each SDK's pinned contract version and latest release."""
    by_commit = _contract_tags()
    rows = []
    for lang in SDKS:
        status, _ = repo_status(lang)
        repo = f"{ORG}/also-asked-{lang}"
        if status != "public":
            rows.append(f"| {lang} | `{repo}` | private, skipped | not published |")
            continue
        try:
            gitlink = request(f"{API}/repos/{repo}/contents/conformance")
            pinned = by_commit.get(
                gitlink.get("sha", ""), f"untagged {gitlink.get('sha', '')[:12]}"
            )
        except urllib.error.HTTPError:
            pinned = "no submodule yet"
        try:
            latest = request(f"{API}/repos/{repo}/releases/latest")["tag_name"]
        except urllib.error.HTTPError:
            latest = "none"
        rows.append(f"| {lang} | `{repo}` | {pinned} | {latest} |")
    table = "| SDK | Repo | Pinned contract | Latest release |\n|---|---|---|---|\n" + "\n".join(
        rows
    )
    print("## SDK contract pins\n\n" + table + "\n")  # noqa: T201
    if write is not None:
        text = write.read_text(encoding="utf-8")
        start, end = text.index(TABLE_BEGIN) + len(TABLE_BEGIN), text.index(TABLE_END)
        write.write_text(
            text[:start] + "\n" + table + "\n" + text[end:], encoding="utf-8", newline="\n"
        )
    return 0


def _newer_release(owner_repo: str, current: str) -> str | None:
    """Return the newest release older than the cooldown, when it isn't `current`."""
    releases = request(f"{API}/repos/{owner_repo}/releases?per_page=20")
    cutoff = dt.datetime.now(dt.UTC) - COOLDOWN
    for release in releases:
        if release["draft"] or release["prerelease"]:
            continue
        published = dt.datetime.fromisoformat(release["published_at"])
        if published <= cutoff:
            tag = release["tag_name"]
            return None if tag.lstrip("v").rsplit("@", 1)[-1] == current.lstrip("v") else tag
    return None


def pin_report() -> int:
    """Monthly: list mise.lock tools and action pins with a newer release past the cooldown."""
    if dt.datetime.now(dt.UTC).day > 7:  # noqa: PLR2004 - the first weekly run of each month
        print("## Pin report\n\nRuns in the first week of each month.\n")  # noqa: T201
        return 0
    lines = ["## Pin report", "", "| Pin | Current | Newer past the cooldown |", "|---|---|---|"]
    lock = tomllib.loads((ROOT / "mise.lock").read_text(encoding="utf-8"))
    for tool, entries in sorted(lock.get("tools", {}).items()):
        backend = entries[0].get("backend", "")
        match = re.match(r"aqua:([^/]+/[^/]+)", backend)
        if match is None:
            continue
        newer = _newer_release(match.group(1), entries[0]["version"])
        if newer:
            lines.append(f"| `{tool}` | {entries[0]['version']} | {newer} |")
    for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for action, version in set(
            re.findall(
                r"uses: ([\w.-]+/[\w.-]+)(?:/[\w./-]+)?@[0-9a-f]{40} # (v[\w.]+)",
                workflow.read_text(),
            )
        ):
            newer = _newer_release(action, version)
            if newer:
                lines.append(f"| `{action}` ({workflow.name}) | {version} | {newer} |")
    if len(lines) == 4:  # noqa: PLR2004 - only the header
        lines.append("| everything | current | none |")
    print("\n".join(lines) + "\n")  # noqa: T201
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "command",
        choices=[
            "visibility",
            "spec-drift",
            "lookalikes",
            "packagist",
            "reminder",
            "sdk-table",
            "pin-report",
        ],
    )
    parser.add_argument("--write", type=Path)
    args = parser.parse_args(argv)
    commands = {
        "visibility": visibility,
        "spec-drift": spec_drift,
        "lookalikes": lookalikes,
        "packagist": packagist,
        "reminder": reminder,
        "pin-report": pin_report,
    }
    if args.command == "sdk-table":
        return sdk_table(args.write)
    return commands[args.command]()


if __name__ == "__main__":
    sys.exit(main())
