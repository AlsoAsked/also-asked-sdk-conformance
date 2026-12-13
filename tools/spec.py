"""Pin the bundled OpenAPI spec and derive the model and request manifests, locales and Vale style.

Usage:
    python tools/spec.py pin --git <spec repo checkout> --commit <sha>
    python tools/spec.py check

`pin` reads the files at the commit with `git show`, so it never touches the checkout's working
tree. It needs PyYAML (a locked dev dependency), because the spec repo keeps its bundle as YAML.
`check` is standard-library only: it re-derives every generated file from the committed inputs and
fails on any difference.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.common import ROOT, CheckError, load_json, sha256_bytes, write_json
from tools.expand import ExpandError, pointer_get

SPEC_DIR = ROOT / "spec"
SPEC_REPOSITORY = "AlsoAsked/also-asked-api-specification"
BUNDLE_PATH = "openapi/openapi.yaml"
COPIED_TREES = ("style/termbase.yaml", "vale/")
SDK_STYLE_DIR = ROOT / "shared" / "vale" / "AlsoAskedSDK"

# Swaps in the spec's term rule that are correct language words in SDK docs (contract).
SDK_DROPPED_SWAPS = ("'propert(?:y|ies)'", "'attributes?'", "'keywords?'", "'flags?'")

# Regions that must leave the spec before locales.json is first generated (contract (i)).
REGIONS_TO_DROP = ("cu", "kp")

# Wire schema of each model. `None` marks models that are built from headers or other models.
MODEL_SCHEMAS: dict[str, str] = {
    "Search": "SearchRequestResults",
    "SearchSummary": "SearchRequest",
    "SearchPage": "PaginatedSearchRequests",
    "Query": "SearchQuery",
    "Result": "SearchResult",
    "Account": "Account",
}

ENUM_NAMES = {
    ("Account", "plan_type"): "PlanType",
    ("Search", "status"): "SearchStatus",
    ("SearchSummary", "status"): "SearchStatus",
    ("Query", "status"): "QueryStatus",
    ("Search", "language"): "Language",
    ("SearchSummary", "language"): "Language",
    ("Search", "region"): "Region",
    ("SearchSummary", "region"): "Region",
    ("WebhookEvent", "event_type"): "WebhookEventType",
    ("WebhookEvent", "environment"): "Environment",
}

REF_MODELS = {
    "SearchRequestResults": "Search",
    "SearchRequest": "SearchSummary",
    "SearchQuery": "Query",
    "SearchResult": "Result",
}

# Recorded exceptions to the field-name rule (contract). Everything else is camelCase of the
# wire name.
RENAMES = {
    ("Account", "web_credits"): "planCredits",
    ("Account", "api_credits"): "payAsYouGoCredits",
}
COORDINATE_MODELS = ("Search", "SearchSummary")


def camel(name: str) -> str:
    """Convert a snake_case wire name to its camelCase concept name."""
    head, *rest = name.split("_")
    return head + "".join(part[:1].upper() + part[1:] for part in rest)


def _resolve(spec: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if isinstance(ref, str):
        return _resolve(spec, spec["components"]["schemas"][ref.rsplit("/", 1)[-1]])
    return schema


def _variants(schema: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    """Split a schema into its non-null variants and whether null is allowed."""
    nullable = False
    variants: list[dict[str, Any]] = []
    if "anyOf" in schema:
        for option in schema["anyOf"]:
            if option.get("type") == "null":
                nullable = True
            else:
                variants.append(option)
        return variants, nullable
    kind = schema.get("type")
    if isinstance(kind, list):
        nullable = "null" in kind
        rest = [k for k in kind if k != "null"]
        variants.append({**schema, "type": rest[0]})
        return variants, nullable
    variants.append(schema)
    return variants, nullable


def _type_of(model: str, wire: str, schema: dict[str, Any]) -> dict[str, Any]:  # noqa: PLR0911 - one return per case
    ref = schema.get("$ref")
    if isinstance(ref, str):
        name = ref.rsplit("/", 1)[-1]
        return {"kind": "model", "name": REF_MODELS.get(name, name)}
    if "enum" in schema:
        return {"kind": "enum", "name": ENUM_NAMES[(model, wire)], "values": list(schema["enum"])}
    kind = schema.get("type")
    if kind == "array":
        items, _ = _variants(schema["items"])
        return {"kind": "list", "items": _type_of(model, wire, items[0])}
    if kind == "string":
        return {"kind": "datetime"} if schema.get("format") == "date-time" else {"kind": "string"}
    if kind == "integer":
        return {"kind": "integer", "format": schema.get("format", "int64")}
    if kind == "number":
        return {"kind": "number", "format": schema.get("format", "double")}
    if kind == "boolean":
        return {"kind": "boolean"}
    msg = f"{model}.{wire}: unsupported schema {schema}"
    raise CheckError(msg)


TYPE_DEFAULTS: dict[str, object] = {
    "string": "",
    "enum": "",
    "boolean": False,
    "integer": 0,
    "number": 0,
    "datetime": "1970-01-01T00:00:00Z",
}


def missing_value(field_type: dict[str, Any], *, nullable: bool, wire: str) -> object:
    """Return what a missing field decodes to (CONTRACT.md "Decoding", owner decision 2026-12-06).

    A field the spec makes nullable decodes to null. A non-nullable one decodes to its type's
    default: "" for strings and enums (open enums keep the raw string), false, 0, an empty list,
    and the Unix epoch for timestamps. `id` is the one field whose absence fails decoding.
    """
    if wire == "id":
        return "error"
    kind = field_type["kind"]
    if kind == "list":
        return []
    if nullable:
        return None
    return TYPE_DEFAULTS.get(kind)


def _field(model: str, wire: str, schema: dict[str, Any], *, required: bool) -> dict[str, Any]:
    variants, nullable = _variants(schema)
    field_type = _type_of(model, wire, variants[0])
    missing = missing_value(field_type, nullable=nullable, wire=wire)
    return {
        "wire": wire,
        "concept": RENAMES.get((model, wire), camel(wire)),
        "type": field_type,
        "wireNullable": nullable,
        "alwaysPresent": required,
        "missing": missing,
        "modelNullable": missing is None,
        **({"rename": "recorded exception, contract"} if (model, wire) in RENAMES else {}),
    }


def _json_types(
    spec: dict[str, Any], schema: dict[str, Any], pointer: str, out: dict[str, str]
) -> None:
    """Record the JSON type of a request schema and of everything inside it, by JSON pointer.

    An array's items sit at `<pointer>/*`. A nullable field records its other type.
    """
    variants, _ = _variants(_resolve(spec, schema))
    node = _resolve(spec, variants[0])
    kind = node.get("type")
    if not isinstance(kind, str):
        msg = f"request field {pointer or '/'} has no single JSON type: {node}"
        raise CheckError(msg)
    if pointer:
        out[pointer] = kind
    if kind == "object":
        for name, child in node.get("properties", {}).items():
            _json_types(spec, child, f"{pointer}/{name}", out)
    elif kind == "array":
        _json_types(spec, node["items"], f"{pointer}/*", out)


def build_requests(spec: dict[str, Any]) -> dict[str, Any]:
    """Build the request manifest: each request field's JSON type (review, spike F-09).

    Runners compare a JSON request body field by field, `number` fields by value (0 equals 0.0)
    and `integer` fields only as integers, so they need each field's type; this file gives it
    without parsing OpenAPI. Query parameters are listed too.
    """
    operations: dict[str, Any] = {}
    for path, item in spec["paths"].items():
        for method, operation in item.items():
            if not isinstance(operation, dict) or "responses" not in operation:
                continue
            entry: dict[str, Any] = {"operationId": operation.get("operationId")}
            query: dict[str, str] = {}
            for parameter in operation.get("parameters", []):
                resolved = (
                    pointer_get(spec, parameter["$ref"]) if "$ref" in parameter else parameter
                )
                if resolved.get("in") == "query":
                    query[resolved["name"]] = _resolve(spec, resolved["schema"])["type"]
            if query:
                entry["query"] = query
            body = operation.get("requestBody")
            if body is not None:
                body = pointer_get(spec, body["$ref"]) if "$ref" in body else body
                body_types: dict[str, str] = {}
                _json_types(spec, body["content"]["application/json"]["schema"], "", body_types)
                entry["body"] = body_types
            if "query" in entry or "body" in entry:
                operations[f"{method.upper()} {path}"] = entry
    return {
        "$comment": (
            "Generated by `python tools/spec.py derive` from spec/openapi.json. Do not edit. Each "
            "request field's JSON type, by JSON pointer into the body (array items at /*), so "
            'runners compare request bodies without parsing OpenAPI (CONTRACT.md, "Scenario '
            'sources").'
        ),
        "operations": operations,
    }


def build_models(spec: dict[str, Any]) -> dict[str, Any]:
    """Build the model manifest (contract) from the bundled spec."""
    schemas = spec["components"]["schemas"]
    models: dict[str, Any] = {}
    for model, schema_name in MODEL_SCHEMAS.items():
        schema = schemas[schema_name]
        required = set(schema.get("required", []))
        fields = [
            _field(model, wire, prop, required=wire in required)
            for wire, prop in schema["properties"].items()
        ]
        entry: dict[str, Any] = {"wireSchema": schema_name, "fields": fields}
        if model in COORDINATE_MODELS:
            entry["fields"] = [f for f in fields if f["wire"] not in {"latitude", "longitude"}]
            entry["fields"].insert(
                3,
                {
                    "wire": ["latitude", "longitude"],
                    "concept": "coordinates",
                    "type": {"kind": "model", "name": "Coordinates"},
                    "wireNullable": True,
                    "alwaysPresent": True,
                    "missing": None,
                    "modelNullable": True,
                    "rename": (
                        "recorded exception, contract: set only when both are non-null"
                    ),
                },
            )
        models[model] = entry

    errors_items = schemas["ValidationError"]["properties"]["errors"]["items"]
    models["FieldError"] = {
        "wireSchema": "ValidationError.errors[]",
        "fields": [
            _field("FieldError", wire, prop, required=wire in set(errors_items["required"]))
            for wire, prop in errors_items["properties"].items()
        ],
    }

    event = schemas["SearchStatusChangedEvent"]["allOf"][0]
    models["WebhookEvent"] = {
        "wireSchema": "SearchStatusChangedEvent",
        "envelope": "recorded exception, contract",
        "fields": [
            {
                "wire": "event_id",
                "concept": "eventId",
                "type": {"kind": "string"},
                "wireNullable": False,
                "alwaysPresent": True,
                "missing": None,
                "modelNullable": True,
                "rename": "null for a v1 body",
            },
            {
                "wire": None,
                "concept": "format",
                "type": {"kind": "enum", "name": "WebhookFormat", "values": ["v1", "v1.1"]},
                "wireNullable": False,
                "alwaysPresent": True,
                "missing": "derived",
                "modelNullable": False,
                "rename": "derived: v1.1 when event_id is present, else v1",
            },
            {
                **_field(
                    "WebhookEvent", "event_type", event["properties"]["event_type"], required=True
                ),
                "concept": "type",
                "missing": None,
                "modelNullable": True,
                "rename": "recorded exception: event_type becomes type; null for a v1 body",
            },
            {
                **_field(
                    "WebhookEvent", "environment", event["properties"]["environment"], required=True
                ),
                "missing": None,
                "modelNullable": True,
                "rename": "null for a v1 body",
            },
            {
                "wire": "*",
                "concept": "search",
                "type": {"kind": "model", "name": "Search"},
                "wireNullable": False,
                "alwaysPresent": True,
                "missing": "the remaining fields, decoded as Search",
                "modelNullable": False,
                "rename": "recorded exception: the remaining fields become search",
            },
        ],
    }
    headers = spec["components"]["headers"]
    models["Coordinates"] = {
        "wireSchema": None,
        "fields": [
            {
                "wire": "latitude",
                "concept": "latitude",
                "type": {"kind": "number", "format": "double"},
            },
            {
                "wire": "longitude",
                "concept": "longitude",
                "type": {"kind": "number", "format": "double"},
            },
        ],
    }
    models["RateLimit"] = {
        "wireSchema": None,
        "fromHeaders": True,
        "fields": [
            {
                "wire": "X-RateLimit-Limit",
                "concept": "limit",
                "type": _header_type(headers, "X-RateLimit-Limit"),
            },
            {
                "wire": "X-RateLimit-Remaining",
                "concept": "remaining",
                "type": _header_type(headers, "X-RateLimit-Remaining"),
            },
            {
                "wire": "X-RateLimit-Reset",
                "concept": "resetAt",
                "type": {"kind": "datetime", "from": "Unix seconds"},
            },
        ],
        "absentWhen": "any of the three headers is missing or not an integer",
    }
    models["ResponseMeta"] = {
        "wireSchema": None,
        "fromHeaders": True,
        "fields": [
            {
                "wire": "X-Request-Id",
                "concept": "requestId",
                "type": {"kind": "string"},
                "optional": True,
            },
            {"wire": "CF-Ray", "concept": "rayId", "type": {"kind": "string"}, "optional": True},
            {
                "wire": "X-AlsoAsked-Credits",
                "concept": "credits",
                "type": _header_type(headers, "X-AlsoAsked-Credits"),
                "optional": True,
            },
            {
                "wire": "X-RateLimit-*",
                "concept": "rateLimit",
                "type": {"kind": "model", "name": "RateLimit"},
                "optional": True,
            },
            {
                "wire": "Idempotency-Key (request)",
                "concept": "idempotencyKey",
                "type": {"kind": "string"},
                "optional": True,
                "searchesOnly": True,
            },
            {
                "wire": "Idempotent-Replayed",
                "concept": "replayed",
                "type": {"kind": "boolean"},
                "searchesOnly": True,
                "missing": False,
            },
        ],
    }
    return {
        "$comment": "Generated by tools/spec.py from spec/openapi.json. Do not edit.",
        "models": models,
    }


def _header_type(headers: dict[str, Any], name: str) -> dict[str, Any]:
    schema = headers[name]["schema"]
    return {"kind": schema["type"], "format": schema.get("format", "int64")}


def build_locales(spec: dict[str, Any], names: dict[str, dict[str, str]]) -> dict[str, Any]:
    """Build locales.json: codes from the spec, English names from locale-names.json."""
    options = spec["components"]["schemas"]["SearchRequestOptions"]["properties"]
    result: dict[str, Any] = {
        "$comment": (
            "Generated by tools/spec.py from spec/openapi.json and spec/locale-names.json. "
            "Do not edit."
        )
    }
    for kind in ("language", "region"):
        codes: list[str] = options[kind]["enum"]
        missing = [code for code in codes if code not in names[kind]]
        if missing:
            msg = f"spec/locale-names.json has no {kind} name for: {', '.join(missing)}"
            raise CheckError(msg)
        result[kind] = {
            "default": options[kind]["default"],
            "codes": [{"code": code, "name": names[kind][code]} for code in codes],
        }
    return result


def regions_waiting(spec: dict[str, Any]) -> list[str]:
    """Return the regions that still have to leave the spec before locales.json can be generated."""
    codes = spec["components"]["schemas"]["SearchRequestOptions"]["properties"]["region"]["enum"]
    return [code for code in REGIONS_TO_DROP if code in codes]


def build_sdk_terms(terms_yml: str) -> str:
    """Return the SDK variant of the spec's AlsoAsked/Terms.yml (contract)."""
    lines = terms_yml.splitlines()
    kept = [
        line
        for line in lines
        if not line.lstrip().startswith("#")
        and not any(line.strip().startswith(swap + ":") for swap in SDK_DROPPED_SWAPS)
    ]
    for swap in SDK_DROPPED_SWAPS:
        if not any(line.strip().startswith(swap + ":") for line in lines):
            msg = f"the spec's Terms.yml no longer has the swap {swap}; review the SDK variant"
            raise CheckError(msg)
    header = (
        "# Generated by tools/spec.py from spec/vale/AlsoAsked/Terms.yml without the swaps\n"
        "# for property, attribute, keyword and flag, which are language words in SDK docs.\n"
        "# Do not edit.\n"
    )
    return header + "\n".join(kept) + "\n"


