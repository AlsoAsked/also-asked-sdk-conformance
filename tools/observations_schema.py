"""Validate raw observations against `scenarios/schema/observations.schema.json`.

Standard library only, so the SDK-facing observation checker stays runnable on Python 3.11 from
an SDK's conformance submodule. Implements the JSON Schema 2020-12 keywords the observations
schema uses.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "scenarios" / "schema" / "observations.schema.json"
)
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _pointer(document: Any, reference: str) -> Any:  # noqa: ANN401 - JSON values
    if not reference.startswith("#/"):
        msg = f"unsupported schema reference {reference!r}"
        raise ValueError(msg)
    node = document
    for token in reference[2:].split("/"):
        key = token.replace("~1", "/").replace("~0", "~")
        node = node[key]
    return node


def _equal(left: object, right: object) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    return type(left) is type(right) and left == right


def _is_type(value: object, kind: str) -> bool:  # noqa: PLR0911 - one branch per JSON type
    if kind == "object":
        return isinstance(value, dict)
    if kind == "array":
        return isinstance(value, list)
    if kind == "string":
        return isinstance(value, str)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "null":
        return value is None
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "integer":
        return (isinstance(value, int) and not isinstance(value, bool)) or (
            isinstance(value, float) and not isinstance(value, bool) and value.is_integer()
        )
    return False


def _check(  # noqa: C901, PLR0912, PLR0915 - one branch per keyword the schema uses
    value: object,
    schema: Any,  # noqa: ANN401 - JSON schema value
    root: dict[str, Any],
    path: str,
) -> list[str]:
    if schema is True or schema == {}:
        return []
    if schema is False:
        return [f"{path or '/'}: no value is allowed"]
    if not isinstance(schema, dict):
        return []
    if "$ref" in schema:
        ref_problems = _check(value, _pointer(root, str(schema["$ref"])), root, path)
        # Other keywords beside $ref in 2020-12 apply too.
        rest = {k: v for k, v in schema.items() if k != "$ref"}
        return ref_problems + (_check(value, rest, root, path) if rest else [])
    problems: list[str] = []
    if "type" in schema:
        kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, str(kind)) for kind in kinds):
            return [f"{path or '/'}: expected {' or '.join(map(str, kinds))}"]
    if "const" in schema and not _equal(value, schema["const"]):
        problems.append(f"{path or '/'}: must equal {schema['const']!r}")
    if "enum" in schema and not any(_equal(value, item) for item in schema["enum"]):
        problems.append(f"{path or '/'}: {value!r} isn't one of {schema['enum']!r}")
    if (
        "pattern" in schema
        and isinstance(value, str)
        and re.search(str(schema["pattern"]), value) is None
    ):
        problems.append(f"{path or '/'}: {value!r} doesn't match {schema['pattern']!r}")
    if (
        "minimum" in schema
        and isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value < schema["minimum"]
    ):
        problems.append(f"{path or '/'}: {value} is below {schema['minimum']}")
    if isinstance(value, dict):
        required = schema.get("required", [])
        for name in required:
            if name not in value:
                problems.append(f"{path or '/'}: lacks {name!r}")
        properties = schema.get("properties", {})
        for name, item in value.items():
            child = f"{path}/{name}"
            if name in properties:
                problems.extend(_check(item, properties[name], root, child))
            elif "additionalProperties" in schema:
                extra = schema["additionalProperties"]
                if extra is False:
                    problems.append(f"{path or '/'}: unknown key {name!r}")
                elif extra is not True:
                    problems.extend(_check(item, extra, root, child))
    if isinstance(value, list):
        prefix = schema.get("prefixItems", [])
        items = schema.get("items")
        for index, item in enumerate(value):
            child = f"{path}/{index}"
            if index < len(prefix):
                problems.extend(_check(item, prefix[index], root, child))
            elif isinstance(items, (dict, bool)):
                problems.extend(_check(item, items, root, child))
        if "minItems" in schema and len(value) < schema["minItems"]:
            problems.append(f"{path or '/'}: has fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            problems.append(f"{path or '/'}: has more than {schema['maxItems']} items")
    if "allOf" in schema:
        for part in schema["allOf"]:
            problems.extend(_check(value, part, root, path))
    if "anyOf" in schema and not any(
        not _check(value, part, root, path) for part in schema["anyOf"]
    ):
        problems.append(f"{path or '/'}: matches none of anyOf")
    if "oneOf" in schema:
        matches = sum(not _check(value, part, root, path) for part in schema["oneOf"])
        if matches != 1:
            problems.append(f"{path or '/'}: matches {matches} of oneOf, expected 1")
    if "not" in schema and not _check(value, schema["not"], root, path):
        problems.append(f"{path or '/'}: matches the forbidden schema")
    if "if" in schema:
        if not _check(value, schema["if"], root, path):
            if "then" in schema:
                problems.extend(_check(value, schema["then"], root, path))
        elif "else" in schema:
            problems.extend(_check(value, schema["else"], root, path))
    return problems


def validate_observation(observation: object) -> list[str]:
    """Return the schema problems of one observation entry."""
    return _check(observation, SCHEMA["$defs"]["observation"], SCHEMA, "")


def validate_envelope(document: object, *, require_envelope: bool = True) -> list[str]:
    """Return the schema problems of the document's top level (not its observations)."""
    if not isinstance(document, dict):
        return ["/: expected object"]
    schema = SCHEMA
    allowed = set(schema["properties"])
    problems = [f"/: unknown key {name!r}" for name in document if name not in allowed]
    required = ["format", "observations"]
    if require_envelope:
        required = list(schema["required"])
    for name in required:
        if name not in document:
            problems.append(f"/: lacks {name!r}")
    if "format" in document and document["format"] != schema["properties"]["format"]["const"]:
        problems.append(f"/format: must equal {schema['properties']['format']['const']!r}")
    if "observations" in document and not isinstance(document["observations"], dict):
        problems.append("/observations: expected object")
    for name, item in document.items():
        if name in {"format", "observations"} or name not in schema["properties"]:
            continue
        problems.extend(_check(item, schema["properties"][name], SCHEMA, f"/{name}"))
    return problems


def validate_document(document: object) -> list[str]:
    """Return every schema problem of an observations document, observations included."""
    problems = validate_envelope(document)
    observations = document.get("observations") if isinstance(document, dict) else None
    if isinstance(observations, dict):
        for key, observation in observations.items():
            problems.extend(
                f"/observations/{key}{problem if problem.startswith('/') else '/' + problem}"
                for problem in validate_observation(observation)
            )
    return problems
