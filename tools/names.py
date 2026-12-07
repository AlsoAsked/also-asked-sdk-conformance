"""Regenerate the generated rows of contract/names.json and check the whole table.

Usage:
    python tools/names.py write
    python tools/names.py check

Field rows come from spec/models.json and `fieldRules`; enum-constant rows from the enums and
`caseRules`; PHP value-object rows from the open enums the models use. `write` replaces those rows
in place and leaves every other row alone. `check` fails when a generated row differs, and checks
every cell: a symbol or a note, an owner that exists in that language, the symbol's form, no two
symbols alike under one owner, and coverage of the models, enums, error classes and error fields.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.common import ROOT, load_json, write_json

NAMES = ROOT / "contract" / "names.json"
GENERATED_PREFIXES = ("field.", "const.", "valueObject.")
CELL_KEYS = {"symbol", "kind", "owner", "signature", "note", "overloads", "alsoOwners"}
ROW_KEYS = {
    "id",
    "kind",
    "section",
    "owner",
    "alsoOwners",
    "cells",
    "proposed",
    "note",
    "alsoDefinedBy",
}
KINDS = {
    "class",
    "class method",
    "constant",
    "client option",
    "call option",
    "constructor",
    "enum",
    "enum case",
    "enum variant",
    "error class",
    "error field",
    "feature",
    "field",
    "free function",
    "function",
    "keyword argument",
    "method",
    "model",
    "module",
    "named argument",
    "namespace",
    "option property",
    "package",
    "parameter",
    "property",
    "read-only property",
    "search input",
    "sentinel error",
    "static method",
    "struct",
    "subpath export",
    "trait",
    "type",
}
QUALIFIED = {
    "php": ("AlsoAsked\\Api\\",),
    "dotnet": ("AlsoAsked.",),
    "python": ("alsoasked.",),
    "rust": ("alsoasked::",),
    "go": ("alsoasked.", "alsoaskedtest."),
}
UNQUALIFIED_KINDS = {"feature", "module", "namespace", "package", "subpath export"}
MEMBER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\.ctor")
TS_EXPORT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
WORD = re.compile(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])")
EXTRA_ENUMS = {"WebhookVerificationReason": "errors.json webhookReasons"}


def _words(concept: str) -> list[str]:
    return WORD.findall(concept)


def cased(concept: str, style: str, initialisms: dict[str, str] | None = None) -> str:
    """Name a camelCase concept in a casing style; Go also upper-cases its initialisms."""
    words = _words(concept)
    if style == "camel":
        return concept
    if style == "snake":
        return "_".join(word.lower() for word in words)
    parts = [word[:1].upper() + word[1:] for word in words]
    if initialisms:
        parts = [initialisms.get(part.lower(), part) for part in parts]
    return "".join(parts)


def case_name(value: str, style: str, digit_join: str = "_") -> str:
    """Name an enum wire value in a case style (see caseRules.$comment)."""
    if style == "upper":
        return re.sub(r"[-_.]", "_", value).upper()
    parts = [part for part in re.split(r"[-_.]", value) if part]
    if style == "upperSnake":
        return "_".join(part.upper() for part in parts)
    out = ""
    for part in parts:
        piece = part[:1].upper() + (part[1:].lower() if style == "rustCamel" else part[1:])
        if out and piece[:1].isdigit():
            out += digit_join
        out += piece
    return out


def model_enums(models: dict[str, Any]) -> dict[str, list[str]]:
    """Return every enum a model field uses, with its wire values, in first-use order."""
    enums: dict[str, list[str]] = {}

    def walk(field_type: dict[str, Any]) -> None:
        if field_type["kind"] == "enum":
            enums.setdefault(field_type["name"], field_type["values"])
        elif field_type["kind"] == "list":
            walk(field_type["items"])

    for entry in models["models"].values():
        for field in entry["fields"]:
            walk(field["type"])
    return enums


def all_enums(models: dict[str, Any], errors: dict[str, Any]) -> dict[str, list[str]]:
    """Return the model enums plus the SDK-side enums, with their values."""
    enums = model_enums(models)
    enums["WebhookVerificationReason"] = list(errors["webhookReasons"])
    return enums


def generate_fields(names: dict[str, Any], models: dict[str, Any]) -> list[dict[str, Any]]:
    """Build one row per model field, named by fieldRules."""
    rules = names["fieldRules"]
    initialisms = {word.lower(): word for word in rules["goInitialisms"]}
    exceptions = {(e["row"], e["language"]): e["symbol"] for e in rules["exceptions"]}
    rows = []
    for model, entry in models["models"].items():
        concepts = [field["concept"] for field in entry["fields"]]
        concepts += rules["extra"].get(model, [])
        for concept in concepts:
            row_id = f"field.{model}.{concept}"
            cells: dict[str, Any] = {}
            for lang in names["languages"]:
                style = rules["casing"][lang]
                symbol = exceptions.get(
                    (row_id, lang),
                    cased(concept, style, initialisms if lang == "go" else None),
                )
                cell: dict[str, Any] = {"symbol": symbol}
                if rules["kind"][lang] != "property":
                    cell["kind"] = rules["kind"][lang]
                cells[lang] = cell
            rows.append(
                {
                    "id": row_id,
                    "kind": "property",
                    "section": "2.1",
                    "owner": f"model.{model}",
                    "cells": cells,
                }
            )
    return rows


def _case_for(rule: dict[str, Any], enum: str, value: str) -> str:
    style = rule.get("overrides", {}).get(enum, rule["case"])
    return case_name(value, style, rule.get("digitJoin", "_"))


def _example_value(enum: str, values: list[str], examples: dict[str, str]) -> str:
    if enum in examples:
        return examples[enum]
    return next((v for v in values if re.search(r"[-_.]", v)), values[0])


def generate_constants(
    names: dict[str, Any], enums: dict[str, list[str]], rows: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Build one example enum-constant row per enum, named by caseRules."""
    rules = names["caseRules"]
    out = []
    for enum, values in enums.items():
        value = _example_value(enum, values, rules["examples"])
        enum_row = rows[f"enum.{enum}"]
        cells: dict[str, Any] = {}
        proposed = []
        for lang in names["languages"]:
            enum_cell = enum_row["cells"].get(lang, {})
            if "symbol" not in enum_cell:
                continue
            rule = rules["languages"][lang]
            case = _case_for(rule, enum, value)
            if rule.get("prefixEnum"):
                stem = re.split(r"[.:\\]+", enum_cell["symbol"])[-1]
                package = enum_cell["symbol"][: -len(stem)]
                cells[lang] = {
                    "symbol": f"{package}{stem}{case}",
                    "kind": "constant",
                    "owner": None,
                }
            else:
                cells[lang] = {"symbol": case}
            if enum not in rule["stated"] and "*" not in rule["stated"]:
                proposed.append(lang)
        row: dict[str, Any] = {
            "id": f"const.{enum}.{value}",
            "kind": "enum case",
            "section": "2.4",
            "owner": f"enum.{enum}",
            "cells": cells,
        }
        if proposed:
            row["proposed"] = proposed
        row["note"] = f"The constant for `{value}`; every {enum} value follows the same case rule."
        out.append(row)
    return out


