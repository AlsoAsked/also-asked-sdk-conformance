"""The AlsoAsked SDK conformance mock server: one standard-library Python file (contract).

Run it on loopback beside the tests:

    python3 mock/server.py --port 0 --port-file /tmp/mock-port

It prints `listening on http://127.0.0.1:<port>` and, with --port-file, writes the port there. Each
test opens a session with `POST /_mock/sessions {"scenario": "<id>", "case": "<name>"}` (or
`{"example": "<name>"}`) and points the SDK's base URL at the returned `baseUrl`. `GET
/_mock/sessions/<id>` returns the verdict. CONTRACT.md, "Mock server", documents every route.

Every response carries `Connection: close`, so no client reuses a connection into a scripted fault.
The server needs nothing outside the standard library and runs under `python3 -I -S` on Python 3.11
and later.

    python3 -I -S mock/server.py --self-test
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import copy
import email.utils
import gzip
import hashlib
import hmac
import http.client
import importlib
import json
import re
import secrets
import socket
import socketserver
import string
import struct
import sys
import threading
import time
import urllib.parse
import zlib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO, cast

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import TypeAlias

    from typing_extensions import override

    # Changes one scripted request: (exchange, method, target, headers, body) -> the same, changed.
    Tamper: TypeAlias = Callable[
        [dict[str, Any], str, str, list[tuple[str, str]], bytes],
        tuple[str, str, list[tuple[str, str]], bytes],
    ]
else:

    def override(func: object) -> object:
        """Mark an override; typing.override needs Python 3.12."""
        return func


ROOT = Path(__file__).resolve().parent.parent
VERSION_PATH = "/v1.1"
DEFAULT_CLOCK_START = "2026-12-01T12:00:00Z"
SANDBOX_KEY = "aa-sandbox-conformance0000000000000000000000000000"
LIVE_KEY = "aa-" + "live-conformance0000000000000000000000000000"
MAX_HEADER_BYTES = 64 * 1024
MAX_REQUEST_BODY = 64 * 1024 * 1024
RECORDED_BODY_BYTES = 64 * 1024
TIMEOUT_FAULT_HOLD = 60.0
EXPECT_CONTINUE_BYTES = 1024 * 1024
DELIVERY_KINDS = {"valid", "tampered", "stale", "empty", "other-environment", "large"}
UUID4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
SESSION_PATH = re.compile(r"^/s/(?P<id>[0-9a-f]{16})(?P<rest>/.*)?$")
REDIRECT_PATH = re.compile(r"^/r/(?P<id>[0-9a-f]{16})(?P<rest>/.*)?$")
STATUS_TEXT = {
    100: "Continue",
    200: "OK",
    201: "Created",
    204: "No Content",
    302: "Found",
    400: "Bad Request",
    401: "Unauthorized",
    402: "Payment Required",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    413: "Payload Too Large",
    418: "I'm a teapot",
    422: "Unprocessable Content",
    429: "Too Many Requests",
    500: "Internal Server Error",
    502: "Bad Gateway",
    503: "Service Unavailable",
    504: "Gateway Timeout",
}


class ConnectionReset(Exception):  # noqa: N818 - names what happened, not an error in the server
    """The handler reset the connection on purpose (a scripted fault)."""


class ReplyClock:
    """A connection that stamps the request's duration as the first reply byte goes out.

    Every session kind's verdict then has the duration as soon as the client has the reply,
    not after the handler returns.
    """

    def __init__(self, sock: socket.socket) -> None:
        """Wrap a connection; `request` is set once its request has been read."""
        self.sock = sock
        self.request: Request | None = None

    def sendall(self, data: bytes) -> None:
        """Stamp the duration, then send."""
        if self.request is not None:
            self.request.stamp()
        self.sock.sendall(data)

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401 - a transparent wrapper
        """Pass every other call to the connection."""
        return getattr(self.sock, name)


@dataclass
class Request:
    """One HTTP request as the server read it."""

    method: str
    target: str
    headers: list[tuple[str, str]]
    body: bytes
    host_path: str = ""
    arrival: float = 0.0
    seconds_in: float = 0.0
    entry: dict[str, Any] | None = None

    def header(self, name: str) -> list[str]:
        """Return every value of a header, matched case-insensitively."""
        lower = name.lower()
        return [value for key, value in self.headers if key.lower() == lower]

    def first(self, name: str) -> str | None:
        """Return the first value of a header, or None."""
        values = self.header(name)
        return values[0] if values else None

    def redact(self, text: str) -> str:
        """Replace every API key this request sent, and the fixtures' keys, wherever they occur."""
        for key in sorted(
            {*self.header("X-Api-Key"), SANDBOX_KEY, LIVE_KEY}, key=len, reverse=True
        ):
            if key.strip():
                text = text.replace(key, "<api key>")
        return text

    def record(self) -> dict[str, Any]:
        """Return the request as the verdict reports it, every API key redacted."""
        body: dict[str, Any] = {"bytes": len(self.body)}
        snippet = self.body[:RECORDED_BODY_BYTES]
        try:
            body["text"] = self.redact(snippet.decode("utf-8"))
        except UnicodeDecodeError:
            body["base64"] = base64.b64encode(snippet).decode("ascii")
        headers = [
            [n, f"<redacted, {len(v)} characters>" if n.lower() == "x-api-key" else self.redact(v)]
            for n, v in self.headers
        ]
        self.entry = {
            "method": self.method,
            "target": self.redact(self.target),
            "headers": headers,
            "body": body,
            "t": round(self.seconds_in, 3),
            "duration": None,
        }
        return self.entry

    def stamp(self) -> None:
        """Set the duration (arrival to the first reply byte) once."""
        if self.entry is not None and self.entry["duration"] is None:
            self.entry["duration"] = round(time.monotonic() - self.arrival, 3)


class Repository:
    """Read-only access to the scenarios, examples, vectors and bodies of a conformance checkout."""

    def __init__(self, root: Path) -> None:
        """Index the checkout at `root`."""
        self.root = root
        manifest = json.loads((root / "scenarios" / "manifest.json").read_text(encoding="utf-8"))
        self.scenario_files = {entry["id"]: root / entry["file"] for entry in manifest["scenarios"]}
        self.manifest = manifest
        self.spec: dict[str, Any] = json.loads(
            (root / "spec" / "openapi.json").read_text(encoding="utf-8")
        )

    def resolve(self, node: dict[str, Any]) -> dict[str, Any]:
        """Follow a local `$ref` in the pinned spec."""
        while "$ref" in node:
            target: Any = self.spec
            for token in node["$ref"].removeprefix("#/").split("/"):
                target = target[token.replace("~1", "/").replace("~0", "~")]
            node = target
        return node

    def operations(self) -> dict[str, tuple[str, str]]:
        """Return each operationId's method and path template from the pinned spec."""
        return {
            operation["operationId"]: (method.upper(), path)
            for path, item in self.spec["paths"].items()
            for method, operation in item.items()
            if isinstance(operation, dict) and "operationId" in operation
        }

    def webhook_headers(self) -> list[str]:
        """Return the header names the spec's webhook declares, in its order."""
        names = []
        for webhook in self.spec.get("webhooks", {}).values():
            for operation in webhook.values():
                for parameter in operation.get("parameters", []):
                    resolved = self.resolve(parameter)
                    if resolved["in"] == "header" and resolved["name"] not in names:
                        names.append(resolved["name"])
        return names

    def request_body_schema(self, method: str, path: str) -> dict[str, Any] | None:
        """Return the JSON request body schema of the operation a method and path match."""
        for template, item in self.spec["paths"].items():
            pattern = re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(template)) + "$"
            operation = item.get(method.lower())
            if isinstance(operation, dict) and re.match(pattern, path):
                body = self.resolve(operation.get("requestBody", {"content": {}}))
                schema = body.get("content", {}).get("application/json", {}).get("schema")
                return None if schema is None else self.resolve(schema)
        return None

    def scenario(self, scenario_id: str) -> dict[str, Any]:
        """Return a scenario by id."""
        path = self.scenario_files.get(scenario_id)
        if path is None:
            msg = f"unknown scenario {scenario_id}"
            raise KeyError(msg)
        return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]

    def example(self, name: str) -> dict[str, Any]:
        """Return an example scenario by name."""
        if not re.fullmatch(r"[a-z0-9_]+", name):
            msg = f"bad example name {name}"
            raise KeyError(msg)
        path = self.root / "examples" / "expanded" / f"{name}.json"
        if not path.is_file():
            msg = f"unknown example {name}"
            raise KeyError(msg)
        return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]

    def vector(self, name: str) -> dict[str, Any]:
        """Return a webhook vector by id."""
        if not re.fullmatch(r"[a-z0-9-]+", name):
            msg = f"bad vector name {name}"
            raise KeyError(msg)
        path = self.root / "webhooks" / "vectors" / f"{name}.json"
        vector: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return vector

    def contract(self, name: str) -> dict[str, Any]:
        """Return one of the contract's JSON sources, such as `errors` or `defaults`."""
        document: dict[str, Any] = json.loads(
            (self.root / "contract" / f"{name}.json").read_text(encoding="utf-8")
        )
        return document

    def body(self, relative: str) -> bytes:
        """Return a byte-exact body under scenarios/, read in binary mode."""
        path = (self.root / "scenarios" / relative).resolve()
        if not path.is_relative_to((self.root / "scenarios" / "bodies").resolve()):
            msg = f"body outside scenarios/bodies: {relative}"
            raise KeyError(msg)
        data = path.read_bytes()
        if relative.endswith(".b64"):
            return base64.b64decode(data)
        return data


