"""Render the side-by-side artefacts of the cross-SDK review (plan section 6 step 6) as Markdown.

Usage:
    python3 tools/review_artefacts.py defaults --dump <lang>=<dump.json> [--results <lang>=<f>]
    python3 tools/review_artefacts.py errors --surface <lang>=<surface.json> [--results <lang>=<f>]
    python3 tools/review_artefacts.py traces --results <lang>=<results.json> [--skips <lang>=<f>]
        [--socket-pass]
    python3 tools/review_artefacts.py user-agents --headers <lang>=<headers.jsonl> [--suffix <s>]
    python3 tools/review_artefacts.py package-contents --listing <lang>=<files.txt>
Each takes `--output <file.md>` and exits 1 when its Problems section lists anything.

Every command is a view over the check that owns the rule: `defaults` reads contract/defaults.json,
`errors` takes its problems from `surface.compare`, and `traces` from `check_results.check`. The
contract's own tools do the checking; this file lines their answers up per SDK. A results file
holds verdicts, not traces: "passed" means the runner's trace was inside the scenario's windows
(requests, outcomes, `elapsed` min and max), and two passing SDKs can still differ inside them.

The inputs are what each SDK produced (its surface, defaults dump and results files, the headers a
local server captured, a listing of each built package); every input must say it is the language
it is labelled as, and the results files must name one contract tag. Standard library, plus the
repository's other tools.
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
    parse_pairs,
    problems_section,
    write_output,
)
from tools.references import merge_case
from tools.surface import BASE_MEMBERS, Expected, compare, effective, load_actual

Report = tuple[str, list[str]]

# Paths no package may ship (plan section 3): the conformance corpus, scenarios, fixtures,
# the repo's llms.txt, a skips file and the leftovers of a build.
PACKAGE_DENY = (
    re.compile(r"(^|/)llms\.txt$"),
    re.compile(r"(^|/)conformance(/|-skips\.json$)"),
    re.compile(r"(^|/)(scenarios|fixtures|mock)/"),
    re.compile(r"\.orig$"),
)


def _json(value: object) -> str:
    return json.dumps(value, separators=(", ", ": "))


def _manifest() -> dict[str, Any]:
    manifest: dict[str, Any] = load_json(ROOT / "scenarios" / "manifest.json")
    return manifest


def _load_results(
    paths: dict[str, Path], contract: str | None = None
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Read results files, and report any that isn't its label's language or contract tag."""
    docs: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    for language, path in paths.items():
        doc = load_json(path)
        docs[language] = doc
        if doc.get("sdk") != language:
            problems.append(
                f"{TITLES[language]}: {path.name} is a results file of {doc.get('sdk')}"
            )
    pinned = {(doc.get("contract"), doc.get("contractCommit")) for doc in docs.values()}
    if len(pinned) > 1:
        problems.append(f"the results name different contracts: {sorted(map(str, pinned))}")
    if contract is not None and any(doc.get("contract") != contract for doc in docs.values()):
        problems.append(f"a results file isn't for contract {contract}")
    return docs, problems


def _case_scenario(entry: dict[str, Any], case: str | None) -> dict[str, Any]:
    """Return a manifest entry's scenario, merged with its case."""
    scenario: dict[str, Any] = load_json(ROOT / entry["file"])
    return merge_case(scenario, scenario["cases"][case]) if case else scenario


def _window(key: str, manifest: dict[str, Any]) -> str:
    scenario_id, _, case = key.partition("#")
    entry = next((item for item in manifest["scenarios"] if item["id"] == scenario_id), None)
    if entry is None:
        return ""
    elapsed = _case_scenario(entry, case or None).get("expect", {}).get("elapsed")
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


