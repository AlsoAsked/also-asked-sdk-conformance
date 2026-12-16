"""Decode a wire body into the normalised value runners compare (CONTRACT.md, "Normalised values").

The reference checks use this to confirm that a scenario's expected `value` is what the scripted
reply decodes to, through the model manifest `spec/models.json`, so an expectation can't drift from
its body. It also checks that each webhook vector's expected event matches its body. Only what the
contract defines is produced: concept field names, RFC 3339 UTC times with `Z`, `coordinates`,
`isComplete`, `isDeleted`, `isSuccess`, and `resultsDepthFirst` on Search (its queries' lists in
order), Query (its results and their descendants) and Result (its descendants, without itself),
each in pre-order. Standard library only.

A webhook body without `event_id` is an API v1 body: the SDK raises WebhookMalformedBodyError,
because the search was created through API v1 rather than API v1.1.
"""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime
from typing import Any

from tools.common import ROOT, CheckError, load_json

TERMINAL = {"success", "no_results", "error"}
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
ENVELOPE = ("event_id", "event_type", "environment")


class MalformedWebhookBodyError(CheckError):
    """An authentic webhook body the SDK can't use: the SDK raises WebhookMalformedBodyError."""


def parse_rfc3339(value: object) -> datetime | None:
    """Return a wire timestamp as a UTC datetime with its fraction truncated to milliseconds.

    Uses Python's standard ISO 8601 parser (`datetime.fromisoformat`) and converts an aware result
    to UTC. None when the value isn't a string, has no offset (zone-less or date-only), doesn't
    parse, or the type can't hold the instant: that decodes as if the field were missing
    (CONTRACT.md, "Responses").
    """
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    try:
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
            if type(value) is not int:
                return INVALID
            number = value
            low, high = INT_RANGES.get(field_type.get("format", "int64"), INT_RANGES["int64"])
            return number if low <= number <= high else INVALID
        if kind == "number":
            if type(value) is bool or not isinstance(value, (int, float)):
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
                out[field["concept"]] = "v1.1"
            elif (
                isinstance(field.get("missing"), str)
                and field["missing"] in {"error", "malformed"}
                and not isinstance(wire.get(source), str)
            ):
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


API_V1_MESSAGE = "This search was created through API v1, which this SDK doesn't support."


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
    has no `event_id` (a search created through API v1), or has a wrong-typed `event_id` or `id`.
    """
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        msg = f"body isn't JSON: {exc}"
        raise MalformedWebhookBodyError(msg) from exc
    if not isinstance(body, dict):
        msg = f"body is a JSON {type(body).__name__}, not an object"
        raise MalformedWebhookBodyError(msg)
    if "event_id" not in body:
        raise MalformedWebhookBodyError(API_V1_MESSAGE)
    _check_required(body)
    try:
        return (normaliser or Normaliser()).model("WebhookEvent", body)
    except MalformedWebhookBodyError:
        raise
    except CheckError as exc:
        raise MalformedWebhookBodyError(str(exc)) from exc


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