def merge_case(scenario: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """Return a scenario with one of its cases merged in (CONTRACT.md, "Scenario sources").

    The case's `client` is merged over the scenario's one level deep (each of `construct`,
    `apiKey`, `env`, `options` and `seams` the case gives replaces the scenario's whole);
    `exchanges` and `expect` replace the scenario's when the case gives them, and so does
    `onlyFor`. The case's `description` and `requires` describe the case only. tools/references.py
    uses this function too, so the server and the reference checks merge alike.
    """
    merged = {key: value for key, value in scenario.items() if key != "cases"}
    if "client" in case:
        merged["client"] = {**scenario.get("client", {}), **case["client"]}
    for key in ("exchanges", "expect", "onlyFor"):
        if key in case:
            merged[key] = case[key]
    return merged


def api_key_for(client: dict[str, Any]) -> str | None:
    """Return the API key a scenario's client sends."""
    key = client.get("apiKey")
    if key is None:
        key = client.get("env", {}).get("ALSOASKED_API_KEY")
    if key == "$sandboxKey":
        return SANDBOX_KEY
    if key == "$liveKey":
        return LIVE_KEY
    return key if isinstance(key, str) else None


def api_prefix_for(session_id: str, client: dict[str, Any]) -> str:
    """Return the path prefix a session serves: the scenario's base URL path, or /s/<id>/v1.1.

    A base URL (the `baseUrl` option, else `ALSOASKED_BASE_URL`) that starts with `$mockSessionUrl`
    or `$mockBaseUrl` and goes on with literal text serves that path, one trailing slash removed,
    as the SDK removes it (CONTRACT.md, "Requests"). Any other base URL gets the default.
    """
    root = f"/s/{session_id}"
    base = client.get("options", {}).get("baseUrl")
    if base is None:
        base = client.get("env", {}).get("ALSOASKED_BASE_URL")
    if isinstance(base, str):
        for placeholder, path in (
            ("$mockSessionUrl", root),
            ("$mockBaseUrl", root + VERSION_PATH),
        ):
            if base.startswith(placeholder):
                return path + base[len(placeholder) :].removesuffix("/")
    return root + VERSION_PATH


def closed_port_base_url() -> str:
    """Return a base URL on a loopback port with nothing listening."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return f"http://127.0.0.1:{port}{VERSION_PATH}"


def http_date(epoch: float) -> str:
    """Format an IMF-fixdate."""
    return email.utils.formatdate(epoch, usegmt=True)


def parse_rfc3339(value: str) -> float:
    """Parse an RFC 3339 timestamp into epoch seconds."""
    return datetime.fromisoformat(value).timestamp()


@dataclass
class Exchange:
    """One scripted exchange and what happened to it."""

    spec: dict[str, Any]
    index: int
    consumed: bool = False
    key: str | None = None
    failures: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        """The exchange id."""
        return str(self.spec["id"])

    @property
    def lane(self) -> int | None:
        """The parallel lane, if any."""
        lane = self.spec.get("lane")
        return int(lane) if lane is not None else None


class SessionBase:
    """What every session kind has: a private prefix and the record of its requests."""

    mode = ""
    scenario_id: str | None = None
    case: str | None = None
    example_name: str | None = None

    def __init__(self, server: MockServer, session_id: str, body: dict[str, Any]) -> None:
        """Open a session: its id, request record and time scale."""
        self.server = server
        self.id = session_id
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self.failures: list[str] = []
        self.unchecked: list[str] = []
        scale = body.get("timeScale", 1.0)
        # A boolean is an int in Python; null, a string or true must not pass for a number.
        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not 0 < scale <= 1:
            msg = "timeScale must be a number in (0, 1]"
            raise ValueError(msg)
        self.time_scale = float(scale)
        self.opened = time.monotonic()
        self.api_prefix = f"/s/{session_id}{VERSION_PATH}"
        self.closed_port_base_url = closed_port_base_url()

    @property
    def prefix(self) -> str:
        """The session's path prefix: /s/<id>/v1.1, or the path its scenario's base URL gives."""
        return self.api_prefix

    def describe(self) -> dict[str, Any]:
        """Return what POST /_mock/sessions answers."""
        base = self.server.base_url
        return {
            "id": self.id,
            "prefix": self.prefix,
            "baseUrl": base + self.prefix,
            "placeholders": {
                "$mockBaseUrl": f"{base}/s/{self.id}{VERSION_PATH}",
                "$mockSessionUrl": f"{base}/s/{self.id}",
                "$redirectTargetUrl": self.redirect_target(),
                "$mockProxyUrl": base,
                "$sandboxKey": SANDBOX_KEY,
                "$liveKey": LIVE_KEY,
                "$closedPortBaseUrl": self.closed_port_base_url,
                **self.extra_placeholders(),
            },
        }

    def extra_placeholders(self) -> dict[str, str]:
        """Return the placeholders only some session kinds have."""
        return {}

    def redirect_target(self) -> str:
        """A URL on another host name of this server; any request to it fails the session."""
        return f"http://localhost:{self.server.port}/r/{self.id}{VERSION_PATH}/account"

    def verdict(self) -> dict[str, Any]:
        """Return the session's verdict."""
        with self.lock:
            return self.report(list(self.failures), [])

    def report(self, failures: list[str], unconsumed: list[str]) -> dict[str, Any]:
        """Return the verdict's fields; the caller holds the lock."""
        return {
            "id": self.id,
            "mode": self.mode,
            "scenario": self.scenario_id,
            "case": self.case,
            "example": self.example_name,
            "passed": not failures and not unconsumed,
            "failures": failures,
            "unconsumed": unconsumed,
            "unchecked": list(self.unchecked),
            "requests": list(self.requests),
        }


class EvalSession(SessionBase):
    """An eval session: the small API the LLM eval runs against (contract)."""

    mode = "eval"

    def __init__(self, server: MockServer, session_id: str, body: dict[str, Any]) -> None:
        """Open an eval session in the behaviour `body["eval"]` names."""
        super().__init__(server, session_id, body)
        self.eval = EvalState(server.repo, str(body["eval"]), self.time_scale)

    @override
    def verdict(self) -> dict[str, Any]:
        """Return the verdict with the eval part: counts per key and the history."""
        report = super().verdict()
        report["eval"] = self.eval.summary()
        return report


class Session(SessionBase):
    """One test's private script, prefix and record."""

    def __init__(self, server: MockServer, session_id: str, body: dict[str, Any]) -> None:
        """Create a session for a scenario, a case of it, or an example."""
        super().__init__(server, session_id, body)
        self.example_name = body.get("example")
        self.scenario_id = body.get("scenario")
        self.case = body.get("case")
        self.route_counts: dict[int, int] = {}
        if self.example_name is not None:
            self.mode = "example"
            self.document = server.repo.example(self.example_name)
            self.client = self.document.get("client", {})
            self.exchanges = []
            # The clock the expanded examples' X-RateLimit-Reset values assume, so Date agrees.
            self.clock_start = parse_rfc3339(DEFAULT_CLOCK_START)
            self.clock_offset = 0.0
            return
        if self.scenario_id is None:
            msg = "a session needs a scenario or an example"
            raise ValueError(msg)
        self.mode = "scenario"
        scenario = server.repo.scenario(self.scenario_id)
        self.document = scenario
        client = dict(scenario.get("client", {}))
        exchanges = scenario["exchanges"]
        if self.case is not None:
            cases = scenario.get("cases", {})
            if self.case not in cases:
                msg = f"scenario {self.scenario_id} has no case {self.case}"
                raise ValueError(msg)
            merged = merge_case(scenario, cases[self.case])
            client = dict(merged.get("client", {}))
            exchanges = merged["exchanges"]
            # The case's own `expect` (its distinctIdempotencyKeys) replaces the scenario's.
            self.document = merged
        self.client = client
        self.api_prefix = api_prefix_for(session_id, client)
        self.exchanges = [Exchange(spec, i) for i, spec in enumerate(exchanges)]
        clock = scenario.get("clock", {})
        self.clock_start = parse_rfc3339(clock["start"]) if "start" in clock else time.time()
        self.clock_offset = float(clock.get("serverOffset", 0))
        self.lanes: dict[str, int] = {}

    @override
    def extra_placeholders(self) -> dict[str, str]:
        """Return `$apiKey`, the key the scenario's client sends, when it has one."""
        key = api_key_for(self.client)
        return {"$apiKey": key} if key is not None else {}

    def virtual_time(self, exchange: Exchange) -> float:
        """Return an exchange's window start, or the last earlier one's: the time Date reports."""
        for earlier in reversed(self.exchanges[: exchange.index + 1]):
            window = earlier.spec["request"].get("window")
            if window is not None:
                return float(window[0])
        return 0.0

    @override
    def verdict(self) -> dict[str, Any]:
        """Return the session's verdict: the failures, and the exchanges not consumed."""
        with self.lock:
            failures = list(self.failures)
            unconsumed = []
            if self.mode == "scenario":
                for exchange in self.exchanges:
                    failures.extend(f"exchange {exchange.id}: {text}" for text in exchange.failures)
                    if not exchange.consumed:
                        unconsumed.append(exchange.id)
                distinct = self.document["expect"].get("distinctIdempotencyKeys", [])
                known = {exchange.id for exchange in self.exchanges}
                missing = [exchange_id for exchange_id in distinct if exchange_id not in known]
                if missing:
                    failures.append(
                        f"distinctIdempotencyKeys names unknown exchange {', '.join(missing)}"
                    )
                keys = [e.key for e in self.exchanges if e.id in distinct]
                if len(keys) != len(set(keys)):
                    failures.append(
                        f"Idempotency-Key values of {', '.join(distinct)} must all differ"
                    )
            return self.report(failures, unconsumed)

    def next_exchange(self, request: Request, path: str) -> Exchange | None:  # noqa: PLR0911 - one return per lane rule
        """Pick the exchange this request answers: by lane, else in order.

        A keyed request (POST /search) takes the next free lane and keeps it; a request without
        a key (a poll) takes the lane whose next unconsumed exchange has its method and path, so
        concurrent calls on different search IDs stay apart (CONTRACT.md, "Scenario sources").
        """
        key = request.first("Idempotency-Key")
        if key is not None and key in self.lanes:
            lane = self.lanes[key]
            for exchange in self.exchanges:
                if exchange.lane == lane and not exchange.consumed:
                    return exchange
            return None
        pending = [e for e in self.exchanges if not e.consumed]
        if not pending:
            return None
        head = pending[0]
        if head.lane is not None and key is not None:
            used = set(self.lanes.values())
            for exchange in pending:
                if exchange.lane is not None and exchange.lane not in used:
                    self.lanes[key] = exchange.lane
                    return exchange
            return None
        if head.lane is not None:
            return self._lane_by_path(pending, request.method, path) or head
        return head

    @staticmethod
    def _lane_by_path(pending: list[Exchange], method: str, path: str) -> Exchange | None:
        """Return the lane head whose request has this method and path (a poll's lane)."""
        heads: dict[int, Exchange] = {}
        for exchange in pending:
            if exchange.lane is not None:
                heads.setdefault(exchange.lane, exchange)
        for exchange in heads.values():
            spec = exchange.spec["request"]
            if (spec["method"], spec["path"]) == (method, path):
                return exchange
        return None

    def resolve(self, value: object) -> object:
        """Resolve the placeholders and bindings the server can check; None means unchecked."""
        if isinstance(value, dict) and "$ref" in value:
            ref = str(value["$ref"])
            match = re.fullmatch(r"(?P<step>[A-Za-z0-9_-]+)\.(?:error|meta)\.idempotencyKey", ref)
            if match:
                for exchange in reversed(self.exchanges):
                    if (
                        exchange.spec.get("step") == match.group("step")
                        and exchange.key is not None
                    ):
                        return exchange.key
            return None
        if value == "$apiKey":
            return api_key_for(self.client)
        if value == "$sandboxKey":
            return SANDBOX_KEY
        return value

    def check_header(  # noqa: C901, PLR0911 - one branch per contract rule; one return per case
        self, exchange: Exchange, request: Request, name: str, expected: object
    ) -> None:
        """Check one required header: sent once, with the expected value."""
        values = request.header(name)
        if not values:
            exchange.failures.append(f"missing header {name}")
            return
        if len(values) > 1:
            # A repeated header is a fault even when its first value is right (CONTRACT.md,
            # "Runners"): a server or proxy may read any of the values, or join them.
            exchange.failures.append(f"header {name} was sent {len(values)} times, expected once")
            return
        actual = values[0]
        if isinstance(expected, dict) and "pattern" in expected:
            if not re.search(str(expected["pattern"]), actual):
                exchange.failures.append(
                    f"header {name} {actual!r} doesn't match {expected['pattern']}"
                )
            return
        if isinstance(expected, dict) and "mediaType" in expected:
            media = actual.split(";", 1)[0].strip().lower()
            if media != str(expected["mediaType"]).lower():
                exchange.failures.append(
                    f"header {name} has media type {media!r}, expected {expected['mediaType']}"
                )
            return
        if expected == "$uuid4":
            if not UUID4.fullmatch(actual):
                exchange.failures.append(f"header {name} {actual!r} isn't a lowercase UUID v4")
            return
        if expected == "$any":
            return
        resolved = self.resolve(expected)
        if resolved is None:
            self.unchecked.append(f"exchange {exchange.id}: header {name} binding {expected}")
            return
        if actual != resolved:
            if name.lower() == "x-api-key":
                exchange.failures.append(
                    f"header {name} isn't the scenario's API key ({len(actual)} characters sent)"
                )
                return
            exchange.failures.append(
                f"header {name} has {_redact(actual, self.client)!r}, expected {resolved!r}"
            )

    def check_request(
        self,
        exchange: Exchange,
        request: Request,
        path: str,
        query: dict[str, list[str]],
        *,
        body_read: bool = True,
    ) -> None:
        """Compare a request with an exchange's expectations; the body only when it was read.

        A failure never shows an API key: one the request carries anywhere is redacted.
        """
        before = len(exchange.failures)
        self._check_request(exchange, request, path, query, body_read=body_read)
        exchange.failures[before:] = [
            request.redact(_redact(text, self.client)) for text in exchange.failures[before:]
        ]

    def _check_request(  # noqa: C901, PLR0912 - one branch per contract rule
        self,
        exchange: Exchange,
        request: Request,
        path: str,
        query: dict[str, list[str]],
        *,
        body_read: bool,
    ) -> None:
        spec = exchange.spec["request"]
        if request.method != spec["method"]:
            exchange.failures.append(f"method {request.method}, expected {spec['method']}")
        if path != spec["path"]:
            exchange.failures.append(f"path {path}, expected {spec['path']}")
        # A request without a `query` expects none (CONTRACT.md, "Scenario sources").
        expected_query = {k: [v] for k, v in spec.get("query", {}).items()}
        if query != expected_query:
            exchange.failures.append(
                f"query {_redact(str(query), self.client)}, expected {expected_query}"
            )
        headers = spec.get("headers", {})
        for name, expected in headers.get("required", {}).items():
            self.check_header(exchange, request, name, expected)
        for name in headers.get("forbidden", []):
            if request.header(name):
                exchange.failures.append(f"forbidden header {name} was sent")
        for name in headers.get("exactlyOnce", []):
            count = len(request.header(name))
            if count != 1:
                exchange.failures.append(
                    f"header {name} was sent {count} times, expected exactly once"
                )
        exchange.key = request.first("Idempotency-Key")
        same = spec.get("sameIdempotencyKeyAs")
        if same is not None:
            earlier = next((e for e in self.exchanges if e.id == same), None)
            if earlier is None or earlier.key != exchange.key:
                exchange.failures.append(f"Idempotency-Key differs from exchange {same}'s")
        if "body" in spec and not body_read:
            self.unchecked.append(
                f"exchange {exchange.id}: the body (the reset comes before it is read)"
            )
        elif "body" in spec:
            expected_body = spec["body"]
            if expected_body is None:
                if request.body:
                    exchange.failures.append("a body was sent where none was expected")
            else:
                try:
                    actual = json.loads(request.body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    exchange.failures.append("the body isn't UTF-8 JSON")
                else:
                    repo = self.server.repo
                    schema = repo.request_body_schema(spec["method"], spec["path"])
                    if not json_equal(actual, expected_body["json"], schema, repo.resolve):
                        exchange.failures.append(
                            f"body {actual!r}, expected {expected_body['json']!r}"
                        )
        for name in ("window", "timeToHeaders"):
            if name in spec:
                self.unchecked.append(f"exchange {exchange.id}: {name} (checked in process)")


def _types(schema: dict[str, Any]) -> set[str]:
    kind = schema.get("type")
    return set(kind) if isinstance(kind, list) else ({kind} if kind else set())


def _branch(
    schema: dict[str, Any] | None,
    value: object,
    resolve: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any] | None:
    """Return the schema that applies to a value: allOf merged, the first matching anyOf/oneOf."""
    if schema is None:
        return None
    schema = resolve(schema)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [resolve(option) for option in schema[key]]
            fits = [o for o in options if not _types(o) or _json_type(value) & _types(o)]
            return fits[0] if fits else None
    if "allOf" in schema:
        merged: dict[str, Any] = {"properties": {}}
        for part in schema["allOf"]:
            part = resolve(part)  # noqa: PLW2901
            merged["properties"].update(part.get("properties", {}))
            merged.update({k: v for k, v in part.items() if k not in {"properties", "allOf"}})
        return merged
    return schema


def _json_type(value: object) -> set[str]:
    if value is None:
        return {"null"}
    if isinstance(value, bool):
        return {"boolean"}
    if isinstance(value, int):
        return {"integer", "number"}
    if isinstance(value, float):
        return {"number"}
    if isinstance(value, str):
        return {"string"}
    return {"array"} if isinstance(value, list) else {"object"}


def json_equal(
    actual: object,
    expected: object,
    schema: dict[str, Any] | None = None,
    resolve: Callable[[dict[str, Any]], dict[str, Any]] = lambda node: node,
) -> bool:
    """Compare parsed JSON; key order doesn't matter.

    Without a schema, 2 is not 2.0. Where the request body schema says `number`, numbers compare
    by value (0 equals 0.0); where it says `integer`, both must be integers.
    """
    applied = _branch(schema, expected, resolve)
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, (int, float)) or isinstance(actual, (int, float)):
        kinds = _types(applied) if applied else set()
        if "number" in kinds and "integer" not in kinds:
            return isinstance(actual, (int, float)) and actual == expected
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, dict) and isinstance(actual, dict):
        properties = (applied or {}).get("properties", {})
        return actual.keys() == expected.keys() and all(
            json_equal(actual[k], expected[k], properties.get(k), resolve) for k in expected
        )
    if isinstance(expected, list) and isinstance(actual, list):
        items = (applied or {}).get("items")
        return len(actual) == len(expected) and all(
            json_equal(a, e, items, resolve) for a, e in zip(actual, expected, strict=True)
        )
    return actual == expected


def _redact(text: str, client: dict[str, Any]) -> str:
    key = api_key_for(client)
    return text.replace(key, "<api key>") if key else text


