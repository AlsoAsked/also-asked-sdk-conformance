"""Compare an SDK runner's results file with the scenario manifest (CONTRACT.md, "Runners").

Usage, from an SDK repo with this repo at `conformance/`:
    python3 conformance/tools/check_results.py results.json --language python \
        --skips conformance-skips.json \
        --sdk-version 1.0.0b1

It fails when a scenario for that language isn't reported (a silent skip), when a negative control
is reported as passed, when any other scenario failed, when a skip isn't in the committed skips file
with a reason, or when any skip remains from 1.0.0. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent.parent
LANGUAGES = ("php", "typescript", "dotnet", "python", "rust", "go")


def is_release(version: str) -> bool:
    """Return whether an SDK version is 1.0.0 or later (PHP 2.0.0), counting only final releases."""
    match = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(.*)$", version)
    if match is None:
        return False
    major, rest = int(match.group(1)), match.group(4)
    prerelease = bool(re.match(r"^(-|a|b|rc|\.dev)", rest))
    return major >= 1 and not prerelease


def check(  # noqa: C901 - one branch per contract rule
    manifest: dict[str, Any],
    results: dict[str, Any],
    skips: list[dict[str, Any]],
    language: str,
    sdk_version: str,
) -> list[str]:
    """Return every problem with a results file."""
    problems: list[str] = []
    reported: dict[str, Any] = results.get("results", {})
    expected = {
        entry["id"]: entry
        for entry in manifest["scenarios"]
        if language in entry.get("onlyFor", LANGUAGES)
    }
    skip_reasons = {item["id"]: item.get("reason", "") for item in skips}
    for scenario_id in sorted(set(reported) - set(manifest_ids(manifest))):
        problems.append(f"{scenario_id}: not in the manifest of the pinned contract")  # noqa: PERF401 - a loop reads clearer here
    for scenario_id, entry in sorted(expected.items()):
        result = reported.get(scenario_id)
        negative = "negative-control" in entry["tags"]
        if result is None:
            problems.append(f"{scenario_id}: not reported (a silent skip)")
            continue
        status = result.get("status")
        if status == "skipped":
            if negative:
                problems.append(f"{scenario_id}: a negative control can't be skipped")
            elif not skip_reasons.get(scenario_id):
                problems.append(f"{scenario_id}: skipped but not in the skips file with a reason")
            elif is_release(sdk_version):
                problems.append(f"{scenario_id}: skipped, and skips are forbidden from 1.0.0")
            continue
        if negative and status != "failed":
            problems.append(
                f"{scenario_id}: a negative control must be reported as failed, got {status}"
            )
        elif not negative and status != "passed":
            problems.append(f"{scenario_id}: {status}: {result.get('reason', 'no reason given')}")
    for scenario_id in sorted(set(skip_reasons) - set(expected)):
        problems.append(f"skips file names {scenario_id}, which isn't a scenario for {language}")  # noqa: PERF401 - a loop reads clearer here
    return problems


def manifest_ids(manifest: dict[str, Any]) -> list[str]:
    """Return every scenario id in a manifest."""
    return [entry["id"] for entry in manifest["scenarios"]]


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--language", required=True, choices=LANGUAGES)
    parser.add_argument(
        "--skips", type=Path, help="the SDK's committed skips file (a JSON list of {id, reason})"
    )
    parser.add_argument("--sdk-version", required=True)
    parser.add_argument("--manifest", type=Path, default=HERE / "scenarios" / "manifest.json")
    args = parser.parse_args(argv)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    results = json.loads(args.results.read_text(encoding="utf-8"))
    skips = json.loads(args.skips.read_text(encoding="utf-8")) if args.skips else []
    problems = check(manifest, results, skips, args.language, args.sdk_version)
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    total = len([e for e in manifest["scenarios"] if args.language in e.get("onlyFor", LANGUAGES)])
    print(f"{total} scenarios for {args.language}: {len(problems)} problems")  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