SDK_PACKAGE_INI = """\
# The SDK variant of the spec repo's AlsoAsked Vale style, as a Vale package
# directory. Generated by tools/spec.py. Do not edit.
[*.md]
BasedOnStyles = AlsoAsked
"""


def derived_files() -> dict[Path, str | object]:
    """Return every file derived from the committed spec inputs, keyed by path.

    JSON files map to their parsed value, so the check compares meaning and Biome owns their layout.
    Text files map to their exact text.
    """
    spec = load_json(SPEC_DIR / "openapi.json")
    out: dict[Path, str | object] = {
        SPEC_DIR / "models.json": build_models(spec),
        SPEC_DIR / "requests.json": build_requests(spec),
    }
    if not regions_waiting(spec):
        out[SPEC_DIR / "locales.json"] = build_locales(
            spec, load_json(SPEC_DIR / "locale-names.json")
        )
    terms = (SPEC_DIR / "vale" / "AlsoAsked" / "Terms.yml").read_text(encoding="utf-8")
    out[SDK_STYLE_DIR / "styles" / "AlsoAsked" / "Terms.yml"] = build_sdk_terms(terms)
    out[SDK_STYLE_DIR / "styles" / "AlsoAsked" / "SelfContained.yml"] = (
        SPEC_DIR / "vale" / "AlsoAsked" / "SelfContained.yml"
    ).read_text(encoding="utf-8")
    out[SDK_STYLE_DIR / ".vale.ini"] = SDK_PACKAGE_INI
    return out