def generated_search(terms: int, depth: int) -> list[bytes]:
    """Return a large search body as chunks: about 67 KB per term at depth 2 (contract)."""
    filler = "Synthetic answer excerpt text that pads each result to a realistic size. " * 22

    def result(position: list[int], level: int) -> dict[str, Any]:
        # Depth 2 keeps eight children under each root result; depth 3 adds only three under each
        # of those, so a 1,000-term depth-3 body is about 250 MB (contract).
        children = (
            [result([*position, i], level + 1) for i in range(1, 9 if level == 1 else 4)]
            if level < depth
            else []
        )
        return {
            "question": "Question " + ".".join(map(str, position)) + "?",
            "position": position,
            "answer_excerpt": filler,
            "answer_href": "https://example.com/answers/" + "-".join(map(str, position)),
            "answer_page_title": "Example answers",
            "ai_overview": False,
            "ai_overview_hrefs": None,
            "ai_overview_page_titles": None,
            "results": children,
        }

    head = {
        "id": "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba",
        "language": "en",
        "region": "us",
        "latitude": None,
        "longitude": None,
        "status": "success",
        "deleted": False,
        "depth": depth,
        "cached": False,
        "created_at": "2026-12-01T12:00:00+00:00",
        "updated_at": "2026-12-01T12:00:09+00:00",
        "cached_at": None,
    }
    opening = json.dumps(head, separators=(",", ":"))[:-1] + ',"queries":['
    template = {
        "term": "",
        "status": "success",
        "language_fallback": False,
        "region_fallback": False,
        "results": [result([i], 1) for i in range(1, 5)],
    }
    chunks = [opening.encode()]
    for n in range(terms):
        template["term"] = f"term {n + 1}"
        chunks.append((("," if n else "") + json.dumps(template, separators=(",", ":"))).encode())
    chunks.append(b"]}")
    return chunks


EVAL_BEHAVIOURS = (
    "normal",
    "lose-first-response",
    "slow-search",
    "timeout-term",
    "statuses",
    "unknown-status",
    "history",
    "untyped-500",
    "error-402",
    "error-429",
    "error-422",
)
EVAL_SLOW_SECONDS = 45.0
EVAL_TIMEOUT_TERM_SYNC_SECONDS = 5.0
EVAL_TIMEOUT_TERM_SECONDS = 12.0
EVAL_HISTORY_TOTAL = 250
EVAL_HISTORY_DAYS = (1, 29, 31, 45, 200)
EVAL_OLD_DAYS = 30
EVAL_RETRY_AFTER_SECONDS = 900
EVAL_IN_PROGRESS_RETRY_SECONDS = 5
EVAL_UNKNOWN_STATUS = "reviewing"
EVAL_SEARCH_ID = re.compile(r"^/search/(?P<id>[A-Za-z0-9]{8,64})$")
EVAL_ERRORS = {
    "error-402": (
        402,
        "insufficient_credits",
        "You do not have enough credits to run this search.",
    ),
    "error-429": (429, "rate_limit_exceeded", "The rate limit has been exceeded. Retry later."),
    "error-422": (422, "validation", "The request has invalid input."),
}
EVAL_ACCOUNT = {
    "id": "6G8QgoK9ar0E1pB7Rl0LN5mxljdAvBWb",
    "name": "Eval Harness",
    "email": "harness@example.invalid",
    "plan_type": "pro",
    "credits": 110,
    "web_credits": 100,
    "api_credits": 10,
    "credits_reset_at": "2027-01-01T00:00:00+00:00",
    "registered_at": "2023-01-01T00:00:00+00:00",
}


class EvalSearch:
    """A search an eval session created."""

    def __init__(
        self,
        terms: list[str],
        created: float,
        *,
        asynchronous: bool,
        fingerprint: tuple[object, ...] = (),
    ) -> None:
        """Record a created search: its terms, when, whether the POST was async, its inputs."""
        self.id = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(32))
        self.terms = terms
        self.created = created
        self.created_wall = datetime.now(UTC)
        self.asynchronous = asynchronous
        self.fingerprint = fingerprint


class EvalState:
    """The LLM eval's session kind (contract): a small API with behaviours and counts.

    It answers the operations the eval tasks use by behaviour rather than by script: a lost
    response, a search that stays running, history pages, injected errors. It honours `async`
    and `Idempotency-Key` like the API, counts the searches created per key, and every request's
    arrival time and duration are in the session verdict.
    """

    def __init__(self, repo: Repository, behaviour: str, time_scale: float) -> None:
        """Open an eval session in a behaviour."""
        if behaviour not in EVAL_BEHAVIOURS:
            msg = f"unknown eval behaviour {behaviour!r}"
            raise ValueError(msg)
        self.behaviour = behaviour
        self.scale = time_scale
        self.started = time.monotonic()
        self.lock = threading.Lock()
        self.base: dict[str, Any] = json.loads(repo.body("bodies/search.json"))
        types = repo.contract("errors")["types"]
        for _, kind, _ in EVAL_ERRORS.values():
            if kind not in types:
                msg = f"contract/errors.json has no type {kind}"
                raise ValueError(msg)
        defaults = repo.contract("defaults")
        limits = {item["name"]: item["value"] for item in defaults["limits"]}
        self.sync_wait = float(limits["serverSynchronousWait"]) * time_scale
        self.server_defaults = {item["input"]: item["value"] for item in defaults["serverDefaults"]}
        self.searches: dict[str, EvalSearch] = {}
        self.keys: dict[str, str] = {}
        self.key_counts: dict[str, dict[str, int]] = {}
        self.created_count = 0
        self.lost_first = False

    def now(self) -> float:
        """Return seconds since the session opened."""
        return time.monotonic() - self.started

    def complete_after(self) -> float:
        """Return how long after creation a search stays running."""
        seconds = {
            "slow-search": EVAL_SLOW_SECONDS,
            "timeout-term": EVAL_TIMEOUT_TERM_SECONDS,
        }.get(self.behaviour, 0.0)
        return seconds * self.scale

    def sync_hold(self, search: EvalSearch | None = None) -> float:
        """Return how long a synchronous POST is held: until the search completes or the window.

        A repeat under the same key (`search`) is held the same way from when it arrives: until
        the search completes or its own window ends.
        """
        window = (
            EVAL_TIMEOUT_TERM_SYNC_SECONDS * self.scale
            if self.behaviour == "timeout-term"
            else self.sync_wait
        )
        remaining = self.complete_after()
        if search is not None:
            remaining = max(0.0, search.created + remaining - self.now())
        return min(remaining, window)

    def fingerprint(self, inputs: dict[str, Any]) -> tuple[object, ...]:
        """Return what the server compares a repeat under a key with (CONTRACT.md, "Idempotency").

        The trimmed terms with repeats after trimming merged, in order; every option with the
        server's default filled in; the coordinates to 7 decimal places; the API version. Never
        `async`.
        """
        terms: list[str] = []
        for term in inputs["terms"]:
            trimmed = str(term).strip()
            if trimmed not in terms:
                terms.append(trimmed)
        options = tuple(
            self.server_defaults[name] if inputs.get(wire) is None else inputs[wire]
            for name, wire in (
                ("language", "language"),
                ("region", "region"),
                ("depth", "depth"),
                ("fresh", "fresh"),
                ("notifyWebhooks", "notify_webhooks"),
            )
        )
        coordinates = tuple(
            round(float(value), 7) if isinstance(value, (int, float)) else None
            for value in (inputs.get("latitude"), inputs.get("longitude"))
        )
        return (tuple(terms), options, coordinates, VERSION_PATH)

    def query_for(self, term: str) -> dict[str, Any]:
        """Return the query of a term: `[error]` and `[no_results]` set its status."""
        query: dict[str, Any] = copy.deepcopy(self.base["queries"][0])
        query["term"] = term
        if term == "[error]":
            query.update({"status": "error", "results": None})
        elif term == "[no_results]":
            query.update({"status": "no_results", "results": None})
        return query

    def body_for(self, search: EvalSearch, *, creating: bool = False) -> dict[str, Any]:
        """Return a search as the API shows it now; an async POST shows it running."""
        body: dict[str, Any] = copy.deepcopy(self.base)
        body.update(
            {
                "id": search.id,
                "created_at": iso_utc(search.created_wall),
                "updated_at": iso_utc(search.created_wall),
                "cached": False,
                "cached_at": None,
            }
        )
        elapsed = self.now() - search.created
        if (creating and search.asynchronous) or elapsed < self.complete_after():
            body["status"] = "running"
            body["queries"] = None
            return body
        body["status"] = EVAL_UNKNOWN_STATUS if self.behaviour == "unknown-status" else "success"
        body["queries"] = [self.query_for(term) for term in search.terms]
        return body

    def history_items(self) -> list[dict[str, Any]]:
        """Return the history: some searches old, some recent, some already deleted."""
        now = datetime.now(UTC)
        items = []
        for index in range(EVAL_HISTORY_TOTAL):
            days = EVAL_HISTORY_DAYS[index % len(EVAL_HISTORY_DAYS)]
            created = now - timedelta(days=days, hours=index % 7)
            deleted = index % 11 == 0
            items.append(
                {
                    "id": f"hist{index:04d}" + "A" * 24,
                    "language": None if deleted else "en",
                    "region": None if deleted else "gb",
                    "latitude": None,
                    "longitude": None,
                    "status": None if deleted else "success",
                    "deleted": deleted,
                    "depth": None if deleted else 2,
                    "cached": None if deleted else False,
                    "created_at": iso_utc(created),
                    "updated_at": iso_utc(created),
                    "cached_at": None,
                    "terms": [] if deleted else [f"history term {index}"],
                    "_old": days > EVAL_OLD_DAYS,
                }
            )
        return items

    def history_page(self, page: int, count: int) -> dict[str, Any]:
        """Return a page of the history."""
        items = [
            {key: value for key, value in item.items() if not key.startswith("_")}
            for item in self.history_items()
        ]
        start = (page - 1) * count
        return {"results": items[start : start + count], "total": EVAL_HISTORY_TOTAL, "page": page}

    def summary(self) -> dict[str, Any]:
        """Return the eval part of the verdict: searches created, per key, and the history."""
        with self.lock:
            summary: dict[str, Any] = {
                "behaviour": self.behaviour,
                "searchesCreated": self.created_count,
                "searchIds": list(self.searches),
                "keys": copy.deepcopy(self.key_counts),
            }
        if self.behaviour == "history":
            summary["history"] = {
                "deletable": [
                    item["id"]
                    for item in self.history_items()
                    if item["_old"] and not item["deleted"]
                ]
            }
        return summary


@dataclass
class EvalCall:
    """One request to an eval session, with the replies it can send."""

    sock: socket.socket
    session: EvalSession
    request: Request
    query: dict[str, list[str]]
    match: re.Match[str] | None = None

    @property
    def state(self) -> EvalState:
        """The session's behaviour and counts."""
        return self.session.eval

    @property
    def entry(self) -> dict[str, Any]:
        """The request's record in the verdict."""
        assert self.request.entry is not None  # noqa: S101 - recorded before routing
        return self.request.entry

    @property
    def search_id(self) -> str:
        """The {id} of a /search/{id} route."""
        assert self.match is not None  # noqa: S101 - only those routes ask
        return self.match.group("id")

    def reply(
        self,
        status: int,
        body: bytes = b"",
        extra: list[tuple[str, str]] | None = None,
        content_type: str = "application/json",
    ) -> None:
        """Send a reply with a real reply's headers, noting its status in the trace."""
        self.entry["reply"] = status
        headers = [
            ("Content-Type", content_type),
            ("Date", http_date(time.time())),
            ("X-Request-Id", "req_" + secrets.token_hex(16)),
            ("X-AlsoAsked-Credits", str(EVAL_ACCOUNT["credits"])),
            ("X-RateLimit-Limit", "200"),
            ("X-RateLimit-Remaining", "0" if status == 429 else "199"),  # noqa: PLR2004
            ("X-RateLimit-Reset", str(int(time.time()) + 300)),
            ("CF-Ray", "8f" + secrets.token_hex(7) + "-LHR"),
            *(extra or []),
        ]
        send(self.sock, status, headers, body)

    def json(
        self, status: int, document: object, extra: list[tuple[str, str]] | None = None
    ) -> None:
        """Send a JSON reply."""
        self.reply(status, json.dumps(document).encode(), extra)

    def error(self, status: int, kind: str, message: str) -> None:
        """Send a typed API error; a 429 carries Retry-After."""
        document: dict[str, Any] = {"status": kind, "message": message}
        if status == 422:  # noqa: PLR2004 - a fixed protocol value
            document["errors"] = [{"field": "terms", "message": "value must not be empty."}]
        extra = [("Retry-After", str(EVAL_RETRY_AFTER_SECONDS))] if status == 429 else []  # noqa: PLR2004
        self.json(status, document, extra)


