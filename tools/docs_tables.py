"""Render the developer docs' tables from the contract data.

The docs pages hold these between `<!-- contract: <scope>/<name> -->` and `<!-- contract:end -->`,
and `snippets.py docs-shared` fills them (CONTRACT.md, "Docs pages"). A table holds facts only:
names, packages, endpoints and values. The contract's own wording (`chosenWhen`, `meaning`, the
framework notes) is written for SDK authors, so the docs pages say in their own words what the
facts mean.

Shared tables (scope `all`) cover every released SDK, for `sdks.md` and `errors.md`, and
`snippets.py docs-shared` fills them from a contract release. Language tables (scope `<language>`)
are for that SDK's page, and `snippets.py docs` fills them with the SDK's examples, from the
contract commit that the SDK pins. Standard-library Python, like `snippets.py`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools.contract import blocking_times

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
    "Go module proxy": "https://pkg.go.dev/{package}",
}
# The name a reader knows the registry's site by, where it differs from packages.json's registry.
REGISTRY_LABELS = {"Go module proxy": "pkg.go.dev"}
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
# The guide page that shows each method in use, for an SDK page's methods table.
METHOD_GUIDES = (
    ("op.performSearch", "POST /search", "perform-a-search.md", "Perform a search"),
    ("op.startSearch", "POST /search", "searches.md", "Synchronous and asynchronous searches"),
    (
        "helper.waitForSearch",
        "GET /search/{searchId}",
        "searches.md",
        "Synchronous and asynchronous searches",
    ),
    ("op.getSearch", "GET /search/{searchId}", "search-results.md", "Search results"),
    ("op.listSearches", "GET /search", "search-history.md", "Search history"),
    ("helper.iterateSearches", "GET /search", "search-history.md", "Search history"),
    ("op.deleteSearch", "DELETE /search/{searchId}", "search-history.md", "Search history"),
    ("op.getAccount", "GET /account", "account.md", "Account"),
    ("helper.newIdempotencyKey", None, "retry-a-search-safely.md", "Retry a search safely"),
    ("helper.verifyWebhook", None, "verify-webhook-signatures.md", "Verify webhook signatures"),
)
# The client and call options, with what each one does in the docs' words. `{wait}` and `{perform}`
# are the language's names for waitForSearch and performSearch.
OPTION_MEANINGS = {
    "option.environment": (
        "The API that the API key must be for: sandbox or live. A key for the other API fails "
        "with a configuration error before any request. Use it in tests."
    ),
    "option.baseUrl": "Another server for the requests, for example a mock server.",
    "option.requestTimeout": (
        "How long each request attempt may take, including the response headers and body."
    ),
    "option.maxRetries": (
        "How many times to send a request again after no response, a `5xx` status code, or a "
        "`429 Too Many Requests` response. `0` turns retries off."
    ),
    "option.maxRetryWait": (
        "The longest wait in the `Retry-After` header of a `429 Too Many Requests` response that "
        "the SDK waits out before it sends the request again. A longer wait ends the call with "
        "the rate limit error."
    ),
    "option.httpClient": (
        "Your own HTTP client, for a proxy, your own certificate authorities, or a mock in tests."
    ),
    "option.fetch": "Another name for the HTTP client option. Pass one or the other, not both.",
    "option.userAgentSuffix": "Text that the SDK adds to the `User-Agent` header.",
    "option.logger": (
        "Your logger, which gets a debug message for each request attempt, retry, and "
        "response. The messages never include the API key, the webhook signing key, or a "
        "request or response body."
    ),
    "option.dangerouslyAllowBrowser": (
        "Lets you create the client where the SDK detects a browser, for example in a test that "
        "runs in jsdom or happy-dom. Never pass it in code that runs in a browser, because the "
        "browser would get your API key."
    ),
    "call.waitTimeout": "How long {perform} and {wait} wait for the search to complete.",
    "call.deadline": "The longest time that one call can take, retries included.",
    "call.cancellation": "{cancellation}",
}
# What stops a call, in each language that has a cancellation parameter or option.
CANCELLATION_MEANINGS = {
    "typescript": "An `AbortSignal` that stops the call.",
    "dotnet": "A `CancellationToken` that stops the call.",
    "go": "The `context.Context` whose deadline or cancellation stops the call.",
}
DURATION_OPTIONS = (
    "option.requestTimeout",
    "option.maxRetryWait",
    "call.waitTimeout",
    "call.deadline",
)
DURATION_UNITS = {"typescript": ("milliseconds", 1000)}
# Client options that one call can also set (CONTRACT.md, per-call overrides): the option's
# row, and the call row whose symbol sets it for one call.
PER_CALL_OPTIONS = {
    "option.requestTimeout": "call.requestTimeout",
    "option.maxRetries": "call.maxRetries",
    "option.maxRetryWait": "call.maxRetryWait",
}
# How each language sets a per-call option, where it isn't a same-named argument of each call.
PER_CALL_FORMS = {
    "dotnet": "The client, or one call in `RequestOptions`",
    "rust": "The client, or a copy of the client from `{symbol}()`",
    "go": "The client, or one call with `{symbol}`",
}
RETRYABLE = {
    True: "Yes",
    False: "No",
    "see the subclass": "Depends on the subclass",
    "true for 5xx except 525 and 526, else false": (
        "Yes for a `5xx` status code other than `525` and `526`"
    ),
}
INSTALL_FENCE = "sh"
# Text that belongs to the contract, not to a docs page.
CONTRACT_WORDING = ("plan section", "(p)", "checked 20", "proposed")


def load(conformance: Path = HERE) -> dict[str, Any]:
    """Read the contract data and the spec copy that the tables use."""
    contract = conformance / "contract"
    return {
        "packages": json.loads((contract / "packages.json").read_text(encoding="utf-8")),
        "names": json.loads((contract / "names.json").read_text(encoding="utf-8")),
        "defaults": json.loads((contract / "defaults.json").read_text(encoding="utf-8")),
        "errors": json.loads((contract / "errors.json").read_text(encoding="utf-8")),
        "spec": json.loads((conformance / "spec" / "openapi.json").read_text(encoding="utf-8")),
    }


def load_at(conformance: Path, commit: str) -> dict[str, Any]:
    """Read the same files as `load()`, as they are at a commit of the conformance repo."""
    import subprocess  # noqa: PLC0415 - only the docs sync reads an older commit

    def read(path: str) -> Any:  # noqa: ANN401 - JSON
        done = subprocess.run(  # noqa: S603 - fixed git arguments
            ["git", "-C", str(conformance), "show", f"{commit}:{path}"],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        if done.returncode != 0:
            msg = f"git show {commit[:12]}:{path} failed: {done.stderr.strip()}"
            raise ValueError(msg)
        return json.loads(done.stdout)

    return {
        "packages": read("contract/packages.json"),
        "names": read("contract/names.json"),
        "defaults": read("contract/defaults.json"),
        "errors": read("contract/errors.json"),
        "spec": read("spec/openapi.json"),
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
    "go": 'import alsoasked "{package_import}"',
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
        label = REGISTRY_LABELS.get(package["registry"], package["registry"])
        rows.append(
            [
                TITLES[lang],
                f"`{package['install']}`",
                f"`{import_line(data, lang)}`",
                package["runtimes"],
                f"[`{package['package']}` on {label}]({registry})",
                f"[{package['repo']}](https://github.com/{package['repo']})",
            ]
        )
    return table(["SDK", "Install", "Import", "Requires", "Package", "Source code"], rows)


def short(symbol: str) -> str:
    """Drop the module or namespace: `alsoasked.verify_webhook` -> `verify_webhook`."""
    return symbol.replace("\\", ".").replace("::", ".").rsplit(".", 1)[-1]


# How a language writes a static method after its class, where it isn't `::` (PHP).
STATIC_SEPARATORS = {"dotnet": "."}


def method_name(rows_by_id: dict[str, Any], row_id: str, lang: str) -> str:
    """Return how a page writes a method: `get_account()`, `Webhooks::verify()`."""
    cell = rows_by_id[row_id]["cells"].get(lang)
    if not cell:
        return ""
    owner = cell.get("owner")
    if cell.get("kind") == "static method" and owner:
        separator = STATIC_SEPARATORS.get(lang, "::")
        owner_name = short(rows_by_id[owner]["cells"][lang]["symbol"])
        return f"`{owner_name}{separator}{short(cell['symbol'])}()`"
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


def render_shared(data: dict[str, Any]) -> dict[str, str]:
    """Return every shared table, by name."""
    return check_wording(
        "all",
        {
            "packages": render_packages(data),
            "methods": render_methods(data),
            "errors": render_error_map(data),
        },
    )


def symbol_of(rows_by_id: dict[str, Any], row_id: str, lang: str) -> str:
    """Return a row's symbol in one language, or an empty string."""
    cell = rows_by_id.get(row_id, {}).get("cells", {}).get(lang)
    return cell["symbol"] if cell and cell.get("symbol") else ""


