"""Check raw SDK observations against a scenario's expectations and write a results document.

A runner records what it observed (step values, errors and cancellations, request trace, elapsed
time, and the server verdict of a socket pass) in the JSON document described by
`scenarios/schema/observations.schema.json`. This checker compares that document with the expanded
scenario's `expect` and its exchanges (hand-written expectations, plus the generic partial-value
matcher), and returns the results document `tools/check_results.py` validates.

Usage, from an SDK repo with this repo at `conformance/`:
    python3 conformance/tools/check_observations.py observations.json --language python \
        [--output results.json]

The observations document's `sdk`, `sdkVersion`, `contract`, `contractCommit` and `runtime` are
copied into the results document. Every observation is a list entry under `observations`, keyed as
`check_results.py` expects (`id`, `id#case` or `webhook-vector/<name>`). Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn, cast

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import checker_vectors, observations_schema
from tools.common import LANGUAGES, load_json
from tools.matching import mismatches
from tools.vectors import SYNTHETIC_KEYS

if TYPE_CHECKING:
    from collections.abc import Iterable

HERE = Path(__file__).resolve().parent.parent
FORMAT = "also-asked-observations/1"
SCENARIO_SCHEMA = HERE / "scenarios" / "schema" / "scenario.schema.json"
SUMMARY_LIMIT = 8
TIME_TOLERANCE = 0.05
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
ANY_UUID = re.compile(r"[0-9a-f-]{36}")
SANDBOX_KEY = "aa-sandbox-conformance0000000000000000000000000000"
LIVE_KEY = "aa-live-conformance0000000000000000000000000000"
SEARCH_ID = "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba"
DEFAULT_KEY = "00000000-0000-4000-8000-000000000001"
PLACEHOLDER_VALUES = {
    "$sandboxKey": SANDBOX_KEY,
    "$liveKey": LIVE_KEY,
}
ERROR_SKIP = {"class", "messageContains", "secretsAbsent"}
PLACEHOLDER = re.compile(r"\{([A-Za-z]+(?:\.[A-Za-z0-9_]+)*)\}")


def _schema_keys(definition: str) -> frozenset[str]:
    schema = load_json(SCENARIO_SCHEMA)
    return frozenset(schema["$defs"][definition]["properties"])


@lru_cache(maxsize=1)
def _outcome_keys() -> frozenset[str]:
    return _schema_keys("outcome")


@lru_cache(maxsize=1)
def _error_keys() -> frozenset[str]:
    return _schema_keys("errorExpectation")


@lru_cache(maxsize=1)
def _concept_symbols() -> dict[str, dict[str, str]]:
    """Return each names.json concept's symbol, per language, without its package prefix."""
    rows = load_json(HERE / "contract" / "names.json")["rows"]
    symbols: dict[str, dict[str, str]] = {}
    for row in rows:
        for language, cell in row.get("cells", {}).items():
            if isinstance(cell, dict) and "symbol" in cell:
                symbols.setdefault(row["id"], {})[language] = str(cell["symbol"]).rsplit(".", 1)[-1]
    return symbols


def _camel(name: str) -> str:
    head, *tail = name.split("_")
    return head + "".join(part.title() for part in tail)


SERIALISING_LANGUAGES = frozenset({"php", "python", "typescript"})


@lru_cache(maxsize=1)
def _expect_keys() -> frozenset[str]:
    return _schema_keys("expect")


@lru_cache(maxsize=1)
def _error_field_names() -> frozenset[str]:
    rows = load_json(HERE / "contract" / "errors.json")["fields"]
    return frozenset(str(row["name"]) for row in rows)


@lru_cache(maxsize=1)
def _meta_field_names() -> frozenset[str]:
    fields = load_json(HERE / "spec" / "models.json")["models"]["ResponseMeta"]["fields"]
    return frozenset(str(field["concept"]) for field in fields)


@lru_cache(maxsize=1)
def _meta_names() -> frozenset[str]:
    schema = load_json(SCENARIO_SCHEMA)
    return frozenset(str(name) for name in schema["$defs"]["metaNames"]["items"]["enum"])


def _double_numbers(value: object) -> object:
    """Round JSON numbers to IEEE doubles for TypeScript's number semantics."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, list):
        return [_double_numbers(item) for item in value]
    if isinstance(value, dict):
        return {key: _double_numbers(item) for key, item in value.items()}
    return value


def _mismatches(
    actual: object, expected: object, path: str = "value", language: str = "python"
) -> list[str]:
    if language == "typescript":
        actual = _double_numbers(actual)
        expected = _double_numbers(expected)
    return mismatches(actual, expected, path)


def _matches(actual: object, expected: object, language: str = "python") -> bool:
    """Whether `actual` passes the contract's partial match against `expected`."""
    if expected == "$absent":
        return actual is None
    return not _mismatches(actual, expected, "value", language)


def _api_key(scenario: dict[str, Any]) -> str:
    client = scenario.get("client", {})
    value = client.get("apiKey") or client.get("env", {}).get("ALSOASKED_API_KEY")
    if isinstance(value, str):
        value = PLACEHOLDER_VALUES.get(value, value)
    return value if isinstance(value, str) else ""


def _vector_signing_key(vector: dict[str, Any]) -> str:
    key = vector["signingKey"]
    if isinstance(key, dict):
        key = key["key"]
    if isinstance(key, str):
        return SYNTHETIC_KEYS.get(key, key)
    return ""


