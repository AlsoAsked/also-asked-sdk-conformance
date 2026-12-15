"""Compare an SDK runner's results file with the scenario manifest (CONTRACT.md, "Runners").

Usage, from an SDK repo with this repo at `conformance/`:
    python3 conformance/tools/check_results.py results.json --language python \
        --skips conformance-skips.json --sdk-version 1.0.0b1 \
        --contract contract-v1.0.0 [--socket-pass]

Results are keyed by scenario id, or `id#case` for each case of a scenario with cases, and by
`webhook-vector/<name>` for every file of `webhooks/vectors/` (the manifest's `vectors`), named by
a scenario or not. It fails when
a scenario or case for that language isn't reported (a silent skip); when a negative control is
reported as passed; when any other one failed; when a result lacks a pass it needs (`in-process`
unless the scenario is wire-only, `socket` for wire-only ones, and with `--socket-pass` for every
scenario that isn't in-process or local); when a skip isn't in the committed skips file with a
reason, or any skip remains from 1.0.0; when a result leaves out a pass (`not-applicable` for the
whole result, or `notApplicable: {pass: reason}` beside the passes it ran) that none of its
`requires` conditions can affect for that language (the manifest's `conditions`, from
contract/requires.json: today every condition affects the socket pass only, so the in-process pass
always runs); when a negative control is not-applicable at all; when a failed negative control
gives no reason; and when the results' `sdk`,
`sdkVersion` or `contract` differ from `--language`, `--sdk-version` and `--contract`, or the
optional `contractCommit` isn't a 40-hex commit. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.common import LANGUAGES

HERE = Path(__file__).resolve().parent.parent

RESULT_FIELDS = {"status", "pass", "reason", "notApplicable", "trace", "note"}
RESULT_STATUSES = {"passed", "failed", "skipped", "not-applicable"}
PASS_NAMES = {"in-process", "socket"}


def is_release(version: str) -> bool:
    """Return whether an SDK version is 1.0.0 or later (PHP 2.0.0), counting only final releases."""
    match = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(.*)$", version)
    if match is None:
        return False
    major, rest = int(match.group(1)), match.group(4)
    prerelease = bool(re.match(r"^(-|a|b|rc|\.dev)", rest))
    return major >= 1 and not prerelease


def expected_results(manifest: dict[str, Any], language: str) -> dict[str, dict[str, Any]]:
    """Return the result keys a language must report, each with its scenario entry and case."""
    expected: dict[str, dict[str, Any]] = {}
    for entry in manifest["scenarios"]:
        if language not in entry.get("onlyFor", LANGUAGES):
            continue
        if not entry["cases"]:
            expected[entry["id"]] = {"entry": entry, "case": None}
        for case in entry["cases"]:
            if language in case.get("onlyFor", LANGUAGES):
                expected[f"{entry['id']}#{case['name']}"] = {"entry": entry, "case": case}
    return expected


def expected_vectors(
    manifest: dict[str, Any], language: str | None = None
) -> dict[str, dict[str, Any]]:
    """Return the result key of each webhook vector (for a language: those it runs)."""
    return {
        f"webhook-vector/{vector['name']}": {
            "entry": {"id": f"webhook-vector/{vector['name']}", "tags": ["in-process"]},
            "case": None,
        }
        for vector in manifest.get("vectors", [])
        if language is None or language in vector.get("onlyFor", LANGUAGES)
    }


def required_passes(tags: list[str], *, socket_pass: bool) -> list[str]:
    """Return the passes a scenario's result must list (CONTRACT.md, "Runners")."""
    if "wire-only" in tags:
        return ["socket"]
    if "in-process" in tags or "local" in tags or not socket_pass:
        return ["in-process"]
    return ["in-process", "socket"]