def render_install(data: dict[str, Any], lang: str) -> str:
    """The install command as a code block, then what the SDK needs."""
    package = data["packages"]["packages"][lang]
    return f"```{INSTALL_FENCE}\n{package['install']}\n```\n\nThe SDK needs {package['runtimes']}."


def render_language_methods(data: dict[str, Any], lang: str) -> str:
    """One row per method: the request it sends and the guide page that shows it."""
    rows_by_id = {row["id"]: row for row in data["names"]["rows"]}
    base = "/" + data["spec"]["servers"][0]["url"].split("://", 1)[1].split("/", 1)[1]
    rows = []
    for row_id, endpoint, page, title in METHOD_GUIDES:
        name = method_name(rows_by_id, row_id, lang)
        if not name:
            msg = f"names.json has no {lang} name for {row_id}"
            raise ValueError(msg)
        method, _, path = (endpoint or "").partition(" ")
        sends = f"`{method} {base}{path}`" if endpoint else "No request"
        rows.append([name, sends, f"[{title}](./{page})"])
    return table(["Method", "Request", "Guide"], rows)


def duration(value: float, lang: str) -> str:
    """Return a duration in seconds in the language's unit."""
    factor = DURATION_UNITS.get(lang, ("seconds", 1))[1]
    return number(value * factor)