def _scenario_secrets(scenario: dict[str, Any], root: Path) -> list[str]:
    secrets = [_api_key(scenario)]
    stack = list(scenario.get("steps", []))
    while stack:
        step = stack.pop()
        stack.extend(step.get("parallel", []))
        name = step.get("args", {}).get("vector")
        if isinstance(name, str):
            vector = load_json(root / "webhooks" / "vectors" / f"{name}.json")
            secrets.append(_vector_signing_key(vector))
    return [secret for secret in secrets if secret.strip()]


def _placeholder_key(scenario: dict[str, Any]) -> str:
    key = DEFAULT_KEY
    for exchange in scenario.get("exchanges", []):
        required = exchange.get("request", {}).get("headers", {}).get("required", {})
        candidate = required.get("Idempotency-Key")
        if isinstance(candidate, str) and ANY_UUID.fullmatch(candidate):
            return candidate
    for step in scenario.get("steps", []):
        candidate = step.get("args", {}).get("idempotencyKey")
        if isinstance(candidate, str):
            return candidate
    return key


def _fill_placeholder(text: str, scenario: dict[str, Any], language: str) -> str:
    """Fill a scenario message key phrase with the SDK's own names."""
    key = _placeholder_key(scenario)
    values = {
        "idempotencyKey": key,
        "searchId": SEARCH_ID,
    }
    symbols = _concept_symbols()

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in values:
            return str(values[name])
        symbol = symbols.get(name, {}).get(language)
        return symbol if symbol is not None else match.group(0)

    return PLACEHOLDER.sub(replace, text)


def _vector_matches(
    expect: dict[str, Any],
    actual: dict[str, Any],
    secrets: list[str] | None = None,
) -> str | None:
    """Ask the reference matcher in `tools/checker_vectors.py` about one expectation rule."""
    vector = {"expect": expect, "actual": actual, "secrets": secrets or []}
    return checker_vectors.matches(vector)


def _repeated_sentences(message: str) -> list[str]:
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", message) if part.strip()]
    return [
        f"message repeats {sentence!r}"
        for sentence in dict.fromkeys(sentences)
        if sentences.count(sentence) > 1
    ]


def _secrets_problem(
    prefix: str,
    observation: dict[str, Any],
    scenario: dict[str, Any],
    root: Path,
) -> list[str]:
    strings = observation.get("strings")
    if not isinstance(strings, list):
        return [f"{prefix}: secretsAbsent: observation lacks strings"]
    problem = _vector_matches(
        {"secretsAbsent": True},
        {"strings": [str(item) for item in strings]},
        _scenario_secrets(scenario, root),
    )
    return [f"{prefix}: secretsAbsent: {problem}"] if problem else []


def _error_rule_problem(  # noqa: C901, PLR0911, PLR0912 - one branch per error expectation key
    prefix: str,
    key: str,
    wanted: object,
    error_observation: dict[str, Any],
    scenario: dict[str, Any],
    language: str,
) -> list[str]:
    error = error_observation.get("error") or {}
    if key == "bodyExcerptLength":
        length = len(error.get("bodyExcerpt") or "")
        if length != wanted:
            return [f"{prefix}: bodyExcerptLength {length} != {wanted}"]
    elif key == "argument" and isinstance(wanted, dict):
        argument = error.get("argument")
        if not isinstance(argument, str) or re.search(wanted["pattern"], argument) is None:
            return [f"{prefix}: argument {argument!r} !~ {wanted['pattern']!r}"]
    elif key == "argument":
        expected = _fill_placeholder(cast("str", wanted), scenario, language)
        if error.get("argument") != expected:
            return [f"{prefix}: argument {error.get('argument')!r} != {expected!r}"]
    elif key == "fields":
        failures = []
        for name, field in cast("dict[str, Any]", wanted).items():
            if not _matches(error.get(_camel(name)), field, language):
                failures.append(f"{prefix}: fields.{name} mismatch")
        return failures
    elif key == "present":
        return [
            f"{prefix}: present {name} is missing"
            for name in cast("list[str]", wanted)
            if error.get(_camel(name)) is None
        ]
    elif key == "absent":
        return [
            f"{prefix}: absent {name} is set"
            for name in cast("list[str]", wanted)
            if error.get(_camel(name)) is not None
        ]
    elif key == "hasCause":
        if wanted:
            problem = _vector_matches({"hasCause": True}, {"cause": error_observation.get("cause")})
            if problem:
                return [f"{prefix}: hasCause: {problem}"]
        elif error_observation.get("cause") is not None:
            return [f"{prefix}: hasCause: the error kept its cause"]
    elif key in {"serialisedKeeps", "serialisedDrops"}:
        if language not in SERIALISING_LANGUAGES:
            return []
        serialised = error_observation.get("serialised")
        if not isinstance(serialised, list):
            return [f"{prefix}: {key}: observation lacks serialised fields"]
        names = cast("list[str]", wanted)
        actual_serialised = dict.fromkeys(serialised, True)
        problem = _vector_matches({key: names}, {"serialised": actual_serialised})
        if problem:
            return [f"{prefix}: {key}: {problem}"]
    elif key == "searchInputsOmit":
        problem = _vector_matches(
            {"searchInputsOmit": wanted},
            {"searchInputs": error.get("searchInputs") or {}},
        )
        if problem:
            return [f"{prefix}: searchInputsOmit: {problem}"]
    elif key not in ERROR_SKIP and key != "class":
        mapped = _camel(key)
        if not _matches(error.get(mapped), wanted, language):
            return [f"{prefix}: {mapped} {error.get(mapped)!r} != {wanted!r}"]
    return []


