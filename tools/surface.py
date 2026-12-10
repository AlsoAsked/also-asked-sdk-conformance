"""Compare an SDK's exported names with contract/names.json, and render the names side by side.

Usage:
    python3 tools/surface.py expected --language <lang>
    python3 tools/surface.py check --language <lang> --actual <surface.json>
    python3 tools/surface.py matrix --actual <lang>=<surface.json> ... [--output <file.md>]

Standard library only, so an SDK runs it from its conformance submodule. Each SDK writes its
exported names with a small extractor in its own language (Python `inspect`, the TypeScript
compiler API, .NET reflection, `go/doc`, rustdoc JSON, PHP reflection) into this format:

    {
      "language": "python",
      "entries": [
        {"owner": [], "symbol": "alsoasked.AlsoAskedClient", "kind": "class"},
        {"owner": ["alsoasked.APIError"], "symbol": "status_code", "kind": "property"},
        {"owner": ["alsoasked.AlsoAskedClient", "perform_search"], "symbol": "depth",
         "kind": "keyword argument"}
      ],
      "parents": {"alsoasked.APIError": "alsoasked.AlsoAskedError"}
    }

`owner` is the path to the member's owner: [] for a top-level symbol (the fully qualified name, as
names.json writes it), the owner's qualified name for a member, and the owner's path plus the
member's name for an argument (parameters, keyword and named arguments, and the properties of an
options object a method takes). `kind` uses the names.json vocabulary; the check compares the
category of the kind (type, callable, value or argument), so property against method is caught.
`parents` maps each SDK type that extends another SDK type (or embeds one, in Go) to that type.

The check (CONTRACT.md, "Names"):
- every expected type, callable and value is present, under the same owner and of the same
  category, and nothing else is: an unlisted public member fails (plan section 2.13);
- arguments are checked for presence, and so is every argument that isn't a positional
  `parameter`: an unlisted keyword argument, option property or call option fails like an
  unlisted member, while positional parameters such as a search ID aren't rows of the names table;
- members are compared after inheritance: a type's members are its own plus its parent's, so an
  error field declared on the base error counts on every subclass;
- each error class's parent is the expected one, in the languages whose errors form a hierarchy;
- members the language's base error type supplies (`getMessage()` in PHP, `Exception.Message`
  in .NET, `message` and `cause` in TypeScript, `__cause__` in Python, `to_string()` and
  `source()` in Rust) aren't expected from the SDK's own declarations.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, NamedTuple

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.common import ROOT, TITLES, load_json, markdown_table, parse_pairs, write_output
from tools.names import _case_for, all_enums

CATEGORIES = {
    "type": {
        "class",
        "model",
        "enum",
        "error class",
        "struct",
        "type",
        "trait",
        "module",
        "namespace",
        "package",
        "subpath export",
        "feature",
    },
    "callable": {
        "method",
        "static method",
        "class method",
        "constructor",
        "free function",
        "function",
    },
    "value": {
        "property",
        "read-only property",
        "field",
        "constant",
        "enum case",
        "enum variant",
        "sentinel error",
        "error field",
    },
    "argument": {
        "keyword argument",
        "named argument",
        "parameter",
        "option property",
        "search input",
        "client option",
        "call option",
    },
}
CATEGORY_OF = {kind: category for category, kinds in CATEGORIES.items() for kind in kinds}
# Positional parameters such as a search ID aren't rows of the names table; every other kind of
# argument is, so an unlisted one is an unlisted member too.
NAMED_ARGUMENTS = CATEGORIES["argument"] - {"parameter"}
BASE_MEMBERS = {
    "php": {"getMessage", "getPrevious"},
    "typescript": {"message", "cause"},
    "dotnet": {"Message", "InnerException"},
    "python": {"__cause__"},
    "rust": {"to_string", "source"},
    "go": set(),
}
# Python's asyncio client has the sync client's members, except the sync-only `deadline` option.
MIRRORS = {"python": {"type.AsyncAlsoAskedClient": ("type.AlsoAskedClient", {"call.deadline"})}}

Key = tuple[tuple[str, ...], str]


def category(kind: str) -> str:
    """Return the category of a names.json kind."""
    if kind not in CATEGORY_OF:
        msg = f"unknown kind {kind!r}"
        raise ValueError(msg)
    return CATEGORY_OF[kind]


class Expected:
    """The surface one language must export, derived from names.json and errors.json."""

    def __init__(self, language: str, names: dict[str, Any] | None = None) -> None:
        """Derive the expected entries for a language."""
        self.language = language
        self.names = names if names is not None else load_json(ROOT / "contract" / "names.json")
        self.errors = load_json(ROOT / "contract" / "errors.json")
        self.models = load_json(ROOT / "spec" / "models.json")
        self.by_id = {row["id"]: row for row in self.names["rows"]}
        self.entries: dict[Key, dict[str, Any]] = {}
        self.parents: dict[str, str] = {}
        self._build()

    def cell(self, row_id: str) -> dict[str, Any] | None:
        """Return this language's cell of a row, or None."""
        row = self.by_id.get(row_id)
        return None if row is None else row["cells"].get(self.language)

    def kind(self, row: dict[str, Any]) -> str:
        """Return this language's kind of a row."""
        return str(row["cells"][self.language].get("kind", row["kind"]))

    def owner_id(self, row: dict[str, Any]) -> str | None:
        """Return the row ID that owns this language's cell, or None for a top-level symbol."""
        cell = row["cells"][self.language]
        owner = cell["owner"] if "owner" in cell else row.get("owner")
        return None if owner is None else str(owner)

    def path(self, row_id: str) -> tuple[str, ...] | None:
        """Return the path of a row's symbol: its owner's path plus its own symbol."""
        row = self.by_id.get(row_id)
        cell = self.cell(row_id)
        if row is None or cell is None or "symbol" not in cell:
            return None
        owner = self.owner_id(row)
        if owner is None:
            return (cell["symbol"],)
        owner_path = self.path(owner)
        return None if owner_path is None else (*owner_path, cell["symbol"])

    def _add(self, owner: tuple[str, ...], symbol: str, kind: str, row_id: str) -> None:
        self.entries[(owner, symbol)] = {"kind": kind, "category": category(kind), "row": row_id}

    def _also_owners(self, row: dict[str, Any]) -> list[str]:
        cell = row["cells"][self.language]
        return list(cell.get("alsoOwners", row.get("alsoOwners", [])))

    def _build(self) -> None:
        errors_rows = {"errorField."}
        for row in self.names["rows"]:
            cell = row["cells"].get(self.language)
            if cell is None or "symbol" not in cell or "overloads" in cell:
                continue
            if row["id"].startswith(tuple(errors_rows)):
                continue
            if cell["symbol"] in BASE_MEMBERS[self.language] and self.owner_id(row) == "error.*":
                continue
            kind = self.kind(row)
            owner = self.owner_id(row)
            if owner is None:
                self._add((), cell["symbol"], kind, row["id"])
            else:
                for owner_id in [owner, *self._also_owners(row)]:
                    for owner_path in self._owner_paths(owner_id):
                        self._add(owner_path, cell["symbol"], kind, row["id"])
            if kind == "enum" or row["id"].startswith("enum."):
                self._add_enum_cases(row)
        self._add_error_fields()
        self._add_mirrors()

    def _owner_paths(self, owner_id: str) -> list[tuple[str, ...]]:
        if owner_id.endswith(".*"):
            prefix = owner_id[:-1]
            ids = [row_id for row_id in self.by_id if row_id.startswith(prefix)]
        else:
            ids = [owner_id]
        paths = [self.path(row_id) for row_id in ids]
        return [path for path in paths if path is not None]

    def _add_enum_cases(self, row: dict[str, Any]) -> None:
        enum = row["id"].removeprefix("enum.")
        values = all_enums(self.models, self.errors).get(enum)
        rule = self.names["caseRules"]["languages"][self.language]
        path = self.path(row["id"])
        if values is None or path is None:
            return
        example = next(
            (r for r in self.names["rows"] if r["id"].startswith(f"const.{enum}.")),
            None,
        )
        example_cell = {} if example is None else example["cells"].get(self.language, {})
        kind = example_cell.get("kind", "enum case")
        for value in values:
            case = _case_for(rule, enum, value)
            if rule.get("prefixEnum"):
                prefix = path[0].rsplit(".", 1)[0]
                self._add((), f"{prefix}.{enum}{case}", kind, f"const.{enum}")
            else:
                self._add(path, case, kind, f"const.{enum}")

    def _error_classes(self) -> list[dict[str, Any]]:
        return list(self.errors["classes"])

    def _class_like(self, name: str) -> bool:
        cell = self.cell(f"error.{name}")
        if cell is None or "symbol" not in cell:
            return False
        row = self.by_id[f"error.{name}"]
        return category(str(cell.get("kind", row["kind"]))) == "type"

    def _error_field_symbols(self) -> dict[str, tuple[str, str]]:
        symbols = {}
        for row in self.names["rows"]:
            cell = row["cells"].get(self.language)
            if not row["id"].startswith("errorField.") or cell is None or "symbol" not in cell:
                continue
            if cell["symbol"] not in BASE_MEMBERS[self.language]:
                name = row["id"].removeprefix("errorField.")
                symbols[name] = (cell["symbol"], str(cell.get("kind", "property")))
        return symbols

    def error_holders(self, name: str) -> list[str]:
        """Return the error classes that carry a class's fields in this language."""
        return self._holders(name, {entry["name"]: entry for entry in self.errors["classes"]})

    def _holders(self, name: str, classes: dict[str, dict[str, Any]]) -> list[str]:
        """Return the error classes that carry a class's fields in this language.

        A class that is a type here keeps its fields. A sentinel or enum variant (Go, Rust) hands
        them up to its nearest ancestor that is a type. A class with no symbol (Go's missing base)
        hands them down to its children that are types.
        """
        if self._class_like(name):
            return [name]
        cell = self.cell(f"error.{name}")
        if cell is not None and "symbol" in cell:
            parent = classes[name]["parent"]
            return self._holders(parent, classes) if parent else []
        children = [n for n, entry in classes.items() if entry["parent"] == name]
        return [holder for child in children for holder in self._holders(child, classes)]

    def _add_error_fields(self) -> None:
        classes = {entry["name"]: entry for entry in self._error_classes()}
        symbols = self._error_field_symbols()
        for name, entry in classes.items():
            for field in entry.get("fields") or []:
                if field not in symbols:
                    continue
                symbol, kind = symbols[field]
                for holder in self._holders(name, classes):
                    path = self.path(f"error.{holder}")
                    if path is not None:
                        self._add(path, symbol, kind, f"errorField.{field}")
        for name, entry in classes.items():
            parent = entry["parent"]
            while parent and not self._class_like(parent):
                parent = classes[parent]["parent"]
            own = self.path(f"error.{name}")
            parent_path = self.path(f"error.{parent}") if parent else None
            if self._class_like(name) and own is not None and parent_path is not None:
                self.parents[own[0]] = parent_path[0]

    def _add_mirrors(self) -> None:
        for target_id, (source_id, excluded) in MIRRORS.get(self.language, {}).items():
            source = self.path(source_id)
            target = self.path(target_id)
            if source is None or target is None:
                continue
            for (owner, symbol), entry in list(self.entries.items()):
                if entry["row"] in excluded or owner[: len(source)] != source or not owner:
                    continue
                self.entries[((*target, *owner[len(source) :]), symbol)] = dict(entry)