def number(value: float) -> str:
    """Write a number as the docs do: `1,200`, `0.5`."""
    return f"{int(value):,}" if float(value).is_integer() else f"{value:,}"


# The HTTP client a language uses when none is passed, where the SDK doesn't create one itself.
HTTP_CLIENT_DEFAULTS = {"typescript": "The runtime's `fetch`"}


def render_options(data: dict[str, Any], lang: str) -> str:
    """The client options, then the call options, with defaults in the language's units."""
    rows_by_id = {row["id"]: row for row in data["names"]["rows"]}
    defaults = {entry["name"]: entry["default"] for entry in data["defaults"]["options"]}
    unit = DURATION_UNITS.get(lang, ("seconds", 1))[0]
    perform = method_name(rows_by_id, "op.performSearch", lang)
    wait = method_name(rows_by_id, "helper.waitForSearch", lang)
    from_key = "Taken from the API key"
    special = {
        "option.environment": from_key,
        "option.baseUrl": from_key,
        "option.httpClient": HTTP_CLIENT_DEFAULTS.get(lang, "Created by the SDK"),
        "option.userAgentSuffix": "None",
        "option.fetch": HTTP_CLIENT_DEFAULTS.get(lang, "Created by the SDK"),
        "option.logger": "None",
        "option.dangerouslyAllowBrowser": "`false`",
        "call.deadline": "None",
        "call.cancellation": "None",
    }
    rows = []
    for row_id, meaning in OPTION_MEANINGS.items():
        name = symbol_of(rows_by_id, row_id, lang)
        if not name:
            continue
        key = row_id.split(".", 1)[1]
        if row_id in special:
            default = special[row_id]
        elif row_id == "option.requestTimeout":
            value = defaults[key]
            default = (
                f"{duration(value['other'], lang)}, or "
                f"{duration(value['synchronousPerformSearchPost'], lang)} "
                f"for {perform} with one term"
                if isinstance(value, dict)
                else duration(value, lang)
            )
        elif row_id in DURATION_OPTIONS:
            default = duration(defaults[key], lang)
        else:
            default = number(defaults[key])
        if row_id == "call.waitTimeout":
            where = f"{perform} and {wait}"
        elif row_id.startswith("call."):
            where = "Each call"
        elif row_id in PER_CALL_OPTIONS and symbol_of(rows_by_id, PER_CALL_OPTIONS[row_id], lang):
            call_symbol = short(symbol_of(rows_by_id, PER_CALL_OPTIONS[row_id], lang))
            where = PER_CALL_FORMS.get(lang, "The client, or one call").format(symbol=call_symbol)
        else:
            where = "The client"
        rows.append(
            [
                f"`{short(name)}`",
                where,
                default,
                meaning.format(
                    perform=perform, wait=wait, cancellation=CANCELLATION_MEANINGS.get(lang, "")
                ),
            ]
        )
    return table(["Option", "Set on", f"Default (times in {unit})", "What it does"], rows)


def error_types(data: dict[str, Any]) -> dict[str, list[str]]:
    """Return the API error types that each error class stands for."""
    found: dict[str, list[str]] = {}
    for error_type, name in data["errors"]["types"].items():
        found.setdefault(name, []).append(error_type)
    return found


def type_list(types: list[str]) -> str:
    """Write error types as code, and a status fallback (`or any ...`) as words after them."""
    codes = [f"`{t}`" for t in types if not t.startswith("or ")]
    words = [t for t in types if t.startswith("or ")]
    return " ".join([", ".join(codes), *words]).strip()


def error_name(rows_by_id: dict[str, Any], row_id: str, lang: str) -> str:
    """Return how a page writes an error: `RateLimitError`, or `ErrorKind::RateLimit` in Rust."""
    cell = rows_by_id.get(row_id, {}).get("cells", {}).get(lang) or {}
    name = short(cell.get("symbol") or "")
    owner = cell.get("owner")
    if name and cell.get("kind") == "enum variant" and owner:
        return f"{short(rows_by_id[owner]['cells'][lang]['symbol'])}::{name}"
    return name