def _check_error(
    prefix: str,
    error_observation: dict[str, Any],
    wanted: dict[str, Any],
    scenario: dict[str, Any],
    language: str,
    root: Path,
) -> list[str]:
    """Check a normalised error observation against an error expectation."""
    failures = [
        f"{prefix}: unknown expectation key {key!r}" for key in wanted if key not in _error_keys()
    ]
    for key in ("present", "absent"):
        for name in wanted.get(key, []):
            if name not in _error_field_names():
                failures.append(f"{prefix}: unknown error field {name!r} in {key}")
    for name in wanted.get("fields") or {}:
        if name not in _error_field_names():
            failures.append(f"{prefix}: unknown error field {name!r} in fields")
    error = error_observation.get("error") or {}
    if error.get("class") != wanted.get("class"):
        failures.append(f"{prefix}: error {error.get('class')} != {wanted.get('class')}")
    for key, value in wanted.items():
        failures.extend(
            _error_rule_problem(prefix, key, value, error_observation, scenario, language)
        )
    message = str(error.get("message", ""))
    failures.extend(
        f"{prefix}: message lacks {text!r}"
        for text in (
            _fill_placeholder(item, scenario, language)
            for item in wanted.get("messageContains", [])
        )
        if text not in message
    )
    failures.extend(f"{prefix}: {item}" for item in _repeated_sentences(message))
    if wanted.get("secretsAbsent"):
        failures.extend(_secrets_problem(prefix, error_observation, scenario, root))
    return failures


def _check_meta(  # noqa: C901, PLR0912 - one branch per meta expectation
    prefix: str, observation: dict[str, Any], wanted: dict[str, Any], language: str = "python"
) -> list[str]:
    failures = [
        f"{prefix}: meta.{key} isn't a ResponseMeta field"
        for key in wanted
        if key not in {"present", "absent"} and key not in _meta_field_names()
    ]
    for key in ("present", "absent"):
        for name in wanted.get(key, []):
            if name not in _meta_names():
                failures.append(f"{prefix}: meta.{key} names unknown field {name!r}")
    if not observation.get("hasMeta"):
        return [*failures, f"{prefix}: value has no meta"]
    meta = observation.get("meta")
    if meta is None:
        return [*failures, f"{prefix}: meta missing"]
    normalized = cast("dict[str, Any]", meta)
    for key in wanted.get("present", []):
        if normalized.get(_camel(key)) is None:
            failures.append(f"{prefix}: meta.{key} missing")
    for key in wanted.get("absent", []):
        value = normalized.get(_camel(key))
        if key == "replayed" and value is False:
            continue
        if value is not None:
            failures.append(f"{prefix}: meta.{key} present")
    for key, value in wanted.items():
        if key in {"present", "absent"}:
            continue
        if not _matches(normalized.get(_camel(key)), value, language):
            failures.append(f"{prefix}: meta.{key} mismatch")
    return failures


def _check_value_part(
    prefix: str,
    observation: dict[str, Any],
    wanted: dict[str, Any],
    scenario: dict[str, Any],
    root: Path,
    language: str = "python",
) -> list[str]:
    failures: list[str] = []
    if wanted.get("secretsAbsent"):
        failures.extend(_secrets_problem(prefix, observation, scenario, root))
    if "stringFormsOmit" in wanted:
        value = observation.get("value")
        omitted = [
            str(value[name])
            for name in wanted["stringFormsOmit"]
            if isinstance(value, dict) and value.get(name) is not None
        ]
        strings = observation.get("displayStrings")
        if not isinstance(strings, list):
            failures.append(f"{prefix}: stringFormsOmit: observation lacks displayStrings")
        else:
            problem = _vector_matches(
                {"stringFormsOmit": omitted},
                {"strings": [str(item) for item in strings]},
            )
            if problem:
                failures.append(f"{prefix}: stringFormsOmit: {problem}")
    if "meta" in wanted:
        failures.extend(
            _check_meta(prefix, observation, cast("dict[str, Any]", wanted["meta"]), language)
        )
    if "value" in wanted:
        expected = wanted["value"]
        actual = observation.get("value")
        if expected == "$absent":
            if actual is not None:
                failures.append(f"{prefix}: value is present")
        else:
            failures.extend(_mismatches(actual, expected, prefix, language))
    return failures


def _check_outcome(  # noqa: PLR0911 - one return per expectation form
    prefix: str,
    observation: dict[str, Any],
    wanted: dict[str, Any],
    scenario: dict[str, Any],
    language: str,
    root: Path,
) -> list[str]:
    """Check one observed outcome against its expectation."""
    failures = [
        f"{prefix}: unknown expectation key {key!r}" for key in wanted if key not in _outcome_keys()
    ]
    kind = observation.get("kind")
    if "error" in wanted:
        if kind == "error":
            return failures + _check_error(
                prefix, observation, wanted["error"], scenario, language, root
            )
        if kind == "cancelled":
            pseudo = {
                "kind": "error",
                "type": "Cancelled",
                "error": {"class": "Cancelled", "message": ""},
            }
            return failures + _check_error(
                prefix, pseudo, wanted["error"], scenario, language, root
            )
        if kind == "binding-error":
            pseudo = {
                "kind": "error",
                "type": "BindingError",
                "error": {"class": "BindingError", "message": observation.get("message", "")},
            }
            return failures + _check_error(
                prefix, pseudo, wanted["error"], scenario, language, root
            )
        return [
            *failures,
            f"{prefix}: expected error {wanted['error']['class']}, got {observation.get('type')}",
        ]
    if "cancelled" in wanted:
        if kind != "cancelled":
            failures.append(
                f"{prefix}: expected cancellation, got {observation.get('type') or kind}"
            )
        return failures
    if kind != "value":
        got = observation.get("error", {}).get("class") if kind == "error" else kind
        return [*failures, f"{prefix}: expected a value, got {got}"]
    return [
        *failures,
        *_check_value_part(prefix, observation, wanted, scenario, root, language),
    ]