def effective(
    entries: dict[Key, dict[str, Any]], parents: dict[str, str]
) -> dict[Key, dict[str, Any]]:
    """Add each type's inherited members: a member of a parent also counts on its children."""
    out = dict(entries)
    for child in parents:
        seen = {child}
        parent = parents.get(child)
        while parent is not None and parent not in seen:
            seen.add(parent)
            for (owner, symbol), entry in entries.items():
                if owner == (parent,):
                    out.setdefault(((child,), symbol), dict(entry, inherited=parent))
            parent = parents.get(parent)
    return out


def load_actual(path: Path, language: str) -> tuple[dict[Key, dict[str, Any]], dict[str, str]]:
    """Read an SDK's surface file."""
    document = load_json(path)
    if document.get("language") != language:
        msg = f"{path}: language is {document.get('language')!r}, expected {language!r}"
        raise ValueError(msg)
    entries: dict[Key, dict[str, Any]] = {}
    for item in document["entries"]:
        kind = str(item["kind"])
        entries[(tuple(item["owner"]), str(item["symbol"]))] = {
            "kind": kind,
            "category": category(kind),
        }
    return entries, {str(k): str(v) for k, v in document.get("parents", {}).items()}


def show(key: Key) -> str:
    """Render an entry key for a message."""
    owner, symbol = key
    return f"{'.'.join(owner)} -> {symbol}" if owner else symbol