def generate_value_objects(
    names: dict[str, Any], models: dict[str, Any], rows: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Build one PHP value-object row per open enum a model field uses."""
    rules = names["caseRules"]["valueObjects"]
    lang = rules["language"]
    out = []
    for enum in model_enums(models):
        symbol = rows[f"enum.{enum}"]["cells"][lang]["symbol"] + rules["suffix"]
        out.append(
            {
                "id": f"valueObject.{enum}",
                "kind": "class",
                "section": "2.4",
                "cells": {lang: {"symbol": symbol}},
                **({} if rules.get("stated") else {"proposed": [lang]}),
                "note": f"The type of a {enum} response property; members are valueObjectMember.*.",
            }
        )
    return out


def regenerate(names: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the rows with every generated group rebuilt in place."""
    models = load_json(ROOT / "spec" / "models.json")
    errors = load_json(ROOT / "contract" / "errors.json")
    hand = [row for row in names["rows"] if not row["id"].startswith(GENERATED_PREFIXES)]
    by_id = {row["id"]: row for row in hand}
    fields = generate_fields(names, models)
    enum_rows = generate_value_objects(names, models, by_id) + generate_constants(
        names, all_enums(models, errors), by_id
    )
    out: list[dict[str, Any]] = []
    last_model = max(i for i, row in enumerate(hand) if row["id"].startswith("model."))
    last_enum = max(i for i, row in enumerate(hand) if row["id"].startswith("enum."))
    for index, row in enumerate(hand):
        out.append(row)
        if index == last_model:
            out.extend(fields)
        if index == last_enum:
            out.extend(enum_rows)
    return out


def _owner_rows(owner: str, by_id: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    if owner.endswith(".*"):
        prefix = owner[:-1]
        return [row for row_id, row in by_id.items() if row_id.startswith(prefix)]
    return [by_id[owner]] if owner in by_id else []


def _check_owner(owner: str | None, lang: str, by_id: dict[str, dict[str, Any]]) -> str:
    if owner is None:
        return ""
    owners = _owner_rows(owner, by_id)
    if not owners:
        return f"owner {owner} isn't a row"
    if not any("symbol" in row["cells"].get(lang, {}) for row in owners):
        return f"owner {owner} has no {lang} symbol"
    return ""


def _check_symbol(row: dict[str, Any], lang: str, cell: dict[str, Any], owner: str | None) -> str:
    symbol = cell["symbol"]
    kind = cell.get("kind", row["kind"])
    if owner is not None:
        return "" if MEMBER.fullmatch(symbol) else f"member symbol {symbol!r} isn't an identifier"
    if kind in UNQUALIFIED_KINDS:
        return ""
    if lang == "typescript":
        return "" if TS_EXPORT.fullmatch(symbol) else f"export {symbol!r} isn't an identifier"
    if not symbol.startswith(QUALIFIED[lang]):
        return f"top-level symbol {symbol!r} isn't qualified with {' or '.join(QUALIFIED[lang])}"
    return ""


def _check_row(row: dict[str, Any], languages: set[str]) -> list[str]:
    where = f"names.json {row['id']}"
    problems = []
    if set(row) - ROW_KEYS:
        problems.append(f"{where}: unknown keys {sorted(set(row) - ROW_KEYS)}")
    if row["kind"] not in KINDS:
        problems.append(f"{where}: unknown kind {row['kind']!r}")
    if not row["cells"]:
        problems.append(f"{where}: no cells")
    if set(row["cells"]) - languages:
        problems.append(f"{where}: unknown languages {sorted(set(row['cells']) - languages)}")
    if set(row.get("proposed", [])) - set(row["cells"]):
        problems.append(f"{where}: proposed names a language without a cell")
    return problems


def _check_also_owners(
    row: dict[str, Any],
    cell: dict[str, Any],
    owner: str | None,
    by_id: dict[str, dict[str, Any]],
    at: str,
) -> list[str]:
    """`alsoOwners` names other owners that carry the same member; each must exist."""
    also = cell.get("alsoOwners", row.get("alsoOwners", []))
    lang = at.rsplit("[", 1)[1].rstrip("]")
    problems = [f"{at}: alsoOwners on a top-level symbol"] if also and owner is None else []
    for other in also:
        problem = _check_owner(other, lang, by_id)
        if problem:
            problems.append(f"{at}: alsoOwners: {problem}")
    return problems


def _check_cell(
    row: dict[str, Any], lang: str, by_id: dict[str, dict[str, Any]]
) -> tuple[list[str], tuple[str, str | None, str] | None]:
    """Check one cell; also return its (language, owner, symbol) key unless it's an overload."""
    cell = row["cells"][lang]
    at = f"names.json {row['id']} [{lang}]"
    problems = []
    if set(cell) - CELL_KEYS:
        problems.append(f"{at}: unknown keys {sorted(set(cell) - CELL_KEYS)}")
    if "symbol" not in cell:
        if "note" not in cell or set(cell) - {"note"}:
            problems.append(f"{at}: a cell without a symbol has only a note")
        return problems, None
    if cell.get("kind", row["kind"]) not in KINDS:
        problems.append(f"{at}: unknown kind {cell['kind']!r}")
    owner = cell["owner"] if "owner" in cell else row.get("owner")
    for problem in (_check_owner(owner, lang, by_id), _check_symbol(row, lang, cell, owner)):
        if problem:
            problems.append(f"{at}: {problem}")
    problems.extend(_check_also_owners(row, cell, owner, by_id, at))
    if "overloads" in cell:
        target = by_id.get(cell["overloads"], {}).get("cells", {}).get(lang, {})
        if target.get("symbol") != cell["symbol"]:
            problems.append(f"{at}: overloads {cell['overloads']}, which has another symbol")
        return problems, None
    return problems, (lang, owner, cell["symbol"])


def _check_cells(names: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> list[str]:
    problems = []
    languages = set(names["languages"])
    seen: Counter[tuple[str, str | None, str]] = Counter()
    for row in names["rows"]:
        problems.extend(_check_row(row, languages))
        for lang in row["cells"]:
            found, key = _check_cell(row, lang, by_id)
            problems.extend(found)
            if key is not None:
                seen[key] += 1
    problems.extend(
        f"names.json: {lang} symbol {symbol!r} appears {count} times under owner {owner}"
        for (lang, owner, symbol), count in seen.items()
        if count > 1
    )
    return problems


def check_case_clashes(names: dict[str, Any]) -> list[str]:
    """Every value of every enum gets a distinct, valid constant name in every language."""
    models = load_json(ROOT / "spec" / "models.json")
    errors = load_json(ROOT / "contract" / "errors.json")
    problems = []
    for lang, rule in names["caseRules"]["languages"].items():
        for enum, values in all_enums(models, errors).items():
            cases = Counter(_case_for(rule, enum, value) for value in values)
            clashes = sorted(case for case, count in cases.items() if count > 1)
            invalid = sorted(
                case for case in cases if not MEMBER.fullmatch(case) or case[0].isdigit()
            )
            if clashes:
                problems.append(f"caseRules: {lang} {enum} values clash as {', '.join(clashes)}")
            if invalid:
                problems.append(f"caseRules: {lang} {enum} names aren't identifiers: {invalid}")
    return problems


def _check_coverage(ids: set[str]) -> list[str]:
    models = load_json(ROOT / "spec" / "models.json")
    errors = load_json(ROOT / "contract" / "errors.json")
    problems = []
    expected = {
        "model.": {f"model.{name}" for name in models["models"]},
        "enum.": {f"enum.{name}" for name in all_enums(models, errors)},
        "error.": {f"error.{entry['name']}" for entry in errors["classes"]},
        "errorField.": {f"errorField.{entry['name']}" for entry in errors["fields"]},
    }
    sources = {
        "model.": "spec/models.json models",
        "enum.": f"the model enums and {', '.join(EXTRA_ENUMS.values())}",
        "error.": "errors.json classes",
        "errorField.": "errors.json fields",
    }
    for prefix, want in expected.items():
        have = {row_id for row_id in ids if row_id.startswith(prefix)}
        if have != want:
            missing = ", ".join(sorted(want - have)) or "none"
            extra = ", ".join(sorted(have - want)) or "none"
            problems.append(
                f"names.json {prefix}* rows differ from {sources[prefix]}: "
                f"missing {missing}; extra {extra}"
            )
    return problems


def check(names: dict[str, Any] | None = None) -> list[str]:
    """Return every problem with contract/names.json (or the given document)."""
    if names is None:
        names = load_json(NAMES)
    problems = []
    ids = [row["id"] for row in names["rows"]]
    duplicates = sorted(row_id for row_id, count in Counter(ids).items() if count > 1)
    if duplicates:
        return [f"names.json: duplicate row IDs {', '.join(duplicates)}"]
    if regenerate(names) != names["rows"]:
        problems.append(
            "names.json generated rows (field.*, const.*, valueObject.*) differ from "
            "spec/models.json and the rules; run `python tools/names.py write`"
        )
    by_id = {row["id"]: row for row in names["rows"]}
    problems.extend(_check_cells(names, by_id))
    problems.extend(_check_coverage(set(ids)))
    problems.extend(check_case_clashes(names))
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["write", "check"])
    args = parser.parse_args(argv)
    if args.command == "write":
        names = load_json(NAMES)
        names["rows"] = regenerate(names)
        write_json(NAMES, names)
        return 0
    problems = check()
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
