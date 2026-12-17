"""Helpers shared by the repository tools: paths, JSON files and hashes."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def load_json(path: Path) -> Any:  # noqa: ANN401 - JSON documents have no fixed type
    """Read a UTF-8 JSON file."""
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def dump_json(value: object) -> str:
    """Serialise a JSON value the way the repository stores generated JSON files."""
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def write_json(path: Path, value: object) -> None:
    """Write a JSON value to a file, creating its directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_json(value), encoding="utf-8", newline="\n")


def duration_seconds(value: dict[str, Any]) -> float:
    """Return a scenario duration's seconds, a tagged `{"$number": "NaN"}` included."""
    seconds = value["seconds"]
    if isinstance(seconds, dict):
        # float() reads "NaN", "Infinity" and "-Infinity", the tags the schema allows.
        return float(seconds["$number"])
    return float(seconds)


def replayed(value: str | None) -> bool:
    """Decode `Idempotent-Replayed`: true only for `true`, trimmed and ASCII case-insensitive."""
    return value is not None and value.strip(" \t").lower() == "true"


def sha256_bytes(data: bytes) -> str:
    """Return the lowercase hex SHA-256 of some bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Return the lowercase hex SHA-256 of a file's bytes."""
    return sha256_bytes(path.read_bytes())


def relative(path: Path) -> str:
    """Return a path relative to the repository root, with forward slashes."""
    return path.resolve().relative_to(ROOT).as_posix()


def is_idempotency_conflict(reply: dict[str, Any]) -> bool:
    """Whether a reply is the API's own 409, the typed `idempotency_key_in_progress` JSON object."""
    body = reply.get("body")
    if reply.get("status") != 409 or not isinstance(body, dict):  # noqa: PLR2004
        return False
    payload = body.get("json")
    return isinstance(payload, dict) and payload.get("status") == "idempotency_key_in_progress"


def server_error_retryable(status: int | None) -> bool:
    """Whether an `ApiError` with this status is retryable: a 5xx except 525 and 526."""
    return status is not None and 500 <= status < 600 and status not in {525, 526}  # noqa: PLR2004 - HTTP status codes


def merge_case(scenario: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """Return a scenario with one of its cases merged in (CONTRACT.md, "Scenario sources").

    The case's `client` is merged over the scenario's one level deep; `exchanges`, `expect` and
    `onlyFor` replace the scenario's when the case gives them.
    """
    merged = {key: value for key, value in scenario.items() if key != "cases"}
    if "client" in case:
        merged["client"] = {**scenario.get("client", {}), **case["client"]}
    for key in ("exchanges", "expect", "onlyFor"):
        if key in case:
            merged[key] = case[key]
    return merged


def reply_headers(reply: dict[str, Any]) -> dict[str, str]:
    """Return a reply's usable headers by lowercase name (CONTRACT.md, "Responses").

    A header that occurs more than once counts as missing, and so does an `X-Request-Id` or
    `CF-Ray` value with a comma (a stack that joins repeats with `, ` gives one).
    """
    pairs = reply.get("headers", [])
    counts: dict[str, int] = {}
    for name, _ in pairs:
        counts[name.lower()] = counts.get(name.lower(), 0) + 1
    return {
        name.lower(): value
        for name, value in pairs
        if counts[name.lower()] == 1
        and not (name.lower() in {"x-request-id", "cf-ray"} and "," in value)
    }


def new_page(before: dict[str, Any], exchange: dict[str, Any]) -> bool:
    """Whether an exchange of iterateSearches asks for another page than the one before it."""
    return bool(
        before.get("step") == exchange.get("step")
        and exchange["request"]["method"] == "GET"
        and exchange["request"]["path"] == "/search"
        and before["request"].get("query", {}).get("page")
        != exchange["request"].get("query", {}).get("page")
    )


def encoded_json(reply: dict[str, Any]) -> Any:  # noqa: ANN401 - JSON documents have no fixed type
    """Return the JSON a complete encoded reply body decodes to, or None.

    The body file's entry in `scenarios/bodies-provenance.json` says which plain file it is of.
    """
    encoding = reply.get("encoding")
    if not isinstance(encoding, dict) or reply.get("fault") in {
        "truncated-body",
        "bad-encoding",
        "short-encoded-body",
    }:
        return None
    name = str(encoding.get("file", "")).removeprefix("bodies/")
    plain = (
        load_json(ROOT / "scenarios" / "bodies-provenance.json")["files"].get(name, {}).get("of")
    )
    return None if plain is None else load_json(ROOT / "scenarios" / "bodies" / plain)


def headers_delayed_out(
    reply: dict[str, Any], *, timed_out: bool = False, limit: float | None = None
) -> bool:
    """Whether a reply's delayed headers outlast the attempt, so the SDK times out waiting.

    That is when the step ends in ApiTimeoutError (the delay is what timed out), or when the delay
    reaches the attempt's timeout, whatever the step ends in.
    """
    if "delayHeaders" not in reply:
        return False
    return timed_out or (limit is not None and reply["delayHeaders"] >= limit)


class CheckError(Exception):
    """A check found a problem; the message says what and how to fix it."""


TITLES = {
    "php": "PHP",
    "typescript": "TypeScript",
    "dotnet": ".NET",
    "python": "Python",
    "rust": "Rust",
    "go": "Go",
}
LANGUAGES = tuple(TITLES)


def parse_pairs(values: list[str]) -> dict[str, Path]:
    """Read `<lang>=<file>` options into a map; an unknown or repeated language is an error."""
    pairs: dict[str, Path] = {}
    for value in values:
        language, _, path = value.partition("=")
        if language not in TITLES or not path:
            msg = f"expected <lang>=<file> with a language of {', '.join(TITLES)}, got {value!r}"
            raise ValueError(msg)
        if language in pairs:
            msg = f"{language} is given twice"
            raise ValueError(msg)
        pairs[language] = Path(path)
    return pairs


def markdown_table(header: list[str], rows: list[list[str]]) -> list[str]:
    """Render a Markdown table, escaping the pipes in its cells."""
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines.extend("| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |" for row in rows)
    return lines


def problems_section(problems: list[str]) -> list[str]:
    """Render the "Problems" section of a generated report: a list, or the word none."""
    return ["## Problems", "", *(f"- {problem}" for problem in problems or ["none"])]


def write_output(text: str, output: Path | None) -> None:
    """Write generated text to a file, or to standard output without one."""
    if output is None:
        sys.stdout.write(text)
    else:
        output.write_text(text, encoding="utf-8", newline="\n")