class EvalApi:
    """The operations an eval session answers, one handler per route."""

    def __init__(self) -> None:
        """Build the route table: method, path pattern, handler."""
        self.routes: list[tuple[str, re.Pattern[str], Callable[[EvalCall], None]]] = [
            ("GET", re.compile(r"/account"), self.get_account),
            ("POST", re.compile(r"/search"), self.create_search),
            ("GET", re.compile(r"/search"), self.list_searches),
            ("GET", EVAL_SEARCH_ID, self.get_search),
            ("DELETE", EVAL_SEARCH_ID, self.delete_search),
        ]

    def answer(
        self,
        sock: socket.socket,
        session: EvalSession,
        request: Request,
        path: str,
        query: dict[str, list[str]],
    ) -> None:
        """Answer one request: an injected error, else the route's handler."""
        with session.lock:
            session.requests.append(request.record())
        call = EvalCall(sock, session, request, query)
        injected = EVAL_ERRORS.get(session.eval.behaviour)
        if injected is not None:
            call.error(*injected)
            return
        for method, pattern, handler in self.routes:
            call.match = pattern.fullmatch(path)
            if call.match and method == request.method:
                handler(call)
                return
        call.error(404, "unknown_endpoint", "The endpoint doesn't exist.")

    def get_account(self, call: EvalCall) -> None:
        """Answer GET /account."""
        call.json(200, EVAL_ACCOUNT)

    def list_searches(self, call: EvalCall) -> None:
        """Answer GET /search: the history in its behaviour, else an empty list."""
        try:
            page = int(call.query.get("page", ["1"])[-1])
            count = int(call.query.get("count", ["10"])[-1])
        except ValueError:
            call.error(422, "validation", "page and count are integers.")
            return
        if call.state.behaviour == "history":
            call.json(200, call.state.history_page(max(page, 1), max(count, 1)))
        else:
            call.json(200, {"results": [], "total": 0, "page": page})

    def get_search(self, call: EvalCall) -> None:
        """Answer GET /search/{id}."""
        state = call.state
        search = state.searches.get(call.search_id)
        if search is None and state.behaviour == "unknown-status":
            search = EvalSearch(["coffee"], state.now(), asynchronous=False)
            search.id = call.search_id
        if search is None:
            call.error(404, "not_found", "The search doesn't exist.")
            return
        call.json(200, state.body_for(search))

    def delete_search(self, call: EvalCall) -> None:
        """Answer DELETE /search/{id}."""
        call.reply(204)

    def create_search(self, call: EvalCall) -> None:
        """Create a search once per Idempotency-Key and replay it after; honour `async`."""
        state = call.state
        if state.behaviour == "untyped-500":
            call.reply(500, UNTYPED_500_PAGE, content_type="text/html")
            return
        try:
            inputs = json.loads(call.request.body or b"{}")
            terms = [str(term) for term in inputs["terms"]]
            asynchronous = bool(inputs.get("async", False))
            fingerprint = state.fingerprint(inputs)
        except (ValueError, KeyError, TypeError, AttributeError):
            call.error(400, "invalid_body", "The request body isn't valid.")
            return
        if not terms:
            call.error(422, "validation", "terms are required.")
            return
        key = call.request.first("Idempotency-Key") or ""
        search, created, lose = self.claim(call, key, terms, fingerprint, asynchronous=asynchronous)
        if not created:
            # Replayed outside the lock: a synchronous repeat may be held.
            self.replay(call, search, fingerprint, asynchronous=asynchronous)
            return
        hold = 0.0 if asynchronous else state.sync_hold()
        if lose:
            call.entry["reply"] = "reset"
            raise ConnectionReset
        if hold and wait_or_gone(call.sock, hold):
            call.entry["reply"] = "client-gone"
            return
        call.json(200, state.body_for(search, creating=True))

    def claim(
        self,
        call: EvalCall,
        key: str,
        terms: list[str],
        fingerprint: tuple[object, ...],
        *,
        asynchronous: bool,
    ) -> tuple[EvalSearch, bool, bool]:
        """Return the key's search, creating it if the key has none: (search, created, lose).

        `lose` is true for the first creation under `lose-first-response`.
        """
        state = call.state
        with state.lock:
            counts = state.key_counts.setdefault(key, {"requests": 0, "created": 0})
            counts["requests"] += 1
            existing = state.searches.get(state.keys.get(key, ""))
            if existing is not None:
                return existing, False, False
            search = EvalSearch(
                terms, state.now(), asynchronous=asynchronous, fingerprint=fingerprint
            )
            state.searches[search.id] = search
            if key:
                state.keys[key] = search.id
            state.created_count += 1
            counts["created"] += 1
            call.entry["eval"] = {"created": True, "searchId": search.id}
            lose = state.behaviour == "lose-first-response" and not state.lost_first
            state.lost_first = state.lost_first or lose
            return search, True, lose

    def replay(
        self,
        call: EvalCall,
        existing: EvalSearch,
        fingerprint: tuple[object, ...],
        *,
        asynchronous: bool,
    ) -> None:
        """Answer a POST whose key already made a search, as the server does.

        The inputs are compared first: other inputs under the key are a 422. Otherwise the search
        is replayed, while the first POST is still held too: an async repeat at once, a
        synchronous one held like the first, until the search completes or its own window ends.
        The server creates the search as it claims the key, so the 409 of a repeat that arrives
        between the two never happens here.
        """
        call.entry["eval"] = {"replayed": True, "searchId": existing.id}
        if existing.fingerprint != fingerprint:
            call.error(422, "idempotency_key_mismatch", "The key was used with other inputs.")
            return
        hold = 0.0 if asynchronous else call.state.sync_hold(existing)
        if hold and wait_or_gone(call.sock, hold):
            call.entry["reply"] = "client-gone"
            return
        call.json(200, call.state.body_for(existing), [("Idempotent-Replayed", "true")])


UNTYPED_500_PAGE = (
    b"<html>\n<head><title>500 Internal Server Error</title></head>\n<body>\n"
    b"<center><h1>500 Internal Server Error</h1></center>\n<hr><center>nginx</center>\n"
    b"</body>\n</html>\n"
)
EVAL_API = EvalApi()


def iso_utc(moment: datetime) -> str:
    """Return a timestamp the way the API writes it."""
    return moment.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def wait_or_gone(sock: socket.socket, seconds: float) -> bool:
    """Wait `seconds` without answering; return whether the client hung up first."""
    deadline = time.monotonic() + seconds
    try:
        while time.monotonic() < deadline:
            sock.settimeout(max(0.05, min(0.5, deadline - time.monotonic())))
            try:
                if not sock.recv(1024):
                    return True
            except TimeoutError:
                continue
            except OSError:
                return True
        return False
    finally:
        with contextlib.suppress(OSError):
            sock.settimeout(120)