def _check_construct(
    prefix: str,
    observation: dict[str, Any],
    wanted: dict[str, Any],
    scenario: dict[str, Any],
    language: str,
    root: Path,
) -> list[str]:
    if "error" in wanted:
        if observation.get("kind") == "error":
            return _check_error(prefix, observation, wanted["error"], scenario, language, root)
        return [f"{prefix}: expected error {wanted['error']['class']}, construction succeeded"]
    if observation.get("kind") == "error":
        error = observation.get("error") or {}
        message = error.get("message") or observation.get("type")
        return [f"unexpected construction error {message}"]
    failures = []
    if "value" in wanted:
        failures.extend(_mismatches(observation.get("value"), wanted["value"], prefix, language))
    if wanted.get("secretsAbsent"):
        failures.extend(_secrets_problem(prefix, observation, scenario, root))
    return failures


def _header_values(request: dict[str, Any], name: str) -> list[str]:
    return [
        cast("str", value)
        for header, value in request.get("headers", [])
        if str(header).lower() == name.lower()
    ]


def _request_key(request: dict[str, Any]) -> str | None:
    values = _header_values(request, "Idempotency-Key")
    return values[0] if values else None


def _resolve_header(value: object, scenario: dict[str, Any]) -> object:
    if isinstance(value, str):
        if value == "$apiKey":
            return _api_key(scenario)
        return PLACEHOLDER_VALUES.get(value, value)
    return value


_MISSING = object()


def _resolve_observation_ref(ref: str, observation: dict[str, Any]) -> object:
    head, *segments = ref.split(".")
    current: object
    if head == "client":
        current = observation.get("client")
    else:
        outcome = (observation.get("steps") or {}).get(head)
        if not isinstance(outcome, dict) or not segments:
            return _MISSING
        kind, *segments = segments
        current = outcome.get(kind)
    for part in segments:
        if isinstance(current, dict):
            if part not in current:
                return _MISSING
            current = current[part]
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            if index >= len(current):
                return _MISSING
            current = current[index]
        else:
            return _MISSING
    return current


@lru_cache(maxsize=1)
def _request_operations() -> dict[str, Any]:
    return cast(
        "dict[str, Any]",
        load_json(HERE / "spec" / "requests.json")["operations"],
    )


def _body_types(method: str, path: str) -> dict[str, str]:
    operations = _request_operations()
    key = f"{method} {path}"
    if key in operations:
        return cast("dict[str, str]", operations[key].get("body") or {})
    for name, operation in operations.items():
        op_method, _, template = name.partition(" ")
        if op_method != method or "{" not in template:
            continue
        prefix = template.split("{", 1)[0]
        if path.startswith(prefix):
            return cast("dict[str, str]", operation.get("body") or {})
    return {}