def render_errors(data: dict[str, Any], lang: str) -> str:
    """One row per error class: its parent, its API error types, and whether to retry.

    A language whose errors are the variants of one enum (Rust's `ErrorKind`) has no parents, so its
    table has no parent column.
    """
    rows_by_id = {row["id"]: row for row in data["names"]["rows"]}
    types = error_types(data)
    fallback = data["errors"]["classification"]["untypedFallback"].split()[0]
    classification = data["errors"]["classification"]
    # A contract before v1.3.0 has statusFallbacks: the status decided the class only untyped.
    by_status = classification.get("statusClasses")
    words = "whatever its type" if by_status is not None else "without an error type"
    for status, name in (by_status or classification.get("statusFallbacks", {})).items():
        if not status.startswith("$"):
            types.setdefault(name, []).append(f"or any `{status}` response, {words}")
    flat = any(
        (rows_by_id.get(f"error.{entry['name']}", {}).get("cells", {}).get(lang) or {}).get("kind")
        == "enum variant"
        for entry in data["errors"]["classes"]
    )
    rows = []
    for entry in data["errors"]["classes"]:
        name = error_name(rows_by_id, f"error.{entry['name']}", lang)
        if not name:
            continue
        retryable = RETRYABLE[entry["retryable"]]
        if flat and entry["retryable"] == "see the subclass":
            retryable = "Depends on the kind"
        parent = error_name(rows_by_id, f"error.{entry['parent']}", lang) if entry["parent"] else ""
        rows.append(
            [
                f"`{name}`",
                *([] if flat else [f"`{parent}`" if parent else "None"]),
                type_list(types.get(entry["name"], []))
                or ("Any other error response" if entry["name"] == fallback else "None"),
                retryable,
            ]
        )
    if flat:
        return table(["Error kind", "API error types", "Retryable"], rows)
    return table(["Error class", "Parent", "API error types", "Retryable"], rows)


def render_error_map(data: dict[str, Any]) -> str:
    """One row per API error type, with the error class of each released SDK, for errors.md."""
    rows_by_id = {row["id"]: row for row in data["names"]["rows"]}
    langs = [lang for lang, _ in released(data)]
    rows = []
    for error_type, name in data["errors"]["types"].items():
        rows.append(
            [f"`{error_type}`"]
            + [f"`{error_name(rows_by_id, f'error.{name}', lang)}`" for lang in langs]
        )
    outcome = "SearchOutcomeUnknownError"
    for error_type in data["errors"]["unmapped"]:
        rows.append(
            [f"`{error_type}`"]
            + [
                f"Retried; then `{error_name(rows_by_id, f'error.{outcome}', lang)}`"
                for lang in langs
            ]
        )
    return table(["Error type"] + [TITLES[lang] for lang in langs], rows)


def render_blocking(data: dict[str, Any], lang: str) -> str:
    """The longest time each call can take with the default options."""
    rows_by_id = {row["id"]: row for row in data["names"]["rows"]}
    times = blocking_times(data["defaults"])
    names = [
        ("op.getAccount", "op.listSearches", "op.getSearch", "op.deleteSearch"),
        ("op.startSearch",),
        ("op.performSearch",),
        ("op.performSearch", "helper.waitForSearch"),
    ]
    suffix = ["", "", " with one term, to the response", ", the whole call"]
    if len(times) != len(names):
        msg = "tools/contract.py blocking_times() changed its rows; update docs_tables.py"
        raise ValueError(msg)
    rows = []
    for ids, extra, (_, seconds) in zip(names, suffix, times, strict=True):
        names_here = [method_name(rows_by_id, row_id, lang) for row_id in ids]
        joiner = " and " if len(names_here) == 2 else ", and "  # noqa: PLR2004 - no comma for two
        calls = (
            ", ".join(names_here[:-1]) + (joiner if len(names_here) > 1 else "") + names_here[-1]
        )
        rows.append(
            [calls + extra, f"{number(seconds)} seconds (about {round(seconds / 60, 1):g} minutes)"]
        )
    return table(["Call", "Longest time with the default options"], rows)


def check_wording(scope: str, rendered: dict[str, str]) -> dict[str, str]:
    """Refuse a table with the contract's own wording."""
    for name, text in rendered.items():
        found = [word for word in CONTRACT_WORDING if word in text.lower()]
        if found:
            msg = f"the docs table {scope}/{name} has contract wording: {', '.join(found)}"
            raise ValueError(msg)
    return rendered


def render_language(data: dict[str, Any], lang: str) -> dict[str, str]:
    """Return every table of one SDK's page, by name."""
    return check_wording(
        lang,
        {
            "install": render_install(data, lang),
            "methods": render_language_methods(data, lang),
            "options": render_options(data, lang),
            "errors": render_errors(data, lang),
            "blocking": render_blocking(data, lang),
        },
    )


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
    }
