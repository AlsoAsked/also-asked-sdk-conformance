"""Decode a wire body into the normalised value runners compare (CONTRACT.md, "Normalised values").

The reference checks use this to confirm that a scenario's expected `value` is what the scripted
reply decodes to, through the model manifest `spec/models.json`, so an expectation can't drift from
its body. It also checks that each webhook vector's expected event matches its body. Only what the
contract defines is produced: concept field names, RFC 3339 UTC times with `Z`, `coordinates`,
`isComplete`, `isDeleted`, `isSuccess`, and `resultsDepthFirst` on Search (its queries' lists in
order), Query (its results and their descendants) and Result (its descendants, without itself),
each in pre-order. Standard library only.

A webhook body without `event_id` is an API v1 body, normalised first (contract): the
top-level copies of child results are removed by multiset subtraction of subtrees, positions are
rebuilt from the tree, and each query's status is derived from its results (`success` when it
has any, else null: v1 can't tell `error` from `no_results`). `queries` keeps every query whenever
the search's status is `success`, the one status the server lists v1 queries for; otherwise it
is null when the wire's is null and empty when it isn't. A live v1 body lists every result with
a parent ID at the top level, and root results store an empty parent ID, so each child result
appears once nested under its parent and again at the top level with its own subtree (the web
repo's LivePublicApiSearchResultsPresenter); a sandbox v1 body is a plain tree with no copies.
"""

from __future__ import annotations

import copy
import json
import math
import re
from collections import Counter
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from tools.common import ROOT, CheckError, load_json

TERMINAL = {"success", "no_results", "error"}
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
ENVELOPE = ("event_id", "event_type", "environment")


class MalformedWebhookBodyError(CheckError):
    """An authentic webhook body the SDK can't use: the SDK raises WebhookMalformedBodyError."""


MAX_OFFSET_HOURS = 23
MAX_OFFSET_MINUTES = 59
RFC3339 = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})[Tt]([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]+))?"
    r"(?:[Zz]|([+-])([0-9]{2}):([0-9]{2}))"
)


def parse_rfc3339(value: object) -> datetime | None:
    """Return a wire timestamp as a UTC datetime with its fraction truncated to milliseconds.

    None when it isn't an RFC 3339 date-time with `Z` or a numeric offset that names a real date
    and time: a zone-less or date-only value, another format, or a value that isn't a string
    decodes as if the field were missing (CONTRACT.md, "Responses").
    """
    match = RFC3339.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        return None
    year, month, day, hour, minute, second = (int(part) for part in match.group(1, 2, 3, 4, 5, 6))
    millis = int((match.group(7) or "0")[:3].ljust(3, "0"))
    offset = timedelta(0)
    if match.group(8):
        offset_hours, offset_minutes = int(match.group(9)), int(match.group(10))
        if offset_hours > MAX_OFFSET_HOURS or offset_minutes > MAX_OFFSET_MINUTES:
            return None
        offset = timedelta(hours=offset_hours, minutes=offset_minutes)
        offset = -offset if match.group(8) == "-" else offset
    try:
        moment = datetime(year, month, day, hour, minute, second, millis * 1000, timezone(offset))
        return moment.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def rfc3339(value: str) -> str:
    """Normalise a wire timestamp to UTC with `Z`, truncated to milliseconds.

    The fraction appears only when it isn't zero, without trailing zeros (CONTRACT.md, "Normalised
    values"). The value must parse (`parse_rfc3339`).
    """
    moment = parse_rfc3339(value)
    if moment is None:
        msg = f"{value!r} isn't an RFC 3339 date-time with an offset"
        raise CheckError(msg)
    text = moment.strftime("%Y-%m-%dT%H:%M:%S")
    if moment.microsecond:
        text += f".{moment.microsecond // 1000:03d}".rstrip("0")
    return text + "Z"


def _pre_order(results: list[dict[str, Any]]) -> list[list[int]]:
    """Return the positions of decoded results in pre-order (a missing position decodes to [])."""
    out: list[list[int]] = []
    for result in results:
        out.append(list(result["position"]))
        out.extend(_pre_order(result["results"]))
    return out


INVALID = object()
INT_RANGES = {
    "int32": (-(2**31), 2**31 - 1),
    "int64": (-(2**63), 2**63 - 1),
}