def _json_typed_equal(  # noqa: C901, PLR0911 - one check per JSON type
    actual: object, expected: object, pointer: str, types: dict[str, str]
) -> bool:
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or set(actual) != set(expected):
            return False
        return all(
            _json_typed_equal(actual[key], value, f"{pointer}/{key}", types)
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return all(
            _json_typed_equal(a, e, f"{pointer}/*", types)
            for a, e in zip(actual, expected, strict=True)
        )
    if expected is None:
        return actual is None
    if isinstance(expected, bool):
        return isinstance(actual, bool) and actual == expected
    if isinstance(expected, (int, float)):
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        wanted = types.get(pointer)
        if wanted == "integer" and not isinstance(actual, int):
            return False
        if wanted in {"string", "boolean", "array"}:
            return False
        return actual == expected
    if isinstance(expected, str):
        return isinstance(actual, str) and actual == expected
    return actual == expected


def _check_required_header(  # noqa: C901, PLR0911, PLR0912 - one branch per header rule
    name: str,
    wanted: object,
    request: dict[str, Any],
    scenario: dict[str, Any],
    observation: dict[str, Any],
) -> list[str]:
    values = _header_values(request, name)
    if len(values) > 1:
        return [f"required header {name} was sent {len(values)} times"]
    actual = values[0] if values else None
    if name == "Idempotency-Key" and isinstance(wanted, str) and wanted.startswith("$"):
        if actual is None or UUID4.fullmatch(actual) is None:
            return [f"header {name} {actual!r} is no UUID"]
        return []
    if isinstance(wanted, dict) and "$ref" in wanted:
        resolved = _resolve_observation_ref(str(wanted["$ref"]), observation)
        if resolved is _MISSING:
            return [f"required header {name}: cannot resolve {wanted['$ref']}"]
        if actual != resolved:
            return [f"header {name} {actual!r} != {resolved!r}"]
        return []
    if isinstance(wanted, dict) and "mediaType" in wanted:
        media = None if actual is None else actual.split(";")[0].strip().lower()
        if media != str(wanted["mediaType"]).lower():
            return [f"header {name} {actual!r} mediaType {wanted['mediaType']}"]
        return []
    if isinstance(wanted, dict) and "pattern" in wanted:
        if actual is None or re.search(wanted["pattern"], actual) is None:
            return [f"header {name} {actual!r} !~ {wanted['pattern']}"]
        return []
    if isinstance(wanted, dict) and "$uuid4" in wanted:
        if actual is None or UUID4.fullmatch(actual) is None:
            return [f"header {name} {actual!r} !~ uuid4"]
        return []
    expected = _resolve_header(wanted, scenario)
    if actual != expected:
        return [f"header {name} {actual!r} != {expected!r}"]
    return []


def _check_headers(
    spec: dict[str, Any],
    request: dict[str, Any],
    scenario: dict[str, Any],
    observation: dict[str, Any],
) -> list[str]:
    failures = []
    headers = spec.get("headers", {})
    for name, wanted in headers.get("required", {}).items():
        failures.extend(_check_required_header(name, wanted, request, scenario, observation))
    names = {(str(header)).lower() for header, _ in request.get("headers", [])}
    for name in headers.get("forbidden", []):
        if name.lower() in names:
            failures.append(f"forbidden header {name}")
    for name in headers.get("exactlyOnce", []):
        count = len(_header_values(request, name))
        if count != 1:
            failures.append(f"header {name} was sent {count} times, expected exactly once")
    return failures


def _query_pairs(request: dict[str, Any]) -> list[tuple[str, str]]:
    return [(str(pair[0]), str(pair[1])) for pair in request.get("query", [])]


def _check_request_against_exchange(  # noqa: C901 - one check per request field
    exchange: dict[str, Any],
    request: dict[str, Any],
    scenario: dict[str, Any],
    observation: dict[str, Any],
) -> list[str]:
    spec = exchange["request"]
    failures: list[str] = []
    window = spec.get("window")
    if window is not None:
        if exchange.get("lane") is not None:
            origin = request.get("laneStartedAt")
            elapsed = float(request.get("at", 0.0)) - float(origin or 0.0)
        else:
            elapsed = float(request.get("at", 0.0))
        if not float(window[0]) <= elapsed <= float(window[1]):
            failures.append(f"request at {elapsed} outside window {window[0]}..{window[1]}")
    expected_limit = spec.get("timeToHeaders")
    if expected_limit is not None:
        actual_limit = request.get("timeToHeaders")
        if (
            actual_limit is None
            or abs(float(actual_limit) - float(expected_limit)) > TIME_TOLERANCE
        ):
            failures.append(f"timeToHeaders {actual_limit} != {expected_limit}")
    if request.get("method") != spec["method"]:
        failures.append(f"method {request.get('method')} != {spec['method']}")
    if request.get("path") != spec["path"]:
        failures.append(f"path {request.get('path')} != {spec['path']}")
    pairs = _query_pairs(request)
    query = dict(pairs)
    expected_query = spec.get("query") or {}
    if len(pairs) != len(query) or query != expected_query:
        failures.append(f"query {pairs} != {expected_query}")
    expected_body = spec.get("body")
    if expected_body is not None:
        body_types = _body_types(str(spec.get("method")), str(spec.get("path")))
        if not _json_typed_equal(request.get("body"), expected_body.get("json"), "", body_types):
            failures.append(f"body {request.get('body')} != {expected_body.get('json')}")
    elif request.get("bodyPresent"):
        failures.append("unexpected body")
    failures.extend(_check_headers(spec, request, scenario, observation))
    return failures


def _request_failures(scenario: dict[str, Any], observation: dict[str, Any]) -> list[str]:
    requests = observation.get("requests")
    if requests is None:
        return []
    exchanges = scenario.get("exchanges", [])
    by_id = {exchange["id"]: exchange for exchange in exchanges}
    problems: dict[str, list[str]] = {exchange["id"]: [] for exchange in exchanges}
    unexpected: list[str] = []
    unknown_exchanges: list[str] = []
    sent_keys: dict[str, str | None] = {}
    seen_exchanges: set[str] = set()
    for request in requests:
        exchange_id = request.get("exchange")
        if exchange_id is None:
            full = request.get("urlPath", request.get("path"))
            unexpected.append(f"unexpected request {request.get('method')} {full}")
            continue
        exchange = by_id.get(exchange_id)
        if exchange is None:
            unknown_exchanges.append(f"request names unknown exchange {exchange_id}")
            continue
        seen_exchanges.add(exchange_id)
        local = problems[exchange_id]
        local.extend(_check_request_against_exchange(exchange, request, scenario, observation))
        key = _request_key(request)
        sent_keys[exchange_id] = key
        same = exchange["request"].get("sameIdempotencyKeyAs")
        if same is not None and sent_keys.get(same) != key:
            local.append(f"Idempotency-Key differs from exchange {same}'s")
    failures: list[str] = []
    remaining = len(exchanges) - len(seen_exchanges)
    if remaining:
        failures.append(f"unconsumed exchanges: {remaining}")
    for exchange in exchanges:
        failures.extend(problems[exchange["id"]])
    failures.extend(unexpected)
    failures.extend(unknown_exchanges)
    return failures


def _distinct_key_failures(scenario: dict[str, Any], observation: dict[str, Any]) -> list[str]:
    names = scenario.get("expect", {}).get("distinctIdempotencyKeys", [])
    requests = observation.get("requests")
    if not names or requests is None:
        return []
    keys_by_exchange: dict[str, str | None] = {}
    for request in requests:
        exchange_id = request.get("exchange")
        if exchange_id is not None and exchange_id not in keys_by_exchange:
            keys_by_exchange[exchange_id] = _request_key(request)
    keys = [
        keys_by_exchange.get(exchange["id"])
        for exchange in scenario.get("exchanges", [])
        if exchange["id"] in names
    ]
    if len(keys) != len(set(keys)):
        return [f"Idempotency-Key values of {', '.join(names)} must all differ"]
    return []


def _distinct_step_failures(scenario: dict[str, Any], steps: dict[str, Any]) -> list[str]:
    names = scenario.get("expect", {}).get("distinctSteps") or []
    if not names:
        return []
    failures = []
    seen: dict[str, str] = {}
    for name in names:
        observation = steps.get(name)
        if observation is None or observation.get("kind") != "value":
            failures.append(f"distinctSteps: step {name!r} returned no value")
            continue
        value = observation.get("value")
        if value is None:
            failures.append(f"distinctSteps: step {name!r} returned no value")
            continue
        try:
            key = json.dumps(value, sort_keys=True, separators=(",", ":"), default=repr)
        except Exception:  # noqa: BLE001 - an unrepresentable value still gets a key
            key = repr(value)
        if key in seen:
            failures.append(
                f"distinctSteps: steps {seen[key]!r} and {name!r} returned the same value"
            )
        else:
            seen[key] = name
    return failures


def _key_failures(scenario: dict[str, Any], observation: dict[str, Any]) -> list[str]:
    values = scenario.get("keys")
    if values is None:
        return []
    asked = int(observation.get("keysAsked", 0))
    if asked > len(values):
        return [f"the SDK asked for {asked} keys, but the scenario lists {len(values)}"]
    return []


def _elapsed_failures(expected: dict[str, Any], observation: dict[str, Any]) -> list[str]:
    if "elapsed" not in expected:
        return []
    bounds = expected["elapsed"]
    elapsed = observation.get("elapsed")
    if (
        not isinstance(elapsed, (int, float))
        or isinstance(elapsed, bool)
        or not bounds.get("min", 0) <= elapsed <= bounds.get("max", float("inf"))
    ):
        return [f"elapsed {elapsed} outside {bounds}"]
    return []


def _real_time_failures(expected: dict[str, Any], observation: dict[str, Any]) -> list[str]:
    bounds = expected.get("realTime")
    if bounds is None:
        return []
    seconds = observation.get("realTime")
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool):
        return [
            f"realTime {seconds!r} is missing or not a number, but the scenario expects {bounds}"
        ]
    floor = bounds.get("min")
    if floor is not None and seconds < floor:
        return [
            (
                f"the call took {seconds:.2f} real seconds, under the {floor} s floor "
                "(it must run in real, unscaled time)"
            )
        ]
    ceiling = bounds.get("max")
    if ceiling is not None and seconds > ceiling:
        return [f"the call took {seconds:.2f} real seconds, over the {ceiling} s ceiling"]
    return []