class Difference(NamedTuple):
    """One difference between the expected and the exported surface."""

    message: str
    row: str | None  # the names.json row of a missing or mistyped symbol; None for the others
    owner: tuple[str, ...]  # the owner path of the symbol, or the child type of a parent difference


def differences(
    expected: Expected, actual: dict[Key, dict[str, Any]], actual_parents: dict[str, str]
) -> list[Difference]:
    """Return every difference between the expected and the exported surface."""
    found_differences = []
    want = effective(expected.entries, expected.parents)
    have = effective(actual, actual_parents)
    for key, entry in sorted(want.items()):
        found = have.get(key)
        if found is None:
            message = f"missing {entry['kind']} {show(key)} ({entry['row']})"
            found_differences.append(Difference(message, entry["row"], key[0]))
        elif found["category"] != entry["category"]:
            message = (
                f"{show(key)} is a {found['kind']}, expected a {entry['kind']} ({entry['row']})"
            )
            found_differences.append(Difference(message, entry["row"], key[0]))
    found_differences.extend(
        Difference(f"unlisted {entry['kind']} {show(key)}", None, key[0])
        for key, entry in sorted(have.items())
        if key not in want and (entry["category"] != "argument" or entry["kind"] in NAMED_ARGUMENTS)
    )
    for child, parent in sorted(expected.parents.items()):
        if actual_parents.get(child) != parent:
            message = f"{child} extends {actual_parents.get(child)}, expected {parent}"
            found_differences.append(Difference(message, None, (child,)))
    return found_differences


