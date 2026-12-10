"""Render the side-by-side artefacts of the cross-SDK review (plan section 6 step 6) as Markdown.

Usage:
    python3 tools/review_artefacts.py defaults --dump <lang>=<defaults.json> ... [--output <md>]
    python3 tools/review_artefacts.py errors --surface <lang>=<surface.json> ... [--output <md>]
    python3 tools/review_artefacts.py traces --results <lang>=<results.json> ... [--output <md>]

`defaults` compares each SDK's defaults dump (the seconds-based dump of the internal seam the
`requests/defaults-dump` scenario reads) with contract/defaults.json, and prints each SDK's native
unit. `errors` compares each SDK's exported error classes, parents and fields with
contract/errors.json, and the `retryable` the passing scenarios assert for each class. `traces`
lines up every scenario's outcome in each SDK's results file beside the elapsed virtual time the
scenario asserts, and says why a scenario is absent from an SDK. Standard library only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.check_results import expected_results
from tools.common import ROOT, load_json
from tools.surface import TITLES, Expected, effective, load_actual


def _pairs(values: list[str]) -> dict[str, Path]:
    pairs = {}
    for value in values:
        language, _, path = value.partition("=")
        if not path:
            msg = f"expected <lang>=<file>, got {value!r}"
            raise ValueError(msg)
        pairs[language] = Path(path)
    return pairs


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines.extend("| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |" for row in rows)
    return lines


def expected_defaults() -> dict[str, Any]:
    """Return the defaults the `requests/defaults-dump` scenario expects, in seconds."""
    scenario = load_json(ROOT / "scenarios" / "src" / "requests" / "defaults-dump.json")
    value: dict[str, Any] = scenario["expect"]["construct"]["value"]["defaults"]
    return value


def render_defaults(dumps: dict[str, Path]) -> str:
    """Render each SDK's defaults dump against the contract's, with the native unit of durations."""
    defaults = load_json(ROOT / "contract" / "defaults.json")
    expected = expected_defaults()
    actual = {language: load_json(path) for language, path in dumps.items()}
    languages = list(actual)
    lines = [
        "# Defaults",
        "",
        (
            "Values are the dump each SDK's internal seam reports, in seconds for durations "
            "(`requests/defaults-dump`); the first column is `contract/defaults.json`."
        ),
        "",
        *_table(
            ["Name", "Contract", *[TITLES[lang] for lang in languages]],
            [
                [
                    f"`{name}`",
                    f"`{value}`",
                    *[
                        f"`{actual[lang].get(name, 'MISSING')}`"
                        + ("" if actual[lang].get(name, object()) == value else " **DIFFERS**")
                        for lang in languages
                    ],
                ]
                for name, value in expected.items()
            ],
        ),
        "",
        "## Native units of durations",
        "",
        *_table(
            ["Language", "Unit"],
            [[TITLES[lang], defaults["durationUnits"][lang]] for lang in languages],
        ),
        "",
        "## Problems",
        "",
    ]
    problems = [
        f"- {TITLES[lang]}: `{name}` is `{actual[lang].get(name, 'MISSING')}`, expected `{value}`"
        for lang in languages
        for name, value in expected.items()
        if actual[lang].get(name, object()) != value
    ]
    problems += [
        f"- {TITLES[lang]}: unlisted default `{name}`"
        for lang in languages
        for name in actual[lang]
        if name not in expected
    ]
    lines.extend(problems or ["none"])
    return "\n".join(lines) + "\n"


def _asserted_retryable() -> dict[str, set[bool]]:
    found: dict[str, set[bool]] = {}

    def walk(node: Any) -> None:  # noqa: ANN401 - a JSON value
        if isinstance(node, dict):
            if isinstance(node.get("class"), str) and isinstance(node.get("retryable"), bool):
                found.setdefault(node["class"], set()).add(node["retryable"])
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    for path in sorted((ROOT / "scenarios" / "expanded").rglob("*.json")):
        if "controls" not in path.parts:
            walk(load_json(path))
    return found


def render_errors(surfaces: dict[str, Path]) -> str:
    """Render each SDK's error classes, parents and fields against errors.json."""
    errors = load_json(ROOT / "contract" / "errors.json")
    asserted = _asserted_retryable()
    names = load_json(ROOT / "contract" / "names.json")
    rows: list[list[str]] = []
    problems: list[str] = []
    per_language = {}
    for language, path in surfaces.items():
        expected = Expected(language, names)
        actual, parents = load_actual(path, language)
        per_language[language] = (expected, effective(actual, parents), parents)
    for entry in errors["classes"]:
        name = entry["name"]
        evidence = asserted.get(name)
        row = [
            f"`{name}`",
            f"`{entry['parent']}`" if entry["parent"] else "-",
            str(entry["retryable"]),
            ", ".join(str(v).lower() for v in sorted(evidence)) if evidence else "not asserted",
        ]
        for language, (expected, have, parents) in per_language.items():
            path_ = expected.path(f"error.{name}")
            if path_ is None:
                row.append("no symbol")
                continue
            symbol = path_[0]
            want_parent = expected.parents.get(symbol)
            cell = [f"`{symbol}`"]
            if want_parent is not None:
                got = parents.get(symbol)
                cell.append(f"extends `{got}`")
                if got != want_parent:
                    problems.append(
                        f"{TITLES[language]}: {symbol} extends {got}, expected {want_parent}"
                    )
            fields = {
                key[1]: entry_
                for key, entry_ in effective(expected.entries, expected.parents).items()
                if key[0] == (symbol,) and entry_["row"].startswith("errorField.")
            }
            missing = [field for field in fields if ((symbol,), field) not in have]
            cell.append(f"{len(fields) - len(missing)}/{len(fields)} fields")
            if missing:
                problems.append(f"{TITLES[language]}: {symbol} lacks {', '.join(missing)}")
            row.append("; ".join(cell))
        rows.append(row)
    lines = [
        "# Error table",
        "",
        (
            "Class, parent and `retryable` come from `contract/errors.json`; the `retryable` the "
            "passing scenarios assert is beside it. An SDK cell gives its symbol, its parent and "
            "how many of the class's fields (own and inherited) it exports under the names-table "
            "symbols."
        ),
        "",
        *_table(
            ["Class", "Parent", "Contract retryable", "Asserted by scenarios"]
            + [TITLES[lang] for lang in per_language],
            rows,
        ),
        "",
        "## Problems",
        "",
        *(f"- {problem}" for problem in problems),
    ]
    if not problems:
        lines.append("none")
    return "\n".join(lines) + "\n"