def _server_failures(observation: dict[str, Any]) -> list[str]:
    server = observation.get("server")
    if not isinstance(server, dict):
        return []
    failures = list(server.get("failures", []))
    if server.get("unconsumed"):
        failures.append(f"unconsumed {server['unconsumed']}")
    unchecked = [
        item
        for item in server.get("unchecked", [])
        if "the reset comes before it is read" not in item and "(checked in process)" not in item
    ]
    if unchecked:
        failures.append(f"unchecked {unchecked}")
    return failures


def _trace(observation: dict[str, Any]) -> dict[str, Any]:
    started = float(observation.get("startedAt", 0.0))
    outcomes: dict[str, Any] = {}
    for step_id, outcome in observation.get("steps", {}).items():
        kind = outcome.get("kind")
        if kind == "cancelled":
            outcomes[step_id] = {"cancelled": True}
        elif kind == "value":
            outcomes[step_id] = {"ok": True}
        else:
            error = outcome.get("error") or {}
            outcomes[step_id] = {
                "error": error.get("class"),
                "retryable": error.get("retryable"),
                "attempts": error.get("attempts"),
            }
    requests = []
    for request in observation.get("requests", []):
        pairs = sorted(_query_pairs(request))
        query = urllib.parse.urlencode(pairs)
        entry = f"{request.get('method')} {request.get('path')}{'?' + query if query else ''}"
        origin = request.get("laneStartedAt")
        at = float(request.get("at", 0.0))
        requests.append(
            {
                "request": entry,
                "at": round(at - (started if origin is None else float(origin)), 2),
            }
        )
    return {
        "elapsed": round(float(observation.get("elapsed", 0.0)), 2),
        "requests": requests,
        "steps": outcomes,
    }


def _result(observation: dict[str, Any], failures: Iterable[str]) -> dict[str, Any]:
    problems = list(failures)
    stage = cast("str", observation.get("pass", "in-process"))
    if problems:
        entry: dict[str, Any] = {
            "status": "failed",
            "reason": "; ".join(problems[:SUMMARY_LIMIT]),
            "pass": [stage],
        }
    else:
        entry = {"status": "passed", "pass": [stage]}
        if stage == "in-process" and "requests" in observation and "elapsed" in observation:
            entry["trace"] = _trace(observation)
    if "proxySawConnect" in observation:
        entry["note"] = (
            "HTTPS_PROXY was used" if observation["proxySawConnect"] else "HTTPS_PROXY was not used"
        )
    return entry