def compare(
    expected: Expected, actual: dict[Key, dict[str, Any]], actual_parents: dict[str, str]
) -> list[str]:
    """Return every difference between the expected and the exported surface, as messages."""
    return [item.message for item in differences(expected, actual, actual_parents)]


def _matrix_cell(row: dict[str, Any], lang: str, found: dict[str, dict[str, list[str]]]) -> str:
    keys = [row["id"]]
    if row["id"].startswith("enum."):
        keys.append(f"const.{row['id'].removeprefix('enum.')}")
    symbols = [symbol for key in keys for symbol in found.get(key, {}).get(lang, [])]
    if row["id"].startswith("enum.") and len(symbols) > 4:  # noqa: PLR2004 - a short sample
        symbols = [symbols[0], f"{symbols[1]} and {len(symbols) - 2} more cases"]
    note = row["cells"].get(lang, {}).get("note", "")
    text = ", ".join(f"`{symbol}`" for symbol in symbols) or note
    return str(text).replace("|", "\\|")


def render_matrix(names: dict[str, Any], surfaces: dict[str, Path]) -> str:
    """Render the concept-by-language matrix from the SDKs' exported names."""
    languages = [lang for lang in names["languages"] if lang in surfaces]
    found: dict[str, dict[str, list[str]]] = {}
    extras: dict[str, list[str]] = {}
    status: dict[str, list[str]] = {}
    for lang in languages:
        expected = Expected(lang, names)
        actual, parents = load_actual(surfaces[lang], lang)
        have = effective(actual, parents)
        for key, entry in effective(expected.entries, expected.parents).items():
            mark = key[1] if key in have else f"MISSING {key[1]}"
            marks = found.setdefault(entry["row"], {}).setdefault(lang, [])
            if mark not in marks:
                marks.append(mark)
        status[lang] = compare(expected, actual, parents)
        extras[lang] = [
            p.removeprefix("unlisted ") for p in status[lang] if p.startswith("unlisted")
        ]
    lines = [
        "# Concept-by-language matrix",
        "",
        (
            "Generated by `tools/surface.py matrix` from each stub's exported names. A cell lists "
            "the exported symbols that stand for the concept (members appear once per owner); "
            "MISSING marks an expected symbol the SDK doesn't export."
        ),
        "",
        *markdown_table(
            ["Concept", *[TITLES[lang] for lang in languages]],
            [
                [f"`{row['id']}`", *cells]
                for row in names["rows"]
                if any(cells := [_matrix_cell(row, lang, found) for lang in languages])
            ],
        ),
        "",
        "## Check results",
        "",
    ]
    for lang in languages:
        lines.append(f"- {TITLES[lang]}: {len(status[lang])} problems")
        lines.extend(f"  - {problem}" for problem in status[lang])
    lines += ["", "## Unlisted members", ""]
    lines.extend(
        f"- {TITLES[lang]}: {', '.join(f'`{e}`' for e in extras[lang]) or 'none'}"
        for lang in languages
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    expected_parser = sub.add_parser("expected", help="print the expected entries")
    expected_parser.add_argument("--language", required=True)
    check_parser = sub.add_parser("check", help="compare an SDK's surface file")
    check_parser.add_argument("--language", required=True)
    check_parser.add_argument("--actual", required=True, type=Path)
    matrix_parser = sub.add_parser("matrix", help="render the concept-by-language matrix")
    matrix_parser.add_argument("--actual", action="append", default=[], metavar="LANG=FILE")
    matrix_parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "expected":
        expected = Expected(args.language)
        for (owner, symbol), entry in sorted(expected.entries.items()):
            print(f"{'.'.join(owner) or '-'}\t{symbol}\t{entry['kind']}\t{entry['row']}")  # noqa: T201
        for child, parent in sorted(expected.parents.items()):
            print(f"parent\t{child}\t{parent}")  # noqa: T201
        return 0
    if args.command == "check":
        expected = Expected(args.language)
        actual, parents = load_actual(args.actual, args.language)
        problems = compare(expected, actual, parents)
        for problem in problems:
            print(problem, file=sys.stderr)  # noqa: T201
        print(f"{args.language}: {len(problems)} problems against contract/names.json")  # noqa: T201
        return 1 if problems else 0
    try:
        surfaces = parse_pairs(args.actual)
    except ValueError as error:
        parser.error(str(error))
    text = render_matrix(load_json(ROOT / "contract" / "names.json"), surfaces)
    write_output(text, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