def render_defaults(dumps: dict[str, Path], results: dict[str, Path] | None = None) -> Report:
    """Render each SDK's defaults dump against contract/defaults.json, with units."""
    contract = load_json(ROOT / "contract" / "defaults.json")
    expected = contract_defaults()
    actual = {language: load_json(path) for language, path in dumps.items()}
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
        [f"`{name}`", unit, _json(value)]
        + [_json(actual[lang].get(name, "MISSING")) for lang in actual]
        for name, value, unit in expected
    ]
    unset = [item["name"] for item in contract["options"] if item["default"] is None]
    lines = [
        "# Defaults",
        "",
        "Each SDK's dump (seconds for durations; its internal seam) against defaults.json.",
        "",
        *markdown_table(["Name", "Unit", "Contract", *[TITLES[lang] for lang in actual]], rows),
        "",
        f"Options with no default: {', '.join(f'`{name}`' for name in unset)}.",
        "",
        "## Native duration types",
        "",
        *markdown_table(
            ["Language", "Public duration type (contract)"],
            [[TITLES[lang], contract["durationUnits"][lang]] for lang in actual],
        ),
    ]
    if results:
        docs, wrong = _load_results(results)
        problems += wrong
        lines += ["", "## Native unit check (`options/duration-wrong-unit`)", ""]
        for lang, doc in docs.items():
            found = {
                k: v
                for k, v in doc["results"].items()
                if k.startswith("options/duration-wrong-unit")
            }
            lines.append(
                f"- {TITLES[lang]}: "
                + (", ".join(f"{k} {v['status']}" for k, v in found.items()) or "not reported")
            )
            problems += [
                f"{TITLES[lang]}: {k} is {v['status']}"
                for k, v in found.items()
                if v["status"] != "passed"
            ]
    return "\n".join([*lines, "", *problems_section(problems)]) + "\n", problems


def _collect_retryable(node: Any, out: list[tuple[str, bool, int | None]]) -> None:  # noqa: ANN401
    """Collect (class, retryable, statusCode) from the error expectations of an `expect`."""
    if isinstance(node, dict):
        if isinstance(node.get("class"), str) and isinstance(node.get("retryable"), bool):
            out.append((node["class"], node["retryable"], node.get("statusCode")))
        for child in node.values():
            _collect_retryable(child, out)
    elif isinstance(node, list):
        for child in node:
            _collect_retryable(child, out)


def _asserted_retryable(
    docs: dict[str, dict[str, Any]], manifest: dict[str, Any]
) -> dict[str, dict[str, set[bool]]]:
    """Return, per SDK and class, the `retryable` values its passing scenarios assert."""
    found: dict[str, dict[str, set[bool]]] = {lang: {} for lang in docs}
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
                _collect_retryable(scenario.get("expect", {}), cache[cache_key])
            for name, value, status in cache[cache_key]:
                label = f"{name} (status {status})" if name == "ApiError" else name
                found[language].setdefault(label, set()).add(value)
    return found


def _contract_retryable(name: str, entry: dict[str, Any], status: int | None) -> bool | None:
    if isinstance(entry["retryable"], bool):
        return entry["retryable"]
    if name == "ApiError" and status is not None:
        return 500 <= status < 600 and status not in {525, 526}  # noqa: PLR2004
    return None


class _Surface:
    """One SDK's exported surface beside what names.json expects of it."""

    def __init__(self, language: str, path: Path, names: dict[str, Any]) -> None:
        self.expected = Expected(language, names)
        actual, parents = load_actual(path, language)
        self.have = effective(actual, parents)
        self.problems = compare(self.expected, actual, parents)
        self.all_expected = effective(self.expected.entries, self.expected.parents)


def _error_problems(
    language: str, surface: _Surface, symbols: set[str], asserted: dict[str, set[bool]]
) -> list[str]:
    """Return the names-check problems of the error classes, and contradicted `retryable`s."""
    problems = [
        f"{TITLES[language]}: {problem}"
        for problem in surface.problems
        if "(error." in problem
        or "(errorField." in problem
        or any(re.search(rf"\b{re.escape(symbol)}\b", problem) for symbol in symbols)
    ]
    errors = load_json(ROOT / "contract" / "errors.json")
    classes = {entry["name"]: entry for entry in errors["classes"]}
    for label, seen in asserted.items():
        name, _, rest = label.partition(" (status ")
        status = int(rest.rstrip(")")) if rest else None
        want = _contract_retryable(name, classes[name], status) if name in classes else None
        if want is not None and seen != {want}:
            problems.append(
                f"{TITLES[language]}: scenarios assert retryable {sorted(seen)} for {label}, "
                f"errors.json says {want}"
            )
    return problems