def result_for_scenario(
    scenario: dict[str, Any],
    observation: dict[str, Any],
    *,
    language: str = "python",
    root: Path = HERE,
) -> dict[str, Any]:
    """Return the result entry for one scenario or case observation."""
    failures: list[str] = [
        f"observation schema: {problem}"
        for problem in observations_schema.validate_observation(observation)
    ]
    if observation.get("pass", "in-process") == "in-process" and not isinstance(
        observation.get("requests"), list
    ):
        failures.append("requests: the in-process observation lacks a requests trace")
    expected = scenario.get("expect", {})
    failures.extend(
        f"unknown expectation key {key!r}" for key in expected if key not in _expect_keys()
    )
    if "construct" in expected:
        construct = observation.get("construct")
        if not isinstance(construct, dict):
            failures.append("c1: construction was not observed")
        else:
            failures.extend(
                _check_construct("c1", construct, expected["construct"], scenario, language, root)
            )
    steps = observation.get("steps") or {}
    for step_id, outcome in steps.items():
        if outcome.get("kind") == "binding-error":
            failures.append(f"{step_id}: {outcome.get('message', '')}")
    failures.extend(_distinct_step_failures(scenario, steps))
    failures.extend(_key_failures(scenario, observation))
    if (
        "loggerCalled" in expected
        and observation.get("loggerCalled") is not expected["loggerCalled"]
    ):
        failures.append(
            f"loggerCalled: {observation.get('loggerCalled')!r}, "
            f"expected {expected['loggerCalled']!r}"
        )
    failures.extend(_real_time_failures(expected, observation))
    failures.extend(_distinct_key_failures(scenario, observation))
    for step_id, wanted in expected.get("steps", {}).items():
        outcome = steps.get(step_id)
        if outcome is None:
            failures.append(f"{step_id}: step outcome was not observed")
            continue
        failures.extend(_check_outcome(step_id, outcome, wanted, scenario, language, root))
    failures.extend(_elapsed_failures(expected, observation))
    failures.extend(_request_failures(scenario, observation))
    failures.extend(_server_failures(observation))
    return _result(observation, failures)


def result_for_vector(
    name: str,
    observation: dict[str, Any],
    *,
    language: str = "python",
    root: Path = HERE,
) -> dict[str, Any]:
    """Return the result entry for one webhook vector observation."""
    vector = load_json(root / "webhooks" / "vectors" / f"{name}.json")
    expected = vector["expect"]
    outcome = observation.get("outcome")
    if not isinstance(outcome, dict):
        schema_failures = [
            f"observation schema: {problem}"
            for problem in observations_schema.validate_observation(observation)
        ]
        return _result(
            observation, [*schema_failures, f"{name}: the vector outcome was not observed"]
        )
    scenario = {"steps": [{"id": "v", "args": {"vector": name}}]}
    failures: list[str] = [
        f"observation schema: {problem}"
        for problem in observations_schema.validate_observation(observation)
    ]
    if "error" in expected:
        if outcome.get("kind") == "error":
            failures.extend(
                _check_error(name, outcome, expected["error"], scenario, language, root)
            )
        else:
            failures.append(
                f"{name}: expected error {expected['error']['class']}, got {outcome.get('type')}"
            )
    elif outcome.get("kind") == "error":
        error = outcome.get("error") or {}
        failures.append(f"{name}: unexpected {outcome.get('type')}: {error.get('message', '')}")
    else:
        failures.extend(_mismatches(outcome.get("value"), expected["event"], name, language))
    reads = vector.get("reads")
    if isinstance(reads, dict):
        actual_reads = observation.get("reads")
        if not isinstance(actual_reads, dict):
            failures.append(f"{name}: reads were not observed")
        else:
            for key in ("maxChunksRead", "cancelled"):
                if key in reads and actual_reads.get(key) != reads[key]:
                    failures.append(
                        f"{name}: reads.{key} {actual_reads.get(key)!r} != {reads[key]!r}"
                    )
    return _result(observation, failures)