def _git_show(repo: Path, commit: str, path: str) -> bytes:
    return subprocess.run(  # noqa: S603 - fixed git arguments
        ["git", "-C", str(repo), "show", f"{commit}:{path}"],  # noqa: S607
        check=True,
        capture_output=True,
    ).stdout


def _git_tree(repo: Path, commit: str, path: str) -> list[str]:
    out = subprocess.run(  # noqa: S603 - fixed git arguments
        ["git", "-C", str(repo), "ls-tree", "-r", "--name-only", commit, path],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def pin(repo: Path, commit: str) -> None:
    """Copy the bundle, termbase and Vale styles at `commit` into spec/, then derive the rest."""
    import yaml  # noqa: PLC0415 - only `pin` needs PyYAML

    full = subprocess.run(  # noqa: S603 - fixed git arguments
        ["git", "-C", str(repo), "rev-parse", "--verify", f"{commit}^{{commit}}"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    bundle = _git_show(repo, full, BUNDLE_PATH)
    files = {BUNDLE_PATH: sha256_bytes(bundle)}
    write_json(SPEC_DIR / "openapi.json", yaml.safe_load(bundle))
    for tree in COPIED_TREES:
        for name in _git_tree(repo, full, tree):
            data = _git_show(repo, full, name)
            target = SPEC_DIR / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            files[name] = sha256_bytes(data)
    write_json(
        SPEC_DIR / "SOURCE.json",
        {
            "repository": SPEC_REPOSITORY,
            "commit": full,
            "bundle": BUNDLE_PATH,
            "openapiJsonCanonicalSha256": canonical_sha256(load_json(SPEC_DIR / "openapi.json")),
            "files": files,
        },
    )
    _write_derived()
    waiting = regions_waiting(load_json(SPEC_DIR / "openapi.json"))
    if waiting:
        print(  # noqa: T201
            f"locales.json not generated: the spec still lists {', '.join(waiting)} "
            "(contract (i))."
        )


def _write_derived() -> None:
    for path, value in derived_files().items():
        if isinstance(value, str):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value, encoding="utf-8", newline="\n")
        else:
            write_json(path, value)


def canonical_sha256(value: object) -> str:
    """Return the SHA-256 of a JSON value in canonical form: sorted keys, no spaces, UTF-8."""
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256_bytes(text.encode("utf-8"))


def _environment_problems(spec: dict[str, Any], defaults: dict[str, Any]) -> list[str]:
    """Each inferred base URL is the spec's server URL, and each key prefix is in its key scheme."""
    problems = []
    schemes = spec.get("components", {}).get("securitySchemes", {})
    described = " ".join(str(scheme.get("description", "")) for scheme in schemes.values())
    for entry in defaults.get("environments", []):
        label = f"contract/defaults.json environments {entry['name']}"
        try:
            url = pointer_get(spec, entry["spec"])
        except ExpandError:
            problems.append(f"{label}: {entry['spec']} doesn't resolve")
        else:
            if url != entry["baseUrl"]:
                problems.append(f"{label}: baseUrl is {entry['baseUrl']!r}; the spec says {url!r}")
        if f"`{entry['keyPrefix']}`" not in described:
            problems.append(
                f"{label}: the spec's security schemes don't name the key prefix "
                f"`{entry['keyPrefix']}`"
            )
    return problems


def check_contract(
    spec: dict[str, Any],
    defaults: dict[str, Any] | None = None,
    errors: dict[str, Any] | None = None,
) -> list[str]:
    """Return where contract/defaults.json and contract/errors.json disagree with the spec.

    That covers the server defaults, the inferred base URLs and key prefixes, and the error types.
    """
    problems = []
    defaults = defaults or load_json(ROOT / "contract" / "defaults.json")
    errors = errors or load_json(ROOT / "contract" / "errors.json")
    for entry in defaults["serverDefaults"]:
        try:
            value = pointer_get(spec, entry["spec"])
        except ExpandError:
            problems.append(
                f"contract/defaults.json serverDefaults {entry['input']}: "
                f"{entry['spec']} doesn't resolve"
            )
            continue
        if value != entry["value"]:
            problems.append(
                f"contract/defaults.json serverDefaults {entry['input']} is {entry['value']!r}; "
                f"the spec says {value!r}"
            )
    problems.extend(_environment_problems(spec, defaults))
    statuses = set(spec["components"]["schemas"]["Error"]["properties"]["status"]["enum"])
    mapped, unmapped = set(errors["types"]), set(errors["unmapped"])
    for name in sorted(mapped & unmapped):
        problems.append(f"contract/errors.json maps {name} and lists it as unmapped")
    for name in sorted(statuses - mapped - unmapped):
        problems.append(
            f"contract/errors.json has no class for the spec's error type {name}, "
            "and no reason in unmapped"
        )
    for name in sorted((mapped | unmapped) - statuses):
        problems.append(f"contract/errors.json names {name}, which isn't an error type in the spec")
    return problems


def check() -> list[str]:  # noqa: C901 - one branch per contract rule
    """Return the problems with spec/ and the files derived from it."""
    problems: list[str] = []
    source = load_json(SPEC_DIR / "SOURCE.json")
    if not re.fullmatch(r"[0-9a-f]{40}", source["commit"]):
        problems.append("spec/SOURCE.json: commit must be a full SHA")
    spec = load_json(SPEC_DIR / "openapi.json")
    if canonical_sha256(spec) != source.get("openapiJsonCanonicalSha256"):
        problems.append(
            "spec/openapi.json differs from the bundle pinned in spec/SOURCE.json; "
            "re-run `python tools/spec.py pin`, never edit it"
        )
    problems.extend(check_contract(spec))
    for name, digest in source["files"].items():
        if name == source["bundle"]:
            continue
        path = SPEC_DIR / name
        if not path.is_file():
            problems.append(f"spec/{name} is missing; re-run `python tools/spec.py pin`")
        elif sha256_bytes(path.read_bytes()) != digest:
            problems.append(
                f"spec/{name} differs from the pinned spec commit; don't edit copied files"
            )
    spec_vale = {
        p.relative_to(SPEC_DIR).as_posix() for p in (SPEC_DIR / "vale").rglob("*") if p.is_file()
    }
    extra = spec_vale - set(source["files"])
    problems.extend(f"spec/{name} isn't in the pinned spec commit" for name in sorted(extra))
    for path, expected in derived_files().items():
        rel = path.relative_to(ROOT).as_posix()
        if not path.is_file():
            problems.append(f"{rel} is missing; run `python tools/spec.py derive`")
            continue
        if isinstance(expected, str):
            if path.read_text(encoding="utf-8") != expected:
                problems.append(f"{rel} is out of date; run `python tools/spec.py derive`")
        elif load_json(path) != expected:
            problems.append(f"{rel} is out of date; run `python tools/spec.py derive`")
    locales = SPEC_DIR / "locales.json"
    if locales not in derived_files() and locales.exists():
        problems.append(
            "spec/locales.json exists, but the spec still lists cu or kp (contract (i))"
        )
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    pin_parser = sub.add_parser("pin", help="pin a spec commit")
    pin_parser.add_argument("--git", type=Path, required=True, help="a checkout of the spec repo")
    pin_parser.add_argument("--commit", required=True, help="the commit to pin")
    sub.add_parser("derive", help="regenerate the derived files from spec/")
    sub.add_parser("check", help="fail when spec/ or a derived file is out of date")
    args = parser.parse_args(argv)
    if args.command == "pin":
        pin(args.git, args.commit)
        return 0
    if args.command == "derive":
        _write_derived()
        return 0
    problems = check()
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
