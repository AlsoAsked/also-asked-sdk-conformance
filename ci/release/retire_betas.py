"""Retire an SDK's betas on the day it ships 1.0.0 (plan section 4.9), run by the owner.

Usage:
    python3 conformance/ci/release/retire_betas.py <language> [--execute] [--otp <code>]

Without --execute it lists what it would do. Per registry:
- npm: `npm deprecate alsoasked@<beta> "Use 1.0.0 or later"` for each beta (needs the owner's
  one-time code);
- PyPI: yanking has no command-line route, so it opens each beta's management page and waits for the
  owner;
- crates.io: opens each version's page for the owner to yank (the token never sits on disk);
- NuGet: opens each version's manage page for the owner to unlist;
- Go: prints the `retract` block for v1.0.0's go.mod (no Go beta is planned);
- PHP: nothing (Packagist has no yank, and Composer hides betas).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import ReleaseError, request

BETA_SEMVER = re.compile(r"^1\.0\.0-beta\.\d+$")
BETA_PEP440 = re.compile(r"^1\.0\.0b\d+$")
DEPRECATION = "Use 1.0.0 or later"


def betas(language: str) -> list[str]:
    """Return the published betas of an SDK, read from its registry."""
    if language == "typescript":
        versions = request("https://registry.npmjs.org/alsoasked", auth=False)["versions"]
        return sorted(v for v in versions if BETA_SEMVER.match(v))
    if language == "python":
        releases = request("https://pypi.org/pypi/alsoasked/json", auth=False)["releases"]
        return sorted(
            v
            for v, files in releases.items()
            if BETA_PEP440.match(v) and not all(f.get("yanked") for f in files)
        )
    if language == "rust":
        versions = request("https://crates.io/api/v1/crates/alsoasked/versions", auth=False)[
            "versions"
        ]
        return sorted(v["num"] for v in versions if BETA_SEMVER.match(v["num"]) and not v["yanked"])
    if language == "dotnet":
        index = request("https://api.nuget.org/v3-flatcontainer/alsoasked/index.json", auth=False)
        return sorted(v for v in index["versions"] if BETA_SEMVER.match(v))
    return []


def plan_actions(language: str, versions: list[str]) -> list[tuple[str, str]]:
    """Return (kind, what) per action: `run` a command, or `open` a page for the owner."""
    actions: list[tuple[str, str]] = []
    for version in versions:
        if language == "typescript":
            actions.append(("run", f'npm deprecate alsoasked@{version} "{DEPRECATION}"'))
        elif language == "python":
            actions.append(
                ("open", f"https://pypi.org/manage/project/alsoasked/release/{version}/")
            )
        elif language == "rust":
            actions.append(("open", f"https://crates.io/crates/alsoasked/{version}"))
        elif language == "dotnet":
            actions.append(("open", f"https://www.nuget.org/packages/AlsoAsked/{version}/Manage"))
    return actions


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("language", choices=["php", "typescript", "dotnet", "python", "rust", "go"])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--otp", help="npm one-time code from the owner")
    args = parser.parse_args(argv)
    if args.language == "php":
        print("PHP: nothing to retire; Composer hides betas and Packagist has no yank.")  # noqa: T201
        return 0
    if args.language == "go":
        go_note = "Go: no beta is planned. To retract one, add to v1.0.0's go.mod:\n\n"
        print(go_note + "retract v1.0.0-beta.N")  # noqa: T201
        return 0
    try:
        versions = betas(args.language)
    except (ReleaseError, OSError, KeyError) as exc:
        print(f"error: can't list the betas: {exc}", file=sys.stderr)  # noqa: T201
        return 1
    actions = plan_actions(args.language, versions)
    if not actions:
        print(f"{args.language}: no betas left to retire.")  # noqa: T201
        return 0
    for kind, what in actions:
        print(f"{'would run' if not args.execute else kind}: {what}")  # noqa: T201
        if not args.execute:
            continue
        if kind == "run":
            npm = shutil.which("npm")
            if npm is None or not args.otp:
                print("error: npm and --otp are needed for npm deprecate", file=sys.stderr)  # noqa: T201
                return 1
            version = what.split("@", 1)[1].split(" ", 1)[0]
            subprocess.run(  # noqa: S603 - fixed arguments
                [npm, "deprecate", f"alsoasked@{version}", DEPRECATION, f"--otp={args.otp}"],
                check=True,
                timeout=120,
            )
        else:
            webbrowser.open(what)
            input("Yank or unlist it on that page, then press Enter. ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