def _error_cell(name: str, surface: _Surface, asserted: dict[str, set[bool]]) -> str:
    path = surface.expected.path(f"error.{name}")
    if path is None:
        return "no symbol"
    owner, symbol = path[:-1], path[-1]
    fields = sorted(
        key[1]
        for key, item in surface.all_expected.items()
        if key[0] == path and item["row"].startswith("errorField.")
    )
    marks = [field if (path, field) in surface.have else f"MISSING {field}" for field in fields]
    shown = [
        f"`{symbol}`" if (owner, symbol) in surface.have else f"MISSING `{symbol}`",
        "fields: " + (", ".join(marks) or "none"),
    ]
    seen = asserted.get(name) or asserted.get(f"{name} (status 500)")
    if seen:
        shown.append("asserted retryable " + ", ".join(_json(value) for value in sorted(seen)))
    return "; ".join(shown)


def render_errors(surfaces: dict[str, Path], results: dict[str, Path] | None = None) -> Report:
    """Render each SDK's error classes, parents and fields against errors.json."""
    errors = load_json(ROOT / "contract" / "errors.json")
    names = load_json(ROOT / "contract" / "names.json")
    classes = {entry["name"]: entry for entry in errors["classes"]}
    docs, problems = _load_results(results) if results else ({}, [])
    asserted = _asserted_retryable(docs, _manifest()) if docs else {}
    per_language = {lang: _Surface(lang, file, names) for lang, file in surfaces.items()}
    symbols = {
        path[-1]
        for surface in per_language.values()
        for name in classes
        for path in [surface.expected.path(f"error.{name}")]
        if path
    }
    for language, surface in per_language.items():
        problems += _error_problems(language, surface, symbols, asserted.get(language, {}))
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
            "exported symbol, the field symbols it exports and, with `--results`, the "
            "`retryable` its passing scenarios assert. Members a language's base error supplies "
            f"aren't counted: {base}."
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


def _not_owed(key: str, manifest: dict[str, Any]) -> str:
    scenario_id, _, case = key.partition("#")
    entry = next((item for item in manifest["scenarios"] if item["id"] == scenario_id), None)
    if entry is None:
        return "not in the manifest"
    only = entry.get("onlyFor")
    for item in entry["cases"]:
        if item["name"] == case and "onlyFor" in item:
            only = item["onlyFor"]
    return f"not owed (onlyFor {', '.join(only)})" if only else "not owed"


