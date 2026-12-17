"""Render the side-by-side artefacts of the cross-SDK review as Markdown.

Usage:
    python3 tools/review_artefacts.py defaults --dump <lang>=<dump.json> [--results <lang>=<f>]
    python3 tools/review_artefacts.py errors --surface <lang>=<surface.json> [--results <lang>=<f>]
    python3 tools/review_artefacts.py traces --results <lang>=<results.json> [--skips <lang>=<f>]
        [--socket-pass] [--strict-traces]
    python3 tools/review_artefacts.py user-agents --headers <lang>=<headers.jsonl> [--suffix <s>]
    python3 tools/review_artefacts.py package-contents --listing <lang>=<files.txt>
Each takes `--output <file.md>` and exits 1 when its Problems section lists anything. The commands
that read results files also take `--contract <tag>`, the tag the SDKs must pin.

Every command is a view over the check that owns the rule: `defaults` reads contract/defaults.json,
`errors` takes its problems from `surface.differences`, and `traces` from `check_results.check`.
A results file holds verdicts, not traces: "passed" means the runner's trace was inside the
scenario's windows (requests, outcomes, `elapsed` min and max), and two passing SDKs can still
differ inside them.

The inputs are what each SDK produced: its surface, defaults dump and results files, the headers a
local server captured, and a listing of each built package. A results or surface file must say it
is the language it is labelled as, and the results files must name one contract tag. The other
inputs carry no language, so their labels are taken as given.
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

from tools.check_results import check as check_results
from tools.check_results import expected_results
from tools.common import (
    ROOT,
    TITLES,
    load_json,
    markdown_table,
    merge_case,
    parse_pairs,
    problems_section,
    server_error_retryable,
    write_output,
)
from tools.expand import USER_AGENT
from tools.surface import BASE_MEMBERS, Expected, differences, effective, load_actual

Report = tuple[str, list[str]]
Asserted = dict[str, dict[tuple[str, int | None], set[bool]]]
PerSdk = dict[tuple[str, int | None], set[bool]]

# Paths no package may ship: the conformance corpus and fixtures, the examples,
# the repo's llms.txt, a skips file, the mock server and the leftovers of a build.
PACKAGE_DENY = (
    re.compile(r"(^|/)llms\.txt$"),
    re.compile(r"(^|/)conformance(/|-skips\.json$)"),
    re.compile(r"(^|/)(scenarios|fixtures|mock|examples)/"),
)
CONTENT_TYPE = re.compile(r"^application/json(; ?charset=utf-8)?$", re.IGNORECASE)


def _json(value: object) -> str:
    return json.dumps(value, separators=(", ", ": "))


def _read(path: Path) -> Any:  # noqa: ANN401 - a JSON document
    """Read a JSON input, naming the file when it can't be read."""
    try:
        return load_json(path)
    except (OSError, json.JSONDecodeError) as error:
        msg = f"{path}: {error}"
        raise ValueError(msg) from error


def _manifest() -> dict[str, Any]:
    manifest: dict[str, Any] = load_json(ROOT / "scenarios" / "manifest.json")
    return manifest