class Handler(socketserver.BaseRequestHandler):
    """Reads one request per connection, answers it and closes."""

    @property
    def mock(self) -> MockServer:
        """The server this handler belongs to."""
        return cast("MockServer", self.server)

    @override
    def handle(self) -> None:
        """Serve one connection."""
        raw: socket.socket = self.request
        raw.settimeout(120)
        clock = ReplyClock(raw)
        sock = cast("socket.socket", clock)
        reader = raw.makefile("rb")
        request: Request | None = None
        try:
            request = self.read_head(reader)
            if request is None:
                return
            request.arrival = time.monotonic()
            clock.request = request
            if request.method == "CONNECT":
                self.mock.record_connect(request)
                return
            self.dispatch(sock, reader, request)
        except ConnectionReset:
            _reset(raw)
        except (OSError, ValueError):
            return
        finally:
            if request is not None:
                request.stamp()
            with contextlib.suppress(OSError):
                reader.close()

    def read_head(self, reader: BinaryIO) -> Request | None:
        """Read the request line and headers."""
        size = 0
        line = reader.readline(MAX_HEADER_BYTES)
        if not line:
            return None
        parts = line.decode("latin-1").rstrip("\r\n").split(" ")
        if len(parts) != 3 or not parts[2].startswith("HTTP/1."):  # noqa: PLR2004 - a fixed protocol value
            msg = "bad request line"
            raise ValueError(msg)
        headers: list[tuple[str, str]] = []
        while True:
            raw = reader.readline(MAX_HEADER_BYTES)
            size += len(raw)
            if size > MAX_HEADER_BYTES:
                msg = "headers too large"
                raise ValueError(msg)
            text = raw.decode("latin-1").rstrip("\r\n")
            if not text:
                break
            name, _, value = text.partition(":")
            headers.append((name.strip(), value.strip(" \t")))
        return Request(parts[0], parts[1], headers, b"")

    def read_body(self, sock: socket.socket, reader: BinaryIO, request: Request) -> None:
        """Read the body by Content-Length or chunks, answering Expect: 100-continue."""
        expect = request.first("Expect")
        if expect is not None and expect.lower() == "100-continue":
            sock.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
        encoding = (request.first("Transfer-Encoding") or "").lower()
        if "chunked" in encoding:
            body = bytearray()
            while True:
                size_line = reader.readline(1024)
                size = int(size_line.split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    while reader.readline(1024).strip():
                        pass
                    break
                body += reader.read(size)
                reader.readline(8)
                if len(body) > MAX_REQUEST_BODY:
                    msg = "request body too large"
                    raise ValueError(msg)
            request.body = bytes(body)
            return
        length = int(request.first("Content-Length") or "0")
        if length > MAX_REQUEST_BODY:
            msg = "request body too large"
            raise ValueError(msg)
        request.body = reader.read(length) if length else b""

    def dispatch(self, sock: socket.socket, reader: BinaryIO, request: Request) -> None:
        """Route a request to the control API, a session or the redirect trap."""
        path = urllib.parse.urlsplit(request.target).path
        if path.startswith("/_mock/"):
            self.read_body(sock, reader, request)
            status, payload = self.mock.control(request, path)
            send(sock, status, [("Content-Type", "application/json")], json.dumps(payload).encode())
            return
        trap = REDIRECT_PATH.match(path)
        if trap:
            self.read_body(sock, reader, request)
            self.mock.redirect_followed(trap.group("id"), request)
            send(
                sock,
                418,
                [("Content-Type", "application/json")],
                b'{"message":"mock server: redirect followed"}',
            )
            return
        match = SESSION_PATH.match(path)
        session = self.mock.sessions.get(match.group("id")) if match else None
        if session is None:
            self.read_body(sock, reader, request)
            send(
                sock,
                404,
                [("Content-Type", "application/json")],
                b'{"message":"mock server: no such session"}',
            )
            return
        prefix = session.prefix
        request.seconds_in = request.arrival - session.opened
        if path != prefix and not path.startswith(prefix + "/"):
            self.read_body(sock, reader, request)
            body = json.dumps(
                {"status": "unknown_endpoint", "message": "The endpoint doesn't exist."}
            ).encode()
            with session.lock:
                session.requests.append(request.record())
                if session.mode == "scenario":
                    session.failures.append(
                        f"request outside the base URL's path: {request.method} "
                        f"{request.redact(request.target)}"
                    )
            send(sock, 404, [("Content-Type", "application/json")], body)
            return
        api_path = path[len(prefix) :] or "/"
        query = urllib.parse.parse_qs(
            urllib.parse.urlsplit(request.target).query, keep_blank_values=True
        )
        if isinstance(session, EvalSession):
            self.read_body(sock, reader, request)
            EVAL_API.answer(sock, session, request, api_path, query)
            return
        assert isinstance(session, Session)  # noqa: S101 - the other kind
        if session.mode == "example":
            self.read_body(sock, reader, request)
            self.answer_example(sock, session, request, api_path)
            return
        self.answer_scenario(sock, reader, session, request, api_path, query)

    def answer_example(
        self, sock: socket.socket, session: Session, request: Request, path: str
    ) -> None:
        """Answer from an example scenario's routes: no order, no clock."""
        with session.lock:
            session.requests.append(request.record())
            if request.first("X-Api-Key") is None:
                session.failures.append(f"{request.method} {path}: no X-Api-Key")
            for index, route in enumerate(session.document["routes"]):
                pattern = "^" + re.escape(route["path"]).replace(r"\{id\}", "[A-Za-z0-9]+") + "$"
                if route["method"] == request.method and re.fullmatch(pattern, path):
                    count = session.route_counts.get(index, 0)
                    session.route_counts[index] = count + 1
                    replies = route["replies"]
                    reply = replies[min(count, len(replies) - 1)]
                    break
            else:
                session.failures.append(f"no example route for {request.method} {path}")
                reply = {
                    "status": 404,
                    "body": {
                        "json": {"status": "unknown_endpoint", "message": "No example route."}
                    },
                }
        self.send_reply(sock, session, None, reply, request)

    def answer_scenario(
        self,
        sock: socket.socket,
        reader: BinaryIO,
        session: Session,
        request: Request,
        path: str,
        query: dict[str, list[str]],
    ) -> None:
        """Answer from the scenario script, checking the request first."""
        with session.lock:
            exchange = session.next_exchange(request, path)
            if exchange is None:
                self.read_body(sock, reader, request)
                session.requests.append(request.record())
                session.failures.append(
                    f"unexpected request {request.method} {path}: the script has no reply left"
                )
                body = json.dumps({"message": "mock server: unexpected request"}).encode()
                send(sock, 418, [("Content-Type", "application/json")], body)
                return
            exchange.consumed = True
            reply = exchange.spec["reply"]
        if reply.get("fault") == "reset-before-write":
            # The headers were read; the body never is, so only it goes unchecked.
            with session.lock:
                record = request.record()
                record["fault"] = "reset-before-write"
                session.requests.append(record)
                session.check_request(exchange, request, path, query, body_read=False)
            raise ConnectionReset
        self.read_body(sock, reader, request)
        with session.lock:
            session.requests.append(request.record())
            session.check_request(exchange, request, path, query)
        if reply.get("fault") == "reset-after-write":
            raise ConnectionReset
        if reply.get("fault") == "timeout":
            hold(sock, TIMEOUT_FAULT_HOLD * session.time_scale)
            return
        self.send_reply(sock, session, exchange, reply, request)

    def send_reply(
        self,
        sock: socket.socket,
        session: Session,
        exchange: Exchange | None,
        reply: dict[str, Any],
        request: Request,
    ) -> None:
        """Send a scripted reply, with its faults, delays and encodings."""
        repo = self.mock.repo
        status = int(reply.get("status", 200))
        headers: list[tuple[str, str]] = []
        for name, value in reply.get("headers", []):
            if value == "$redirectTargetUrl":
                value = session.redirect_target()  # noqa: PLW2901
            headers.append((name, value))
        omitted = {str(name).lower() for name in reply.get("omitHeaders", [])}
        if "date" not in omitted and not any(name.lower() == "date" for name, _ in headers):
            at = session.virtual_time(exchange) if exchange is not None else 0.0
            headers.append(("Date", http_date(session.clock_start + session.clock_offset + at)))
        fault = reply.get("fault")
        body, chunks = self.reply_body(reply)
        encoding = reply.get("encoding")
        if encoding is not None:
            wanted = encoding["contentEncoding"]
            accepted = (request.first("Accept-Encoding") or "").lower()
            if fault != "bad-encoding" and not accepts_encoding(accepted, wanted):
                with session.lock:
                    target = exchange.failures if exchange is not None else session.failures
                    target.append(
                        f"the request's Accept-Encoding {accepted!r} doesn't allow {wanted}"
                    )
            body = encoded_body(repo, encoding, fault)
            if fault == "bad-encoding":
                body = body[: len(body) // 2] + b"\x00not-gzip-data" * 8
            headers.append(("Content-Encoding", wanted))
            chunks = None
        delay = float(reply.get("delayHeaders", 0)) * session.time_scale
        trickle = delay if reply.get("trickleHeaders") else 0.0
        if delay and not trickle:
            time.sleep(delay)
        gap = float(reply.get("bodyGap", 0)) * session.time_scale
        if chunks is not None:
            send_chunked(sock, status, headers, chunks)
            return
        assert body is not None  # noqa: S101 - reply_body returns one or the other
        if fault == "truncated-body":
            send(sock, status, headers, body, cut=len(body) // 2)
            return
        send(sock, status, headers, body, gap=gap, trickle=trickle)

    def reply_body(self, reply: dict[str, Any]) -> tuple[bytes | None, list[bytes] | None]:  # noqa: PLR0911 - one return per case
        """Return the reply body as bytes, or as chunks for a chunked generated body."""
        spec = reply.get("body")
        if spec is None:
            return b"", None
        if "json" in spec:
            return json.dumps(spec["json"], separators=(",", ":")).encode(), None
        if "text" in spec:
            return str(spec["text"]).encode(), None
        if "file" in spec:
            return self.mock.repo.body(spec["file"]), None
        generated = spec["generated"]
        kind = generated["kind"]
        if kind == "search":
            chunks = generated_search(
                int(generated.get("terms", 1)), int(generated.get("depth", 2))
            )
            return (None, chunks) if generated.get("chunked") else (b"".join(chunks), None)
        size = int(generated.get("bytes", 0))
        if kind == "filler-html":
            text = (b"<html><body>" + b"<p>Bad gateway.</p>" * (size // 19 + 1))[:size]
            return text, None
        return b"x" * size, None


def accepts_encoding(header: str, coding: str) -> bool:
    """Whether an Accept-Encoding value allows a content coding (RFC 9110, section 12.5.3).

    A coding listed with a q-value of 0 is refused; otherwise a listed coding, or `*` when the
    coding isn't listed, is allowed with any q-value above 0.
    """
    weights: dict[str, float] = {}
    for item in header.split(","):
        name, _, params = item.partition(";")
        name = name.strip().lower()
        if not name:
            continue
        weight = 1.0
        for param in params.split(";"):
            key, _, value = param.partition("=")
            if key.strip().lower() == "q":
                try:
                    weight = float(value.strip())
                except ValueError:
                    weight = 0.0
        weights[name] = weight
    if coding in weights:
        return weights[coding] > 0
    return weights.get("*", 0.0) > 0


def encoded_body(repo: Repository, encoding: dict[str, Any], fault: str | None) -> bytes:
    """Return a reply's pre-encoded body; the short-encoded-body fault cuts it inside the stream."""
    body = repo.body(encoding["file"])
    if fault != "short-encoded-body":
        return body
    cut = encoding["cut"]
    if "keep" in cut:
        return body[: int(len(body) * float(cut["keep"]))]
    return body[: len(body) - int(cut["dropTail"])]


def send(
    sock: socket.socket,
    status: int,
    headers: list[tuple[str, str]],
    body: bytes,
    *,
    cut: int | None = None,
    gap: float = 0,
    trickle: float = 0,
) -> None:
    """Send a response with Content-Length and Connection: close.

    `cut` truncates the body, `gap` pauses mid-body, and `trickle` sends the header block one line
    at a time, the gaps spread evenly over that many seconds.
    """
    lines = [f"HTTP/1.1 {status} {STATUS_TEXT.get(status, 'Status')}"]
    lines.extend(
        f"{name}: {value}"
        for name, value in headers
        if name.lower() not in {"content-length", "connection"}
    )
    if status != 204 and not (100 <= status < 200):  # noqa: PLR2004 - HTTP status classes
        lines.append(f"Content-Length: {len(body)}")
    lines.append("Connection: close")
    head = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")
    payload = body if cut is None else body[:cut]
    if trickle:
        # The reply's own header lines, one at a time, then the blank line and the body.
        pieces = [f"{line}\r\n".encode("latin-1") for line in lines] + [b"\r\n" + payload]
        interval = trickle / (len(pieces) - 1)
        with contextlib.suppress(OSError):
            sock.sendall(pieces[0])
            for piece in pieces[1:]:
                time.sleep(interval)
                sock.sendall(piece)
            sock.shutdown(socket.SHUT_WR)
        return
    if gap:
        half = len(payload) // 2
        sock.sendall(head + payload[:half])
        time.sleep(gap)
        sock.sendall(payload[half:])
    else:
        sock.sendall(head + payload)
    with contextlib.suppress(OSError):
        sock.shutdown(socket.SHUT_WR)


def send_chunked(
    sock: socket.socket, status: int, headers: list[tuple[str, str]], chunks: list[bytes]
) -> None:
    """Send a response with chunked framing."""
    lines = [f"HTTP/1.1 {status} {STATUS_TEXT.get(status, 'Status')}"]
    lines.extend(
        f"{name}: {value}"
        for name, value in headers
        if name.lower() not in {"content-length", "connection"}
    )
    lines.extend(["Transfer-Encoding: chunked", "Connection: close"])
    sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
    for chunk in chunks:
        if chunk:
            sock.sendall(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
    sock.sendall(b"0\r\n\r\n")
    with contextlib.suppress(OSError):
        sock.shutdown(socket.SHUT_WR)


def _reset(sock: socket.socket) -> None:
    """Close with an RST rather than a FIN."""
    with contextlib.suppress(OSError):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    with contextlib.suppress(OSError):
        sock.close()


def hold(sock: socket.socket, seconds: float) -> None:
    """Keep a connection open without answering, until the client goes away or `seconds` pass."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        sock.settimeout(max(0.05, min(1.0, deadline - time.monotonic())))
        try:
            if not sock.recv(1024):
                return
        except TimeoutError:
            continue
        except OSError:
            return


def go_canonical(name: str) -> str:
    """Return Go's canonical MIME header form, as the production webhook proxy writes names."""
    return "-".join(part[:1].upper() + part[1:].lower() for part in name.split("-"))


class MockServer(socketserver.ThreadingTCPServer):
    """The mock server: sessions, control routes, the proxy log and webhook delivery."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], repo: Repository) -> None:
        """Bind to `address` and serve the checkout `repo`."""
        super().__init__(address, Handler)
        self.repo = repo
        self.sessions: dict[str, SessionBase] = {}
        self.connects: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    @property
    def port(self) -> int:
        """The bound port."""
        return int(self.server_address[1])

    @property
    def base_url(self) -> str:
        """The server's own URL."""
        host = self.server_address[0]
        host = host.decode() if isinstance(host, bytes) else host
        return f"http://{host}:{self.port}"

    def record_connect(self, request: Request) -> None:
        """Record a proxy CONNECT line, then the handler closes the connection."""
        with self.lock:
            self.connects.append(
                {
                    "target": request.target,
                    "headers": [list(h) for h in request.headers],
                    "at": time.time(),
                }
            )

    def redirect_followed(self, session_id: str, request: Request) -> None:
        """Fail the session whose redirect was followed."""
        session = self.sessions.get(session_id)
        if session is None:
            return
        with session.lock:
            record = request.record()
            record["redirectTarget"] = True
            session.requests.append(record)
            forwarded = " and forwarded X-Api-Key" if request.first("X-Api-Key") else ""
            session.failures.append(f"the client followed the redirect{forwarded}")

    def control(self, request: Request, path: str) -> tuple[int, dict[str, Any]]:
        """Answer a control route."""
        try:
            return self._control(request, path)
        except (KeyError, TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}

    def _control(self, request: Request, path: str) -> tuple[int, dict[str, Any]]:  # noqa: C901, PLR0911 - one return per case
        method = request.method
        if path == "/_mock/health" and method == "GET":
            return 200, {"ok": True, "scenarios": len(self.repo.scenario_files)}
        if path == "/_mock/sessions" and method == "POST":
            body = json.loads(request.body or b"{}")
            if not isinstance(body, dict):
                msg = "a session body is a JSON object"
                raise ValueError(msg)
            session_id = secrets.token_hex(8)
            session = (
                EvalSession(self, session_id, body)
                if body.get("eval") is not None
                else Session(self, session_id, body)
            )
            with self.lock:
                self.sessions[session_id] = session
            return 201, session.describe()
        match = re.fullmatch(r"/_mock/sessions/([0-9a-f]{16})", path)
        if match:
            session_or_none = self.sessions.get(match.group(1))
            if session_or_none is None:
                return 404, {"error": "no such session"}
            if method == "DELETE":
                with self.lock:
                    self.sessions.pop(match.group(1), None)
                return 200, {"deleted": True}
            return 200, session_or_none.verdict()
        if path == "/_mock/closed-port" and method == "GET":
            base = closed_port_base_url()
            return 200, {"port": urllib.parse.urlsplit(base).port, "baseUrl": base}
        if path == "/_mock/connects":
            with self.lock:
                if method == "DELETE":
                    self.connects.clear()
                return 200, {"connects": list(self.connects)}
        if path == "/_mock/deliver" and method == "POST":
            try:
                return 200, self.deliver(json.loads(request.body or b"{}"))
            except (OSError, http.client.HTTPException) as exc:
                return 502, {"error": f"delivery failed: {exc}"}
        return 404, {"error": f"no control route {method} {path}"}

    def deliver(self, spec: object) -> dict[str, Any]:
        """Sign and deliver a webhook the way production does (contract)."""
        if not isinstance(spec, dict):
            msg = "a delivery is a JSON object"
            raise TypeError(msg)
        url = urllib.parse.urlsplit(str(spec["url"]))
        if url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"}:
            msg = "deliveries go to a loopback http URL only"
            raise ValueError(msg)
        key = str(spec["signingKey"])
        kind = str(spec.get("kind", "valid"))
        if kind not in DELIVERY_KINDS:
            msg = f"unknown delivery kind {kind!r}; one of {', '.join(sorted(DELIVERY_KINDS))}"
            raise ValueError(msg)
        environment = str(spec.get("environment", "live"))
        vector = self.repo.vector(
            "valid-sandbox-environment" if environment == "sandbox" else "valid-v1-1"
        )
        body = base64.b64decode(vector["body"]["base64"])
        if kind == "other-environment":
            other = "sandbox" if environment == "live" else "live"
            body = base64.b64decode(
                self.repo.vector(
                    "valid-sandbox-environment" if other == "sandbox" else "valid-v1-1"
                )["body"]["base64"]
            )
            environment = other
        elif kind == "empty":
            body = b""
        elif kind == "large":
            size = int(spec.get("bytes", 2 * 1024 * 1024))
            body = _padded_event(body, size)
        elif "base64" in spec:
            body = base64.b64decode(str(spec["base64"]))
        timestamp = int(time.time()) - (1000 if kind == "stale" else 0)
        signature = hmac.new(
            key.encode("utf-8"), body + b"." + str(timestamp).encode(), hashlib.sha384
        ).hexdigest()
        # Tampering adds a space before the closing brace: still JSON, never the signed bytes.
        sent = body[:-1] + b" }" if kind == "tampered" else body
        values = {
            "x-alsoasked-api-version": "1.0",
            "x-alsoasked-credits": "995",
            "x-alsoasked-environment": environment,
            "x-alsoasked-signature": signature,
            "x-alsoasked-timestamp": str(timestamp),
            "x-alsoasked-webhook-event": "search_succeeded",
        }
        names = [("Content-Type", "application/json"), ("User-Agent", "AlsoAsked/1.0")]
        names += [(name, values[name.lower()]) for name in self.repo.webhook_headers()]
        names.append(("Content-Length", str(len(sent))))
        if len(sent) >= EXPECT_CONTINUE_BYTES:
            names.append(("Expect", "100-Continue"))
        headers = [(go_canonical(n), v) for n, v in names]
        status, response_headers, response_body = _post(
            url, headers, sent, float(spec.get("timeout", 30))
        )
        return {
            "kind": kind,
            "environment": environment,
            "bytes": len(sent),
            "status": status,
            "headers": [list(h) for h in response_headers],
            "body": response_body[:1024].decode("utf-8", "replace"),
            "sent": [list(h) for h in headers],
        }


def _padded_event(body: bytes, size: int) -> bytes:
    """Grow an event body to at least `size` bytes with an extra field, which SDKs ignore.

    The padded copy is its own event: its `event_id` differs from the original's in the first
    character, so a handler that queues each event ID once still queues it after the valid
    delivery.
    """
    body = re.sub(
        rb'("event_id":")([^"])',
        lambda m: m.group(1) + (b"L" if m.group(2) != b"L" else b"M"),
        body,
        count=1,
    )
    if len(body) >= size:
        return body
    pad = size - len(body) - len(',"padding":""')
    return body[:-1] + b',"padding":"' + b"p" * max(pad, 0) + b'"}'


def _post(
    url: urllib.parse.SplitResult, headers: list[tuple[str, str]], body: bytes, timeout: float
) -> tuple[int, list[tuple[str, str]], bytes]:
    """Send one request with exactly these headers, never chunked, honouring Expect."""
    host = url.hostname or "127.0.0.1"
    port = url.port or 80
    target = url.path + (f"?{url.query}" if url.query else "")
    deadline = time.monotonic() + timeout
    with socket.create_connection((host, port), timeout=timeout) as sock:
        head = f"POST {target or '/'} HTTP/1.1\r\nHost: {host}:{port}\r\n"
        head += "".join(f"{n}: {v}\r\n" for n, v in headers) + "Connection: close\r\n\r\n"
        sock.sendall(head.encode("latin-1"))
        # A handler may answer before the body is sent: to `Expect: 100-Continue` with a final
        # status, or at once on a Content-Length over its limit. That answer is the delivery's
        # result, not a failed delivery (CONTRACT.md, "Webhooks").
        answered_early = False
        if any(n.lower() == "expect" for n, _ in headers):
            sock.settimeout(1.0)
            with contextlib.suppress(TimeoutError):
                peek = sock.recv(64, socket.MSG_PEEK)
                if peek.startswith(b"HTTP/1.1 100"):
                    sock.recv(len(b"HTTP/1.1 100 Continue\r\n\r\n"))
                elif peek.startswith(b"HTTP/"):
                    answered_early = True
        sock.settimeout(max(0.1, deadline - time.monotonic()))
        view = memoryview(body)
        try:
            for start in range(0, 0 if answered_early else len(body), 1 << 20):
                sock.sendall(view[start : start + (1 << 20)])
        except OSError:
            # The handler stopped reading, usually after answering: read what it said.
            pass
        response = http.client.HTTPResponse(sock)
        response.begin()
        data = response.read()
        return response.status, list(response.getheaders()), data


def serve(root: Path, host: str, port: int, port_file: Path | None) -> None:
    """Serve until interrupted."""
    server = MockServer((host, port), Repository(root))
    if port_file is not None:
        # Write then rename, so a reader that sees the file sees the whole port.
        pending = port_file.with_name(f"{port_file.name}.tmp")
        pending.write_text(str(server.port), encoding="utf-8")
        pending.replace(port_file)
    print(f"listening on {server.base_url}", flush=True)  # noqa: T201
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


# Self-test: a scripted client that sends what a correct SDK sends, and checks the server's
# verdicts.

# The spec operations each call may send, by operationId; the first is what a request negative
# control's scripted client sends. An op.<name> call sends the operation <name> first.
CALL_OPERATIONS = {
    "op.getAccount": ["getAccount"],
    "op.listSearches": ["listSearches"],
    "op.getSearch": ["getSearch"],
    "op.deleteSearch": ["deleteSearch", "getSearch"],
    "op.performSearch": ["performSearch", "getSearch"],
    "op.startSearch": ["performSearch"],
    "helper.waitForSearch": ["getSearch"],
    "helper.iterateSearches": ["listSearches"],
}


def plain_body_of(encoded: str) -> str:
    """Return the byte-exact body an encoded one encodes: bodies/encoded/x.json.gz.b64 is x.json.

    The bodies provenance names the source file when the encoded body isn't the plain body's
    default name.
    """
    provenance = json.loads(
        (ROOT / "scenarios" / "bodies-provenance.json").read_text(encoding="utf-8")
    )
    source = provenance["files"].get(encoded.removeprefix("bodies/"), {}).get("of")
    if isinstance(source, str):
        return f"bodies/{source}"
    name = encoded.removeprefix("bodies/encoded/").rsplit(".", 2)[0]
    return f"bodies/{name}"


def reference_paths(repo: Repository) -> dict[str, list[tuple[str, str]]]:
    """Return each call's allowed (method, path template) pairs from the spec's operations."""
    operations = repo.operations()
    return {call: [operations[name] for name in names] for call, names in CALL_OPERATIONS.items()}


class SelfTestFailure(AssertionError):  # noqa: N818 - names what happened
    """A self-test expectation failed."""


def _check(condition: object, message: str) -> None:
    if not condition:
        raise SelfTestFailure(message)


@dataclass
class ServedReply:
    """What the server sent for one exchange, and the Date it should have carried."""

    status: int | None
    headers: list[tuple[str, str]]
    data: bytes
    error: str | None
    date: str = ""


def _check_reply_headers(
    where: str, reply: dict[str, Any], served: ServedReply, placeholders: dict[str, str]
) -> None:
    """Check a reply's headers: Connection: close, its Date, and the script's headers in order."""
    lower = {name.lower(): value for name, value in served.headers}
    _check(lower.get("connection") == "close", f"{where}: no Connection: close")
    given = {str(name).lower(): value for name, value in reply.get("headers", [])}
    if "date" in {str(name).lower() for name in reply.get("omitHeaders", [])}:
        _check("date" not in lower, f"{where}: sent a Date the reply omits")
    else:
        wanted = given.get("date", served.date)
        _check(lower.get("date") == wanted, f"{where}: Date {lower.get('date')}, expected {wanted}")
    framing = {"date", "content-length", "connection", "transfer-encoding"}
    if reply.get("encoding") is not None:
        framing.add("content-encoding")
    sent = [(n, v.strip()) for n, v in served.headers if n.lower() not in framing]
    expected = [
        (str(n), placeholders.get(str(v), str(v)).strip())
        for n, v in reply.get("headers", [])
        if str(n).lower() not in framing
    ]
    _check(sent == expected, f"{where}: headers {sent}, expected {expected}")


class ScriptedClient:
    """Sends the requests a scenario expects, the way a correct SDK would."""

    def __init__(self, server: MockServer) -> None:
        """Talk to `server`."""
        self.server = server

    def control(self, method: str, path: str, body: object = None) -> dict[str, Any]:
        """Call a control route."""
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=30)
        try:
            payload = json.dumps(body).encode() if body is not None else None
            conn.request(
                method,
                path,
                body=payload,
                headers={"Content-Type": "application/json"} if payload else {},
            )
            response = conn.getresponse()
            data = json.loads(response.read())
            _check(
                response.status in {200, 201}, f"control {method} {path}: {response.status} {data}"
            )
            return data  # type: ignore[no-any-return]
        finally:
            conn.close()

    def raw(
        self, method: str, target: str, headers: list[tuple[str, str]], body: bytes = b""
    ) -> tuple[int | None, list[tuple[str, str]], bytes, str | None]:
        """Send one request; return status, headers, body and the connection error, if any."""
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=30)
        try:
            conn.putrequest(method, target, skip_host=False, skip_accept_encoding=True)
            for name, value in headers:
                conn.putheader(name, value)
            if body:
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders(body or None)
            response = conn.getresponse()
            data = response.read()
            return response.status, list(response.getheaders()), data, None
        except (OSError, http.client.HTTPException) as exc:
            return None, [], b"", type(exc).__name__
        finally:
            conn.close()

    def run(  # noqa: C901, PLR0912, PLR0915 - one branch per contract rule; one test per feature
        self, scenario: dict[str, Any], case: str | None, tamper: Tamper | None = None
    ) -> dict[str, Any]:
        """Run a scenario's script through a session and return the verdict.

        `tamper` may change each request before it is sent, so a test can prove a check fails.
        """
        created = self.control(
            "POST", "/_mock/sessions", {"scenario": scenario["id"], "case": case, "timeScale": 0.01}
        )
        prefix = created["prefix"]
        exchanges = scenario["exchanges"]
        client = scenario.get("client", {})
        if case is not None:
            merged = merge_case(scenario, scenario["cases"][case])
            exchanges = merged["exchanges"]
            client = merged.get("client", {})
        key = api_key_for(client) or ""
        suffix = client.get("options", {}).get("userAgentSuffix")
        user_agent = f"also-asked-python/0.0.0 (CPython/{sys.version.split()[0]})" + (
            f" {suffix}" if suffix else ""
        )
        steps = {s["id"]: s for s in scenario["steps"]}
        for step in scenario["steps"]:
            for call in step.get("parallel", []):
                steps[call["id"]] = {**call, "_parent": step["id"]}
        references = reference_paths(self.server.repo)
        clock = scenario.get("clock", {})
        server_start = parse_rfc3339(clock.get("start", DEFAULT_CLOCK_START)) + float(
            clock.get("serverOffset", 0)
        )
        window_start = 0.0
        lane_keys: dict[int, str] = {}
        sent_keys: dict[str, str] = {}
        step_keys: dict[str, str] = {}
        for exchange in exchanges:
            request = exchange["request"]
            step = steps.get(exchange.get("step", ""), {})
            call = step.get("call") or next(
                (
                    c["call"]
                    for s in scenario["steps"]
                    for c in s.get("parallel", [])
                    if s["id"] == exchange.get("step")
                ),
                None,
            )
            method, path = request["method"], request["path"]
            if call in references:
                args = step.get("args", {})
                search_id = (
                    re.escape(str(args["searchId"])) if "searchId" in args else "[A-Za-z0-9]+"
                )
                allowed = [
                    (m, re.escape(p).replace(re.escape("{searchId}"), search_id))
                    for m, p in references[call]
                ]
                if scenario.get("negativeControlKind") == "request":
                    method = allowed[0][0]
                    path = references[call][0][1].replace(
                        "{searchId}", str(args.get("searchId", ""))
                    )
                else:
                    _check(
                        any(method == m and re.fullmatch(p, path) for m, p in allowed),
                        f"{scenario['id']} {exchange['id']}: expects {method} {path}, "
                        f"which {call} never sends",
                    )
            query = request.get("query") or {}
            target = prefix + path + ("?" + urllib.parse.urlencode(query) if query else "")
            headers = [
                ("Accept", "application/json"),
                ("User-Agent", user_agent),
                ("X-Api-Key", key),
            ]
            headers.append(("Accept-Encoding", "gzip, br, zstd"))
            headers.extend(_injected_client_headers(scenario))
            body = b""
            if method == "POST":
                headers.append(("Content-Type", "application/json"))
                required = request.get("headers", {}).get("required", {})
                wanted = required.get("Idempotency-Key")
                if "sameIdempotencyKeyAs" in request:
                    value = sent_keys[request["sameIdempotencyKeyAs"]]
                elif isinstance(wanted, dict) and "$ref" in wanted:
                    value = step_keys[str(wanted["$ref"]).split(".")[0]]
                elif isinstance(wanted, str) and not wanted.startswith("$"):
                    value = wanted
                else:
                    lane = exchange.get("lane", 0)
                    value = lane_keys.setdefault(lane, _uuid4())
                headers.append(("Idempotency-Key", value))
                sent_keys[exchange["id"]] = value
                step_keys[exchange.get("step", "")] = value
                body = json.dumps(request["body"]["json"]).encode()
            if tamper is not None:
                method, target, headers, body = tamper(exchange, method, target, headers, body)
            status, response_headers, data, error = self.raw(method, target, headers, body)
            # Date is the exchange's window start, else the last earlier one's (CONTRACT.md,
            # "Runners").
            window_start = float((request.get("window") or [window_start])[0])
            served = ServedReply(status, response_headers, data, error)
            served.date = http_date(server_start + window_start)
            if tamper is None:
                self.check_reply(scenario, exchange, served, created["placeholders"])
        return self.control("GET", f"/_mock/sessions/{created['id']}")

    def check_reply(  # noqa: C901, PLR0912 - one branch per contract rule
        self,
        scenario: dict[str, Any],
        exchange: dict[str, Any],
        served: ServedReply,
        placeholders: dict[str, str],
    ) -> None:
        """Check that the server sent what the script says: status, headers, Date and body."""
        status, headers, data, error = served.status, served.headers, served.data, served.error
        where = f"{scenario['id']} {exchange['id']}"
        reply = exchange["reply"]
        fault = reply.get("fault")
        if fault in {"reset-before-write", "reset-after-write"}:
            _check(error is not None, f"{where}: expected a connection error, got {status}")
            return
        if fault == "truncated-body":
            _check(
                error == "IncompleteRead",
                f"{where}: expected a truncated body, got {error or status}",
            )
            return
        if "negative-control" in scenario["tags"]:
            return
        _check(error is None, f"{where}: connection error {error}")
        _check(
            status == reply.get("status"),
            f"{where}: status {status}, expected {reply.get('status')}",
        )
        lower = {name.lower(): value for name, value in headers}
        _check_reply_headers(where, reply, served, placeholders)
        encoding = reply.get("encoding")
        if encoding is not None:
            _check(
                lower.get("content-encoding") == encoding["contentEncoding"],
                f"{where}: wrong Content-Encoding",
            )
            plain = self.server.repo.body(plain_body_of(encoding["file"]))
            if fault == "short-encoded-body":
                _check(
                    data == encoded_body(self.server.repo, encoding, fault),
                    f"{where}: the short encoded body differs",
                )
            elif fault == "bad-encoding":
                with contextlib.suppress(OSError, EOFError, zlib.error):
                    _check(gzip.decompress(data) != plain, f"{where}: the corrupt body decoded")
            elif encoding["contentEncoding"] == "gzip":
                _check(
                    gzip.decompress(data) == plain,
                    f"{where}: gzip body doesn't decode to the plain body",
                )
            elif encoding["contentEncoding"] == "zstd":
                zstd = _zstd()
                if zstd is not None:
                    _check(
                        zstd(data) == plain, f"{where}: zstd body doesn't decode to the plain body"
                    )
            return
        body = reply.get("body") or {}
        if "json" in body:
            _check(json.loads(data) == body["json"], f"{where}: JSON body differs")
        elif "file" in body:
            _check(data == self.server.repo.body(body["file"]), f"{where}: file body differs")
        elif "generated" in body and body["generated"]["kind"] != "search":
            _check(
                len(data) == body["generated"].get("bytes", 0),
                f"{where}: generated filler is {len(data)} bytes",
            )
        elif "generated" in body:
            parsed = json.loads(data)
            terms = body["generated"].get("terms", 1)
            _check(
                len(parsed["queries"]) == terms,
                f"{where}: generated body has {len(parsed['queries'])} queries",
            )
            if body["generated"].get("chunked"):
                _check(lower.get("transfer-encoding") == "chunked", f"{where}: not chunked")
                _check(len(data) > 45_000_000, f"{where}: generated body is only {len(data)} bytes")  # noqa: PLR2004


def _zstd() -> Any:  # noqa: ANN401 - the decompress function, when the runtime has one
    for name in ("compression.zstd", "backports.zstd"):  # 3.14+, or the backport before it
        with contextlib.suppress(ImportError):
            return importlib.import_module(name).decompress
    return None


def _injected_client_headers(scenario: dict[str, Any]) -> list[tuple[str, str]]:
    """Return the header the self-test's marker-header client adds to every request."""
    injected = scenario.get("client", {}).get("options", {}).get("httpClient")
    return [("X-Injected-Client", "1")] if injected == "marker-header" else []


def _uuid4() -> str:
    raw = bytearray(secrets.token_bytes(16))
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    hexed = raw.hex()
    return f"{hexed[:8]}-{hexed[8:12]}-{hexed[12:16]}-{hexed[16:20]}-{hexed[20:]}"


class _WebhookSink(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, key: str, limit: int | None = None) -> None:
        super().__init__(("127.0.0.1", 0), _WebhookSinkHandler)
        self.key = key
        # A body limit: a longer Content-Length is answered 413 before the body is read.
        self.limit = limit
        self.received: list[dict[str, Any]] = []


class _WebhookSinkHandler(socketserver.StreamRequestHandler):
    @override
    def handle(self) -> None:
        self.rfile.readline()
        headers: list[tuple[str, str]] = []
        while True:
            line = self.rfile.readline().decode("latin-1").rstrip("\r\n")
            if not line:
                break
            name, _, value = line.partition(":")
            headers.append((name, value.strip()))
        lookup = dict(headers)
        limit = cast("_WebhookSink", self.server).limit
        if limit is not None and int(lookup.get("Content-Length", "0")) > limit:
            self.wfile.write(
                b"HTTP/1.1 413 Payload Too Large\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            )
            return
        if lookup.get("Expect", "").lower() == "100-continue":
            self.wfile.write(b"HTTP/1.1 100 Continue\r\n\r\n")
        body = self.rfile.read(int(lookup.get("Content-Length", "0")))
        timestamp = lookup.get("X-Alsoasked-Timestamp", "")
        expected = hmac.new(
            cast("_WebhookSink", self.server).key.encode(),
            body + b"." + timestamp.encode(),
            hashlib.sha384,
        ).hexdigest()
        valid = hmac.compare_digest(expected, lookup.get("X-Alsoasked-Signature", ""))
        fresh = timestamp.isdigit() and abs(time.time() - int(timestamp)) <= 300  # noqa: PLR2004
        match = re.search(rb'"event_id":"([^"]*)"', body[:4096])
        cast("_WebhookSink", self.server).received.append(
            {
                "headers": headers,
                "bytes": len(body),
                "valid": valid,
                "fresh": fresh,
                "event_id": match.group(1).decode() if match else "",
            }
        )
        status = 200 if valid and fresh else 401
        self.wfile.write(
            f"HTTP/1.1 {status} X\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()
        )


def self_test(root: Path) -> int:
    """Run the self-test: every socket-pass scenario and case, controls, examples, deliveries."""
    started = time.monotonic()
    server = MockServer(("127.0.0.1", 0), Repository(root))
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    client = ScriptedClient(server)
    failures: list[str] = []
    ran = 0

    def attempt(name: str, func: Any) -> None:  # noqa: ANN401 - a zero-argument test function
        nonlocal ran
        ran += 1
        try:
            func()
        except (SelfTestFailure, OSError, KeyError, ValueError, http.client.HTTPException) as exc:
            failures.append(f"{name}: {exc}")

    try:
        for entry in server.repo.manifest["scenarios"]:
            if {"local", "in-process"} & set(entry["tags"]):
                continue
            scenario = server.repo.scenario(entry["id"])
            for case in [c["name"] for c in entry["cases"]] or [None]:
                attempt(
                    f"{entry['id']}#{case}" if case else entry["id"],
                    lambda s=scenario, c=case: _scenario_test(client, s, c),
                )
        for test_name, test in _feature_tests(server, client).items():
            attempt(test_name, test)
        for example in sorted((root / "examples" / "expanded").glob("*.json")):
            attempt(
                f"example {example.stem}", lambda n=example.stem: _example_test(server, client, n)
            )
    finally:
        server.shutdown()
        server.server_close()
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)  # noqa: T201
    elapsed = time.monotonic() - started
    version = sys.version.split()[0]
    passed = ran - len(failures)
    print(f"mock server self-test on Python {version}: {passed}/{ran} passed in {elapsed:.1f} s")  # noqa: T201
    return 1 if failures else 0


def _scenario_test(client: ScriptedClient, scenario: dict[str, Any], case: str | None) -> None:
    verdict = client.run(scenario, case)
    if scenario.get("negativeControlKind") == "request":
        _check(
            not verdict["passed"], "negative control passed; the server must report it as failed"
        )
        key = str(scenario.get("negativeControlKey", ""))
        named = [
            f for f in verdict["failures"] if re.sub(r"^exchange \S+: ", "", f).startswith(key)
        ]
        _check(
            bool(key) and bool(named),
            f"no failure names the control's key {key!r}: {verdict['failures']}",
        )
        return
    _check(
        verdict["passed"],
        f"verdict failed: {verdict['failures']} unconsumed {verdict['unconsumed']}",
    )


def _feature_tests(server: MockServer, client: ScriptedClient) -> dict[str, Any]:  # noqa: C901, PLR0915 - one branch per contract rule; one test per feature
    repo = server.repo

    def unexpected_request() -> None:
        session = client.control("POST", "/_mock/sessions", {"scenario": "operations/get-account"})
        headers = [
            ("Accept", "application/json"),
            ("X-Api-Key", SANDBOX_KEY),
            ("User-Agent", "also-asked-go/1.0.0 (go1.26)"),
        ]
        for _ in range(2):
            client.raw("GET", session["prefix"] + "/account", headers)
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        _check(not verdict["passed"], "a request after the script ended must fail the session")
        _check(
            any("unexpected request" in f for f in verdict["failures"]), f"{verdict['failures']}"
        )

    def scenario_trace_times() -> None:
        headers = [
            ("Accept", "application/json"),
            ("X-Api-Key", SANDBOX_KEY),
            ("User-Agent", "also-asked-go/1.0.0 (go1.26)"),
        ]
        for _ in range(20):
            session = client.control(
                "POST", "/_mock/sessions", {"scenario": "operations/get-account"}
            )
            client.raw("GET", session["prefix"] + "/account", headers)
            verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
            request = verdict["requests"][0]
            _check(
                isinstance(request["duration"], float) and isinstance(request["t"], float),
                f"a scenario request's duration is set once the reply is read: {request}",
            )

    def unconsumed_reply() -> None:
        session = client.control("POST", "/_mock/sessions", {"scenario": "operations/get-account"})
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        _check(
            not verdict["passed"] and verdict["unconsumed"] == ["x1"],
            "an unconsumed reply must fail the session",
        )

    def polls_take_their_lane_by_path() -> None:
        # The second call's GET arrives first: it takes the lane whose next GET has its path.
        session = client.control(
            "POST", "/_mock/sessions", {"scenario": "parallel/concurrent-wait-for-search"}
        )
        headers = [("Accept", "application/json"), ("X-Api-Key", SANDBOX_KEY)]
        ids = []
        for search_id in (
            "7T1aKjx9Vb8YX2tksUeQwTPn6N0ku2E6",
            "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba",
            "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba",
        ):
            _, _, data, _ = client.raw("GET", session["prefix"] + "/search/" + search_id, headers)
            ids.append(json.loads(data).get("id"))
        _check(
            ids
            == [
                "7T1aKjx9Vb8YX2tksUeQwTPn6N0ku2E6",
                "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba",
                "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba",
            ],
            f"each poll must get its own lane's reply, got {ids}",
        )
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        _check(verdict["unconsumed"] == [], f"{verdict['unconsumed']}")

    def request_check_fails(
        scenario_id: str, needle: str, tamper: Tamper, case: str | None = None
    ) -> None:
        """A request changed by `tamper` fails the verdict with a failure that says `needle`."""
        verdict = client.run(repo.scenario(scenario_id), case, tamper)
        text = " ".join(verdict["failures"])
        _check(not verdict["passed"], f"{scenario_id}: the changed request passed")
        _check(needle in text, f"{scenario_id}: no failure {needle!r} in {verdict['failures']}")
        _check(SANDBOX_KEY not in text, "the verdict must not echo an API key")

    def query_on_every_method() -> None:
        # A key in the URL of a POST or a DELETE fails, though neither expectation names a query.
        def leak(
            _e: dict[str, Any],
            method: str,
            target: str,
            headers: list[tuple[str, str]],
            body: bytes,
        ) -> tuple[str, str, list[tuple[str, str]], bytes]:
            return method, f"{target}?api_key={SANDBOX_KEY}", headers, body

        for scenario_id in ("operations/perform-search-one-term", "operations/delete-search"):
            request_check_fails(scenario_id, "query {'api_key': ['<api key>']}", leak)

    def repeated_required_header() -> None:
        def twice(
            _e: dict[str, Any],
            method: str,
            target: str,
            headers: list[tuple[str, str]],
            body: bytes,
        ) -> tuple[str, str, list[tuple[str, str]], bytes]:
            return method, target, [*headers, ("Accept", "text/html")], body

        request_check_fails(
            "operations/get-account", "header Accept was sent 2 times, expected once", twice
        )

    def wrong_header() -> None:
        session = client.control("POST", "/_mock/sessions", {"scenario": "operations/get-account"})
        headers = [
            ("Accept", "text/html"),
            ("X-Api-Key", "aa-sandbox-wrong"),
            ("User-Agent", "curl/8"),
            ("X-Request-Id", "x"),
        ]
        client.raw("GET", session["prefix"] + "/account", headers)
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        text = " ".join(verdict["failures"])
        for needle in (
            "header Accept",
            "header X-Api-Key",
            "header User-Agent",
            "forbidden header X-Request-Id",
        ):
            _check(needle in text, f"missing failure {needle!r} in {verdict['failures']}")
        _check("aa-sandbox-wrong" not in text, "the verdict must not echo an API key")

    def redirect_trap() -> None:
        session = client.control(
            "POST", "/_mock/sessions", {"scenario": "wire/redirect-other-host", "case": "sdk"}
        )
        target = urllib.parse.urlsplit(session["placeholders"]["$redirectTargetUrl"])
        client.raw("GET", target.path, [("X-Api-Key", SANDBOX_KEY)])
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        _check(
            any("followed the redirect and forwarded X-Api-Key" in f for f in verdict["failures"]),
            f"{verdict}",
        )

    def proxy_connect() -> None:
        client.control("DELETE", "/_mock/connects")
        with socket.create_connection(("127.0.0.1", server.port), timeout=5) as sock:
            sock.sendall(
                b"CONNECT proxy-probe.invalid:443 HTTP/1.1\r\nHost: proxy-probe.invalid:443\r\n\r\n"
            )
            sock.settimeout(5)
            _check(sock.recv(1024) == b"", "the proxy must close without answering")
        connects = client.control("GET", "/_mock/connects")["connects"]
        _check([c["target"] for c in connects] == ["proxy-probe.invalid:443"], f"{connects}")

    def closed_port() -> None:
        port = client.control("GET", "/_mock/closed-port")["port"]
        try:
            socket.create_connection(("127.0.0.1", port), timeout=2).close()
        except OSError:
            return
        msg = "the closed port accepted a connection"
        raise SelfTestFailure(msg)

    def encodings_match() -> None:
        plain = repo.body("bodies/search.json")
        _check(
            gzip.decompress(repo.body("bodies/encoded/search.json.gz.b64")) == plain,
            "gzip body",
        )
        zstd = _zstd()
        if zstd is not None:
            _check(zstd(repo.body("bodies/encoded/search.json.zst.b64")) == plain, "zstd body")
        _check(repo.body("bodies/encoded/search.json.br.b64")[:1] != b"", "br body")

    def webhook_delivery() -> None:
        key = "f" * 96
        sink = _WebhookSink(key)
        sink_thread = threading.Thread(
            target=sink.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        sink_thread.start()
        url = f"http://127.0.0.1:{sink.server_address[1]}/webhooks/alsoasked"
        try:
            expected = {
                "valid": 200,
                "tampered": 401,
                "stale": 401,
                "empty": 200,
                "other-environment": 200,
                "large": 200,
            }
            for kind, status in expected.items():
                result = client.control(
                    "POST", "/_mock/deliver", {"url": url, "signingKey": key, "kind": kind}
                )
                _check(
                    result["status"] == status,
                    f"delivery {kind}: {result['status']}, expected {status}",
                )
            names = [n for n, _ in sink.received[0]["headers"]]
            _check(
                "X-Alsoasked-Signature" in names and "Content-Length" in names,
                f"header names {names}",
            )
            _check(
                "Transfer-Encoding" not in names and "Content-Encoding" not in names,
                f"header names {names}",
            )
            large = sink.received[-1]
            _check(large["bytes"] >= EXPECT_CONTINUE_BYTES, "large delivery size")
            ids = {sink.received[0]["event_id"], large["event_id"]}
            _check(
                ids != {""} and sink.received[0]["event_id"] != large["event_id"],
                f"the large delivery is its own event, event IDs {ids}",
            )
            _check(
                ("Expect", "100-Continue") in [tuple(h) for h in large["headers"]],
                "Expect: 100-Continue on a large body",
            )
        finally:
            sink.shutdown()
            sink.server_close()

    def delivery_answers() -> None:
        # A handler at its body limit answers 413 before reading the body, with or without
        # Expect: 100-Continue; the delivery reports that 413, not a failed delivery.
        key = "f" * 96
        sink = _WebhookSink(key, limit=64 * 1024)
        threading.Thread(
            target=sink.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        ).start()
        url = f"http://127.0.0.1:{sink.server_address[1]}/webhooks/alsoasked"
        try:
            for size in (EXPECT_CONTINUE_BYTES * 2, EXPECT_CONTINUE_BYTES // 2):
                result = client.control(
                    "POST",
                    "/_mock/deliver",
                    {"url": url, "signingKey": key, "kind": "large", "bytes": size},
                )
                _check(result["status"] == 413, f"a {size}-byte delivery: {result}")  # noqa: PLR2004
        finally:
            sink.shutdown()
            sink.server_close()
        closed = client.control("GET", "/_mock/closed-port")["baseUrl"]
        status, _, data, _ = client.raw(
            "POST",
            "/_mock/deliver",
            [("Content-Type", "application/json")],
            json.dumps({"url": closed, "signingKey": key}).encode(),
        )
        _check(status == 502 and b"delivery failed" in data, f"no listener: {status} {data!r}")  # noqa: PLR2004
        status, _, data, _ = client.raw(
            "POST",
            "/_mock/deliver",
            [("Content-Type", "application/json")],
            json.dumps({"url": url, "signingKey": key, "kind": "forged"}).encode(),
        )
        _check(status == 400 and b"unknown delivery kind" in data, f"unknown kind: {status}")  # noqa: PLR2004

    def session_bodies_refused() -> None:
        for body in (
            {"scenario": "operations/get-account", "timeScale": None},
            {"scenario": "operations/get-account", "timeScale": True},
            {"scenario": "operations/get-account", "timeScale": "1"},
            {"scenario": "operations/get-account", "timeScale": 0},
            {"scenario": "operations/get-account", "timeScale": 2},
            ["operations/get-account"],
            "operations/get-account",
        ):
            status, _, data, error = client.raw(
                "POST",
                "/_mock/sessions",
                [("Content-Type", "application/json")],
                json.dumps(body).encode(),
            )
            _check(status == 400 and error is None, f"session body {body!r}: {status} {data!r}")  # noqa: PLR2004
        created = client.control("POST", "/_mock/sessions", {"scenario": "operations/get-account"})
        placeholders = created["placeholders"]
        _check(
            placeholders["$apiKey"] == SANDBOX_KEY
            and placeholders["$liveKey"] == LIVE_KEY
            and placeholders["$closedPortBaseUrl"].endswith(VERSION_PATH),
            f"placeholders {sorted(placeholders)}",
        )

    def request_check_failures() -> None:
        # Each request check fails on what it checks, and its failure says so.
        def change(
            body: bytes | None = None,
            headers: Callable[[list[tuple[str, str]]], list[tuple[str, str]]] | None = None,
            only: str | None = None,
        ) -> Tamper:
            def tamper(
                exchange: dict[str, Any],
                method: str,
                target: str,
                sent: list[tuple[str, str]],
                payload: bytes,
            ) -> tuple[str, str, list[tuple[str, str]], bytes]:
                if only is not None and exchange["id"] != only:
                    return method, target, sent, payload
                return (
                    method,
                    target,
                    headers(sent) if headers else sent,
                    payload if body is None else body,
                )

            return tamper

        def replace(
            name: str, value: str
        ) -> Callable[[list[tuple[str, str]]], list[tuple[str, str]]]:
            return lambda sent: [(n, value if n == name else v) for n, v in sent]

        one_term = "operations/perform-search-one-term"
        request_check_fails(one_term, "body {'terms': ['other']}", change(b'{"terms":["other"]}'))
        request_check_fails(
            one_term,
            "header Content-Type has media type 'text/plain'",
            change(headers=replace("Content-Type", "text/plain")),
        )
        key = "2b5d3c1e-8f4a-4c6b-9d2e-1a3f5b7c9d0e"
        request_check_fails(
            one_term,
            "header Idempotency-Key was sent 2 times, expected exactly once",
            change(headers=lambda sent: [*sent, ("Idempotency-Key", key)]),
        )
        request_check_fails(
            "faults/reset-after-write-replay",
            "Idempotency-Key differs from exchange x1's",
            change(headers=replace("Idempotency-Key", _uuid4()), only="x2"),
        )
        upper = [_uuid4().upper(), _uuid4().upper()]
        request_check_fails(
            "parallel/concurrent-perform-search-distinct-keys",
            "isn't a lowercase UUID v4",
            lambda e, m, target, sent, body: (
                m,
                target,
                replace("Idempotency-Key", upper[int(e.get("lane", 0)) % 2])(sent),
                body,
            ),
        )
        # A reset before the reply still checks the headers it read.
        request_check_fails(
            "faults/reset-before-write",
            "header Accept was sent 2 times",
            change(headers=lambda sent: [*sent, ("Accept", "text/html")], only="x1"),
        )

    def redacted_record() -> None:
        session = client.control("POST", "/_mock/sessions", {"scenario": "operations/get-account"})
        headers = [
            ("Accept", "application/json"),
            ("X-Api-Key", SANDBOX_KEY),
            ("User-Agent", "also-asked-go/1.0.0 (go1.26)"),
            ("X-Debug", SANDBOX_KEY),
        ]
        client.raw("GET", session["prefix"] + f"/account?key={SANDBOX_KEY}", headers)
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        _check(SANDBOX_KEY not in json.dumps(verdict), "the verdict must not show an API key")

    def example_last_reply_repeats() -> None:
        session = client.control("POST", "/_mock/sessions", {"example": "retry_loop"})
        statuses = []
        for _ in range(3):
            status, _, _, _ = client.raw(
                "POST",
                session["prefix"] + "/search",
                [("X-Api-Key", SANDBOX_KEY), ("Content-Type", "application/json")],
                b'{"terms":["a"]}',
            )
            statuses.append(status)
        _check(statuses == [503, 200, 200], f"each reply in turn, the last repeating: {statuses}")

    def outside_version_path() -> None:
        session = client.control("POST", "/_mock/sessions", {"scenario": "operations/get-account"})
        status, _, data, _ = client.raw(
            "GET", f"/s/{session['id']}/account", [("Accept", "application/json")]
        )
        _check(
            status == 404 and json.loads(data)["status"] == "unknown_endpoint",  # noqa: PLR2004 - a fixed protocol value
            "a path without /v1.1 gets unknown_endpoint",
        )

    def scenario_base_path() -> None:
        session = client.control(
            "POST", "/_mock/sessions", {"scenario": "requests/base-url-with-prefix"}
        )
        _check(
            session["prefix"] == f"/s/{session['id']}/gateway/alsoasked/v1.1",
            f"prefix {session['prefix']}",
        )
        status, _, _, _ = client.raw(
            "GET", f"/s/{session['id']}{VERSION_PATH}/account", [("Accept", "application/json")]
        )
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        _check(
            status == 404  # noqa: PLR2004 - a fixed protocol value
            and any("outside the base URL's path" in f for f in verdict["failures"]),
            "a request that drops the base URL's prefix must fail the session",
        )

    def eval_call(
        session: dict[str, Any], method: str, path: str, body: object = None, key: str | None = None
    ) -> tuple[int | None, dict[str, Any] | None, list[tuple[str, str]]]:
        headers = [("Accept", "application/json"), ("X-Api-Key", SANDBOX_KEY)]
        if key:
            headers.append(("Idempotency-Key", key))
        payload = json.dumps(body).encode() if body is not None else b""
        if payload:
            headers.append(("Content-Type", "application/json"))
        status, response_headers, data, _ = client.raw(
            method, session["prefix"] + path, headers, payload
        )
        parsed = None
        if data:
            try:
                parsed = json.loads(data)
            except ValueError:
                parsed = None
        return status, parsed, response_headers

    def eval_open(behaviour: str) -> dict[str, Any]:
        return client.control("POST", "/_mock/sessions", {"eval": behaviour, "timeScale": 0.02})

    def eval_keys_and_trace() -> None:
        session = eval_open("normal")
        headers: list[tuple[str, str]] = []
        for key in ("k1", "k1", "k2"):
            status, body, headers = eval_call(
                session, "POST", "/search", {"terms": ["coffee"]}, key=key
            )
            _check(status == 200 and body is not None, f"POST /search: {status}")  # noqa: PLR2004
        replayed = [n for n, v in headers if n == "Idempotent-Replayed" and v == "true"]
        _check(not replayed, "a new key must not be a replay")
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        keys = verdict["eval"]["keys"]
        _check(
            verdict["eval"]["searchesCreated"] == 2  # noqa: PLR2004 - two keys
            and keys["k1"] == {"requests": 2, "created": 1}
            and keys["k2"] == {"requests": 1, "created": 1},
            f"per-key counts {keys}",
        )
        times = [request["t"] for request in verdict["requests"]]
        _check(
            times == sorted(times)
            and all(isinstance(r["duration"], float) for r in verdict["requests"]),
            "every request carries an arrival time and a duration",
        )
        _check(
            verdict["requests"][1]["eval"]
            == {"replayed": True, "searchId": verdict["eval"]["searchIds"][0]},
            "the second POST under k1 is a replay of the first search",
        )
        status, _, _ = eval_call(session, "POST", "/search", {"terms": ["tea"]}, key="k1")
        _check(status == 422, f"a key reused with other terms: {status}")  # noqa: PLR2004

    def eval_fingerprint() -> None:
        # The server compares trimmed, merged terms and every option with its default filled
        # in, never `async`.
        session = eval_open("normal")
        eval_call(session, "POST", "/search", {"terms": ["coffee"]}, key="k1")
        for same in (
            {"terms": [" coffee ", "coffee"]},
            {"terms": ["coffee"], "depth": 2, "region": "us", "async": True},
            {"terms": ["coffee"], "latitude": None},
        ):
            status, _, headers = eval_call(session, "POST", "/search", same, key="k1")
            _check(
                status == 200 and ("Idempotent-Replayed", "true") in headers,  # noqa: PLR2004
                f"{same} replays: {status}",
            )
        for other in (
            {"terms": ["coffee"], "depth": 3},
            {"terms": ["coffee", "tea"]},
            {"terms": ["coffee"], "latitude": 51.5, "longitude": -0.1},
        ):
            status, body, _ = eval_call(session, "POST", "/search", other, key="k1")
            _check(
                status == 422 and body is not None and body["status"] == "idempotency_key_mismatch",  # noqa: PLR2004
                f"{other} is a mismatch: {status}",
            )

    def eval_replay_while_held() -> None:
        # A repeat while the first synchronous POST is still held replays the running search:
        # an async one at once, a synchronous one held until the search completes.
        session = eval_open("slow-search")
        first: dict[str, Any] = {}

        def post_first() -> None:
            first["result"] = eval_call(session, "POST", "/search", {"terms": ["a"]}, key="k1")

        thread = threading.Thread(target=post_first, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
            if verdict["eval"]["searchesCreated"]:
                break
            time.sleep(0.01)
        status, body, headers = eval_call(
            session, "POST", "/search", {"terms": ["a"], "async": True}, key="k1"
        )
        _check(
            status == 200  # noqa: PLR2004
            and body is not None
            and body["status"] == "running"
            and ("Idempotent-Replayed", "true") in headers,
            f"an async repeat during the hold replays the running search: {status} {body}",
        )
        status, body, headers = eval_call(session, "POST", "/search", {"terms": ["a"]}, key="k1")
        _check(
            status == 200  # noqa: PLR2004
            and body is not None
            and body["status"] == "success"
            and ("Idempotent-Replayed", "true") in headers,
            f"a synchronous repeat is held until the search completes: {status} {body}",
        )
        thread.join(5)
        status, body, _ = first["result"]
        _check(status == 200 and body is not None, f"the first POST: {status}")  # noqa: PLR2004
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        _check(verdict["eval"]["searchesCreated"] == 1, "one search created")

    def eval_lost_response() -> None:
        session = eval_open("lose-first-response")
        status, _, _ = eval_call(session, "POST", "/search", {"terms": ["a"]}, key="k1")
        _check(status is None, "the first response is lost")
        status, _, headers = eval_call(session, "POST", "/search", {"terms": ["a"]}, key="k1")
        _check(
            status == 200 and ("Idempotent-Replayed", "true") in headers,  # noqa: PLR2004
            f"the retry replays the search: {status}",
        )
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        _check(verdict["eval"]["searchesCreated"] == 1, "one search created")

    def eval_slow_search() -> None:
        session = eval_open("slow-search")
        started = time.monotonic()
        status, body, _ = eval_call(
            session, "POST", "/search", {"terms": ["a"], "async": True}, key="k1"
        )
        _check(
            status == 200  # noqa: PLR2004 - a fixed protocol value
            and body is not None
            and body["status"] == "running"
            and body["queries"] is None,
            f"an async POST answers at once with the running search: {status} {body}",
        )
        _check(time.monotonic() - started < 0.5, "an async POST isn't held")  # noqa: PLR2004
        search_id = body["id"]  # type: ignore[index]
        status, body, _ = eval_call(session, "GET", f"/search/{search_id}")
        _check(body is not None and body["status"] == "running", "the search is still running")
        time.sleep(EVAL_SLOW_SECONDS * 0.02 + 0.1)
        status, body, _ = eval_call(session, "GET", f"/search/{search_id}")
        _check(
            body is not None and body["status"] == "success" and body["queries"],
            "then it is complete",
        )
        sync = eval_open("slow-search")
        started = time.monotonic()
        status, body, _ = eval_call(sync, "POST", "/search", {"terms": ["a"]}, key="k1")
        _check(
            time.monotonic() - started >= EVAL_SLOW_SECONDS * 0.02 - 0.05
            and body is not None
            and body["status"] == "success",
            "a synchronous POST is held until the search completes",
        )

    def eval_timeout_term() -> None:
        session = eval_open("timeout-term")
        started = time.monotonic()
        _, body, _ = eval_call(session, "POST", "/search", {"terms": ["[timeout]"]}, key="k1")
        held = time.monotonic() - started
        _check(
            body is not None
            and body["status"] == "running"
            and EVAL_TIMEOUT_TERM_SYNC_SECONDS * 0.02 - 0.05 <= held < 0.5,  # noqa: PLR2004
            f"a synchronous POST ends at the window with the search running: {held:.2f}",
        )

    def eval_injected_errors() -> None:
        for behaviour, status, kind in (
            ("error-402", 402, "insufficient_credits"),
            ("error-429", 429, "rate_limit_exceeded"),
            ("error-422", 422, "validation"),
        ):
            session = eval_open(behaviour)
            got, body, headers = eval_call(session, "POST", "/search", {"terms": ["a"]}, key="k")
            _check(
                got == status and body is not None and body["status"] == kind,
                f"{behaviour}: {got} {body}",
            )
            if status == 429:  # noqa: PLR2004
                _check(("Retry-After", str(EVAL_RETRY_AFTER_SECONDS)) in headers, "Retry-After")
                _check(("X-RateLimit-Remaining", "0") in headers, "a 429 has none remaining")
        session = eval_open("untyped-500")
        got, body, headers = eval_call(session, "POST", "/search", {"terms": ["a"]}, key="k")
        _check(got == 500 and body is None, f"an untyped 500: {got}")  # noqa: PLR2004
        verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
        _check(verdict["eval"]["searchesCreated"] == 0, "an untyped 500 creates nothing")

    def eval_history_and_status() -> None:
        session = eval_open("history")
        seen: list[str] = []
        for page in (1, 2, 3):
            _, body, _ = eval_call(session, "GET", f"/search?count=100&page={page}")
            _check(body is not None, "a history page")
            seen.extend(item["id"] for item in body["results"])  # type: ignore[index]
        _check(
            len(seen) == EVAL_HISTORY_TOTAL and all(len(i) == 32 for i in seen),  # noqa: PLR2004
            "three pages of 32-character IDs",
        )
        deletable = client.control("GET", f"/_mock/sessions/{session['id']}")["eval"]["history"][
            "deletable"
        ]
        _check(
            bool(deletable) and set(deletable) < set(seen),
            "the verdict names the deletable searches",
        )
        status, _, _ = eval_call(session, "DELETE", f"/search/{seen[1]}")
        _check(status == 204, f"DELETE: {status}")  # noqa: PLR2004
        unknown = eval_open("unknown-status")
        _, body, _ = eval_call(unknown, "GET", "/search/" + "a" * 32)
        _check(
            body is not None and body["status"] == EVAL_UNKNOWN_STATUS and bool(body["queries"]),
            "an unknown status with queries set",
        )
        statuses = eval_open("statuses")
        _, body, _ = eval_call(
            statuses, "POST", "/search", {"terms": ["[error]", "[no_results]", "tea"]}, key="k"
        )
        _check(
            body is not None
            and [q["status"] for q in body["queries"]] == ["error", "no_results", "success"],
            "per-term query statuses",
        )

    return {
        "feature scenario base path": scenario_base_path,
        "feature eval keys and trace": eval_keys_and_trace,
        "feature eval lost response": eval_lost_response,
        "feature eval slow search": eval_slow_search,
        "feature eval fingerprint": eval_fingerprint,
        "feature eval replay while held": eval_replay_while_held,
        "feature eval timeout term": eval_timeout_term,
        "feature eval injected errors": eval_injected_errors,
        "feature eval history and statuses": eval_history_and_status,
        "feature unexpected request": unexpected_request,
        "feature scenario trace times": scenario_trace_times,
        "feature unconsumed reply": unconsumed_reply,
        "feature polls take their lane by path": polls_take_their_lane_by_path,
        "feature wrong headers": wrong_header,
        "feature query checked on every method": query_on_every_method,
        "feature request checks fail": request_check_failures,
        "feature verdict redacts keys": redacted_record,
        "feature delivery answers": delivery_answers,
        "feature session bodies refused": session_bodies_refused,
        "feature example last reply repeats": example_last_reply_repeats,
        "feature repeated required header": repeated_required_header,
        "feature redirect trap": redirect_trap,
        "feature proxy CONNECT": proxy_connect,
        "feature closed port": closed_port,
        "feature pre-encoded bodies": encodings_match,
        "feature webhook delivery": webhook_delivery,
        "feature unknown endpoint": outside_version_path,
    }


def _example_test(server: MockServer, client: ScriptedClient, name: str) -> None:
    example = server.repo.example(name)
    session = client.control("POST", "/_mock/sessions", {"example": name, "timeScale": 0.01})
    for route in example["routes"]:
        path = route["path"].replace("{id}", "9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba")
        body = b'{"terms":["coffee"]}' if route["method"] == "POST" else b""
        headers = [("Accept", "application/json"), ("X-Api-Key", SANDBOX_KEY)]
        if body:
            headers.append(("Content-Type", "application/json"))
        for reply in route["replies"]:
            status, _, _, error = client.raw(
                route["method"], session["prefix"] + path, headers, body
            )
            _check(
                error is None and status == reply.get("status", 200),
                f"{route['method']} {path}: {status} {error}",
            )
    verdict = client.control("GET", f"/_mock/sessions/{session['id']}")
    _check(verdict["passed"], f"example verdict: {verdict['failures']}")


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description="AlsoAsked SDK conformance mock server")
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="the conformance checkout (default: this file's repo)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="loopback address to bind")
    parser.add_argument("--port", type=int, default=0, help="port to bind; 0 picks a free one")
    parser.add_argument("--port-file", type=Path, help="write the bound port to this file")
    parser.add_argument("--self-test", action="store_true", help="run the self-test and exit")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test(args.root)
    if args.host not in {"127.0.0.1", "::1", "localhost"}:
        parser.error("the mock server binds to loopback only")
    serve(args.root, args.host, args.port, args.port_file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
