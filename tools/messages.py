"""Check scenario message expectations: at most one key phrase, in each SDK's own wording.

Messages are each SDK's own wording. The contract pins error fields, not message text, so a
scenario's `messageContains` is at most one short key phrase, checked as a substring by the
observations checker. A phrase may hold a names.json concept ID in braces, filled with that
SDK's own name (for example `{op.performSearch}`); per-language call forms and byte-wise templates
are gone. Standard library only.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from tools.common import ROOT, encoded_json, load_json, reply_headers

if TYPE_CHECKING:
    from tools.references import ScenarioReferences

REFERENCE = "python"
PLACEHOLDER = re.compile(r"\{([A-Za-z]+(?:\.[A-Za-z0-9_]+)*)\}")


def _symbols() -> dict[str, dict[str, str]]:
    rows = load_json(ROOT / "contract" / "names.json")["rows"]
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        for lang, cell in row.get("cells", {}).items():
            if isinstance(cell, dict) and "symbol" in cell:
                out.setdefault(row["id"], {})[lang] = str(cell["symbol"]).rsplit(".", 1)[-1]
    return out


class Messages:
    """Fill names.json concept placeholders in one language's spelling."""

    def __init__(self, language: str = REFERENCE) -> None:
        """Read names.json."""
        self.language = language
        self.symbols = _symbols()

    def fill(self, text: str, values: dict[str, Any]) -> str:
        """Fill values first, then names.json concept placeholders in this language's spelling."""

        def replace(match: re.Match[str]) -> str:
            name = match.group(1)
            if name in values:
                return str(values[name])
            symbol = self.symbols.get(name, {}).get(self.language)
            return symbol if symbol is not None else match.group(0)

        return PLACEHOLDER.sub(replace, text)

    def part_problems(self, part: object) -> list[str]:
        """Return why one message part isn't a valid key phrase or concept placeholder."""
        if not isinstance(part, str) or not part.strip():
            return [f"message part {part!r} is not a non-empty string"]
        problems = []
        for match in PLACEHOLDER.finditer(part):
            name = match.group(1)
            if name.startswith("call."):
                problems.append(
                    f"message part {part!r} names a per-language call form {{{name}}}; "
                    "call forms are no longer pinned"
                )
            elif name not in self.symbols:
                problems.append(
                    f"message part {part!r} names {{{name}}}, which isn't in names.json"
                )
        return problems


def _headers(reply: dict[str, Any]) -> dict[str, str]:
    return reply_headers(reply)


CUT_OFF = {"truncated-body", "bad-encoding", "short-encoded-body"}


def _json(reply: dict[str, Any]) -> object:
    body = reply.get("body")
    if reply.get("fault") in CUT_OFF:
        return None
    if isinstance(body, dict) and "json" in body:
        return body["json"]
    if isinstance(body, dict) and str(body.get("file", "")).endswith(".json"):
        return load_json(ROOT / "scenarios" / body["file"])
    return encoded_json(reply)


def _body_ray_id(body: object) -> str | None:
    """Return a body's usable `ray_id`: a non-empty string without a comma."""
    if not isinstance(body, dict):
        return None
    value = body.get("ray_id")
    if not isinstance(value, str):
        return None
    return None if value == "" or "," in value else value


def _ray_id(headers: dict[str, str], body: object, status: int | None) -> str | None:
    """Return a reply's Ray ID: the usable CF-Ray header, else a 300+ body ray_id."""
    ray = headers.get("cf-ray")
    if ray:
        return ray
    if status is not None and status < 300:  # noqa: PLR2004 - HTTP redirect
        return None
    return _body_ray_id(body)


def reply_ray_id(reply: dict[str, Any]) -> str | None:
    """Return a reply's Ray ID: its usable CF-Ray header, else a 300+ body's `ray_id`."""
    return _ray_id(_headers(reply), _json(reply), reply.get("status"))


class MessageCheck:
    """Checks that one error expectation's message parts are simplified key phrases."""

    def __init__(self, refs: ScenarioReferences, messages: Messages) -> None:
        """Share the reference checks' scenario and problem list."""
        self.refs = refs
        self.messages = messages

    def check(self, step: str, error: dict[str, Any]) -> None:
        """Check the error expectation's message fields: one key phrase at most, no call forms."""
        label = f"expect.steps.{step}.error"
        if "messageNotContains" in error:
            self.refs.problem(
                f"{label}.messageNotContains is no longer supported; assert one key phrase "
                "with messageContains instead"
            )
        wants = error.get("messageContains", [])
        if not isinstance(wants, list):
            self.refs.problem(f"{label}.messageContains is {wants!r}, not a list")
            return
        if len(wants) > 1:
            self.refs.problem(
                f"{label}.messageContains lists {len(wants)} parts; a scenario asserts at most "
                "one key phrase"
            )
        for part in wants:
            for problem in self.messages.part_problems(part):
                self.refs.problem(f"{label}.messageContains: {problem}")


def _message_expectations(node: object, path: str) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    if isinstance(node, dict):
        if "messageContains" in node or "messageNotContains" in node:
            out.append((path, node))
        for key, value in node.items():
            if key not in {"messageContains", "messageNotContains"}:
                out.extend(_message_expectations(value, f"{path}/{key}"))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            out.extend(_message_expectations(value, f"{path}/{index}"))
    return out


def check() -> list[str]:
    """Return every scenario source whose message expectations aren't simplified key phrases."""
    messages = Messages()
    problems: list[str] = []
    sources = sorted((ROOT / "scenarios" / "src").rglob("*.json"))
    for path in sources:
        data = json.loads(path.read_text(encoding="utf-8"))
        for where, node in _message_expectations(data, ""):
            label = f"{path.relative_to(ROOT).as_posix()}{where}"
            if "messageNotContains" in node:
                problems.append(f"{label}: messageNotContains is no longer supported")
            wants = node.get("messageContains", [])
            if not isinstance(wants, list) or len(wants) > 1:
                problems.append(f"{label}: messageContains must list at most one key phrase")
                continue
            for part in wants:
                problems.extend(f"{label}: {p}" for p in messages.part_problems(part))
    errors = load_json(ROOT / "contract" / "errors.json")
    for key in ("templates", "callForms"):
        if key in errors:
            problems.append(f"contract/errors.json still carries {key}")
    return problems
