"""Render the developer docs' tables from the contract data.

The docs pages hold these between `<!-- contract: <scope>/<name> -->` and `<!-- contract:end -->`,
and `snippets.py docs-shared` fills them (CONTRACT.md, "Docs pages"). A table holds facts only:
names, packages, endpoints and values. The contract's own wording (`chosenWhen`, `meaning`, the
framework notes) is written for SDK authors, so the docs pages say in their own words what the
facts mean.

Shared tables (scope `all`) cover every released SDK, for `sdks.md`. Standard-library Python, like
`snippets.py`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent.parent

# The docs show the SDKs in this order (the developer docs' style guide, "Language sections").
DOCS_ORDER = ("python", "typescript", "php", "dotnet", "rust", "go")
TITLES = {
    "python": "Python",
    "typescript": "TypeScript",
    "php": "PHP",
    "dotnet": ".NET",
    "rust": "Rust",
    "go": "Go",
}
REGISTRY_URLS = {
    "PyPI": "https://pypi.org/project/{package}/",
    "npm": "https://www.npmjs.com/package/{package}",
    "Packagist": "https://packagist.org/packages/{package}",
    "NuGet": "https://www.nuget.org/packages/{package}",
    "crates.io": "https://crates.io/crates/{package}",
    "Go": "https://pkg.go.dev/{package}",
}
# The methods that send each API operation's request: the operation's own method
# (`op.<operationId>` in names.json), then the helpers built on it.
METHODS_BY_OPERATION = {
    "getAccount": ("op.getAccount",),
    "listSearches": ("op.listSearches", "helper.iterateSearches"),
    "performSearch": ("op.performSearch", "op.startSearch"),
    "getSearch": ("op.getSearch", "helper.waitForSearch"),
    "deleteSearch": ("op.deleteSearch",),
}
# Methods that send no request.
LOCAL_METHODS = (("Verify a webhook signature (no request)", "helper.verifyWebhook"),)
# Text that belongs to the contract, not to a docs page.
CONTRACT_WORDING = ("plan section", "(p)", "checked 20", "proposed")


def load(conformance: Path = HERE) -> dict[str, Any]:
    """Read the contract data and the spec copy that the tables use."""
    contract = conformance / "contract"
    return {
        "packages": json.loads((contract / "packages.json").read_text(encoding="utf-8")),
        "names": json.loads((contract / "names.json").read_text(encoding="utf-8")),
        "spec": json.loads((conformance / "spec" / "openapi.json").read_text(encoding="utf-8")),
    }


def released(data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Return each released SDK's package entry, in the docs order."""
    packages = data["packages"]["packages"]
    return [(lang, packages[lang]) for lang in DOCS_ORDER if packages.get(lang, {}).get("released")]


def table(headers: list[str], rows: list[list[str]]) -> str:
    """Return a Markdown table."""
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines.extend("| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |" for row in rows)
    return "\n".join(lines)


# The line that imports the client, from names.json (`type.AlsoAskedClient`) and packages.json.
IMPORT_LINES = {
    "python": "from {module} import {name}",
    "typescript": "import {{ {name} }} from '{package_import}';",
    "php": "use {symbol};",
    "dotnet": "using {module};",
    "rust": "use {symbol};",
    "go": 'import "{package_import}"',
}


def import_line(data: dict[str, Any], lang: str) -> str:
    """Return the line that imports the client: `from alsoasked import AlsoAskedClient`."""
    rows_by_id = {row["id"]: row for row in data["names"]["rows"]}
    symbol = rows_by_id["type.AlsoAskedClient"]["cells"][lang]["symbol"]
    module, _, name = symbol.replace("::", ".").replace("\\", ".").rpartition(".")
    package_import = data["packages"]["packages"][lang]["import"]
    return IMPORT_LINES[lang].format(
        module=module, name=name, symbol=symbol, package_import=package_import
    )