class Normaliser:
    """Decodes wire objects through the model manifest."""

    def __init__(self, models: dict[str, Any] | None = None) -> None:
        """Read spec/models.json unless a manifest is given."""
        self.models = (models or load_json(ROOT / "spec" / "models.json"))["models"]

    @staticmethod
    def _default(field_type: dict[str, Any]) -> object:
        """Return the type's default for a missing or wrong-typed scalar."""
        kind = field_type["kind"]
        if kind == "list":
            return []
        if kind == "boolean":
            return False
        if kind in {"integer", "number"}:
            return 0
        if kind == "datetime":
            return "1970-01-01T00:00:00Z"
        if kind in {"string", "enum"}:
            return ""
        return None

    def _decode(  # noqa: C901, PLR0911, PLR0912
        self, field_type: dict[str, Any], value: object
    ) -> object:
        """Decode a present non-null wire value, or return INVALID for a wrong type."""
        kind = field_type["kind"]
        if kind == "list":
            if not isinstance(value, list):
                return INVALID
            return [self._item(field_type["items"], item) for item in value]
        if kind == "model":
            if not isinstance(value, dict):
                return INVALID
            return self.model(field_type["name"], value)
        if kind in {"string", "enum"}:
            return value if isinstance(value, str) else INVALID
        if kind == "boolean":
            return value if type(value) is bool else INVALID
        if kind == "datetime":
            if not isinstance(value, str):
                return INVALID
            return rfc3339(value) if parse_rfc3339(value) is not None else INVALID
        if kind == "integer":
            if type(value) is bool:
                return INVALID
            if isinstance(value, Decimal):
                if not value.is_finite() or value != value.to_integral_value():
                    return INVALID
                number = int(value)
            elif isinstance(value, float):
                if not math.isfinite(value) or not value.is_integer():
                    return INVALID
                number = int(value)
            elif isinstance(value, int):
                number = value
            else:
                return INVALID
            low, high = INT_RANGES.get(field_type.get("format", "int64"), INT_RANGES["int64"])
            return number if low <= number <= high else INVALID
        if kind == "number":
            if type(value) is bool or not isinstance(value, (int, float, Decimal)):
                return INVALID
            try:
                double = float(value)
            except (OverflowError, ValueError):
                return INVALID
            return double if math.isfinite(double) else INVALID
        return value

    def _item(self, field_type: dict[str, Any], item: object) -> object:
        """Decode one list item; a wrong-typed item decodes to its type's default."""
        decoded = self._decode(field_type, item)
        return self._default(field_type) if decoded is INVALID else decoded

    def value(self, field_type: dict[str, Any], value: object) -> object:
        """Decode one wire value of a field type, defaulting a wrong-typed scalar."""
        if value is None:
            return [] if field_type["kind"] == "list" else None
        decoded = self._decode(field_type, value)
        if decoded is not INVALID:
            return decoded
        return self._default(field_type)

    def model(self, name: str, wire: dict[str, Any]) -> dict[str, Any]:
        """Decode a wire object as a model, with the contract's helper fields."""
        out: dict[str, Any] = {}
        for field in self.models[name]["fields"]:
            source = field["wire"]
            if isinstance(source, list):
                parts = [wire.get(part) for part in source]
                if any(part is None for part in parts):
                    out[field["concept"]] = None
                else:
                    coordinates = self.model(
                        field["type"]["name"], dict(zip(source, parts, strict=True))
                    )
                    fields = self.models[field["type"]["name"]]["fields"]
                    out[field["concept"]] = (
                        None
                        if any(coordinates.get(item["concept"]) is None for item in fields)
                        else coordinates
                    )
            elif source == "*":
                rest = {k: v for k, v in wire.items() if k not in ENVELOPE}
                out[field["concept"]] = self.model(field["type"]["name"], rest)
            elif not source:
                out[field["concept"]] = "v1.1" if "event_id" in wire else "v1"
            elif field.get("missing") == "error" and not isinstance(wire.get(source), str):
                found = wire.get(source)
                state = "missing or null" if found is None else f"a JSON {type(found).__name__}"
                msg = f"{name}.{field['concept']}: the wire field {source} is {state}, not a string"
                raise CheckError(msg)
            else:
                raw = wire.get(source)
                if raw is None:
                    out[field["concept"]] = self.value(field["type"], field.get("missing"))
                else:
                    decoded = self._decode(field["type"], raw)
                    out[field["concept"]] = (
                        self.value(field["type"], field.get("missing"))
                        if decoded is INVALID
                        else decoded
                    )
        self._helpers(name, wire, out)
        return out

    @staticmethod
    def _helpers(name: str, wire: dict[str, Any], out: dict[str, Any]) -> None:
        if name in {"Search", "SearchSummary"}:
            out["isDeleted"] = bool(out.get("deleted"))
        if name == "Search":
            status = out.get("status")
            known = status in TERMINAL or status in {"queueing", "pending", "running", "fetching"}
            out["isComplete"] = status in TERMINAL or (
                not known and wire.get("queries") is not None
            )
            out["resultsDepthFirst"] = [
                position for query in out["queries"] for position in query["resultsDepthFirst"]
            ]
        if name == "Query":
            out["isSuccess"] = out.get("status") == "success"
            out["resultsDepthFirst"] = _pre_order(out["results"])
        if name == "Result":
            # The result's descendants, without itself: the same meaning as on Search and Query.
            out["resultsDepthFirst"] = _pre_order(out["results"])