def render_traces(
    results: dict[str, Path],
    skips: dict[str, Path] | None = None,
    *,
    socket_pass: bool = False,
    manifest: dict[str, Any] | None = None,
) -> Report:
    """Render every scenario's verdict in each SDK beside the elapsed window it asserts."""
    manifest = manifest if manifest is not None else _manifest()
    docs, problems = _load_results(results)
    for language, doc in docs.items():
        skip_list = load_json((skips or {})[language]) if language in (skips or {}) else []
        problems += [
            f"{TITLES[language]}: {problem}"
            for problem in check_results(
                manifest,
                doc,
                skip_list,
                language,
                doc.get("sdkVersion", ""),
                contract=str(doc.get("contract")),
                socket_pass=socket_pass,
            )
        ]
    keys = sorted(
        {key for doc in docs.values() for key in doc["results"]}
        | {key for language in docs for key in expected_results(manifest, language)}
    )
    rows = []
    for key in keys:
        cells = [
            _cell(doc["results"][key]) if key in doc["results"] else _not_owed(key, manifest)
            for lang, doc in docs.items()
        ]
        rows.append([f"`{key}`", _window(key, manifest), *cells])
        owed = [
            lang
            for lang in docs
            if key in expected_results(manifest, lang) and key in docs[lang]["results"]
        ]
        seen = {
            (
                docs[lang]["results"][key]["status"],
                tuple(docs[lang]["results"][key].get("pass", [])),
            )
            for lang in owed
        }
        if len(seen) > 1:
            problems.append(
                f"{key}: the SDKs report different verdicts or passes: {sorted(map(str, seen))}"
            )
    lines = [
        "# Scenario verdicts",
        "",
        (
            "Each SDK's results file, checked by `check_results.check`. A runner compares its "
            "normalised trace with the scenario and writes the verdict, so a pass means the "
            "trace was inside the scenario's windows, not that two traces are equal. The window "
            "column is `expect.elapsed` (min-max seconds of virtual time) of the scenario or "
            "its case."
        ),
        "",
        "SDKs: "
        + ", ".join(
            f"{TITLES[lang]} {doc.get('sdkVersion')} "
            f"({doc.get('contract')}, {doc.get('runtime', 'runtime not given')})"
            for lang, doc in docs.items()
        ),
        "",
        *markdown_table(["Scenario", "Window (s)", *[TITLES[lang] for lang in docs]], rows),
    ]
    return "\n".join([*lines, "", *problems_section(problems)]) + "\n", problems


def render_user_agents(captures: dict[str, Path], suffix: str | None = None) -> Report:
    """Render the requests a local server captured from each SDK, and check what CONTRACT fixes."""
    rows: list[list[str]] = []
    problems: list[str] = []
    for language, path in captures.items():
        pattern = re.compile(
            rf"^also-asked-{language}/\S+ \(\S+/\S+\)"
            + (rf" {re.escape(suffix)}" if suffix else "")
            + "$"
        )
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
            if not pattern.match(agent):
                problems.append(f"{label}: User-Agent {agent!r} doesn't match {pattern.pattern}")
            if headers.get("accept") != "application/json":
                problems.append(f"{label}: Accept is {headers.get('accept')!r}")
            if request["method"] == "POST" and headers.get("content-type") != "application/json":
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
            groups[name.split("/", 1)[0]] = groups.get(name.split("/", 1)[0], 0) + 1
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
            "Top-level entries of each built package; the deny-list is the conformance corpus, "
            "scenarios, fixtures, the mock server, `llms.txt`, a skips file and build leftovers."
        ),
        "",
        *markdown_table(["SDK", "Files", "Top level"], rows),
    ]
    return "\n".join([*lines, "", *problems_section(problems)]) + "\n", problems


COMMANDS = {
    "defaults": ("dump", ("results",)),
    "errors": ("surface", ("results",)),
    "traces": ("results", ("skips",)),
    "user-agents": ("headers", ()),
    "package-contents": ("listing", ()),
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for command, (required, optional) in COMMANDS.items():
        sub_parser = sub.add_parser(command)
        sub_parser.add_argument(
            f"--{required}", action="append", default=[], metavar="LANG=FILE", required=True
        )
        for option in optional:
            sub_parser.add_argument(f"--{option}", action="append", default=[], metavar="LANG=FILE")
        sub_parser.add_argument("--output", type=Path)
    sub.choices["traces"].add_argument("--socket-pass", action="store_true")
    sub.choices["user-agents"].add_argument("--suffix")
    return parser


def _render(args: argparse.Namespace) -> Report:
    required, optional = COMMANDS[args.command]
    main_input = parse_pairs(getattr(args, required))
    extra = parse_pairs(getattr(args, optional[0])) if optional else {}
    if args.command == "defaults":
        return render_defaults(main_input, extra or None)
    if args.command == "errors":
        return render_errors(main_input, extra or None)
    if args.command == "traces":
        return render_traces(main_input, extra or None, socket_pass=args.socket_pass)
    if args.command == "user-agents":
        return render_user_agents(main_input, args.suffix)
    return render_package_contents(main_input)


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