def render_packages(data: dict[str, Any]) -> str:
    """One row per released SDK: the install command, what it needs, and where it's published."""
    rows = []
    for lang, package in released(data):
        registry = REGISTRY_URLS[package["registry"]].format(package=package["package"])
        rows.append(
            [
                TITLES[lang],
                f"`{package['install']}`",
                f"`{import_line(data, lang)}`",
                package["runtimes"],
                f"[`{package['package']}` on {package['registry']}]({registry})",
                f"[{package['repo']}](https://github.com/{package['repo']})",
            ]
        )
    return table(["SDK", "Install", "Import", "Requires", "Package", "Source code"], rows)


def short(symbol: str) -> str:
    """Drop the module or namespace: `alsoasked.verify_webhook` -> `verify_webhook`."""
    return symbol.replace("\\", ".").rsplit(".", 1)[-1]


def method_name(rows_by_id: dict[str, Any], row_id: str, lang: str) -> str:
    """Return how a page writes a method: `get_account()`, `Webhooks::verify()`."""
    cell = rows_by_id[row_id]["cells"].get(lang)
    if not cell:
        return ""
    owner = cell.get("owner")
    if cell.get("kind") == "static method" and owner:
        return f"`{short(rows_by_id[owner]['cells'][lang]['symbol'])}::{short(cell['symbol'])}()`"
    return f"`{short(cell['symbol'])}()`"


def render_methods(data: dict[str, Any]) -> str:
    """One row per API endpoint, with the methods that send its request in each released SDK."""
    rows_by_id = {row["id"]: row for row in data["names"]["rows"]}
    spec = data["spec"]
    base = "/" + spec["servers"][0]["url"].split("://", 1)[1].split("/", 1)[1]
    endpoints = {
        operation["operationId"]: f"{method.upper()} {base}{path}"
        for path, item in spec["paths"].items()
        for method, operation in item.items()
        if isinstance(operation, dict) and "operationId" in operation
    }
    if set(endpoints) != set(METHODS_BY_OPERATION):
        msg = (
            f"the spec's operations {sorted(endpoints)} differ from METHODS_BY_OPERATION; "
            "update docs_tables.py"
        )
        raise ValueError(msg)
    languages = [lang for lang, _ in released(data)]
    rows = []
    for operation, ids in METHODS_BY_OPERATION.items():
        rows.append(
            [
                f"`{endpoints[operation]}`",
                *(
                    ", ".join(filter(None, (method_name(rows_by_id, i, lang) for i in ids)))
                    for lang in languages
                ),
            ]
        )
    for label, row_id in LOCAL_METHODS:
        rows.append([label, *(method_name(rows_by_id, row_id, lang) for lang in languages)])
    return table(["Endpoint", *(TITLES[lang] for lang in languages)], rows)


def render_lookalikes(data: dict[str, Any]) -> str:
    """The package names that look like AlsoAsked's but that AlsoAsked doesn't publish."""
    names = data["packages"]["lookalikesNotPublished"]
    listed = ", ".join(f"`{name}`" for name in names[:-1]) + f", or `{names[-1]}`"
    return f"AlsoAsked doesn't publish {listed}. Install only the packages in the table."


def render_shared(data: dict[str, Any]) -> dict[str, str]:
    """Return every shared table, by name."""
    rendered = {
        "packages": render_packages(data),
        "methods": render_methods(data),
        "lookalikes": render_lookalikes(data),
    }
    for name, text in rendered.items():
        found = [word for word in CONTRACT_WORDING if word in text.lower()]
        if found:
            msg = f"the docs table all/{name} has contract wording: {', '.join(found)}"
            raise ValueError(msg)
    return rendered


def sdks_json(data: dict[str, Any]) -> dict[str, Any]:
    """The released SDKs, for the docs site's llms.txt (tools/build-llms.mjs)."""
    return {
        "sdks": [
            {
                "language": TITLES[lang],
                "package": package["package"],
                "registry": package["registry"],
                "registryUrl": REGISTRY_URLS[package["registry"]].format(
                    package=package["package"]
                ),
                "install": package["install"],
                "import": import_line(data, lang),
                "requires": package["runtimes"],
                "repository": f"https://github.com/{package['repo']}",
            }
            for lang, package in released(data)
        ],
        "lookalikesNotPublished": data["packages"]["lookalikesNotPublished"],
    }
