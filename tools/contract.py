"""Generate the tables in CONTRACT.md from the contract JSON and fail when they differ.

Usage:
    python tools/contract.py write
    python tools/contract.py check
    python tools/contract.py check-tag contract-vX.Y.Z

`check-tag`, which the contract-tag workflow runs on every pushed `contract-v*` tag, fails unless
the checked-out commit is that release: CHANGELOG.md's newest release section and CONTRACT.md's
`Contract version:` line both name the tag (CONTRACT.md, "Versions").

The JSON files under contract/ and spec/models.json are the source of truth. Each generated table
sits between `<!-- BEGIN generated: <name> -->` and `<!-- END generated: <name> -->` in CONTRACT.md.
"""

from __future__ import annotations

import argparse
import itertools
import re
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.common import ROOT, CheckError, load_json

CONTRACT = ROOT / "CONTRACT.md"
LANGUAGE_TITLES = {
    "php": "PHP",
    "typescript": "TypeScript",
    "dotnet": ".NET",
    "python": "Python",
    "rust": "Rust",
    "go": "Go",
}
NAME_GROUPS = (
    (
        "Client and construction",
        ("type.AlsoAskedClient", "type.AsyncAlsoAskedClient", "ctor.", "prop.", "method."),
    ),
    (
        "Client options",
        (
            "option.environment",
            "option.baseUrl",
            "option.request",
            "option.max",
            "option.fetch",
            "option.http",
            "option.logger",
            "option.user",
        ),
    ),
    (
        "Operations and helpers",
        (
            "op.",
            "helper.waitForSearch",
            "helper.iterateSearches",
            "helper.newIdempotencyKey",
            "helper.resend",
        ),
    ),
    (
        "Search inputs and call options",
        (
            "input.",
            "arg.",
            "call.",
            "type.SearchOptions",
            "type.PerformSearchRequest",
            "type.StartSearchRequest",
            "type.WaitForSearchRequest",
        ),
    ),
    (
        "Webhooks and testing",
        (
            "helper.verifyWebhook",
            "helper.signWebhook",
            "helper.sampleWebhookBody",
            "type.WebhookSigner",
            "option.maxBodyBytes",
            "type.Webhooks",
            "type.WebhookRequest",
            "module.",
        ),
    ),
    ("Models", ("model.",)),
    ("Model fields", ("field.",)),
    (
        "Model helpers",
        ("helper.Search.", "helper.SearchSummary.", "helper.Query.", "helper.Result."),
    ),
    ("Enums and constants", ("enum.", "const.", "valueObject.", "valueObjectMember.")),
    ("Errors", ("error.", "type.ErrorKind", "type.SearchInputs", "searchInputs.")),
    ("Error fields", ("errorField.",)),
    ("Other members", ("member.",)),
    (
        "Per-language allow-list",
        ("type.", "helper.isAlsoAskedError", "feature."),
    ),
)
MARKER = re.compile(
    r"<!-- BEGIN generated: (?P<name>[a-z-]+) -->\n.*?<!-- END generated: (?P=name) -->", re.DOTALL
)


