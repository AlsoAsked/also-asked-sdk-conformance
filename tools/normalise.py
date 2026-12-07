"""Decode a wire body into the normalised value runners compare (CONTRACT.md, "Normalised values").

The reference checks use this to confirm that a scenario's expected `value` is what the scripted
reply decodes to, through the model manifest `spec/models.json`, so an expectation can't drift from
its body. It also checks that each webhook vector's expected event matches its body. Only what the
contract defines is produced: concept field names, RFC 3339 UTC times with `Z`, `coordinates`,
`isComplete`, `isDeleted`, `isSuccess` and `resultsDepthFirst` on Search and Query. Standard library
only.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from tools.common import ROOT, CheckError, load_json

TERMINAL = {"success", "no_results", "error"}
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
ENVELOPE = ("event_id", "event_type", "environment")


def rfc3339(value: str) -> str:
    """Normalise a wire timestamp to UTC with `Z`, keeping a fraction only when it isn't zero."""
    moment = datetime.fromisoformat(value).astimezone(UTC)
    text = moment.strftime("%Y-%m-%dT%H:%M:%S")
    if moment.microsecond:
        text += f".{moment.microsecond:06d}".rstrip("0")
    return text + "Z"


def _pre_order(results: list[dict[str, Any]]) -> list[list[int]]:
    """Return the positions of decoded results in pre-order (a missing position decodes to [])."""
    out: list[list[int]] = []
    for result in results:
        out.append(list(result["position"]))
        out.extend(_pre_order(result["results"]))
    return out


class Normaliser:
    """Decodes wire objects through the model manifest."""

    def __init__(self, models: dict[str, Any] | None = None) -> None:
        """Read spec/models.json unless a manifest is given."""
        self.models = (models or load_json(ROOT / "spec" / "models.json"))["models"]

    def value(self, field_type: dict[str, Any], value: object) -> object:
        """Decode one wire value of a field type."""
        kind = field_type["kind"]
        if value is None:
            return [] if kind == "list" else None
        if kind == "list" and isinstance(value, list):
            return [self.value(field_type["items"], item) for item in value]
        if kind == "model" and isinstance(value, dict):
            return self.model(field_type["name"], value)
        if kind == "datetime" and isinstance(value, str):
            return rfc3339(value)
        return value

    def model(self, name: str, wire: dict[str, Any]) -> dict[str, Any]:
        """Decode a wire object as a model, with the contract's helper fields."""
        out: dict[str, Any] = {}
        for field in self.models[name]["fields"]:
            source = field["wire"]
            if isinstance(source, list):
                parts = [wire.get(part) for part in source]
                out[field["concept"]] = (
                    None
                    if any(part is None for part in parts)
                    else self.model(field["type"]["name"], dict(zip(source, parts, strict=True)))
                )
            elif source == "*":
                rest = {k: v for k, v in wire.items() if k not in ENVELOPE}
                out[field["concept"]] = self.model(field["type"]["name"], rest)
            elif not source:
                out[field["concept"]] = "v1.1" if "event_id" in wire else "v1"
            elif wire.get(source) is not None or (source in wire and field.get("modelNullable")):
                out[field["concept"]] = self.value(field["type"], wire[source])
            elif field.get("missing") == "error":
                msg = f"{name}.{field['concept']}: the wire field {source} is missing or null"
                raise CheckError(msg)
            else:
                # Absent, or null where the spec doesn't allow it: the manifest's missing value.
                out[field["concept"]] = self.value(field["type"], field.get("missing"))
        self._helpers(name, wire, out)
        return out

    @staticmethod
    def _helpers(name: str, wire: dict[str, Any], out: dict[str, Any]) -> None:
        if name in {"Search", "SearchSummary"}:
            out["isDeleted"] = bool(wire.get("deleted"))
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
            if key in actual:
                problems.append(f"{path}.{key} is present")
        elif key not in actual:
            problems.append(f"{path}.{key} isn't in the decoded value")
        else:
            problems.extend(mismatches(actual[key], item, f"{path}.{key}"))
    return problems