def _is_number(value: Any) -> bool:  # noqa: ANN401 - JSON values
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _trace_problems(key: str, trace: Any) -> list[str]:  # noqa: ANN401, C901, PLR0912
    """Return the problems with an optional trace's shape (CONTRACT.md, "Runners")."""
    if not isinstance(trace, dict):
        return [f"{key}: trace must be an object"]
    problems: list[str] = []
    unknown = sorted(set(trace) - {"elapsed", "requests", "steps"})
    if unknown:
        problems.append(f"{key}: trace has unknown fields: {', '.join(unknown)}")
    if not _is_number(trace.get("elapsed")):
        problems.append(f"{key}: trace.elapsed must be a number")
    requests = trace.get("requests")
    if not isinstance(requests, list):
        problems.append(f"{key}: trace.requests must be a list")
    else:
        for index, request in enumerate(requests):
            if (
                not isinstance(request, dict)
                or set(request) != {"request", "at"}
                or not isinstance(request.get("request"), str)
                or not _is_number(request.get("at"))
            ):
                problems.append(
                    f'{key}: trace.requests[{index}] must be {{"request": string, "at": number}}'
                )
    steps = trace.get("steps")
    if not isinstance(steps, dict):
        problems.append(f"{key}: trace.steps must be an object")
    else:
        for step_id, outcome in steps.items():
            if not isinstance(step_id, str) or not isinstance(outcome, dict):
                problems.append(f"{key}: trace.steps must map a step id to an outcome object")
                continue
            if outcome.get("ok") is True and set(outcome) == {"ok"}:
                continue
            if outcome.get("cancelled") is True and set(outcome) == {"cancelled"}:
                continue
            if (
                set(outcome) == {"error", "retryable", "attempts"}
                and isinstance(outcome.get("error"), str)
                and isinstance(outcome.get("retryable"), bool)
                and (
                    outcome.get("attempts") is None
                    or (
                        isinstance(outcome.get("attempts"), int)
                        and not isinstance(outcome.get("attempts"), bool)
                        and outcome["attempts"] >= 0
                    )
                )
            ):
                continue
            problems.append(
                f"{key}: trace.steps.{step_id} must be ok, cancelled, or an error outcome"
            )
    return problems


def _shape_problems(  # noqa: C901, PLR0912, PLR0915 - one check per result field
    key: str,
    result: Any,  # noqa: ANN401 - JSON result
    expected: dict[str, Any],
    *,
    socket_pass: bool,
) -> list[str]:
    """Return the problems with a result entry's shape, before its semantics are checked."""
    if not isinstance(result, dict):
        return [f"{key}: the result must be an object"]
    problems: list[str] = []
    unknown = sorted(set(result) - RESULT_FIELDS)
    if unknown:
        problems.append(f"{key}: unknown result fields: {', '.join(unknown)}")
    status = result.get("status")
    if status not in RESULT_STATUSES:
        problems.append(f"{key}: status {status!r} isn't one of {sorted(RESULT_STATUSES)}")
    passes: set[str] = set()
    if "pass" in result:
        listed = result["pass"]
        if not isinstance(listed, list) or any(not isinstance(item, str) for item in listed):
            problems.append(f"{key}: pass must be a list of names")
        else:
            invalid = sorted(set(listed) - PASS_NAMES)
            if invalid:
                problems.append(f"{key}: pass names not known: {', '.join(invalid)}")
            duplicates = sorted({name for name in listed if listed.count(name) > 1})
            if duplicates:
                problems.append(f"{key}: pass names repeated: {', '.join(duplicates)}")
            passes = set(listed) & PASS_NAMES
    elif status in {"passed", "failed"}:
        problems.append(f"{key}: a {status} result must list its pass")
    for field in ("reason", "note"):
        if field in result and not isinstance(result[field], str):
            problems.append(f"{key}: {field} must be a string")
    left_out: set[str] = set()
    if "notApplicable" in result:
        not_applicable = result["notApplicable"]
        if not isinstance(not_applicable, dict):
            problems.append(f"{key}: notApplicable must map a pass to its reason")
        else:
            invalid = sorted(set(not_applicable) - PASS_NAMES)
            if invalid:
                problems.append(f"{key}: notApplicable names not known: {', '.join(invalid)}")
            for name, reason in not_applicable.items():
                if name in PASS_NAMES and not isinstance(reason, str):
                    problems.append(f"{key}: notApplicable.{name} must be a string")
            left_out = set(not_applicable) & PASS_NAMES
    if "trace" in result:
        problems.extend(_trace_problems(key, result["trace"]))

    tags = expected["entry"]["tags"]
    wire_only = "wire-only" in tags
    in_process_only = "in-process" in tags or "local" in tags
    if wire_only and "in-process" in passes:
        problems.append(f"{key}: a wire-only scenario cannot report the in-process pass")
    if in_process_only and "socket" in passes:
        problems.append(f"{key}: an in-process or local scenario cannot report the socket pass")
    if not wire_only and not socket_pass and "socket" in passes:
        problems.append(f"{key}: the socket pass is reported in a cell without --socket-pass")
    if not wire_only and not socket_pass and "socket" in left_out:
        problems.append(f"{key}: the socket pass is not-applicable in a cell that did not run it")
    return problems


