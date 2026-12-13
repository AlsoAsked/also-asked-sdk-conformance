"""The checker vectors: expectations only a runner's matcher can get wrong, and a reference matcher.

`scenarios/checker-vectors.json` lists expectations paired with an observed value and whether the
matcher must fail it. A negative control can't cover these: a correct SDK never leaks a key or
doubles a header. Each runner feeds the vectors to its own matcher in a unit test; `matches` here is
the reference those matchers port, and `check` proves the vectors agree with it. Standard library
only.
"""

from __future__ import annotations

import json
import re
from typing import Any

from tools.common import ROOT, load_json

VECTORS = ROOT / "scenarios" / "checker-vectors.json"
KEYS = {
    "secretsAbsent",
    "stringFormsOmit",
    "messageNotContains",
    "exactlyOnce",
    "uuid4",
    "replayed",
    "requestIds",
    "hasCause",
    "serialisedKeeps",
    "serialisedDrops",
    "searchInputsOmit",
    "absentFields",
}
UUID4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


def matches(vector: dict[str, Any]) -> str | None:
    """Return why the vector's actual value fails its expectation, or None when it matches."""
    expect, actual = vector["expect"], vector["actual"]
    strings = actual.get("strings", [])
    for key, wanted in expect.items():
        if key not in KEYS:
            return f"unknown expectation key {key!r}"
        problem = _compare(key, wanted, actual, strings, vector.get("secrets", []))
        if problem:
            return problem
    return None


def _compare(  # noqa: C901, PLR0911, PLR0912 - one branch per key
    key: str,
    wanted: Any,  # noqa: ANN401 - each key has its own value type
    actual: dict[str, Any],
    strings: list[str],
    secrets: list[str],
) -> str | None:
    if key == "secretsAbsent" and wanted:
        for secret in secrets:
            if not secret.strip():
                continue
            for form in {secret, secret.strip()}:
                if form and any(form in text for text in strings):
                    return "a secret appears in a message or string form"
    elif key == "stringFormsOmit":
        for text in wanted:
            if any(text in form for form in strings):
                return f"a string form shows {text!r}"
    elif key == "messageNotContains":
        for text in wanted:
            if text in actual.get("message", ""):
                return f"the message contains {text!r}"
    elif key == "exactlyOnce":
        for name in wanted:
            sent = [h for h in actual.get("headers", []) if h[0].lower() == name.lower()]
            if len(sent) != 1:
                return f"{name} is sent {len(sent)} times"
    elif key == "uuid4":
        values = [h[1] for h in actual.get("headers", []) if h[0].lower() == wanted.lower()]
        if len(values) != 1 or not UUID4.fullmatch(values[0]):
            return f"{wanted} isn't one version 4 UUID"
    elif key == "replayed":
        if actual.get("meta", {}).get("replayed") is not wanted:
            return "meta.replayed differs"
    elif key == "requestIds" and actual.get("requestIds") != wanted:
        return "requestIds differ, or are in another order"
    elif key == "hasCause" and wanted and actual.get("cause") is None:
        return "the error dropped its cause"
    elif key == "serialisedKeeps":
        missing = [name for name in wanted if name not in actual.get("serialised", {})]
        if missing:
            return f"the serialised error lost {missing}"
    elif key == "serialisedDrops":
        kept = [name for name in wanted if name in actual.get("serialised", {})]
        if kept:
            return f"the serialised error still holds {kept}"
    elif key == "searchInputsOmit":
        text = json.dumps(actual.get("searchInputs", {}))
        if any(item in text for item in wanted):
            return "searchInputs holds a value it must omit"
    elif key == "absentFields":
        # `$absent` is "absent or null" at any depth (CONTRACT.md, "Placeholders"): a dump that
        # leaves an unset field out passes, one that holds a value fails.
        present = [name for name in wanted if actual.get("object", {}).get(name) is not None]
        if present:
            return f"{present} are present, not absent"
    return None


def check() -> list[str]:
    """Return a problem for each vector the reference matcher judges against its `mustFail`."""
    problems = []
    seen: set[str] = set()
    for vector in load_json(VECTORS)["vectors"]:
        name = vector["id"]
        if name in seen:
            problems.append(f"checker vector {name}: duplicate id")
        seen.add(name)
        failed = matches(vector) is not None
        if failed != vector["mustFail"]:
            verdict = "fails" if failed else "passes"
            problems.append(
                f"checker vector {name}: the reference matcher {verdict}, mustFail is "
                f"{vector['mustFail']}"
            )
        if not vector["mustFail"] and not any(
            other["key"] == vector["key"] and other["mustFail"]
            for other in load_json(VECTORS)["vectors"]
        ):
            problems.append(
                f"checker vector {name}: a passing vector needs a failing one for {vector['key']}"
            )
    return problems