def _malformed(text: str) -> MalformedWebhookBodyError:
    return MalformedWebhookBodyError(f"v1 body can't be normalised: {text}")


def _results_list(value: object, where: str) -> list[dict[str, Any]]:
    """Return a v1 results list (null or missing is empty), checking every result is an object."""
    if value is None:
        return []
    if not isinstance(value, list):
        msg = f"{where} is {type(value).__name__}, not a list"
        raise _malformed(msg)
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            msg = f"{where}[{index}] is {type(item).__name__}, not an object"
            raise _malformed(msg)
        _results_list(item.get("results"), f"{where}[{index}].results")
    return value


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _descendants(result: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for child in result.get("results") or []:
        out.append(child)
        out.extend(_descendants(child))
    return out


def _with_positions(results: list[dict[str, Any]], parent: list[int]) -> list[dict[str, Any]]:
    out = []
    for index, result in enumerate(results, start=1):
        position = [*parent, index]
        children = _with_positions(result.get("results") or [], position)
        out.append({**result, "position": position, "results": children})
    return out


def v1_roots(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a v1 query's root results with positions: top-level copies of children removed.

    Removal is a multiset subtraction. The top-level results are taken from the largest subtree
    down, and among equal sizes from the last listed back, so a root comes before every copy of
    its descendants. One whose whole subtree is still owed by a kept root is a copy: it is removed
    and pays one occurrence. Any other is a root: it is kept and owes each of its strict
    descendants once. So a root whose content equals a result nested under another root stays,
    and of identical top-level results the copies are the last ones listed. A body without copies
    (a sandbox v1 body) keeps every result. The kept roots stay in v1's order.
    """
    canonical = [_canonical(result) for result in results]
    sizes = [len(_descendants(result)) for result in results]
    owed: Counter[str] = Counter()
    kept = set()
    for index in sorted(range(len(results)), key=lambda i: (-sizes[i], -i)):
        if owed[canonical[index]] > 0:
            owed[canonical[index]] -= 1
            continue
        kept.add(index)
        owed.update(_canonical(d) for d in _descendants(results[index]))
    roots = [result for index, result in enumerate(results) if index in kept]
    return _with_positions(roots, [])


def normalise_v1(body: dict[str, Any]) -> dict[str, Any]:
    """Return a v1 body as the v1.1-shaped wire object it normalises to (contract).

    Raises MalformedWebhookBodyError when `queries` or a results list isn't a list of objects.
    """
    queries = body.get("queries")
    if queries is not None and not isinstance(queries, list):
        msg = f"queries is {type(queries).__name__}, not a list"
        raise _malformed(msg)
    normalised = []
    for index, query in enumerate(queries or []):
        if not isinstance(query, dict):
            msg = f"queries[{index}] is {type(query).__name__}, not an object"
            raise _malformed(msg)
        roots = v1_roots(_results_list(query.get("results"), f"queries[{index}].results"))
        # v1 has no query status: a query with results succeeded. One without can be error or
        # no_results, which v1 can't tell apart, so its status is null.
        normalised.append({**query, "status": "success" if roots else None, "results": roots})
    out = copy.deepcopy(body)
    if queries is not None and body.get("status") != "success":
        # The server lists v1 queries for a successful search only. null stays null (an
        # incomplete search), so isComplete reads the same as for the raw body.
        normalised = []
    out["queries"] = None if queries is None else normalised
    return out


def _check_required(body: dict[str, Any]) -> None:
    """Refuse a wrong-typed `event_id` or `id`: the event can't be built without them."""
    for name in ("event_id", "id"):
        if name in body and not isinstance(body[name], str):
            msg = f"{name} is {type(body[name]).__name__}, not a string"
            raise MalformedWebhookBodyError(msg)


def webhook_event(raw: bytes, normaliser: Normaliser | None = None) -> dict[str, Any]:
    """Decode an authentic webhook body as the event verifyWebhook returns.

    Raises MalformedWebhookBodyError where the SDK raises WebhookMalformedBodyError: a body that
    isn't UTF-8 JSON (one that starts with a BOM included: it is never stripped), isn't an object,
    has a wrong-typed
    `event_id` or `id`, or is a v1 body that can't be normalised.
    """
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        msg = f"body isn't JSON: {exc}"
        raise MalformedWebhookBodyError(msg) from exc
    if not isinstance(body, dict):
        msg = f"body is a JSON {type(body).__name__}, not an object"
        raise MalformedWebhookBodyError(msg)
    _check_required(body)
    if "event_id" not in body:
        body = normalise_v1(body)
    try:
        return (normaliser or Normaliser()).model("WebhookEvent", body)
    except MalformedWebhookBodyError:
        raise
    except CheckError as exc:
        raise MalformedWebhookBodyError(str(exc)) from exc


def v1_view_of(event: dict[str, Any]) -> dict[str, Any]:
    """Return the event a v1 body should normalise to, from the v1.1 event of the same search.

    The documented v1 differences (contract): format v1; eventId, type and environment
    null; queries only when the search's status is success, and then every query, but only a
    query whose status is success and that has results keeps them and its status (v1 can't tell
    error from no_results, so any other query has a null status, which decodes to "", and no
    results).
    """
    search = copy.deepcopy(event["search"])
    if search.get("status") != "success":
        search["queries"] = []
    for query in search["queries"]:
        if not (query.get("status") == "success" and query.get("results")):
            query.update(status="", isSuccess=False, results=[], resultsDepthFirst=[])
    search["resultsDepthFirst"] = [
        position for query in search["queries"] for position in query["resultsDepthFirst"]
    ]
    return {
        **event,
        "eventId": None,
        "format": "v1",
        "type": None,
        "environment": None,
        "search": search,
    }


def mismatches(actual: object, expected: object, path: str = "value") -> list[str]:
    """Return where `actual` fails the partial match against `expected` (placeholders included)."""
    if expected == "$any":
        return []
    if expected == "$uuid4":
        ok = isinstance(actual, str) and UUID4.fullmatch(actual)
        return [] if ok else [f"{path} is {actual!r}, not a UUID v4"]
    if isinstance(expected, dict):
        return _object_mismatches(actual, expected, path)
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return [f"{path} is {actual!r}, expected {len(expected)} items"]
        return [
            problem
            for index, (a, e) in enumerate(zip(actual, expected, strict=True))
            for problem in mismatches(a, e, f"{path}[{index}]")
        ]
    if isinstance(expected, bool) or isinstance(actual, bool):
        same = type(actual) is type(expected) and actual == expected
    else:
        same = actual == expected
    return [] if same else [f"{path} is {actual!r}, expected {expected!r}"]


def _object_mismatches(actual: object, expected: dict[str, Any], path: str) -> list[str]:
    if not isinstance(actual, dict):
        return [f"{path} is {actual!r}, not an object"]
    problems = []
    for key, item in expected.items():
        if item == "$absent":
            # Absent or null (CONTRACT.md, "Placeholders"): dumps list nullable fields as null.
            if actual.get(key) is not None:
                problems.append(f"{path}.{key} is present")
        elif key not in actual:
            problems.append(f"{path}.{key} isn't in the decoded value")
        else:
            problems.extend(mismatches(actual[key], item, f"{path}.{key}"))
    return problems