def cell(value: object) -> str:
    """Render a value as one Markdown table cell."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "`true`" if value else "`false`"
    if isinstance(value, list):
        return ", ".join(cell(item) for item in value) if value else "[]"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _code_value(value: object) -> str:
    """Render a JSON value as inline code: true, false, numbers and strings alike."""
    return cell(value) if isinstance(value, bool) else f"`{cell(value)}`"


def flag(value: object) -> str:
    """Render a yes-or-no property of a field (the decoding table's columns)."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return cell(value)


def table(headers: list[str], rows: list[list[str]]) -> str:
    """Render a Markdown table."""
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def _group_of(row_id: str) -> str:
    for title, prefixes in NAME_GROUPS:
        if row_id.startswith(prefixes):
            return title
    msg = f"names.json row {row_id} fits no group in tools/contract.py"
    raise CheckError(msg)


def name_cell(row: dict[str, Any], lang: str) -> str:
    """Render one names.json cell: the symbol, then its kind and owner where they differ."""
    entry = row["cells"].get(lang)
    if entry is None:
        return ""
    if "symbol" not in entry:
        text = cell(entry["note"])
    else:
        parts = [f"`{entry['symbol']}`"]
        if "kind" in entry:
            parts.append(f"({cell(entry['kind'])})")
        if "owner" in entry:
            parts.append(f"on `{entry['owner']}`" if entry["owner"] else "top level")
        if "overloads" in entry:
            parts.append(f"overloads `{entry['overloads']}`")
        if "alsoOwners" in entry:
            parts.append("also on " + ", ".join(f"`{o}`" for o in entry["alsoOwners"]))
        text = " ".join(parts) + (f"; {cell(entry['note'])}" if "note" in entry else "")
    return text + (" (p)" if lang in row.get("proposed", []) else "")


def render_names(names: dict[str, Any]) -> str:
    """Render the names tables, one per group, then signatures, carriers, clashes and notes."""
    languages: list[str] = names["languages"]
    headers = ["ID", "Kind", "Owner", *(LANGUAGE_TITLES[lang] for lang in languages)]
    grouped: dict[str, list[list[str]]] = {title: [] for title, _ in NAME_GROUPS}
    for row in names["rows"]:
        owner = row.get("owner")
        owners = [owner, *row.get("alsoOwners", [])] if owner else []
        cells = [f"`{row['id']}`", cell(row["kind"]), ", ".join(f"`{o}`" for o in owners)]
        cells.extend(name_cell(row, lang) for lang in languages)
        grouped[_group_of(row["id"])].append(cells)
    parts = [
        (
            "`(p)` marks a cell that is a recommendation awaiting the owner's review. "
            "An empty cell means the member doesn't exist in that language. A symbol is a member "
            "name when the row or cell has an owner, otherwise the fully qualified name; a kind or "
            "owner after the symbol overrides the row's for that language."
        ),
    ]
    for title, _ in NAME_GROUPS:
        if grouped[title]:
            parts.append(f"#### {title}\n\n" + table(headers, grouped[title]))
    signatures = [
        [f"`{row['id']}`", LANGUAGE_TITLES[lang], f"`{cell(entry['signature'])}`"]
        for row in names["rows"]
        for lang, entry in row["cells"].items()
        if "signature" in entry
    ]
    parts.append("#### Signatures\n\n" + table(["ID", "Language", "Signature"], signatures))
    carrier_keys = list(names["carriers"][languages[0]])
    carrier_rows = [
        [cell(key), *(cell(names["carriers"][lang][key]) for lang in languages)]
        for key in carrier_keys
    ]
    parts.append(
        "#### Constructors and option carriers\n\n"
        + table(["Form", *(LANGUAGE_TITLES[lang] for lang in languages)], carrier_rows)
    )
    clash_rows = [
        [f"`{row['id']}`", LANGUAGE_TITLES[lang], cell(others)]
        for row in names["rows"]
        for lang, others in row.get("alsoDefinedBy", {}).items()
    ]
    parts.append(
        "#### Also defined by\n\n" + table(["ID", "Language", "Also defined by"], clash_rows)
    )
    notes = [[f"`{row['id']}`", cell(row["note"])] for row in names["rows"] if row.get("note")]
    parts.append("#### Notes on rows\n\n" + table(["ID", "Note"], notes))
    return "\n\n".join(parts)


def render_errors(errors: dict[str, Any]) -> str:
    """Render the error classes, types, fields, untyped messages and templates."""
    classes = [
        [
            f"`{entry['name']}`",
            f"`{entry['parent']}`" if entry["parent"] else "",
            cell(entry["chosenWhen"]),
            cell(entry["retryable"]),
            cell(entry.get("fields", [])) if entry.get("fields") else "as its parent",
        ]
        for entry in errors["classes"]
    ]
    types = [[f"`{key}`", f"`{value}`"] for key, value in errors["types"].items()]
    types.extend(
        [f"any {status}, whatever its type", f"`{value}`"]
        for status, value in errors["classification"]["statusClasses"].items()
        if not status.startswith("$")
    )
    types.extend(
        [f"`{key}`", f"(not returned) {cell(reason)}"] for key, reason in errors["unmapped"].items()
    )
    fields = [
        [f"`{entry['name']}`", cell(entry["type"]), cell(entry["on"]), cell(entry["meaning"])]
        for entry in errors["fields"]
    ]
    untyped = [
        [
            cell(entry["shape"]),
            cell(entry["match"]),
            f"`{cell(entry['message'])}`"
            + (" (p)" if entry.get("proposed") else "")
            + (f" {cell(entry['note'])}" if entry.get("note") else ""),
        ]
        for entry in errors["untypedMessages"]
    ]
    templates = [
        [
            f"`{name}`",
            f"`{cell(entry['text'])}`"
            + (" (p)" if entry.get("proposed") else "")
            + (f" {cell(entry['note'])}" if entry.get("note") else ""),
        ]
        for name, entry in errors["templates"].items()
    ]
    placeholders = [[f"`{{{key}}}`", cell(value)] for key, value in errors["placeholders"].items()]
    forms = {name: value for name, value in errors["callForms"].items() if name != "$comment"}
    languages = ["php", "typescript", "dotnet", "python", "rust", "go"]
    call_forms = [
        [f"`{{call.{name}}}`", *(f"`{cell(value[lang])}`" for lang in languages)]
        for name, value in forms.items()
    ]
    rules = "\n".join(f"- {cell(rule)}" for rule in errors["messageRules"])
    return "\n\n".join(
        [
            "#### Classes\n\n"
            + table(["Class", "Parent", "Chosen when", "`retryable`", "Fields"], classes)
            + "\n\n"
            + cell(errors["retryableNote"]),
            "#### Error types\n\n" + table(["Body `status`", "Class"], types),
            "#### Fields\n\n" + table(["Field", "Type", "On", "Meaning"], fields),
            "#### Webhook verification reasons\n\n"
            + cell([f"`{r}`" for r in errors["webhookReasons"]]),
            "#### Messages for untyped responses\n\n"
            + table(["Shape", "Match", "Message"], untyped),
            "#### Message rules\n\n" + rules,
            "#### Message templates\n\n" + table(["Template", "Text"], templates),
            "#### Placeholders\n\n" + table(["Placeholder", "Filled with"], placeholders),
            "#### Call forms\n\n"
            + cell(errors["callForms"]["$comment"])
            + "\n\n"
            + table(
                ["Placeholder", "PHP", "TypeScript", ".NET", "Python", "Rust", "Go"], call_forms
            ),
        ]
    )


def _seconds(value: object) -> str:
    if isinstance(value, dict):
        return "; ".join(f"{key}: {val} s" for key, val in value.items())
    if value is None:
        return "none"
    return f"{value}"


def render_defaults(defaults: dict[str, Any]) -> str:
    """Render the options, limits, server defaults and duration units."""
    options = [
        [
            f"`{entry['name']}`",
            cell(entry["type"]),
            cell(_seconds(entry["default"])),
            cell(entry["unit"]),
            cell(entry["meaning"]),
        ]
        for entry in defaults["options"]
    ]
    limits = [
        [
            f"`{entry['name']}`",
            cell(entry["value"]) + (" (p)" if entry.get("proposed") else ""),
            cell(entry["unit"]),
            cell(entry["meaning"]),
        ]
        for entry in defaults["limits"]
    ]
    server = [
        [f"`{e['input']}`", _code_value(e["value"]), f"`{e['spec']}`"]
        for e in defaults["serverDefaults"]
    ]
    environments = [
        [
            f"`{e['name']}`",
            f"`{e['keyPrefix']}`",
            f"`{e['baseUrl']}`",
            f"`{e['spec']}`",
        ]
        for e in defaults["environments"]
    ]
    units = [
        [LANGUAGE_TITLES[lang], cell(unit)] for lang, unit in defaults["durationUnits"].items()
    ]
    return "\n\n".join(
        [
            "#### Client and call options\n\n"
            + table(["Option", "Type", "Default", "Unit", "Meaning"], options),
            "#### Durations per language\n\n" + table(["Language", "Duration type"], units),
            "#### Limits\n\n" + table(["Name", "Value", "Unit", "Meaning"], limits),
            "#### Server defaults the SDK relies on by leaving an input out\n\n"
            + table(["Input", "Value", "Spec pointer"], server),
            "#### Environments inferred from the key prefix\n\n"
            + table(["Environment", "Key prefix", "Base URL", "Spec pointer"], environments),
            (
                f"`iterateSearches` requests `count={defaults['iterateSearchesCount']}` "
                "unless overridden."
            ),
        ]
    )


def worst_time_to_headers(
    first: float, after_ambiguous: float, attempts: int, *, cap: float, rate_limit_wait: float
) -> float:
    """Return the worst time to the last attempt's headers over every ordering of earlier outcomes.

    Each earlier attempt either times out (its timeout plus the backoff cap, and every later
    attempt uses `after_ambiguous`) or gets a quick 429 (the longest Retry-After sleep).
    """
    worst = 0.0
    for outcomes in itertools.product((True, False), repeat=attempts - 1):
        total, timeout = 0.0, first
        for timed_out in outcomes:
            if timed_out:
                total += timeout + cap
                timeout = after_ambiguous
            else:
                total += rate_limit_wait
        worst = max(worst, total + timeout)
    return worst


def blocking_times(defaults: dict[str, Any]) -> list[tuple[str, float]]:
    """Worst-case time to the last response headers per operation under the defaults (2.6)."""
    options = {entry["name"]: entry for entry in defaults["options"]}
    limits = {entry["name"]: entry["value"] for entry in defaults["limits"]}
    timeout = options["requestTimeout"]["default"]
    attempts = options["maxRetries"]["default"] + 1
    bounds = {
        "cap": float(limits["backoffCap"]),
        "rate_limit_wait": float(
            options["maxRetryWait"]["default"] + limits["retryAfterJitter"][1]
        ),
    }
    other, sync = timeout["other"], timeout["synchronousPerformSearchPost"]
    read = worst_time_to_headers(other, other, attempts, **bounds)
    return [
        ("getAccount, listSearches, getSearch, deleteSearch", read),
        ("startSearch (POST)", read + limits["startSearchConflictBudget"]),
        ("performSearch, one term (POST)", worst_time_to_headers(sync, other, attempts, **bounds)),
        ("performSearch and waitForSearch, whole call", options["waitTimeout"]["default"]),
    ]


def render_blocking(defaults: dict[str, Any]) -> str:
    """Render the blocking-times table the READMEs copy."""
    rows = [
        [cell(name), f"{seconds:g} s (about {seconds / 60:.1f} minutes)"]
        for name, seconds in blocking_times(defaults)
    ]
    return (
        table(["Operation", "Worst case to the last response headers, defaults"], rows)
        + "\n\nReading a large body adds time beyond the response headers: the body inactivity "
        "limit bounds each gap without bytes, and the stack's native request timeout and a "
        "deadline (the native one, or the `deadline` option) bound the attempt and call as the "
        "SDK's docs page states."
    )


def render_decoding(models: dict[str, Any]) -> str:
    """Render what each wire field decodes to, including a missing field."""
    rows = []
    for model, entry in models["models"].items():
        if entry.get("wireSchema") is None:
            continue
        for field in entry["fields"]:
            missing = field.get("missing")
            if missing == "error":
                missing_text = "`UnexpectedResponseError`"
            elif isinstance(missing, str) and missing != "":
                missing_text = cell(missing)
            else:
                missing_text = (
                    "`"
                    + ("null" if missing is None else cell(missing) if missing != "" else '""')
                    + "`"
                )
            if isinstance(missing, bool):
                missing_text = f"`{str(missing).lower()}`"
            wire = field["wire"]
            wire_text = (
                " + ".join(f"`{w}`" for w in wire)
                if isinstance(wire, list)
                else (f"`{wire}`" if wire else "")
            )
            rows.append(
                [
                    f"`{model}`",
                    f"`{field['concept']}`",
                    wire_text,
                    cell(_type_text(field["type"])),
                    flag(field.get("wireNullable")),
                    flag(field.get("alwaysPresent")),
                    missing_text,
                    cell(field.get("rename", "")),
                ]
            )
    return table(
        [
            "Model",
            "Field",
            "Wire",
            "Type",
            "Null on the wire",
            "Always present",
            "Missing decodes to",
            "Note",
        ],
        rows,
    )


def _type_text(field_type: dict[str, Any]) -> str:
    kind = field_type["kind"]
    if kind == "list":
        return "list of " + _type_text(field_type["items"])
    if kind in {"model", "enum"}:
        return f"{field_type['name']}" + (" (open enum)" if kind == "enum" else "")
    if "format" in field_type:
        return f"{kind} ({field_type['format']})"
    return str(kind)


def render_requires(requires: dict[str, Any]) -> str:
    """Render the `requires` conditions: the passes each may leave out and who may claim it."""
    rows = [
        [
            f"`{cell(item['requires'])}`",
            ", ".join(f"`{name}`" for name in item["passes"]),
            ", ".join(LANGUAGE_TITLES[lang] for lang in item["languages"])
            if "languages" in item
            else "any",
            cell(item["where"]),
        ]
        for item in requires["conditions"]
    ]
    headers = ["`requires`", "Passes it may leave out", "Claimed by", "Where it doesn't hold"]
    return table(headers, rows)


def render_all() -> dict[str, str]:
    """Render every generated block, keyed by marker name."""
    defaults = load_json(ROOT / "contract" / "defaults.json")
    return {
        "names": render_names(load_json(ROOT / "contract" / "names.json")),
        "errors": render_errors(load_json(ROOT / "contract" / "errors.json")),
        "defaults": render_defaults(defaults),
        "blocking-times": render_blocking(defaults),
        "decoding": render_decoding(load_json(ROOT / "spec" / "models.json")),
        "requires": render_requires(load_json(ROOT / "contract" / "requires.json")),
    }


def apply(text: str, blocks: dict[str, str]) -> str:
    """Replace each generated block in `text` with its freshly rendered content."""
    seen: set[str] = set()

    def replace(match: re.Match[str]) -> str:
        name = match.group("name")
        if name not in blocks:
            msg = f"CONTRACT.md has an unknown generated block {name}"
            raise CheckError(msg)
        seen.add(name)
        return f"<!-- BEGIN generated: {name} -->\n{blocks[name]}\n<!-- END generated: {name} -->"

    result = MARKER.sub(replace, text)
    missing = set(blocks) - seen
    if missing:
        msg = f"CONTRACT.md lacks the generated blocks: {', '.join(sorted(missing))}"
        raise CheckError(msg)
    return result


def version_problems(text: str, changelog: str) -> list[str]:
    """Return a problem when CONTRACT.md's version line isn't the CHANGELOG's newest release."""
    released = re.search(r"^## \[(contract-v\d+\.\d+\.\d+)\]", changelog, re.MULTILINE)
    stated = re.search(r"^Contract version: `([^`]+)`", text, re.MULTILINE)
    if released is None or stated is None:
        return ["CONTRACT.md has no `Contract version:` line, or CHANGELOG.md no release entry"]
    if stated.group(1) != released.group(1):
        newest = released.group(1)
        message = (
            f"CONTRACT.md says {stated.group(1)}, but the newest CHANGELOG release is {newest}"
        )
        return [f"{message}: a release commit updates the `Contract version:` line too"]
    return []


CONTRACT_TAG = re.compile(r"contract-v\d+\.\d+\.\d+")


def tag_problems(tag: str, text: str, changelog: str) -> list[str]:
    """Return a problem unless the commit a `contract-v*` tag names is that release's commit."""
    if CONTRACT_TAG.fullmatch(tag) is None:
        return [f"{tag} isn't contract-vX.Y.Z"]
    released = re.search(r"^## \[(contract-v[^\]]+)\]", changelog, re.MULTILINE)
    stated = re.search(r"^Contract version: `([^`]+)`", text, re.MULTILINE)
    problems = []
    if released is None or released.group(1) != tag:
        newest = released.group(1) if released else "none"
        problems.append(
            f"CHANGELOG.md's newest release section is {newest}, not {tag}: tag the release "
            "commit, which turns `[Unreleased]` into the tag's section"
        )
    if stated is None or stated.group(1) != tag:
        line = stated.group(1) if stated else "missing"
        problems.append(f"CONTRACT.md's `Contract version:` line is {line}, not {tag}")
    return problems


def check() -> list[str]:
    """Return a problem when CONTRACT.md's generated blocks or version line are stale."""
    text = CONTRACT.read_text(encoding="utf-8")
    problems = version_problems(text, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    if apply(text, render_all()) != text:
        problems.append(
            "CONTRACT.md differs from contract/*.json or spec/models.json; "
            "run `python tools/contract.py write`"
        )
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["write", "check", "check-tag"])
    parser.add_argument("tag", nargs="?", help="the pushed tag, for check-tag")
    args = parser.parse_args(argv)
    if args.command == "check-tag":
        if not args.tag:
            parser.error("check-tag needs the tag")
        problems = tag_problems(
            args.tag,
            CONTRACT.read_text(encoding="utf-8"),
            (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
        )
        for problem in problems:
            print(problem, file=sys.stderr)  # noqa: T201
        return 1 if problems else 0
    if args.command == "write":
        text = CONTRACT.read_text(encoding="utf-8")
        CONTRACT.write_text(apply(text, render_all()), encoding="utf-8", newline="\n")
        return 0
    problems = check()
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
