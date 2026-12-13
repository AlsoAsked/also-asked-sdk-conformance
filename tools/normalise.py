"""Decode a wire body into the normalised value runners compare (CONTRACT.md, "Normalised values").

The reference checks use this to confirm that a scenario's expected `value` is what the scripted
reply decodes to, through the model manifest `spec/models.json`, so an expectation can't drift from
its body. It also checks that each webhook vector's expected event matches its body. Only what the
contract defines is produced: concept field names, RFC 3339 UTC times with `Z`, `coordinates`,
`isComplete`, `isDeleted`, `isSuccess`, and `resultsDepthFirst` on Search (its queries' lists in
order), Query (its results and their descendants) and Result (its descendants, without itself),
each in pre-order. Standard library only.

A webhook body without `event_id` is an API v1 body, normalised first (contract): each
query's status is derived from its results, the top-level copies of child results are removed by
comparing subtrees, positions are rebuilt from the tree, and `queries` is empty unless the search's
status is `success` and every query has results (what contract "whole search
succeeded" means; every recorded pair follows it). v1 lists every result with a parent ID at the
top level, and root results store an empty parent ID, so each child result appears once nested
under its parent and again at the top level with its own subtree (the web repo's
LivePublicApiSearchResultsPresenter).
"""

from __future__ import annotations

import copy
import json
import re
from datetime import UTC, datetime
from typing import Any

from tools.common import ROOT, CheckError, load_json

TERMINAL = {"success", "no_results", "error"}
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
ENVELOPE = ("event_id", "event_type", "environment")


class MalformedWebhookBodyError(CheckError):
    """An authentic webhook body the SDK can't use: the SDK raises WebhookMalformedBodyError."""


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

    A top-level result is a copy when its whole subtree equals a strict descendant of any
    top-level result. A root can't be one (it is nobody's child), and no subtree equals its own
    strict descendant, so every root stays, whatever order v1 listed the copies in.
    """
    nested = {_canonical(d) for result in results for d in _descendants(result)}
    roots = [result for result in results if _canonical(result) not in nested]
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
        # no_results, which v1 can't tell apart, so such a search keeps no queries (below).
        normalised.append({**query, "status": "success" if roots else None, "results": roots})
    whole_success = (
        body.get("status") == "success"
        and bool(normalised)
        and all(query["status"] == "success" for query in normalised)
    )
    out = copy.deepcopy(body)
    # null stays null (an incomplete search), so isComplete reads the same as for the raw body
    out["queries"] = normalised if whole_success else (None if queries is None else [])
    return out


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build an object from its JSON pairs, refusing a repeated key."""
    names = [name for name, _ in pairs]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        msg = f"body repeats the property {repeated[0]!r}"
        raise MalformedWebhookBodyError(msg)
    return dict(pairs)


def _check_required(body: dict[str, Any]) -> None:
    """Refuse a wrong-typed `event_id` or `id`: the event can't be built without them."""
    for name in ("event_id", "id"):
        if name in body and not isinstance(body[name], str):
            msg = f"{name} is {type(body[name]).__name__}, not a string"
            raise MalformedWebhookBodyError(msg)


def webhook_event(raw: bytes, normaliser: Normaliser | None = None) -> dict[str, Any]:
    """Decode an authentic webhook body as the event verifyWebhook returns.

    Raises MalformedWebhookBodyError where the SDK raises WebhookMalformedBodyError: a body that
    isn't UTF-8 JSON, isn't an object, repeats a property in an object, has a wrong-typed
    `event_id` or `id`, or is a v1 body that can't be normalised.
    """
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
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
    null; and no queries unless the search's status is success and every query succeeded (has
    results, so its derived status is `success`).
    """
    search = copy.deepcopy(event["search"])
    queries = search.get("queries") or []
    if not (
        search.get("status") == "success"
        and queries
        and all(query.get("status") == "success" for query in queries)
    ):
        search["queries"] = []
        search["resultsDepthFirst"] = []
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
