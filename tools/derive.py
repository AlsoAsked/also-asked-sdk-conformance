"""Write the values the reference checks derive into an expanded scenario's expectations.

An author states only what a scenario is about. This module adds the rest of what
`tools/references.py` works out from the script, so a runner compares every one of them and an SDK
that returns an earlier response's value fails:

- on an error expectation: `requestId`, `rayId`, `credits`, `rateLimit` and `retryAfter` (the last
  response's, each when sent and the class has it), and `requestIds`, `rayIds` and `attempts`.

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
)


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


def fill(scenario: dict[str, Any], contract: Contract | None = None) -> None:
    """Add every derivable error value the scenario's expectations leave out, in place."""
    contract = contract or Contract()
    cases = {name: {**case, "name": name} for name, case in scenario.get("cases", {}).items()}
    # (where the expectation lives, step) -> key -> the values its variants derive
    found: dict[tuple[tuple[str, ...], str], dict[str, list[Any]]] = {}
    for case in [None, *cases.values()]:
        merged = scenario if case is None else merge_case(scenario, case)
        where = _expectation(case)
        derived = ScenarioReferences(contract, merged, scenario["id"]).error_references()
        for step, values in derived.items():
            slot = found.setdefault((where, step), {})
            for key, value in values.items():
                slot.setdefault(key, []).append(value)
    for (where, step), keys in found.items():
        holder = scenario if where == ("scenario",) else scenario["cases"][where[1]]
        error = holder["expect"]["steps"][step]["error"]
        variants = sum(1 for case in [None, *cases.values()] if _expectation(case) == where)
        for key in ERROR_KEYS:
            seen = keys.get(key, [])
            if key in error or len(seen) != variants or any(v != seen[0] for v in seen):
                continue
            error[key] = _plain(seen[0])