def _names_key(key: str, reason: str) -> bool:
    """Whether a reason opens with the expectation key it failed on, after a step prefix.

    `s1: attempts 3 != 2`, `s1: meta.replayed mismatch`, `s1: expected error X, got Y` and
    `method GET != DELETE` name their key; a crash such as `KeyError: 'credits'` or
    `s1: TypeError ...` doesn't, though it mentions the word.
    """
    prefix = r"^(?:[scp][0-9]+: |exchange x[0-9]+: )?(?:expected )?(?:(?:meta|error)\.)?"
    # A runner that reports str(exc) for a crash: `TypeError: ...`, `KeyError: ...`, `credits(...)`.
    crash = re.match(r"^(?:[scp][0-9]+: )?[A-Za-z_.]*(?:Error|Exception)\b", reason)
    if crash is not None:
        return False
    return re.search(prefix + re.escape(key) + r"(?![A-Za-z0-9(])", reason) is not None


def claimable_passes(
    expected: dict[str, Any], conditions: dict[str, dict[str, Any]], language: str
) -> set[str]:
    """Return the passes a result may leave out: those its `requires` conditions can affect.

    A condition counts only when contract/requires.json lists it and lets this language claim it;
    a negative control has none (CONTRACT.md, "Runners").
    """
    entry, case = expected["entry"], expected["case"]
    if "negative-control" in entry["tags"]:
        return set()
    out: set[str] = set()
    for item in (entry, case or {}):
        condition = conditions.get(item.get("requires", ""))
        if condition is not None and language in condition.get("languages", LANGUAGES):
            out |= set(condition["passes"])
    return out


def _not_applicable(
    key: str,
    result: dict[str, Any],
    expected: dict[str, Any],
    claimable: set[str],
    *,
    socket_pass: bool,
) -> list[str]:
    """Check a result that is wholly not-applicable: every pass it needs is one it may leave out."""
    entry, case = expected["entry"], expected["case"]
    if "negative-control" in entry["tags"]:
        return [f"{key}: a negative control is never not-applicable"]
    if "requires" not in entry and (case is None or "requires" not in case):
        return [f"{key}: not-applicable is only for a scenario or case with a runtime requirement"]
    if not result.get("reason"):
        return [f"{key}: not-applicable needs a reason"]
    kept = [
        name
        for name in required_passes(entry["tags"], socket_pass=socket_pass)
        if name not in claimable
    ]
    if kept:
        message = (
            f"{key}: not-applicable, but its `requires` can't affect the {' and '.join(kept)} "
            "pass: run that pass, and report the others under `notApplicable`"
        )
        return [message]
    return []


def _partly_applicable(key: str, result: dict[str, Any], claimable: set[str]) -> list[str]:
    """Check a result's `notApplicable`: passes its `requires` may leave out, each with a reason."""
    left_out = result.get("notApplicable", {})
    if not isinstance(left_out, dict):
        return [f"{key}: notApplicable must map a pass to its reason"]
    problems = []
    for name, reason in sorted(left_out.items()):
        if name not in claimable:
            problems.append(
                f"{key}: notApplicable leaves out the {name} pass, which no `requires` of it "
                "can affect for this language"
            )
        elif not reason:
            problems.append(f"{key}: notApplicable.{name} needs a reason")
        elif name in result.get("pass", []):
            problems.append(f"{key}: the {name} pass is both run and not-applicable")
    return problems