def _merge_case(scenario: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """Merge a case over its scenario with the mock server's rule (CONTRACT.md, cases)."""
    merged = {name: value for name, value in scenario.items() if name != "cases"}
    if "client" in case:
        merged["client"] = {**scenario.get("client", {}), **case["client"]}
    for name in ("exchanges", "expect", "onlyFor"):
        if name in case:
            merged[name] = case[name]
    return merged


def _scenario_for_key(manifest: dict[str, Any], key: str, root: Path) -> dict[str, Any] | None:
    scenario_id, _, case_name = key.partition("#")
    entry = next(
        (item for item in manifest.get("scenarios", []) if item["id"] == scenario_id), None
    )
    if entry is None:
        return None
    scenario = cast("dict[str, Any]", load_json(root / entry["file"]))
    if case_name:
        case = scenario.get("cases", {}).get(case_name)
        if case is None:
            return None
        scenario = _merge_case(scenario, case)
    return scenario


def check_document(
    document: dict[str, Any],
    manifest: dict[str, Any],
    language: str,
    *,
    root: Path = HERE,
) -> dict[str, Any]:
    """Return the results document for an observations document."""
    results: dict[str, Any] = {}
    for key, observation in document.get("observations", {}).items():
        if key.startswith("webhook-vector/"):
            results[key] = result_for_vector(
                key.split("/", 1)[1], observation, language=language, root=root
            )
            continue
        scenario = _scenario_for_key(manifest, key, root)
        if scenario is None:
            results[key] = _result(
                observation, [f"{key}: not in the manifest of the pinned contract"]
            )
            continue
        results[key] = result_for_scenario(scenario, observation, language=language, root=root)
    output: dict[str, Any] = {
        name: document[name]
        for name in ("sdk", "sdkVersion", "contract", "contractCommit", "runtime")
        if name in document
    }
    output["results"] = results
    return output


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("observations", type=Path, nargs="?")
    parser.add_argument("--language", choices=LANGUAGES)
    parser.add_argument("--output", type=Path, help="write the results document here")
    parser.add_argument("--manifest", type=Path, default=HERE / "scenarios" / "manifest.json")
    parser.add_argument(
        "--serve",
        action="store_true",
        help=(
            "read JSON-line checker requests from standard input and write answers to standard "
            "output"
        ),
    )
    args = parser.parse_args(argv)
    if args.language is None:
        parser.error("--language is required")
    if args.serve:
        manifest = load_json(args.manifest)
        return serve(sys.stdin, sys.stdout, args.language, manifest)
    if args.observations is None:
        parser.error("observations is required unless --serve is given")
    document = load_json(args.observations)
    if document.get("format") != FORMAT:
        msg = f"observations format must be {FORMAT!r}, got {document.get('format')!r}"
        print(msg, file=sys.stderr)  # noqa: T201
        return 2
    envelope = observations_schema.validate_envelope(document)
    if envelope:
        print(  # noqa: T201
            "observations schema: " + "; ".join(envelope), file=sys.stderr
        )
        return 2
    manifest = load_json(args.manifest)
    output = check_document(document, manifest, args.language)
    text = json.dumps(output, indent=2, ensure_ascii=False) + "\n"
    if args.output is None:
        sys.stdout.write(text)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8", newline="\n")
    failed = [key for key, result in output["results"].items() if result["status"] == "failed"]
    print(  # noqa: T201
        f"{len(output['results'])} observations checked, {len(failed)} failed",
        file=sys.stderr,
    )
    for key in failed:
        print(f"{key}: {output['results'][key].get('reason', '')}", file=sys.stderr)  # noqa: T201
    return 1 if failed else 0


def _require(condition: object, message: str, error: type[Exception] = ValueError) -> None:
    """Raise `error` with `message` when `condition` is false."""
    if not condition:
        raise error(message)


def _invalid_operation(operation: object) -> NoReturn:
    """Raise for an unknown checker request operation."""
    msg = f"unknown checker operation {operation!r}"
    raise ValueError(msg)


def serve(
    input_stream: Any,  # noqa: ANN401 - text IO
    output_stream: Any,  # noqa: ANN401 - text IO
    language: str,
    manifest: dict[str, Any],
    *,
    root: Path = HERE,
) -> int:
    """Answer newline-delimited checker requests on standard input and output.

    Each request is one JSON object with an `op`:

    - `document`: `{"document": {...}}` — returns the results document for a raw observations
      document.
    - `scenario`: `{"scenario": {...}, "observation": {...}}` — returns one result entry.
    - `vector`: `{"name": "...", "observation": {...}}` — returns one result entry.
    - `vectors`: returns the checker-vector problems.
    - `quit`: answers `{"ok": true}` and stops.

    Every answer is one JSON line, flushed. A malformed request or a failed operation answers
    `{"error": "..."}` and the process keeps serving. One line is one response.
    """
    for line in input_stream:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            _require(isinstance(request, dict), "request must be a JSON object", TypeError)
            request = cast("dict[str, Any]", request)
            operation = request.get("op")
            request_language = str(request.get("language", language))
            if operation == "document":
                document = request.get("document")
                _require(isinstance(document, dict), "document must be an object", TypeError)
                document = cast("dict[str, Any]", document)
                request_manifest = (
                    load_json(Path(request["manifest"])) if "manifest" in request else manifest
                )
                answer: Any = check_document(
                    document, request_manifest, request_language, root=root
                )
            elif operation == "scenario":
                scenario = request.get("scenario")
                observation = request.get("observation")
                _require(
                    isinstance(scenario, dict) and isinstance(observation, dict),
                    "scenario and observation must be objects",
                    TypeError,
                )
                scenario = cast("dict[str, Any]", scenario)
                observation = cast("dict[str, Any]", observation)
                answer = result_for_scenario(
                    scenario, observation, language=request_language, root=root
                )
            elif operation == "vector":
                name = request.get("name")
                observation = request.get("observation")
                _require(
                    isinstance(name, str) and isinstance(observation, dict),
                    "vector needs a name and an observation object",
                    TypeError,
                )
                name = cast("str", name)
                observation = cast("dict[str, Any]", observation)
                answer = result_for_vector(name, observation, language=request_language, root=root)
            elif operation == "vectors":
                answer = checker_vectors.check()
            elif operation == "quit":
                answer = {"ok": True}
                output_stream.write(json.dumps(answer, ensure_ascii=False) + "\n")
                output_stream.flush()
                return 0
            else:
                _invalid_operation(operation)
        except Exception as exc:  # noqa: BLE001 - answer every request and keep serving
            answer = {"error": f"{type(exc).__name__}: {exc}"}
        output_stream.write(json.dumps(answer, ensure_ascii=False) + "\n")
        output_stream.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
