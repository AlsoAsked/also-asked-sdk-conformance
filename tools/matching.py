"""Partial-value matching for scenario and vector expectations (CONTRACT.md, "Placeholders").

Only what a central checker needs: `$absent`, `$any`, `$uuid4`, partial objects and lists of
equal length. Standard library only.
"""

from __future__ import annotations

import re
from typing import Any

UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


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
