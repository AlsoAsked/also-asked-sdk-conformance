"""Build and check the webhook vectors (contract).

Usage:
    python tools/vectors.py build   # needs php and openssl: rewrites webhooks/vectors/*.json
    python tools/vectors.py check   # rebuilds in memory and compares; re-checks signatures

Bodies are fixtures of scenarios/fixtures.json (the spec's webhook example and patches of it),
encoded by `php webhooks/bodies.php` (json_encode, so the bytes match production; a fixture may be
turned into the API v1 body the sandbox sends first), or the v1 and
v1.1 bodies the web repo's server test recorded under webhooks/bodies/server-test/, taken byte for
byte after their SHA-256 is checked against webhooks/bodies/provenance.json. Signatures come from
`openssl mac` over those exact bytes, an independent tool, never from an SDK. Each vector records
how it was signed (`signedWith`: key ID, hex-decoded or not, join order, signed timestamp, the
signature, and whether a recipe then edited the signature header); the check recomputes every
signature from that record with Python's hmac and validates each verifiable v1.1 body against the
strict spec overlay. A recorded body's expected event is derived by tools/normalise.py, and the
check compares each v1 body's event with the v1.1 body of the same search, apart from the
documented v1 differences. The server's own signer is compared in the web repo's replay test.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import expand, normalise
from tools.common import ROOT, CheckError, load_json, write_json

if TYPE_CHECKING:
    from collections.abc import Callable

VECTORS = ROOT / "webhooks" / "vectors"
RECORDED = ROOT / "webhooks" / "bodies" / "server-test"
RECORDED_PROVENANCE = ROOT / "webhooks" / "bodies" / "provenance.json"
NOW = expand.epoch(expand.DEFAULT_CLOCK_START)  # 2026-12-01T12:00:00Z, 1796126400
TOLERANCE = 300
# json_encode output is stable from PHP 8.1 (serialize_precision -1); CI images have 8.3.
MINIMUM_PHP_VERSION_ID = 80100


def synthetic_key(n: int) -> str:
    """Return synthetic signing key n: the SHA-384 hex of a fixed label, 96 hex characters."""
    return hashlib.sha384(
        f"also-asked-sdk-conformance synthetic webhook signing key {n}".encode()
    ).hexdigest()


KEY = synthetic_key(1)
OTHER_KEY = synthetic_key(2)
API_KEY_LOOKALIKE = "aa-sandbox-ConformanceKeyThatIsNotASigningKey0000"
SYNTHETIC_KEYS = {"synthetic-1": KEY, "synthetic-2": OTHER_KEY}
RECORDED_SEARCHES = ("full-success-depth-3", "partial-failure", "failed", "no-results")


def _v1_result(question: str, slug: str, *children: dict[str, Any]) -> dict[str, Any]:
    """Return a v1 result (no position) with synthetic text and example.com links."""
    return {
        "question": question,
        "answer_excerpt": f"An answer to the question {question}",
        "answer_href": f"https://example.com/broad-beans/{slug}",
        "answer_page_title": f"{question} - Example Gardening",
        "ai_overview": False,
        "ai_overview_hrefs": None,
        "ai_overview_page_titles": None,
        "results": list(children),
    }


# A live v1 body whose first root has the same content as the child of the second root, then the
# child's top-level copy: multiset removal keeps both roots (CONTRACT.md, "Webhooks"; review).
SHARED_QUESTION = "Do broad beans need full sun?"
SECOND_ROOT = "How long do broad beans take to grow?"
V1_ROOT_EQUALS_NESTED_RESULT = {
    "id": "Hq3vN8xKp2LmR7tYc5WzB1dJs9FgE4aU",
    "language": "en",
    "region": "gb",
    "latitude": None,
    "longitude": None,
    "status": "success",
    "deleted": False,
    "depth": 2,
    "cached": False,
    "created_at": "2026-12-01T12:00:00+00:00",
    "updated_at": "2026-12-01T12:00:21+00:00",
    "cached_at": None,
    "queries": [
        {
            "term": "How to grow broad beans?",
            "language_fallback": False,
            "region_fallback": False,
            "results": [
                _v1_result(SHARED_QUESTION, "sun"),
                _v1_result(SECOND_ROOT, "g1", _v1_result(SHARED_QUESTION, "sun")),
                _v1_result(SHARED_QUESTION, "sun"),
            ],
        }
    ],
}


def _as_sandbox_v1(body: dict[str, Any]) -> dict[str, Any]:
    """Return a v1.1 body as the sandbox sends it to API v1: no envelope, query status or position.

    The sandbox presenter builds a plain tree for every version and only drops `position` for v1
    (the web repo's SandboxPublicApiGetSearchRequestResource), so the body has no top-level copies.
    """

    def result(item: dict[str, Any]) -> dict[str, Any]:
        out = {k: v for k, v in item.items() if k != "position"}
        out["results"] = [result(child) for child in item.get("results") or []]
        return out

    out = {k: v for k, v in body.items() if k not in normalise.ENVELOPE}
    out["queries"] = [
        {
            **{k: v for k, v in query.items() if k not in {"status", "results"}},
            "results": None
            if query.get("results") is None
            else [result(item) for item in query["results"]],
        }
        for query in body["queries"]
    ]
    return out


# Each body: a fixture (with `as: v1`, the sandbox's API v1 body of it) encoded with json_encode's
# flags with a prefix and a suffix, raw bytes, or a recorded file.
BODIES: dict[str, dict[str, Any]] = {
    **{
        f"recorded-{search}-{version}": {"recorded": f"{search}-{version}.json"}
        for search in RECORDED_SEARCHES
        for version in ("v1", "v1.1")
    },
    "recorded-website-search-v1.1": {"recorded": "website-search-v1.1.json"},
    "v1.1-success": {"fixture": "webhook-event-accented"},
    "v1.1-sandbox": {"fixture": "webhook-event-sandbox"},
    "v1.1-deleted": {"fixture": "webhook-event-deleted"},
    "v1.1-queries-null": {"fixture": "webhook-event-started"},
    "v1.1-created": {"fixture": "webhook-event-created"},
    "v1.1-unescaped-utf8": {"fixture": "webhook-event-accented", "flags": "unescaped"},
    "v1.1-trailing-newline": {"fixture": "webhook-event-accented", "suffix": "\n"},
    "v1.1-bom": {"fixture": "webhook-event-accented", "prefix": "\ufeff"},
    "non-object": {"json": [1, 2, 3]},
    "empty": {"raw": ""},
    "search-id-number": {
        "raw": '{"event_id":"4Jk2mQ9xVb7NzR1cT8yHp3LdWs6FgE0a","event_type":"search_succeeded",'
        '"environment":"live","id":12345,"status":"success"}'
    },
    "event-id-number": {
        "raw": '{"event_id":12345,"event_type":"search_succeeded","environment":"live",'
        '"id":"9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba","status":"success"}'
    },
    "v1-unnormalisable": {"fixture": "webhook-v1-unnormalisable"},
    "v1-sandbox": {"fixture": "webhook-event-sandbox", "as": "v1"},
    "v1-root-equals-nested-result": {"json": V1_ROOT_EQUALS_NESTED_RESULT},
    "v1.1-unknown-fields": {"fixture": "webhook-event-unknown-fields"},
}


SEARCH_ID = "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba"
RESULTS_DEPTH_FIRST = [[1], [1, 1], [1, 1, 1], [1, 1, 2], [1, 1, 3], [1, 2]]
EVENT: dict[str, Any] = {
    "eventId": "4Jk2mQ9xVb7NzR1cT8yHp3LdWs6FgE0a",
    "format": "v1.1",
    "type": "search_succeeded",
    "environment": "live",
    "search": {
        "id": SEARCH_ID,
        "status": "success",
        "isComplete": True,
        "isDeleted": False,
        "queries": [
            {
                "term": "When to plant out broad beans?",
                "isSuccess": True,
                "resultsDepthFirst": RESULTS_DEPTH_FIRST,
            },
            {"term": "How to grow broad beans?", "isSuccess": False, "resultsDepthFirst": []},
            {"term": "When to harvest broad beans?", "isSuccess": False, "resultsDepthFirst": []},
        ],
    },
}


def hmac_signature(key: str, message: bytes, *, hex_key: bool = False) -> str:
    """Return the lowercase hex HMAC-SHA384 of a message, as Python's hmac computes it."""
    key_bytes = bytes.fromhex(key) if hex_key else key.encode("utf-8")
    return hmac.new(key_bytes, message, hashlib.sha384).hexdigest()


def signed_message(body: bytes, timestamp: str, join: str) -> bytes:
    """Return the bytes a signature covers: `body.timestamp` (the spec's) or `timestamp.body`."""
    stamp = timestamp.encode("utf-8")
    return body + b"." + stamp if join == "body.timestamp" else stamp + b"." + body


def openssl_signature(key: str, message: bytes, *, hex_key: bool = False) -> str:
    """Return the lowercase hex HMAC-SHA384 that `openssl mac` computes."""
    openssl = shutil.which("openssl")
    if openssl is None:
        msg = "openssl isn't on PATH"
        raise CheckError(msg)
    option = f"hexkey:{key}" if hex_key else f"key:{key}"
    out = subprocess.run(  # noqa: S603 - fixed arguments, synthetic keys only
        [openssl, "mac", "-digest", "SHA384", "-macopt", option, "HMAC"],
        input=message,
        capture_output=True,
        check=True,
    ).stdout
    return out.decode("ascii").strip().lower()


def body_inputs() -> dict[str, dict[str, Any]]:
    """Resolve each vector body's fixture into the input webhooks/bodies.php encodes."""
    fixtures = expand.expander().fixtures
    inputs: dict[str, dict[str, Any]] = {}
    for name, body in BODIES.items():
        if "recorded" in body:
            continue
        if "raw" in body:
            inputs[name] = {"raw": body["raw"]}
            continue
        value = fixtures.get(body["fixture"]) if "fixture" in body else body["json"]
        if body.get("as") == "v1":
            value = _as_sandbox_v1(value)
        inputs[name] = {
            "json": value,
            "flags": body.get("flags", "default"),
            "prefix": body.get("prefix", ""),
            "suffix": body.get("suffix", ""),
        }
    return inputs


def php_bodies() -> dict[str, bytes]:
    """Encode each body with webhooks/bodies.php and return its bytes."""
    php = shutil.which("php")
    if php is None:
        msg = "php isn't on PATH; it builds the vector bodies with json_encode"
        raise CheckError(msg)
    version = subprocess.run(  # noqa: S603 - fixed arguments
        [php, "-r", "echo PHP_VERSION_ID;"], capture_output=True, check=True, text=True
    ).stdout.strip()
    if not version.isdigit() or int(version) < MINIMUM_PHP_VERSION_ID:
        msg = f"php {version} is older than 8.1, whose json_encode the vector bytes assume"
        raise CheckError(msg)
    out = subprocess.run(  # noqa: S603 - fixed arguments
        [php, str(ROOT / "webhooks" / "bodies.php")],
        input=json.dumps(body_inputs(), ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        check=True,
    ).stdout
    return {name: base64.b64decode(value) for name, value in json.loads(out).items()}


def recorded_bodies() -> dict[str, bytes]:
    """Read each recorded body byte for byte, after checking its SHA-256 against provenance.json."""
    files = load_json(RECORDED_PROVENANCE)["files"]
    out: dict[str, bytes] = {}
    for name, body in BODIES.items():
        if "recorded" not in body:
            continue
        file = body["recorded"]
        data = (RECORDED / file).read_bytes()
        expected = files.get(file, {}).get("sha256")
        if hashlib.sha256(data).hexdigest() != expected:
            msg = (
                f"webhooks/bodies/server-test/{file} doesn't match its SHA-256 in "
                "webhooks/bodies/provenance.json; recorded bodies are never edited or reformatted"
            )
            raise CheckError(msg)
        out[name] = data
    return out


def all_bodies() -> dict[str, bytes]:
    """Return every vector body: json_encode'd fixtures and raw strings, then recorded files."""
    return {**php_bodies(), **recorded_bodies()}


def canonical_headers(
    signature: str,
    timestamp: str,
    *,
    environment: str = "live",
    event_type: str = "search_succeeded",
) -> list[list[str]]:
    """Return the headers of a delivery, with the Go-canonical names the webhook proxy writes."""
    return [
        ["Content-Type", "application/json"],
        ["User-Agent", "AlsoAsked/1.0"],
        ["X-Alsoasked-Api-Version", "1.0"],
        ["X-Alsoasked-Credits", "995"],
        ["X-Alsoasked-Environment", environment],
        ["X-Alsoasked-Signature", signature],
        ["X-Alsoasked-Timestamp", timestamp],
        ["X-Alsoasked-Webhook-Event", event_type],
    ]


@dataclass
class Recipe:
    """How one vector is made."""

    id: str
    title: str
    body: str
    # None: the event tools/normalise.py decodes from the body (recorded bodies)
    expect: dict[str, Any] | None
    timestamp: str = str(NOW)
    signed_timestamp: str | None = None
    key_id: str = "synthetic-1"
    hex_key: bool = False
    join: str = "body.timestamp"
    verify_key: str = KEY
    edit_headers: Callable[[list[list[str]]], list[list[str]]] | None = None
    tamper: Callable[[bytes], bytes] | None = None
    forms: list[str] = field(default_factory=lambda: ["raw", "stream", "request"])
    max_body_bytes: int | None = None
    environment: str = "live"
    # The X-AlsoAsked-Webhook-Event header; None: the body's event_type, as the server sends it
    # (search_succeeded for a body without one).
    event_type: str | None = None
    # The clock the runner sets. It keeps its fraction, so a recipe can put an event just inside
    # or outside the tolerance.
    now: float = NOW
    # Sends a Content-Length header with the body's length, as production deliveries do.
    content_length: bool = False
    only_for: list[str] | None = None
    # How a request form's runner feeds the body, and how much of it may be read.
    reads: dict[str, Any] | None = None
    # Why the body breaks the strict spec overlay on purpose; the check then requires it to.
    overlay_exempt: str | None = None


def _error(
    cls: str, reason: str | None = None, contains: list[str] | None = None
) -> dict[str, Any]:
    out: dict[str, Any] = {"error": {"class": cls, "retryable": False, "secretsAbsent": True}}
    if reason is not None:
        out["error"]["reason"] = reason
    if contains:
        out["error"]["messageContains"] = contains
    return out


def _with_signature(value: str) -> Callable[[list[list[str]]], list[list[str]]]:
    def edit(headers: list[list[str]]) -> list[list[str]]:
        return [[n, value if n == "X-Alsoasked-Signature" else v] for n, v in headers]

    return edit


def _rename(transform: Callable[[str], str]) -> Callable[[list[list[str]]], list[list[str]]]:
    def edit(headers: list[list[str]]) -> list[list[str]]:
        return [[transform(n) if n.startswith("X-Alsoasked") else n, v] for n, v in headers]

    return edit


def _spec_case(name: str) -> str:
    return name.replace("X-Alsoasked-", "X-AlsoAsked-")


def _without(header: str) -> Callable[[list[list[str]]], list[list[str]]]:
    def edit(headers: list[list[str]]) -> list[list[str]]:
        return [[n, v] for n, v in headers if n != header]

    return edit


def _duplicate_signature(headers: list[list[str]]) -> list[list[str]]:
    out: list[list[str]] = []
    for name, value in headers:
        out.append([name, value])
        if name == "X-Alsoasked-Signature":
            out.append([name, "0" * 96])
    return out


def _with_timestamp(value: str) -> Callable[[list[list[str]]], list[list[str]]]:
    def edit(headers: list[list[str]]) -> list[list[str]]:
        return [[n, value if n == "X-Alsoasked-Timestamp" else v] for n, v in headers]

    return edit


def _duplicate_timestamp(headers: list[list[str]]) -> list[list[str]]:
    out: list[list[str]] = []
    for name, value in headers:
        out.append([name, value])
        if name == "X-Alsoasked-Timestamp":
            out.append([name, str(NOW - 1000)])
    return out


def _comma_join_timestamp(headers: list[list[str]]) -> list[list[str]]:
    stale = str(NOW - 1000)
    return [[n, f"{v}, {stale}" if n == "X-Alsoasked-Timestamp" else v] for n, v in headers]


def _signature_suffix(suffix: str) -> Callable[[list[list[str]]], list[list[str]]]:
    def edit(headers: list[list[str]]) -> list[list[str]]:
        return [[n, v + suffix if n == "X-Alsoasked-Signature" else v] for n, v in headers]

    return edit


def _comma_join_signature(headers: list[list[str]]) -> list[list[str]]:
    return [[n, f"{v}, {'0' * 96}" if n == "X-Alsoasked-Signature" else v] for n, v in headers]


def _upper_signature(headers: list[list[str]]) -> list[list[str]]:
    return [[n, v.upper() if n == "X-Alsoasked-Signature" else v] for n, v in headers]


def _signature_length(delta: int) -> Callable[[list[list[str]]], list[list[str]]]:
    def edit(headers: list[list[str]]) -> list[list[str]]:
        def changed(value: str) -> str:
            return value[:delta] if delta < 0 else value + "a" * delta

        return [[n, changed(v) if n == "X-Alsoasked-Signature" else v] for n, v in headers]

    return edit


def _tamper(body: bytes) -> bytes:
    return body.replace(b'"status":"success"', b'"status":"error"', 1)


EVENT_SANDBOX = {**EVENT, "environment": "sandbox"}
# The sandbox's v1 body of EVENT_SANDBOX: the same tree, and the queries without results get a
# null status, which decodes to "".
EVENT_SANDBOX_V1 = {
    **EVENT,
    "eventId": None,
    "format": "v1",
    "type": None,
    "environment": None,
    "search": {
        **EVENT["search"],
        "queries": [
            {**EVENT["search"]["queries"][0], "status": "success"},
            *({**query, "status": "", "results": []} for query in EVENT["search"]["queries"][1:]),
        ],
        "resultsDepthFirst": RESULTS_DEPTH_FIRST,
    },
}
ARABIC = "".join(chr(0x0660 + int(d)) for d in str(NOW))
SIGNATURE_FORMAT = "invalid_signature_format"
OUTSIDE = "timestamp_outside_tolerance"

RECIPES = [
    Recipe(
        "valid-v1-1",
        "A valid v1.1 body with escaped slashes and \\u escapes verifies",
        "v1.1-success",
        {"event": EVENT},
    ),
    Recipe(
        "valid-sandbox-environment",
        "A valid body from the sandbox environment verifies; handlers compare environment",
        "v1.1-sandbox",
        {"event": EVENT_SANDBOX},
        environment="sandbox",
    ),
    Recipe(
        "tampered-body",
        "A body changed after signing fails",
        "v1.1-success",
        _error("WebhookVerificationError", "signature_mismatch"),
        tamper=_tamper,
    ),
    Recipe(
        "tolerance-300-past",
        "A timestamp exactly 300 s old verifies",
        "v1.1-success",
        {"event": EVENT},
        timestamp=str(NOW - 300),
    ),
    Recipe(
        "tolerance-300-5-past",
        "A timestamp 300.5 s old fails: the clock keeps its fraction",
        "v1.1-success",
        _error("WebhookVerificationError", OUTSIDE),
        timestamp=str(NOW - 300),
        now=NOW + 0.5,
    ),
    Recipe(
        "tolerance-300-4-past",
        "A timestamp 300.4 s old fails: a clock that rounds to the nearest second reads 300",
        "v1.1-success",
        _error("WebhookVerificationError", OUTSIDE),
        timestamp=str(NOW - 300),
        now=NOW + 0.4,
    ),
    Recipe(
        "tolerance-299-5-past",
        "A timestamp 299.5 s old verifies",
        "v1.1-success",
        {"event": EVENT},
        timestamp=str(NOW - 300),
        now=NOW - 0.5,
    ),
    Recipe(
        "tolerance-301-past",
        "A timestamp 301 s old fails",
        "v1.1-success",
        _error("WebhookVerificationError", OUTSIDE),
        timestamp=str(NOW - 301),
    ),
    Recipe(
        "tolerance-300-future",
        "A timestamp exactly 300 s ahead verifies",
        "v1.1-success",
        {"event": EVENT},
        timestamp=str(NOW + 300),
    ),
    Recipe(
        "tolerance-300-4-future",
        "A timestamp 300.4 s ahead fails: a clock that rounds to the nearest second reads 300",
        "v1.1-success",
        _error("WebhookVerificationError", OUTSIDE),
        timestamp=str(NOW + 300),
        now=NOW - 0.4,
    ),
    Recipe(
        "tolerance-301-future",
        "A timestamp 301 s ahead fails",
        "v1.1-success",
        _error("WebhookVerificationError", OUTSIDE),
        timestamp=str(NOW + 301),
    ),
    Recipe(
        "wrong-key",
        "A body signed with another key fails",
        "v1.1-success",
        _error("WebhookVerificationError", "signature_mismatch"),
        key_id="synthetic-2",
    ),
    Recipe(
        "hex-decoded-key",
        "A signature made with the hex-decoded key fails: the key's characters are the key bytes",
        "v1.1-success",
        _error("WebhookVerificationError", "signature_mismatch"),
        hex_key=True,
    ),
    Recipe(
        "timestamp-first-join",
        "A signature over timestamp.body fails",
        "v1.1-success",
        _error("WebhookVerificationError", "signature_mismatch"),
        join="timestamp.body",
    ),
    Recipe(
        "uppercase-signature",
        "An uppercase signature verifies (compared case-insensitively)",
        "v1.1-success",
        {"event": EVENT},
        edit_headers=_upper_signature,
    ),
    Recipe(
        "signature-95-characters",
        "A 95-character signature is malformed",
        "v1.1-success",
        _error("WebhookVerificationError", SIGNATURE_FORMAT),
        edit_headers=_signature_length(-1),
    ),
    Recipe(
        "signature-97-characters",
        "A 97-character signature is malformed",
        "v1.1-success",
        _error("WebhookVerificationError", SIGNATURE_FORMAT),
        edit_headers=_signature_length(1),
    ),
    Recipe(
        "signature-non-hex",
        "A signature with a non-hex character is malformed",
        "v1.1-success",
        _error("WebhookVerificationError", SIGNATURE_FORMAT),
        edit_headers=_with_signature("g" * 96),
    ),
    Recipe(
        "signature-non-ascii",
        "A signature with a non-ASCII character is malformed",
        "v1.1-success",
        _error("WebhookVerificationError", SIGNATURE_FORMAT),
        edit_headers=_with_signature("a" * 95 + "é"),
    ),
    Recipe(
        "timestamp-plus-sign",
        "A timestamp with a plus sign is invalid",
        "v1.1-success",
        _error("WebhookVerificationError", "invalid_timestamp"),
        timestamp="+" + str(NOW),
    ),
    Recipe(
        "timestamp-exponent",
        "A timestamp in exponent form is invalid",
        "v1.1-success",
        _error("WebhookVerificationError", "invalid_timestamp"),
        timestamp="1e9",
    ),
    Recipe(
        "timestamp-13-digits",
        "A 13-digit timestamp is invalid",
        "v1.1-success",
        _error("WebhookVerificationError", "invalid_timestamp"),
        timestamp=str(NOW) + "000",
    ),
    Recipe(
        "timestamp-arabic-indic-digits",
        "A timestamp in Arabic-Indic digits is invalid",
        "v1.1-success",
        _error("WebhookVerificationError", "invalid_timestamp"),
        timestamp=ARABIC,
    ),
    Recipe(
        "timestamp-leading-space",
        "A timestamp with a leading space, signed over the trimmed value, verifies",
        "v1.1-success",
        {"event": EVENT},
        timestamp=" " + str(NOW),
        signed_timestamp=str(NOW),
    ),
    Recipe(
        "timestamp-leading-nbsp",
        "A timestamp with a leading no-break space is invalid (only space and tab are trimmed)",
        "v1.1-success",
        _error("WebhookVerificationError", "invalid_timestamp"),
        timestamp="\u00a0" + str(NOW),
        signed_timestamp=str(NOW),
    ),
    Recipe(
        "timestamp-comma-joined",
        "A timestamp header joined with another by `, ` uses its first element",
        "v1.1-success",
        {"event": EVENT},
        edit_headers=_comma_join_timestamp,
    ),
    Recipe(
        "timestamp-duplicated",
        "A list-valued timestamp header uses its first value",
        "v1.1-success",
        {"event": EVENT},
        edit_headers=_duplicate_timestamp,
    ),
    Recipe(
        "timestamp-empty-value",
        "A timestamp header present with an empty value counts as missing: missing_header",
        "v1.1-success",
        _error("WebhookVerificationError", "missing_header"),
        edit_headers=_with_timestamp(""),
    ),
    Recipe(
        "signature-blank-value",
        "A signature header of only spaces and tabs is empty after trimming, so it counts as "
        "missing: missing_header",
        "v1.1-success",
        _error("WebhookVerificationError", "missing_header"),
        edit_headers=_with_signature(" \t "),
    ),
    Recipe(
        "both-headers-malformed",
        "With both headers malformed, the timestamp's format is checked first: invalid_timestamp",
        "v1.1-success",
        _error("WebhookVerificationError", "invalid_timestamp"),
        timestamp="1e9",
        edit_headers=_with_signature("g" * 96),
    ),
    Recipe(
        "signature-trailing-tab",
        "A signature with a trailing tab is trimmed and verifies",
        "v1.1-success",
        {"event": EVENT},
        edit_headers=_signature_suffix("\t"),
    ),
    Recipe(
        "header-names-go-canonical",
        "Go-canonical header names (X-Alsoasked-Signature) verify",
        "v1.1-success",
        {"event": EVENT},
    ),
    Recipe(
        "header-names-spec-case",
        "Spec-case header names (X-AlsoAsked-Signature) verify",
        "v1.1-success",
        {"event": EVENT},
        edit_headers=_rename(_spec_case),
    ),
    Recipe(
        "header-names-lowercase",
        "Lowercase header names verify",
        "v1.1-success",
        {"event": EVENT},
        edit_headers=_rename(str.lower),
    ),
    Recipe(
        "duplicated-signature-header",
        "A list-valued signature header uses its first value",
        "v1.1-success",
        {"event": EVENT},
        edit_headers=_duplicate_signature,
    ),
    Recipe(
        "trailing-newline",
        "A body ending in a newline is signed and verified as sent",
        "v1.1-trailing-newline",
        {"event": EVENT},
    ),
    Recipe(
        "unescaped-utf8-body",
        "A body with raw UTF-8 and unescaped slashes verifies byte for byte",
        "v1.1-unescaped-utf8",
        {"event": EVENT},
    ),
    Recipe(
        "deleted-search",
        "A body for a deleted search decodes with isDeleted",
        "v1.1-deleted",
        {
            "event": {
                **EVENT,
                "search": {
                    "id": SEARCH_ID,
                    "isDeleted": True,
                    "status": None,
                    "queries": [],
                },
            }
        },
    ),
    Recipe(
        "queries-null",
        "A body with queries null decodes to an incomplete search with no queries",
        "v1.1-queries-null",
        {
            "event": {
                **EVENT,
                "type": "search_started",
                "search": {"status": "running", "isComplete": False, "queries": []},
            }
        },
        event_type="search_started",
    ),
    Recipe(
        "search-created",
        "A search_created body decodes to a queued, incomplete search with no queries",
        "v1.1-created",
        {
            "event": {
                **EVENT,
                "type": "search_created",
                "search": {"status": "queueing", "isComplete": False, "queries": []},
            }
        },
    ),
    Recipe(
        "empty-signing-key",
        "An empty signing key is a ConfigurationError, never a verification result",
        "v1.1-success",
        _error("ConfigurationError"),
        verify_key="",
    ),
    Recipe(
        "whitespace-signing-key",
        "A whitespace-only signing key is a ConfigurationError",
        "v1.1-success",
        _error("ConfigurationError"),
        verify_key="   ",
    ),
    Recipe(
        "signing-key-trailing-space",
        "A signing key with a trailing space is a ConfigurationError",
        "v1.1-success",
        _error("ConfigurationError"),
        verify_key=KEY + " ",
    ),
    Recipe(
        "signing-key-leading-bom",
        "A signing key that starts with a BOM (a key file saved with one) is a ConfigurationError",
        "v1.1-success",
        _error("ConfigurationError"),
        verify_key="\ufeff" + KEY,
    ),
    Recipe(
        "signing-key-trailing-control",
        "A signing key that ends in a control character (U+001C) is a ConfigurationError",
        "v1.1-success",
        _error("ConfigurationError"),
        verify_key=KEY + "\x1c",
    ),
    Recipe(
        "api-key-as-signing-key",
        "An API key passed as the signing key fails with the hint",
        "v1.1-success",
        _error("WebhookVerificationError", "signature_mismatch", ["API key"]),
        verify_key=API_KEY_LOOKALIKE,
    ),
    Recipe(
        "signed-empty-body",
        "An authentic empty body is a WebhookMalformedBodyError",
        "empty",
        _error("WebhookMalformedBodyError"),
    ),
    Recipe(
        "signed-bom-body",
        "An authentic body that starts with a UTF-8 BOM is a WebhookMalformedBodyError",
        "v1.1-bom",
        _error("WebhookMalformedBodyError"),
    ),
    Recipe(
        "signed-search-id-number",
        "An authentic body whose id is a number is a WebhookMalformedBodyError",
        "search-id-number",
        _error("WebhookMalformedBodyError"),
    ),
    Recipe(
        "signed-event-id-number",
        "An authentic body whose event_id is a number is a WebhookMalformedBodyError",
        "event-id-number",
        _error("WebhookMalformedBodyError"),
    ),
    Recipe(
        "signed-non-object-body",
        "An authentic JSON array is a WebhookMalformedBodyError",
        "non-object",
        _error("WebhookMalformedBodyError"),
    ),
    Recipe(
        "signed-unnormalisable-v1-body",
        "An authentic v1 body that can't be normalised is a WebhookMalformedBodyError",
        "v1-unnormalisable",
        _error("WebhookMalformedBodyError"),
    ),
    Recipe(
        "unsigned-v1-body",
        "A body without event_id or signature headers is a signature error, not a v1 event",
        "v1-unnormalisable",
        _error("WebhookVerificationError", "missing_header"),
        edit_headers=lambda h: _without("X-Alsoasked-Timestamp")(
            _without("X-Alsoasked-Signature")(h)
        ),
    ),
    Recipe(
        "stale-and-wrong-signature",
        "A stale request with a wrong signature reports signature_mismatch (signature first)",
        "v1.1-success",
        _error("WebhookVerificationError", "signature_mismatch"),
        timestamp=str(NOW - 1000),
        key_id="synthetic-2",
    ),
    Recipe(
        "missing-timestamp-header",
        "A missing timestamp header is missing_header",
        "v1.1-success",
        _error("WebhookVerificationError", "missing_header"),
        edit_headers=_without("X-Alsoasked-Timestamp"),
    ),
    Recipe(
        "missing-signature-header",
        "A missing signature header alone is missing_header",
        "v1.1-success",
        _error("WebhookVerificationError", "missing_header"),
        edit_headers=_without("X-Alsoasked-Signature"),
    ),
    Recipe(
        "signature-comma-joined",
        "A signature header joined with another by `, ` (Fetch's join) uses its first element",
        "v1.1-success",
        {"event": EVENT},
        edit_headers=_comma_join_signature,
    ),
    Recipe(
        "body-exactly-at-cap",
        "A body exactly as long as the cap is read and verified through a stream or request form",
        "v1.1-success",
        {"event": EVENT},
        forms=["stream", "request"],
        max_body_bytes=6189,
        only_for=["typescript", "dotnet", "go"],
    ),
    Recipe(
        "body-over-cap",
        "A body over a lowered cap through a stream or request form is WebhookBodyTooLargeError",
        "v1.1-success",
        _error("WebhookBodyTooLargeError"),
        forms=["stream", "request"],
        max_body_bytes=1024,
        only_for=["typescript", "dotnet", "go"],
    ),
    Recipe(
        "over-cap-unsigned",
        "A body over the cap with no signature headers is WebhookBodyTooLargeError: the stream and "
        "request forms read under the cap before the fixed check order",
        "v1.1-success",
        _error("WebhookBodyTooLargeError"),
        edit_headers=lambda h: _without("X-Alsoasked-Timestamp")(
            _without("X-Alsoasked-Signature")(h)
        ),
        forms=["stream", "request"],
        max_body_bytes=1024,
        only_for=["typescript", "dotnet", "go"],
    ),
    Recipe(
        "request-over-cap-content-length",
        "TypeScript request overload: a Content-Length over the cap is refused before any read",
        "v1.1-success",
        _error("WebhookBodyTooLargeError"),
        forms=["request"],
        max_body_bytes=1024,
        content_length=True,
        only_for=["typescript"],
        reads={"chunkBytes": 256, "maxChunksRead": 0, "cancelled": True},
    ),
    Recipe(
        "request-over-cap-chunked",
        "TypeScript request overload: with no Content-Length, reading stops at the first chunk "
        "past the cap and cancels the reader",
        "v1.1-success",
        _error("WebhookBodyTooLargeError"),
        forms=["request"],
        max_body_bytes=1024,
        only_for=["typescript"],
        reads={"chunkBytes": 256, "maxChunksRead": 5, "cancelled": True},
    ),
    Recipe(
        "unknown-fields-every-level",
        "Unknown fields of every JSON type at every level of a v1.1 body are ignored",
        "v1.1-unknown-fields",
        {"event": EVENT},
        overlay_exempt=(
            "Forward compatibility: fields the spec doesn't define yet, at every level, which "
            "decoding ignores (contract)"
        ),
    ),
    Recipe(
        "v1-full-success-depth-3",
        "A recorded API v1 body of a depth-3 search: positions rebuilt, top-level copies removed",
        "recorded-full-success-depth-3-v1",
        None,
    ),
    Recipe(
        "v1-partial-failure",
        "A recorded API v1 body of a search with a failed term: both queries, the failed one with "
        "a null status and no results",
        "recorded-partial-failure-v1",
        None,
    ),
    Recipe(
        "v1-failed",
        "A recorded API v1 body of a search whose every term failed (queries null): no queries",
        "recorded-failed-v1",
        None,
        event_type="search_failed",
    ),
    Recipe(
        "v1-no-results",
        "A recorded API v1 body of a no-results search (queries null): no queries",
        "recorded-no-results-v1",
        None,
    ),
    Recipe(
        "v1-root-equals-nested-result",
        "An API v1 body whose root has the same content as another root's child: copies are "
        "removed as a multiset, so both roots stay",
        "v1-root-equals-nested-result",
        {
            "event": {
                "format": "v1",
                "search": {
                    "status": "success",
                    "queries": [
                        {
                            "status": "success",
                            "results": [
                                {"question": SHARED_QUESTION, "position": [1], "results": []},
                                {
                                    "question": SECOND_ROOT,
                                    "position": [2],
                                    "results": [
                                        {
                                            "question": SHARED_QUESTION,
                                            "position": [2, 1],
                                            "results": [],
                                        }
                                    ],
                                },
                            ],
                        }
                    ],
                    "resultsDepthFirst": [[1], [2], [2, 1]],
                },
            }
        },
    ),
    Recipe(
        "v1-sandbox-plain-tree",
        "A sandbox API v1 body is a plain tree with no top-level copies: every result stays",
        "v1-sandbox",
        {"event": EVENT_SANDBOX_V1},
        environment="sandbox",
    ),
    Recipe(
        "v1-1-full-success-depth-3",
        "The recorded v1.1 body of the same depth-3 search as v1-full-success-depth-3",
        "recorded-full-success-depth-3-v1.1",
        None,
    ),
    Recipe(
        "v1-1-partial-failure",
        "The recorded v1.1 body of the same search as v1-partial-failure",
        "recorded-partial-failure-v1.1",
        None,
    ),
    Recipe(
        "v1-1-failed",
        "The recorded v1.1 body of the same search as v1-failed",
        "recorded-failed-v1.1",
        None,
        event_type="search_failed",
    ),
    Recipe(
        "v1-1-no-results",
        "The recorded v1.1 body of the same search as v1-no-results",
        "recorded-no-results-v1.1",
        None,
    ),
    Recipe(
        "website-search-v1-1",
        "A recorded website-search body, in the v1.1 format",
        "recorded-website-search-v1.1",
        None,
    ),
]
# Each v1 vector and the v1.1 vector of the same search: the recorded ones and the sandbox one.
V1_PAIRS = {
    **{f"v1-{search}": f"v1-1-{search}" for search in RECORDED_SEARCHES},
    "v1-sandbox-plain-tree": "valid-sandbox-environment",
}


def _signature_header(headers: list[list[str]]) -> str | None:
    return next((v for n, v in headers if n.lower() == "x-alsoasked-signature"), None)


def _body_event_type(body: bytes) -> str | None:
    """Return the body's event_type when it is a JSON object with a string one, else None."""
    try:
        value = json.loads(body)
    except ValueError:
        return None
    event_type = value.get("event_type") if isinstance(value, dict) else None
    return event_type if isinstance(event_type, str) else None


def check_event_header(name: str, vector: dict[str, Any]) -> list[str]:
    """Require the X-AlsoAsked-Webhook-Event header to name the body's event_type.

    The server sets both from the same event (the web repo's PublicApiWebhookClient), so a vector
    whose header contradicts its body shows a delivery the API can't send (review).
    """
    signed = vector["signedWith"].get("signedBodyBase64", vector["body"]["base64"])
    wanted = _body_event_type(base64.b64decode(signed))
    header = next(
        (v for n, v in vector["headers"] if n.lower() == "x-alsoasked-webhook-event"), None
    )
    if wanted is None or header in {None, wanted}:
        return []
    return [f"webhooks/vectors/{name}.json: X-AlsoAsked-Webhook-Event {header} isn't {wanted}"]


def build_vector(recipe: Recipe, bodies: dict[str, bytes]) -> dict[str, Any]:
    """Make one vector from its recipe."""
    body = bodies[recipe.body]
    signed_ts = recipe.signed_timestamp or recipe.timestamp
    signature = openssl_signature(
        SYNTHETIC_KEYS[recipe.key_id],
        signed_message(body, signed_ts, recipe.join),
        hex_key=recipe.hex_key,
    )
    headers = canonical_headers(
        signature,
        recipe.timestamp,
        environment=recipe.environment,
        event_type=recipe.event_type or _body_event_type(body) or "search_succeeded",
    )
    if recipe.edit_headers is not None:
        headers = recipe.edit_headers(headers)
    sent = recipe.tamper(body) if recipe.tamper else body
    if recipe.content_length:
        headers = [["Content-Length", str(len(sent))], *headers]
    signed_with: dict[str, Any] = {
        "tool": "openssl mac -digest SHA384 -macopt key:<signing key> HMAC",
        "keyId": recipe.key_id,
        "hexKey": recipe.hex_key,
        "join": recipe.join,
        "signedTimestamp": signed_ts,
        "signature": signature,
        "signatureHeaderEdited": _signature_header(headers) != signature,
    }
    if sent != body:
        signed_with["signedBodyBase64"] = base64.b64encode(body).decode("ascii")
    vector: dict[str, Any] = {
        "$comment": "Generated by tools/vectors.py. Do not edit.",
        "id": recipe.id,
        "title": recipe.title,
        "contract": ["2.11"],
        "provenance": _provenance(recipe),
        "body": {"base64": base64.b64encode(sent).decode("ascii"), "source": recipe.body},
        "signingKey": recipe.verify_key,
        "headers": headers,
        "now": recipe.now,
        "tolerance": TOLERANCE,
        "forms": recipe.forms,
        "maxBodyBytes": recipe.max_body_bytes,
    }
    if recipe.only_for is not None:
        vector["onlyFor"] = recipe.only_for
    if recipe.reads is not None:
        vector["reads"] = recipe.reads
    if recipe.overlay_exempt is not None:
        vector["overlayExempt"] = recipe.overlay_exempt
    vector["signedWith"] = signed_with
    vector["expect"] = (
        recipe.expect if recipe.expect is not None else {"event": normalise.webhook_event(sent)}
    )
    return vector


def _provenance(recipe: Recipe) -> dict[str, Any]:
    source = BODIES[recipe.body]
    if "recorded" in source:
        recorded = load_json(RECORDED_PROVENANCE)["provenance"]
        return {
            **recorded,
            "source": f"webhooks/bodies/server-test/{source['recorded']}; contract",
        }
    fixture = source.get("fixture")
    origin = (
        f"scenarios/fixtures.json {fixture}" if fixture else f"tools/vectors.py body {recipe.body}"
    )
    return {"kind": "synthetic", "source": origin + "; contract"}


def build_all() -> dict[str, dict[str, Any]]:
    """Build every vector, keyed by id."""
    bodies = all_bodies()
    return {recipe.id: build_vector(recipe, bodies) for recipe in RECIPES}


def check_signatures(name: str, vector: dict[str, Any]) -> list[str]:
    """Recompute a vector's signature from its signedWith record with hmac."""
    where = f"webhooks/vectors/{name}.json"
    signed = vector["signedWith"]
    key = SYNTHETIC_KEYS.get(signed["keyId"])
    if key is None:
        return [f"{where}: signedWith.keyId {signed['keyId']} isn't a synthetic key"]
    body = base64.b64decode(signed.get("signedBodyBase64", vector["body"]["base64"]))
    message = signed_message(body, signed["signedTimestamp"], signed["join"])
    problems = []
    if hmac_signature(key, message, hex_key=signed["hexKey"]) != signed["signature"]:
        problems.append(f"{where}: hmac disagrees with the openssl signature in signedWith")
    header = _signature_header(vector["headers"])
    if (header != signed["signature"]) != signed["signatureHeaderEdited"]:
        problems.append(f"{where}: signatureHeaderEdited doesn't match the signature header")
    return problems


EVENT_SCHEMA = "#/components/requestBodies/StatusChangedWebhook/content/application~1json/schema"


def check_bodies(name: str, vector: dict[str, Any], checker: Any) -> list[str]:  # noqa: ANN401
    """Validate the body of a vector that verifies against the strict spec overlay.

    A v1 body (no event_id) has no spec schema, so only its decoded event is compared. A vector
    expecting WebhookMalformedBodyError must have a body tools/normalise.py can't decode.
    """
    where = f"webhooks/vectors/{name}.json"
    raw = base64.b64decode(vector["body"]["base64"])
    if vector["expect"].get("error", {}).get("class") == "WebhookMalformedBodyError":
        try:
            normalise.webhook_event(raw)
        except normalise.MalformedWebhookBodyError:
            return []
        return [f"{where}: expects WebhookMalformedBodyError, but the body decodes"]
    if "event" not in vector["expect"]:
        return []
    body = json.loads(raw)
    problems: list[str] = []
    if "event_id" in body:
        failures = checker.overlay_failures(expand.pointer_get(checker.spec, EVENT_SCHEMA), body)
        if "overlayExempt" not in vector:
            problems.extend(
                f"{where}: body breaks the strict spec overlay at {f}" for f in failures[:1]
            )
        elif not failures:
            problems.append(f"{where}: overlayExempt is set, but the body passes the overlay")
    decoded = normalise.webhook_event(raw)
    problems.extend(
        f"{where}: {problem} (decoded from the body)"
        for problem in normalise.mismatches(decoded, vector["expect"]["event"], "expect.event")
    )
    return problems


def _decoded_event(vector: dict[str, Any]) -> dict[str, Any]:
    return normalise.webhook_event(base64.b64decode(vector["body"]["base64"]))


def check_v1_pairs(vectors: dict[str, dict[str, Any]]) -> list[str]:
    """Compare each v1 vector's event with the v1.1 vector's of the same search (contract).

    The event the v1.1 body decodes to, with the documented v1 differences applied
    (normalise.v1_view_of), must equal the event the v1 body normalises to, and the v1 vector's
    expected event must match it.
    """
    problems = []
    for v1, v11 in V1_PAIRS.items():
        expected = normalise.v1_view_of(_decoded_event(vectors[v11]))
        differences = normalise.mismatches(_decoded_event(vectors[v1]), expected, "event")
        differences += normalise.mismatches(expected, vectors[v1]["expect"]["event"], "expect")
        if differences:
            problems.append(
                f"webhooks/vectors/{v1}.json: the normalised v1 event differs from {v11}'s "
                f"beyond the documented v1 differences: {'; '.join(differences[:3])}"
            )
    return problems


def check_reads(name: str, vector: dict[str, Any]) -> list[str]:
    """Check a request-form vector's `reads` against its body, cap and Content-Length.

    The TypeScript request overload refuses a Content-Length over the cap before reading, so no
    chunk is read; without one it counts while reading and stops at the first chunk that takes
    the total past the cap, which is chunk floor(cap / chunkBytes) + 1 (contract). Either
    way it cancels the body's reader.
    """
    reads = vector.get("reads")
    if reads is None:
        return []
    where = f"webhooks/vectors/{name}.json"
    size = len(base64.b64decode(vector["body"]["base64"]))
    cap = vector["maxBodyBytes"]
    if vector["forms"] != ["request"] or cap is None or size <= cap:
        return [f"{where}: reads needs forms [request] and a body over maxBodyBytes"]
    declared = next((v for n, v in vector["headers"] if n.lower() == "content-length"), None)
    problems = []
    if declared is not None and declared != str(size):
        problems.append(f"{where}: Content-Length {declared} isn't the body's {size} bytes")
    expected = 0 if declared is not None else cap // reads["chunkBytes"] + 1
    if reads["maxChunksRead"] != expected:
        problems.append(
            f"{where}: reads.maxChunksRead is {reads['maxChunksRead']}; the cap gives {expected}"
        )
    if reads.get("cancelled") is not True:
        # The overload cancels the body's reader whenever it refuses, a Content-Length over the
        # cap included (review).
        problems.append(f"{where}: reads.cancelled must be true: the overload cancels the reader")
    return problems


def check() -> list[str]:
    """Return every problem with the committed vectors."""
    from tools import scenarios  # noqa: PLC0415 - jsonschema is a dev dependency of the check only

    problems: list[str] = []
    try:
        built = build_all()
    except (CheckError, OSError, subprocess.CalledProcessError) as exc:
        return [f"webhook vectors: can't rebuild: {exc}"]
    committed = {p.stem: load_json(p) for p in VECTORS.glob("*.json")}
    for name in sorted(set(committed) - set(built)):
        problems.append(f"webhooks/vectors/{name}.json has no recipe in tools/vectors.py")
    checker = scenarios.Checker()
    for name, vector in built.items():
        if committed.get(name) != vector:
            problems.append(
                f"webhooks/vectors/{name}.json is out of date; run `python tools/vectors.py build`"
            )
        problems.extend(check_signatures(name, vector))
        problems.extend(check_bodies(name, vector, checker))
        problems.extend(check_reads(name, vector))
        problems.extend(check_event_header(name, vector))
    problems.extend(check_v1_pairs(built))
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["build", "check"])
    args = parser.parse_args(argv)
    if args.command == "build":
        VECTORS.mkdir(parents=True, exist_ok=True)
        for old in VECTORS.glob("*.json"):
            old.unlink()
        for name, vector in build_all().items():
            write_json(VECTORS / f"{name}.json", vector)
        return 0
    problems = check()
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