def _load_results(
    paths: dict[str, Path], contract: str | None
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Read results files, and report any that isn't its label's language or the given contract."""
    docs = {language: _read(path) for language, path in paths.items()}
    problems = [
        f"{TITLES[language]}: {paths[language].name} is a results file of {doc.get('sdk')}"
        for language, doc in docs.items()
        if doc.get("sdk") != language
    ]
    pinned = {(doc.get("contract"), doc.get("contractCommit")) for doc in docs.values()}
    if len(pinned) > 1:
        problems.append(f"the results name different contracts: {sorted(map(str, pinned))}")
    if contract is not None:
        problems += [
            f"{TITLES[language]}: pins {doc.get('contract')}, expected {contract}"
            for language, doc in docs.items()
            if doc.get("contract") != contract
        ]
    return docs, problems


def _case_scenario(entry: dict[str, Any], case: str | None) -> dict[str, Any]:
    """Return a manifest entry's scenario merged with its case; the plain scenario if none."""
    scenario: dict[str, Any] = load_json(ROOT / entry["file"])
    cases = scenario.get("cases", {})
    return merge_case(scenario, cases[case]) if case in cases else scenario


def _entry(key: str, manifest: dict[str, Any]) -> dict[str, Any] | None:
    scenario_id = key.partition("#")[0]
    return next((item for item in manifest["scenarios"] if item["id"] == scenario_id), None)


def _window(key: str, manifest: dict[str, Any]) -> str:
    entry = _entry(key, manifest)
    if entry is None:
        return ""
    elapsed = _case_scenario(entry, key.partition("#")[2] or None).get("expect", {}).get("elapsed")
    return f"{elapsed['min']}-{elapsed['max']}" if elapsed else ""


def contract_defaults() -> list[tuple[str, object, str]]:
    """Return each default of contract/defaults.json as (name, value, unit), in the dump's order."""
    defaults = load_json(ROOT / "contract" / "defaults.json")
    rows = [
        (item["name"], item["default"], item["unit"])
        for item in defaults["options"]
        if item["default"] is not None
    ]
    rows += [(item["name"], item["value"], item["unit"]) for item in defaults["limits"]]
    rows.append(("iterateSearchesCount", defaults["iterateSearchesCount"], "count"))
    return rows


def _unit_check(results: dict[str, Path], contract: str | None) -> tuple[list[str], list[str]]:
    """Return the lines and problems of each SDK's verdict on `options/duration-wrong-unit`."""
    docs, problems = _load_results(results, contract)
    lines = ["", "## Native unit check (`options/duration-wrong-unit`)", ""]
    for language, doc in docs.items():
        found = {
            key: value
            for key, value in doc["results"].items()
            if key.startswith("options/duration-wrong-unit")
        }
        verdicts = ", ".join(f"{key} {value['status']}" for key, value in found.items())
        lines.append(f"- {TITLES[language]}: {verdicts or 'not reported'}")
        if not found:
            problems.append(f"{TITLES[language]}: options/duration-wrong-unit isn't reported")
        problems += [
            f"{TITLES[language]}: {key} is {value['status']}"
            for key, value in found.items()
            if value["status"] != "passed"
        ]
    return lines, problems


def render_defaults(
    dumps: dict[str, Path], results: dict[str, Path] | None = None, contract: str | None = None
) -> Report:
    """Render each SDK's defaults dump against contract/defaults.json, with units."""
    defaults = load_json(ROOT / "contract" / "defaults.json")
    expected = contract_defaults()
    actual = {language: _read(path) for language, path in dumps.items()}
    problems = [
        f"{TITLES[lang]}: `{name}` is {_json(actual[lang].get(name, 'MISSING'))}, "
        f"expected {_json(value)}"
        for lang in actual
        for name, value, _ in expected
        if actual[lang].get(name, object()) != value
    ]
    names = {name for name, _, _ in expected}
    problems += [
        f"{TITLES[lang]}: unlisted default `{name}`"
        for lang in actual
        for name in actual[lang]
        if name not in names
    ]
    rows = [
        [
            f"`{name}`",
            unit,
            _json(value),
            *[_json(actual[lang].get(name, "MISSING")) for lang in actual],
        ]
        for name, value, unit in expected
    ]
    unset = [item["name"] for item in defaults["options"] if item["default"] is None]
    lines = [
        "# Defaults",
        "",
        "Each SDK's dump (seconds for durations; its internal seam) against defaults.json.",
        "",
        *markdown_table(["Name", "Unit", "Contract", *[TITLES[lang] for lang in actual]], rows),
        "",
        f"Options with no default: {', '.join(f'`{name}`' for name in unset)}.",
        "",
        "## Server defaults (the API's, not the SDK's)",
        "",
        *markdown_table(
            ["Input", "Value"],
            [[f"`{item['input']}`", _json(item["value"])] for item in defaults["serverDefaults"]],
        ),
        "",
        "## Native duration types",
        "",
        *markdown_table(
            ["Language", "Public duration type (contract)"],
            [[TITLES[lang], defaults["durationUnits"][lang]] for lang in actual],
        ),
    ]
    if results:
        unit_lines, unit_problems = _unit_check(results, contract)
        lines += unit_lines
        problems += unit_problems
    return "\n".join([*lines, "", *problems_section(problems)]) + "\n", problems


def _search_known_steps(scenario: dict[str, Any]) -> set[str]:
    """Return the steps whose performSearch error is raised once the search ID is known."""
    calls = {
        call["id"]: call
        for step in scenario.get("steps", [])
        for call in [step, *step.get("parallel", [])]
    }
    known: set[str] = set()
    for step, outcome in scenario.get("expect", {}).get("steps", {}).items():
        if not isinstance(outcome, dict) or "error" not in outcome:
            continue
        if calls.get(step, {}).get("call") != "op.performSearch":
            continue
        exchanges = [e for e in scenario.get("exchanges", []) if e.get("step") == step]
        for exchange in exchanges[:-1]:
            request, reply = exchange["request"], exchange["reply"]
            if request["method"] != "POST" or not 200 <= (reply.get("status") or 0) < 300:  # noqa: PLR2004 - HTTP status codes
                continue
            if "fault" in reply or "delayHeaders" in reply:
                continue
            body = (reply.get("body") or {}).get("json")
            if isinstance(body, dict) and isinstance(body.get("id"), str):
                known.add(step)
                break
    return known


def _says_search_known(node: dict[str, Any], step: str | None, skip_steps: set[str]) -> bool:
    """Whether an error expectation is one performSearch raises once the search ID is known."""
    return step in skip_steps and node.get("class") not in {
        "SearchWaitTimeoutError",
        "SearchDeletedError",
        "NotFoundError",
    }


def _collect_retryable(
    node: Any,  # noqa: ANN401
    out: list[tuple[str, bool, int | None]],
    *,
    step: str | None = None,
    skip_steps: set[str] | None = None,
) -> None:
    """Collect (class, retryable, statusCode) from the error expectations of an `expect`.

    An error `performSearch` raises once the search ID is known is false whatever its class
    (CONTRACT.md, "Errors"), so it says nothing about the class's own `retryable`.
    """
    skip = skip_steps or set()
    if isinstance(node, dict):
        if (
            isinstance(node.get("class"), str)
            and isinstance(node.get("retryable"), bool)
            and not _says_search_known(node, step, skip)
        ):
            out.append((node["class"], node["retryable"], node.get("statusCode")))
        for key, child in node.items():
            if key == "steps" and isinstance(child, dict):
                for step_id, step_node in child.items():
                    _collect_retryable(step_node, out, step=step_id, skip_steps=skip)
            else:
                _collect_retryable(child, out, step=step, skip_steps=skip)
    elif isinstance(node, list):
        for child in node:
            _collect_retryable(child, out, step=step, skip_steps=skip)


def asserted_retryable(docs: dict[str, dict[str, Any]], manifest: dict[str, Any]) -> Asserted:
    """Return, per SDK, class and status, the `retryable` values its passing scenarios assert."""
    found: Asserted = {lang: {} for lang in docs}
    cache: dict[tuple[str, str | None], list[tuple[str, bool, int | None]]] = {}
    for language, doc in docs.items():
        for key, expected in expected_results(manifest, language).items():
            if key not in doc["results"] or doc["results"][key]["status"] != "passed":
                continue
            case = expected["case"]["name"] if expected["case"] else None
            cache_key = (expected["entry"]["file"], case)
            if cache_key not in cache:
                cache[cache_key] = []
                scenario = _case_scenario(expected["entry"], case)
                _collect_retryable(
                    scenario.get("expect", {}),
                    cache[cache_key],
                    skip_steps=_search_known_steps(scenario),
                )
            for name, value, status in cache[cache_key]:
                found[language].setdefault((name, status), set()).add(value)
    return found


def _contract_retryable(name: str, entry: dict[str, Any], status: int | None) -> bool | None:
    """Return the `retryable` errors.json gives a class, or None where it depends on the status."""
    if isinstance(entry["retryable"], bool):
        return entry["retryable"]
    return server_error_retryable(status) if name == "ApiError" and status is not None else None


def retryable_problems(language: str, asserted: PerSdk, classes: dict[str, Any]) -> list[str]:
    """Return the asserted `retryable` values that contradict errors.json."""
    problems = []
    for (name, status), seen in sorted(asserted.items(), key=str):
        want = _contract_retryable(name, classes[name], status) if name in classes else None
        if want is not None and seen != {want}:
            label = f"{name} with status {status}" if status is not None else name
            problems.append(
                f"{TITLES[language]}: scenarios assert retryable {sorted(seen)} for {label}, "
                f"errors.json says {want}"
            )
    return problems


class _Surface:
    """One SDK's exported surface beside what names.json expects of it."""

    def __init__(self, language: str, path: Path, names: dict[str, Any]) -> None:
        self.language = language
        self.expected = Expected(language, names)
        actual, parents = load_actual(path, language)
        self.have = effective(actual, parents)
        self.differences = differences(self.expected, actual, parents)
        self.all_expected = effective(self.expected.entries, self.expected.parents)

    def own_error_symbols(self, classes: dict[str, Any]) -> set[str]:
        """Return the symbols this language gives the error classes."""
        paths = (self.expected.path(f"error.{name}") for name in classes)
        return {path[-1] for path in paths if path}

    def problems(self, classes: dict[str, Any]) -> list[str]:
        """Return the names-check differences of this language's error classes and fields."""
        own = self.own_error_symbols(classes)
        return [
            f"{TITLES[self.language]}: {item.message}"
            for item in self.differences
            if (item.row or "").startswith(("error.", "errorField."))
            or (item.row is None and item.owner[:1] and item.owner[0] in own)
        ]


def _error_cell(
    name: str, surface: _Surface, asserted: dict[tuple[str, int | None], set[bool]]
) -> str:
    path = surface.expected.path(f"error.{name}")
    if path is None:
        return "no symbol"
    owner, symbol = path[:-1], path[-1]
    shown = [f"`{symbol}`" if (owner, symbol) in surface.have else f"MISSING `{symbol}`"]
    for holder in surface.expected.error_holders(name):
        holder_path = surface.expected.path(f"error.{holder}")
        fields = sorted(
            key[1]
            for key, item in surface.all_expected.items()
            if key[0] == holder_path and item["row"].startswith("errorField.")
        )
        marks = [
            field if (holder_path, field) in surface.have else f"MISSING {field}"
            for field in fields
        ]
        where = "" if holder_path == path else f" on `{holder_path[-1] if holder_path else holder}`"
        shown.append(f"fields{where}: " + (", ".join(marks) or "none"))
    seen = {value for (cls, _), values in asserted.items() if cls == name for value in values}
    if seen:
        shown.append("asserted retryable " + ", ".join(_json(value) for value in sorted(seen)))
    return "; ".join(shown)


def render_errors(
    surfaces: dict[str, Path],
    results: dict[str, Path] | None = None,
    contract: str | None = None,
) -> Report:
    """Render each SDK's error classes, parents and fields against errors.json."""
    errors = load_json(ROOT / "contract" / "errors.json")
    names = load_json(ROOT / "contract" / "names.json")
    classes = {entry["name"]: entry for entry in errors["classes"]}
    docs, problems = _load_results(results, contract) if results else ({}, [])
    asserted = asserted_retryable(docs, _manifest()) if docs else {}
    per_language = {lang: _Surface(lang, file, names) for lang, file in surfaces.items()}
    for language, surface in per_language.items():
        problems += surface.problems(classes)
        problems += retryable_problems(language, asserted.get(language, {}), classes)
    rows = [
        [
            f"`{name}`",
            f"`{entry['parent']}`" if entry["parent"] else "-",
            _json(entry["retryable"]),
            *[
                _error_cell(name, surface, asserted.get(language, {}))
                for language, surface in per_language.items()
            ],
        ]
        for name, entry in classes.items()
    ]
    base = "; ".join(
        f"{TITLES[lang]} {', '.join(sorted(BASE_MEMBERS[lang])) or 'none'}" for lang in per_language
    )
    lines = [
        "# Error table",
        "",
        (
            "Class, parent and `retryable` from `contract/errors.json`; each SDK's cell gives its "
            "exported symbol, the field symbols it exports (on the class that holds them) and, "
            "with `--results`, the `retryable` its passing scenarios assert. Members a "
            f"language's base error supplies aren't counted: {base}."
        ),
        "",
        *markdown_table(
            ["Class", "Parent", "Contract retryable", *[TITLES[lang] for lang in per_language]],
            rows,
        ),
    ]
    return "\n".join([*lines, "", *problems_section(problems)]) + "\n", problems


def _cell(result: dict[str, Any]) -> str:
    passes = "+".join(result.get("pass", []))
    text = f"{result['status']} ({passes})" if passes else result["status"]
    return f"{text}: {result['reason']}" if result.get("reason") else text


def _absent_cell(key: str, language: str, manifest: dict[str, Any]) -> str:
    """Say why a key is absent from an SDK's results: owed and missing, or not owed."""
    if key in expected_results(manifest, language):
        return "MISSING (not reported)"
    entry = _entry(key, manifest)
    if entry is None:
        return "not in the manifest"
    only = entry.get("onlyFor")
    for item in entry["cases"]:
        if item["name"] == key.partition("#")[2] and "onlyFor" in item:
            only = item["onlyFor"]
    return f"not owed (onlyFor {', '.join(only)})" if only else "not owed"


def render_traces(
    results: dict[str, Path],
    skips: dict[str, Path] | None = None,
    *,
    socket_pass: bool = False,
    strict_traces: bool = False,
    contract: str | None = None,
    manifest: dict[str, Any] | None = None,
) -> Report:
    """Render every scenario's verdict in each SDK beside the elapsed window it asserts."""
    manifest = manifest if manifest is not None else _manifest()
    docs, problems = _load_results(results, contract)
    for language, doc in docs.items():
        if doc.get("sdk") != language:
            continue
        skip_list = _read(skips[language]) if skips and language in skips else []
        problems += [
            f"{TITLES[language]}: {problem}"
            for problem in check_results(
                manifest,
                doc,
                skip_list,
                language,
                doc.get("sdkVersion", ""),
                contract=contract or str(doc.get("contract")),
                socket_pass=socket_pass,
            )
        ]
    owed = {language: expected_results(manifest, language) for language in docs}
    keys = sorted(
        {key for doc in docs.values() for key in doc["results"]}
        | {key for keys_owed in owed.values() for key in keys_owed}
    )
    rows = []
    for key in keys:
        rows.append(
            [
                f"`{key}`",
                _window(key, manifest),
                *[
                    _cell(doc["results"][key])
                    if key in doc["results"]
                    else _absent_cell(key, language, manifest)
                    for language, doc in docs.items()
                ],
            ]
        )
        verdicts = {
            (
                docs[lang]["results"][key]["status"],
                tuple(docs[lang]["results"][key].get("pass", [])),
            )
            for lang in docs
            if key in owed[lang] and key in docs[lang]["results"]
        }
        if len(verdicts) > 1:
            problems.append(
                f"{key}: the SDKs report different verdicts or passes: {sorted(verdicts)}"
            )
    runtimes = ", ".join(
        f"{TITLES[lang]} {doc.get('sdkVersion')} "
        f"({doc.get('contract')}, {doc.get('runtime', 'runtime not given')})"
        for lang, doc in docs.items()
    )
    lines = [
        "# Scenario verdicts",
        "",
        (
            "Each SDK's results file, checked by `check_results.check`. A pass means the runner's "
            "trace was inside the scenario's windows, not that two traces are equal; the trace "
            "comparison below does that for the results that carry a trace (CONTRACT.md, "
            '"Runners"). The window column is `expect.elapsed` (min-max seconds of virtual '
            "time) of the scenario or its case."
        ),
        "",
        f"SDKs: {runtimes}",
        "",
        *markdown_table(["Scenario", "Window (s)", *[TITLES[lang] for lang in docs]], rows),
        "",
        *_trace_section(docs, problems, strict=strict_traces),
    ]
    return "\n".join([*lines, "", *problems_section(problems)]) + "\n", problems


TRACE_TOLERANCE = 0.05


def trace_differences(traces: dict[str, dict[str, Any]]) -> list[str]:
    """Return how the other SDKs' traces of one scenario differ from the first one's."""
    (first_language, first), *others = traces.items()
    found = []
    for language, trace in others:
        label = f"{TITLES[language]} against {TITLES[first_language]}"
        if abs(trace["elapsed"] - first["elapsed"]) > TRACE_TOLERANCE:
            found.append(f"{label}: elapsed {trace['elapsed']} against {first['elapsed']}")
        mine = sorted(trace["requests"], key=lambda item: (item["at"], item["request"]))
        theirs = sorted(first["requests"], key=lambda item: (item["at"], item["request"]))
        if [item["request"] for item in mine] != [item["request"] for item in theirs]:
            found.append(
                f"{label}: requests {[i['request'] for i in mine]} against "
                f"{[i['request'] for i in theirs]}"
            )
        elif any(
            abs(a["at"] - b["at"]) > TRACE_TOLERANCE for a, b in zip(mine, theirs, strict=True)
        ):
            times = ([i["at"] for i in mine], [i["at"] for i in theirs])
            found.append(f"{label}: request times {times[0]} against {times[1]}")
        if trace["steps"] != first["steps"]:
            found.append(f"{label}: steps {_json(trace['steps'])} against {_json(first['steps'])}")
    return found


def _trace_section(
    docs: dict[str, dict[str, Any]], problems: list[str], *, strict: bool
) -> list[str]:
    """Render the trace comparison, and add its differences to the problems when strict."""
    keys = sorted(
        {key for doc in docs.values() for key, item in doc["results"].items() if "trace" in item}
    )
    counts = ", ".join(
        f"{TITLES[lang]} {sum('trace' in item for item in doc['results'].values())}"
        for lang, doc in docs.items()
    )
    lines = ["## Trace comparison", "", f"Results carrying a trace: {counts}.", ""]
    found: list[str] = []
    for key in keys:
        traces = {
            lang: doc["results"][key]["trace"]
            for lang, doc in docs.items()
            if "trace" in doc["results"].get(key, {})
        }
        if len(traces) > 1:
            found += [f"{key}: {difference}" for difference in trace_differences(traces)]
    compared = sum(
        1
        for key in keys
        if sum("trace" in doc["results"].get(key, {}) for doc in docs.values()) > 1
    )
    lines.append(f"Scenarios traced by two or more SDKs: {compared}.")
    lines.append("")
    lines += [f"- {item}" for item in found] or ["No differences."]
    if strict:
        problems += [f"trace: {item}" for item in found]
    return lines


def render_user_agents(captures: dict[str, Path], suffix: str | None = None) -> Report:
    """Render the requests a local server captured from each SDK, and check what CONTRACT fixes."""
    rows: list[list[str]] = []
    problems: list[str] = []
    form = re.compile(USER_AGENT["pattern"])
    for language, path in captures.items():
        for line in path.read_text(encoding="utf-8").splitlines():
            request = json.loads(line)
            headers = {name.lower(): value for name, value in request["headers"].items()}
            agent = headers.get("user-agent", "")
            label = f"{TITLES[language]} {request['method']}"
            rows.append(
                [
                    label,
                    f"`{agent}`",
                    f"`{headers.get('accept')}`",
                    f"`{headers.get('accept-encoding')}`",
                ]
            )
            match = form.match(agent)
            if not match or match.group(1) != language:
                problems.append(
                    f"{label}: User-Agent {agent!r} isn't also-asked-{language}/<v> (<runtime>/<v>)"
                )
            elif suffix is not None and not agent.endswith(f" {suffix}"):
                problems.append(f"{label}: User-Agent {agent!r} lacks the suffix {suffix!r}")
            if headers.get("accept") != "application/json":
                problems.append(f"{label}: Accept is {headers.get('accept')!r}")
            if request["method"] == "POST" and not CONTENT_TYPE.match(
                headers.get("content-type", "")
            ):
                problems.append(f"{label}: Content-Type is {headers.get('content-type')!r}")
            problems += [
                f"{label}: sends {name}"
                for name in ("x-request-id", "content-encoding")
                if name in headers
            ]
    lines = [
        "# User-Agent and request headers",
        "",
        "From a local server; `Accept-Encoding` is the HTTP stack's own (CONTRACT.md).",
        "",
        *markdown_table(["Request", "User-Agent", "Accept", "Accept-Encoding"], rows),
    ]
    return "\n".join([*lines, "", *problems_section(problems)]) + "\n", problems


def _top_level(name: str) -> str:
    """Return a package file's group: its first directory, or two for a build's output root."""
    parts = name.split("/")
    if parts[0] in {"sdist", "wheel"} and len(parts) > 2:  # noqa: PLR2004
        return "/".join(parts[:2])
    return parts[0]


def render_package_contents(listings: dict[str, Path]) -> Report:
    """Render what each package ships, and flag anything on the deny-list."""
    rows: list[list[str]] = []
    problems: list[str] = []
    for language, path in listings.items():
        files = [
            line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
        ]
        groups: dict[str, int] = {}
        for name in files:
            groups[_top_level(name)] = groups.get(_top_level(name), 0) + 1
        rows.append(
            [
                TITLES[language],
                str(len(files)),
                ", ".join(f"`{k}` ({v})" for k, v in sorted(groups.items())),
            ]
        )
        problems += [
            f"{TITLES[language]}: ships {name}"
            for name in files
            if any(rule.search(name) for rule in PACKAGE_DENY)
        ]
    lines = [
        "# Package contents",
        "",
        (
            "The first directory of each built package's files; the deny-list is the conformance "
            "corpus and fixtures, the examples, the mock server, `llms.txt` and a skips file "
            "."
        ),
        "",
        *markdown_table(["SDK", "Files", "Top level"], rows),
    ]
    return "\n".join([*lines, "", *problems_section(problems)]) + "\n", problems


COMMANDS = {
    "defaults": ("dump", "results"),
    "errors": ("surface", "results"),
    "traces": ("results", "skips"),
    "user-agents": ("headers", None),
    "package-contents": ("listing", None),
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for command, (required, optional) in COMMANDS.items():
        sub_parser = sub.add_parser(command)
        sub_parser.add_argument(
            f"--{required}", action="append", default=[], metavar="LANG=FILE", required=True
        )
        if optional:
            sub_parser.add_argument(
                f"--{optional}", action="append", default=[], metavar="LANG=FILE"
            )
        if "results" in (required, optional):
            sub_parser.add_argument("--contract", help="the contract tag the SDKs must pin")
        sub_parser.add_argument("--output", type=Path)
    sub.choices["traces"].add_argument("--socket-pass", action="store_true")
    sub.choices["traces"].add_argument("--strict-traces", action="store_true")
    sub.choices["user-agents"].add_argument("--suffix")
    return parser


def _render(args: argparse.Namespace) -> Report:
    required, optional = COMMANDS[args.command]
    main_input = parse_pairs(getattr(args, required))
    extra = (parse_pairs(getattr(args, optional)) or None) if optional else None
    renderers = {
        "defaults": lambda: render_defaults(main_input, extra, args.contract),
        "errors": lambda: render_errors(main_input, extra, args.contract),
        "traces": lambda: render_traces(
            main_input,
            extra,
            socket_pass=args.socket_pass,
            strict_traces=args.strict_traces,
            contract=args.contract,
        ),
        "user-agents": lambda: render_user_agents(main_input, args.suffix),
        "package-contents": lambda: render_package_contents(main_input),
    }
    return renderers[args.command]()


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        text, problems = _render(args)
    except ValueError as error:
        parser.error(str(error))
    write_output(text, args.output)
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