def _check_one(  # noqa: C901, PLR0911, PLR0912 - one return per outcome
    key: str,
    result: dict[str, Any],
    expected: dict[str, Any],
    skip_reasons: dict[str, str],
    sdk_version: str,
    *,
    socket_pass: bool,
    claimable: set[str],
) -> list[str]:
    shape = _shape_problems(key, result, expected, socket_pass=socket_pass)
    if shape:
        return shape
    entry = expected["entry"]
    negative = "negative-control" in entry["tags"]
    status = result.get("status")
    if status == "not-applicable":
        return _not_applicable(key, result, expected, claimable, socket_pass=socket_pass)
    if status == "skipped":
        if negative:
            return [f"{key}: a negative control can't be skipped"]
        if not skip_reasons.get(key):
            return [f"{key}: skipped but not in the skips file with a reason"]
        if is_release(sdk_version):
            return [f"{key}: skipped, and skips are forbidden from 1.0.0"]
        return []
    problems = _partly_applicable(key, result, claimable) if "notApplicable" in result else []
    if negative and "notApplicable" in result:
        problems = [f"{key}: a negative control runs every pass it needs; drop notApplicable"]
    if negative and status != "failed":
        problems.append(f"{key}: a negative control must be reported as failed, got {status}")
    elif negative and not result.get("reason"):
        problems.append(f"{key}: a failed negative control must give the reason it failed")
    elif negative and not _names_key(entry.get("negativeControlKey", ""), result["reason"]):
        problems.append(
            f"{key}: a failed negative control's reason must name `{entry['negativeControlKey']}`, "
            f"the expectation it gets wrong, not just fail: {result['reason']!r}"
        )
    elif not negative and status != "passed":
        problems.append(f"{key}: {status}: {result.get('reason', 'no reason given')}")
    left_out = result.get("notApplicable", {}) if not negative else {}
    missing = [
        name
        for name in required_passes(entry["tags"], socket_pass=socket_pass)
        if name not in result.get("pass", []) and name not in left_out
    ]
    if missing:
        problems.append(f"{key}: the result lacks the {' and '.join(missing)} pass")
    required = set(required_passes(entry["tags"], socket_pass=socket_pass))
    ran = set(result.get("pass", [])) & PASS_NAMES
    if status == "passed" and not (required & ran) and required <= set(left_out):
        problems.append(
            f"{key}: every pass it needs is not-applicable; report the result as not-applicable"
        )
    return problems


def check(
    manifest: dict[str, Any],
    results: dict[str, Any],
    skips: list[dict[str, Any]],
    language: str,
    sdk_version: str,
    *,
    contract: str,
    socket_pass: bool = False,
) -> list[str]:
    """Return every problem with a results file."""
    problems: list[str] = []
    identity = {"contract": contract, "sdk": language, "sdkVersion": sdk_version}
    for key, value in identity.items():
        if results.get(key) != value:
            problems.append(f"the results' {key} is {results.get(key)!r}, expected {value!r}")
    commit = results.get("contractCommit")
    if commit is not None and not (
        isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit)
    ):
        problems.append(f"the results' contractCommit {commit!r} isn't a 40-hex commit")
    reported: dict[str, Any] = results.get("results", {})
    expected = {**expected_results(manifest, language), **expected_vectors(manifest, language)}
    known = set(expected_results_all(manifest)) | set(expected_vectors(manifest))
    skip_reasons = {item["id"]: item.get("reason", "") for item in skips}
    conditions = {item["requires"]: item for item in manifest.get("conditions", [])}
    for key in sorted(set(reported) - known):
        problems.append(f"{key}: not in the manifest of the pinned contract")
    for key in sorted(set(reported) & known - set(expected)):
        problems.append(f"{key}: reported, but it isn't a scenario or case for {language}")
    for key, item in sorted(expected.items()):
        result = reported.get(key)
        if result is None:
            problems.append(f"{key}: not reported (a silent skip)")
            continue
        problems.extend(
            _check_one(
                key,
                result,
                item,
                skip_reasons,
                sdk_version,
                socket_pass=socket_pass,
                claimable=claimable_passes(item, conditions, language),
            )
        )
    for key in sorted(set(skip_reasons) - set(expected)):
        problems.append(f"skips file names {key}, which isn't a scenario or case for {language}")
    return problems


def expected_results_all(manifest: dict[str, Any]) -> list[str]:
    """Return every result key the manifest defines, for any language."""
    keys = set()
    for language in LANGUAGES:
        keys |= set(expected_results(manifest, language))
    return sorted(keys)


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--language", required=True, choices=LANGUAGES)
    parser.add_argument(
        "--skips", type=Path, help="the SDK's committed skips file (a JSON list of {id, reason})"
    )
    parser.add_argument("--sdk-version", required=True)
    parser.add_argument(
        "--contract", required=True, help="the contract tag the SDK pins, e.g. contract-v1.0.0"
    )
    parser.add_argument(
        "--socket-pass", action="store_true", help="this matrix cell ran the socket pass"
    )
    parser.add_argument("--manifest", type=Path, default=HERE / "scenarios" / "manifest.json")
    args = parser.parse_args(argv)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    results = json.loads(args.results.read_text(encoding="utf-8"))
    skips = json.loads(args.skips.read_text(encoding="utf-8")) if args.skips else []
    problems = check(
        manifest,
        results,
        skips,
        args.language,
        args.sdk_version,
        contract=args.contract,
        socket_pass=args.socket_pass,
    )
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    total = len(expected_results(manifest, args.language))
    print(f"{total} results expected for {args.language}: {len(problems)} problems")  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
