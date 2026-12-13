"""Write the values the reference checks derive into an expanded scenario's expectations.

An author states only what a scenario is about. This module adds the rest of what
`tools/references.py` works out from the script, so a runner compares every one of them and an SDK
that returns an earlier response's value fails:

- on an error expectation: `requestId`, `rayId`, `credits`, `rateLimit` and `retryAfter` (the last
  response's, each when sent and the class has it), and `requestIds`, `rayIds` and `attempts`;
- on the `meta` of a step that succeeds with a ResponseMeta: `requestId`, `rayId`, `credits` and
  `rateLimit` of the last response (and `absent` for each it doesn't send), the POST's
  `idempotencyKey` when the scenario states it, and `replayed`;
- for a parallel call, the same values from its lane; when the runner's interleaving decides which
  free lane it takes, only the values every lane it could take gives.

A value is written only where the expectation doesn't state it. An expectation shared by the
scenario and its cases that reuse it is filled only with a value every one of them derives. The
reference checks still compare every stated value, so a source that states a derivable value
differently fails. Standard library only.
"""

from __future__ import annotations

from typing import Any

from tools.references import Contract, ScenarioReferences, merge_case

ERROR_KEYS = (
    "requestId",
    "rayId",
    "credits",
    "rateLimit",
    "retryAfter",
    "requestIds",
    "rayIds",
    "attempts",
    "firstSentAt",
    "retryBefore",
    "statusCode",
    "type",
    "retryable",
)
META_VALUES = ("requestId", "rayId", "credits", "rateLimit", "idempotencyKey", "replayed")
ERROR_META = ("requestId", "rayId", "credits", "rateLimit", "retryAfter")
DELETE_KEYS = ("requestId", "rayId", "credits", "rateLimit")
META_OPTIONAL = ("requestId", "rayId", "credits", "rateLimit")
MISSING = object()
# A value that differs with the lane a parallel call takes: neither derived nor absent.
VARIES = object()


def _plain(value: Any) -> Any:  # noqa: ANN401 - JSON values have no fixed type
    """Return a whole-number float as an int, so the JSON reads `30`, not `30.0`."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _expectation(case: dict[str, Any] | None) -> tuple[str, ...]:
    """Return where a variant's expectation lives: its own case, or the shared scenario."""
    if case is not None and "expect" in case:
        return ("cases", case["name"])
    return ("scenario",)


def _agreed(seen: list[Any], variants: int) -> Any:  # noqa: ANN401
    """Return the one value every variant derives, or MISSING."""
    if len(seen) != variants or any(value is VARIES or value != seen[0] for value in seen):
        return MISSING
    return seen[0]


def fill(scenario: dict[str, Any], contract: Contract | None = None) -> None:
    """Add every derivable value the scenario's expectations leave out, in place.

    A negative control is left as written: its expectation is wrong on purpose.
    """
    if "negative-control" in scenario.get("tags", []):
        return
    contract = contract or Contract()
    cases = {name: {**case, "name": name} for name, case in scenario.get("cases", {}).items()}
    variants = [None, *cases.values()]
    # (where the expectation lives, step, "error" or "meta") -> key -> what each variant derives
    found: dict[tuple[tuple[str, ...], str, str], dict[str, list[Any]]] = {}
    for case in variants:
        merged = scenario if case is None else merge_case(scenario, case)
        where = _expectation(case)
        for kind, derived in _lane_agreed(ScenarioReferences(contract, merged, scenario["id"])):
            names = {
                "error": (*ERROR_KEYS, "searchInputs"),
                "meta": META_VALUES,
                "delete": DELETE_KEYS,
            }[kind]
            for step, values in derived.items():
                slot = found.setdefault((where, step, kind), {})
                for key in names:
                    slot.setdefault(key, []).append(values.get(key, MISSING))
    _write(scenario, variants, found)


def _lane_agreed(references: ScenarioReferences) -> list[tuple[str, dict[str, dict[str, Any]]]]:
    """Return the error, meta and delete references of one scenario or case.

    For a parallel call they are the values it gets whichever free lane it takes
    (`ScenarioReferences.lane_assignments`).
    """
    references.all_lanes = True
    out: list[tuple[str, dict[str, dict[str, Any]]]] = []
    for kind, method in (
        ("error", ScenarioReferences.error_references),
        ("meta", ScenarioReferences.meta_references),
        ("delete", ScenarioReferences.delete_value_references),
    ):
        runs = []
        for assignment in references.lane_assignments():
            references.lane_calls = assignment
            runs.append(method(references))
        agreed: dict[str, dict[str, Any]] = {}
        for step in runs[0]:
            seen = [run.get(step, {}) for run in runs]
            keys = {key for values in seen for key in values}
            agreed[step] = {
                key: seen[0][key]
                if all(key in other and other[key] == seen[0].get(key) for other in seen)
                else VARIES
                for key in keys
            }
        out.append((kind, agreed))
    return out


def _write(
    scenario: dict[str, Any],
    variants: list[dict[str, Any] | None],
    found: dict[tuple[tuple[str, ...], str, str], dict[str, list[Any]]],
) -> None:
    for (where, step, kind), keys in found.items():
        holder = scenario if where == ("scenario",) else scenario["cases"][where[1]]
        count = sum(1 for case in variants if _expectation(case) == where)
        outcome = holder["expect"]["steps"][step]
        if kind == "error":
            _fill_error(outcome["error"], keys, count)
        elif kind == "delete":
            for key in DELETE_KEYS:
                value = _agreed(keys[key], count)
                if key not in outcome["value"] and value is not MISSING:
                    outcome["value"][key] = _plain(value)
        else:
            _fill_meta(outcome, keys, count)


def _fill_error(error: dict[str, Any], keys: dict[str, list[Any]], count: int) -> None:
    for key in ERROR_KEYS:
        value = _agreed(keys[key], count)
        if key not in error and value is not MISSING:
            error[key] = _plain(value)
    inputs = _agreed(keys["searchInputs"], count)
    if inputs is not MISSING and "searchInputs" not in error.get("fields", {}):
        error.setdefault("fields", {})["searchInputs"] = inputs
    present = list(error.get("present", []))
    absent = list(error.get("absent", []))
    for key in ERROR_META:
        if key in present or key in absent:
            continue
        seen = keys[key]
        if len(seen) == count and all(v is MISSING for v in seen):
            absent.append(key)
        elif _agreed(seen, count) is not MISSING:
            present.append(key)
    if present or absent:
        error["present"], error["absent"] = present, absent


def _fill_meta(outcome: dict[str, Any], keys: dict[str, list[Any]], count: int) -> None:
    meta: dict[str, Any] = outcome.get("meta", {})
    for key in META_VALUES:
        value = _agreed(keys[key], count)
        if key not in meta and value is not MISSING:
            meta[key] = _plain(value)
    absent = list(meta.get("absent", []))
    listed = {*absent, *meta.get("present", [])}
    for key in META_OPTIONAL:
        missing_everywhere = len(keys[key]) == count and all(v is MISSING for v in keys[key])
        if key not in listed and key not in meta and missing_everywhere:
            absent.append(key)
    if absent:
        meta["absent"] = absent
    if meta:
        outcome["meta"] = meta