def asserted_elapsed(scenario_id: str) -> str:
    """Return the elapsed virtual times a scenario asserts, in seconds."""
    path = ROOT / "scenarios" / "expanded" / f"{scenario_id}.json"
    if not path.exists():
        return ""
    values: list[str] = []

    def walk(node: Any) -> None:  # noqa: ANN401 - a JSON value
        if isinstance(node, dict):
            for key, child in node.items():
                if key == "elapsed" and isinstance(child, dict) and "min" in child:
                    values.append(f"{child['min']}-{child['max']}")
                elif key == "elapsed" and isinstance(child, int | float):
                    values.append(str(child))
                else:
                    walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(load_json(path))
    return ", ".join(dict.fromkeys(values))


def render_traces(results: dict[str, Path]) -> str:
    """Render every scenario's outcome in each SDK beside its asserted elapsed virtual time."""
    manifest = load_json(ROOT / "scenarios" / "manifest.json")
    loaded = {language: load_json(path) for language, path in results.items()}
    owed = {language: expected_results(manifest, language) for language in loaded}
    keys = sorted(
        {key for doc in loaded.values() for key in doc["results"]}
        | {key for keys_owed in owed.values() for key in keys_owed}
    )
    rows = []
    problems = []
    for key in keys:
        cells = []
        for language, doc in loaded.items():
            result = doc["results"].get(key)
            if result is None:
                reason = "n/a (manifest `onlyFor`)" if key not in owed[language] else "MISSING"
                cells.append(reason)
                if key in owed[language]:
                    problems.append(f"{TITLES[language]}: {key} owed but not reported")
            else:
                passes = "+".join(result.get("pass", []))
                cells.append(f"{result['status']} ({passes})" if passes else result["status"])
        rows.append([f"`{key}`", asserted_elapsed(key.split("#", maxsplit=1)[0]), *cells])
    lines = [
        "# Scenario traces",
        "",
        (
            "Each SDK's runner compares its normalised trace (requests, outcomes, elapsed virtual "
            "time) with the shared scenario's expectation and writes only the verdict to its "
            "results file, so the same verdict is the same trace. The elapsed column is what the "
            "scenario asserts, in seconds."
        ),
        "",
        "SDKs: "
        + ", ".join(
            f"{TITLES[lang]} {doc['sdkVersion']} ({doc['contract']}, {doc['runtime']})"
            for lang, doc in loaded.items()
        ),
        "",
        *_table(["Scenario", "Elapsed", *[TITLES[lang] for lang in loaded]], rows),
        "",
        "## Problems",
        "",
        *(f"- {problem}" for problem in problems),
    ]
    if not problems:
        lines.append("none")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for command, option in (
        ("defaults", "--dump"),
        ("errors", "--surface"),
        ("traces", "--results"),
    ):
        sub_parser = sub.add_parser(command)
        sub_parser.add_argument(option, action="append", default=[], metavar="LANG=FILE")
        sub_parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "defaults":
        text = render_defaults(_pairs(args.dump))
    elif args.command == "errors":
        text = render_errors(_pairs(args.surface))
    else:
        text = render_traces(_pairs(args.results))
    if args.output:
        args.output.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
