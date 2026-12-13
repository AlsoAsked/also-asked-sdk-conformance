"""Expand the authored scenario and example sources into the files runners and the mock server read.

A source differs from its expanded file in three ways (CONTRACT.md, "Scenario sources"):

- A body may be `{"fixture": name, "patch": [...]}`: a named fixture from scenarios/fixtures.json,
  which is a spec example (a JSON pointer into spec/openapi.json) or another fixture, then RFC 6902
  `add`, `replace` and `remove` operations.
- A reply carries only the headers it sets itself. Expansion fills, in order, Content-Type for a
  JSON body, each header the spec declares for the operation and status that has a default value,
  and CF-Ray; `omitHeaders` leaves named defaults out (and may name Date, which the mock server and
  in-process runners otherwise add to every reply), and a reply header given in the source
  replaces a default of the same name or is added after them; a name given again is added as a
  repeated header. X-RateLimit-Reset is the server's
  time at the exchange plus the window, as the spec defines it: the clock start, the server
  offset and the exchange's window start (an exchange without a window takes the previous
  exchange's time). A declared header without a default must be given or omitted, except
  Idempotent-Replayed, which only a replay sends. A status the spec doesn't declare needs
  `outsideSpec` with the reason; `defaultHeaders: false` sends the source headers exactly.
- A request gets the default header expectations of its method, merged with the source's
  `headers` (a null value removes a required header); `defaultHeaders: false` turns them off. A
  request without `query` expects no query string, on every method, and a GET or DELETE without
  `body` expects none. A scenario without `client` or `clock` gets the
  sandbox client on the mock base URL and the default clock.

Standard library only. The expanded files are generated: never edit them.
"""

from __future__ import annotations

import copy
import re
from datetime import datetime
from typing import TYPE_CHECKING, Any

from tools.common import ROOT, CheckError, load_json, write_json

if TYPE_CHECKING:
    from pathlib import Path

SPEC_PATH = ROOT / "spec" / "openapi.json"
FIXTURES_PATH = ROOT / "scenarios" / "fixtures.json"
SCENARIO_SOURCES = ROOT / "scenarios" / "src"
SCENARIO_EXPANDED = ROOT / "scenarios" / "expanded"
EXAMPLE_SOURCES = ROOT / "examples" / "src"
EXAMPLE_EXPANDED = ROOT / "examples" / "expanded"
DEFAULT_CLOCK_START = "2026-12-01T12:00:00Z"
DEFAULT_CREDITS = "995"
RATE_LIMIT = 200
RATE_LIMIT_WINDOW = 300
# Declared headers that have no default and are absent unless the source gives them.
ABSENT_UNLESS_GIVEN = {"idempotent-replayed"}
USER_AGENT = {
    "pattern": (
        r"^also-asked-(php|typescript|dotnet|python|rust|go)/[^ ]+ \([^ /()]+/[^ ()]+\)( .+)?$"
    )
}
REQUEST_HEADERS: dict[str, dict[str, Any]] = {
    "GET": {
        "required": {
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
            "X-Api-Key": "$apiKey",
        },
        "forbidden": ["Content-Encoding", "X-Request-Id", "Idempotency-Key", "Content-Type"],
    },
    "POST": {
        "required": {
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
            "X-Api-Key": "$apiKey",
            "Content-Type": {"mediaType": "application/json"},
        },
        "forbidden": ["Content-Encoding", "X-Request-Id"],
    },
}
REQUEST_HEADERS["DELETE"] = REQUEST_HEADERS["GET"]
DEFAULT_CLIENT = {
    "apiKey": "$sandboxKey",
    "options": {"environment": "sandbox", "baseUrl": "$mockBaseUrl"},
}
DEFAULT_CLOCK = {"start": DEFAULT_CLOCK_START, "serverOffset": 0}
# Top-level keys in the order expanded scenarios list them.
SCENARIO_KEYS = (
    "schemaVersion",
    "id",
    "title",
    "description",
    "contract",
    "tags",
    "onlyFor",
    "requires",
    "negativeControl",
    "negativeControlKind",
    "negativeControlKey",
    "negativeControlProblem",
    "provenance",
    "client",
    "clock",
    "random",
    "keys",
    "steps",
    "exchanges",
    "expect",
    "cases",
)


class ExpandError(CheckError):
    """A source can't be expanded; the message names the file and the rule."""


def request_id(n: int) -> str:
    """Return the X-Request-Id default of the n-th exchange (1-based)."""
    return f"req_{n:032x}"


def ray_id(n: int) -> str:
    """Return the CF-Ray default of the n-th exchange (1-based)."""
    return f"8f{n:014x}-LHR"


def epoch(timestamp: str) -> int:
    """Return the epoch seconds of an RFC 3339 timestamp."""
    return int(datetime.fromisoformat(timestamp).timestamp())


def _escape(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _unescape(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def _tokens(pointer: str) -> list[str]:
    pointer = pointer.removeprefix("#")
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        msg = f"JSON pointer {pointer!r} doesn't start with /"
        raise ExpandError(msg)
    return [_unescape(token) for token in pointer[1:].split("/")]


def pointer_get(document: object, pointer: str) -> Any:  # noqa: ANN401 - JSON values have no fixed type
    """Return the value a JSON pointer (RFC 6901, optionally after `#`) names."""
    node: Any = document
    for token in _tokens(pointer):
        if (
            isinstance(node, list)
            and re.fullmatch(r"0|[1-9][0-9]*", token)
            and int(token) < len(node)
        ):
            node = node[int(token)]
        elif isinstance(node, dict) and token in node:
            node = node[token]
        else:
            msg = f"JSON pointer {pointer!r} doesn't resolve at {token!r}"
            raise ExpandError(msg)
    return node


def _patch_list(parent: list[Any], last: str, operation: dict[str, Any]) -> None:
    op, path = operation["op"], operation["path"]
    if op == "add" and last == "-":
        parent.append(copy.deepcopy(operation["value"]))
        return
    limit = len(parent) if op == "add" else len(parent) - 1
    if not re.fullmatch(r"0|[1-9][0-9]*", last) or int(last) > limit:
        msg = f"patch path {path} has no index {last}"
        raise ExpandError(msg)
    index = int(last)
    if op == "add":
        parent.insert(index, copy.deepcopy(operation["value"]))
    elif op == "replace":
        parent[index] = copy.deepcopy(operation["value"])
    else:
        del parent[index]


def _patch_object(parent: dict[str, Any], last: str, operation: dict[str, Any]) -> None:
    op, path = operation["op"], operation["path"]
    if op != "add" and last not in parent:
        msg = f"patch path {path} doesn't exist ({op} needs it)"
        raise ExpandError(msg)
    if op == "remove":
        del parent[last]
    else:
        parent[last] = copy.deepcopy(operation["value"])


def apply_patch(value: object, operations: list[dict[str, Any]]) -> Any:  # noqa: ANN401
    """Apply RFC 6902 add, replace and remove operations to a copy of `value`."""
    result = copy.deepcopy(value)
    for operation in operations:
        op, path = operation.get("op"), operation.get("path")
        if op not in {"add", "replace", "remove"} or not isinstance(path, str):
            msg = f"unsupported patch operation {operation}"
            raise ExpandError(msg)
        tokens = _tokens(path)
        if not tokens:
            result = copy.deepcopy(operation["value"])
            continue
        parent = pointer_get(result, "".join("/" + _escape(token) for token in tokens[:-1]))
        if isinstance(parent, list):
            _patch_list(parent, tokens[-1], operation)
        elif isinstance(parent, dict):
            _patch_object(parent, tokens[-1], operation)
        else:
            msg = f"patch path {path} has no object or array parent"
            raise ExpandError(msg)
    return result


class Fixtures:
    """The named fixtures of scenarios/fixtures.json, resolved against the pinned spec."""

    def __init__(self, spec: dict[str, Any], document: dict[str, Any]) -> None:
        """Index the fixtures; they resolve lazily."""
        self.spec = spec
        self.entries: dict[str, dict[str, Any]] = document["fixtures"]
        self.cache: dict[str, Any] = {}
        self.resolving: list[str] = []

    def get(self, name: str) -> Any:  # noqa: ANN401
        """Return a copy of the named fixture's value."""
        if name not in self.cache:
            if name not in self.entries:
                msg = f"no fixture {name} in scenarios/fixtures.json"
                raise ExpandError(msg)
            if name in self.resolving:
                msg = f"fixture {name} refers to itself through {' -> '.join(self.resolving)}"
                raise ExpandError(msg)
            self.resolving.append(name)
            entry = self.entries[name]
            base = (
                pointer_get(self.spec, entry["spec"])
                if "spec" in entry
                else self.get(entry["fixture"])
            )
            self.cache[name] = apply_patch(base, entry.get("patch", []))
            self.resolving.pop()
        return copy.deepcopy(self.cache[name])

    def body(self, reference: dict[str, Any]) -> Any:  # noqa: ANN401
        """Return the value a `{fixture, patch}` reference names."""
        return apply_patch(self.get(reference["fixture"]), reference.get("patch", []))


def _template_pattern(template: str) -> re.Pattern[str]:
    return re.compile(re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(template)) + "$")


def spec_operation(
    spec: dict[str, Any], method: str, path: str
) -> tuple[str, dict[str, Any]] | None:
    """Return the spec path template and operation a request's method and path match."""
    literal = spec["paths"].get(path, {}).get(method.lower())
    if literal is not None:
        return path, literal
    for template, item in spec["paths"].items():
        if "{" in template and _template_pattern(template).match(path):
            operation = item.get(method.lower())
            if operation is not None:
                return template, operation
    return None


def spec_response(
    spec: dict[str, Any], method: str, path: str, status: int
) -> dict[str, Any] | None:
    """Return the spec response (with `$ref` resolved) for a method, path and status."""
    found = spec_operation(spec, method, path)
    if found is None:
        return None
    response = found[1]["responses"].get(str(status))
    if response is None:
        return None
    if "$ref" in response:
        resolved: dict[str, Any] = pointer_get(spec, response["$ref"])
        return resolved
    return response  # type: ignore[no-any-return]


def _default_value(name: str, n: int, status: int, server_now: int, balance: str) -> str | None:
    lower = name.lower()
    values = {
        "x-request-id": request_id(n),
        "x-alsoasked-credits": balance,
        "x-ratelimit-limit": str(RATE_LIMIT),
        "x-ratelimit-remaining": "0" if status == 429 else str(RATE_LIMIT - 1),  # noqa: PLR2004
        "x-ratelimit-reset": str(server_now + RATE_LIMIT_WINDOW),
    }
    return values.get(lower)


def _is_json_body(reply: dict[str, Any]) -> bool:
    body = reply.get("body")
    if "encoding" in reply:
        return True
    if not isinstance(body, dict):
        return False
    return (
        "json" in body
        or "fixture" in body
        or ("generated" in body and body["generated"]["kind"] == "search")
        or str(body.get("file", "")).endswith(".json")
    )


class Expander:
    """Expands one source document's exchanges, keeping the rules in one place."""

    def __init__(self, spec: dict[str, Any], fixtures: Fixtures) -> None:
        """Hold the spec and fixtures every source shares."""
        self.spec = spec
        self.fixtures = fixtures

    def credits(self, reply: dict[str, Any], method: str, path: str) -> str:
        """Return the credits header default: the account's own credits on GET /account.

        The spec defines both as the same number (plan plus pay-as-you-go credits on live, the
        sandbox credits on the sandbox), so one response can't disagree.
        """
        found = spec_operation(self.spec, method, path)
        body = reply.get("body")
        if found and found[1].get("operationId") == "getAccount" and isinstance(body, dict):
            value = body.get("json", {})
            if isinstance(value, dict) and isinstance(value.get("credits"), int):
                return str(value["credits"])
        return DEFAULT_CREDITS

    def body(self, body: object) -> object:
        """Resolve a fixture reference; any other body is copied."""
        if isinstance(body, dict) and "fixture" in body:
            return {"json": self.fixtures.body(body)}
        return copy.deepcopy(body)

    def reply(  # noqa: C901, PLR0912 - one branch per header rule
        self,
        reply: dict[str, Any],
        *,
        method: str,
        path: str,
        n: int,
        server_now: int,
        where: str,
    ) -> dict[str, Any]:
        """Expand one reply: resolve its body and fill its default headers."""
        out = {key: copy.deepcopy(value) for key, value in reply.items() if key != "headers"}
        if "body" in reply:
            out["body"] = self.body(reply["body"])
        if "status" not in reply:
            if "headers" in reply or "omitHeaders" in reply:
                msg = f"{where}: a reply without a status has no headers"
                raise ExpandError(msg)
            return out
        given = [list(pair) for pair in reply.get("headers", [])]
        if reply.get("defaultHeaders") is False:
            out["headers"] = given
            return out
        status = reply["status"]
        response = spec_response(self.spec, method, path, status)
        if response is None and "outsideSpec" not in reply:
            msg = (
                f"{where}: {method} {path} {status} isn't in the spec; "
                "give the reply an outsideSpec reason"
            )
            raise ExpandError(msg)
        omit = {name.lower() for name in reply.get("omitHeaders", [])}
        given_names = {name.lower() for name, _ in given}
        headers: list[list[str]] = []
        # Date isn't in the expanded headers: the mock server and in-process runners add it unless
        # the reply omits it (CONTRACT.md, "Runners").
        defaultable: set[str] = {"cf-ray", "date"}
        if _is_json_body(reply):
            defaultable.add("content-type")
            if "content-type" not in omit:
                headers.append(["Content-Type", "application/json"])
        for name in (response or {}).get("headers", {}):
            lower = name.lower()
            value = _default_value(name, n, status, server_now, self.credits(out, method, path))
            if lower not in ABSENT_UNLESS_GIVEN:
                defaultable.add(lower)
            if lower in omit or (value is None and lower in given_names):
                continue
            if value is None:
                if lower not in ABSENT_UNLESS_GIVEN:
                    msg = (
                        f"{where}: the spec declares {name} on {method} {path} {status} and it "
                        "has no default; set it in headers or list it in omitHeaders"
                    )
                    raise ExpandError(msg)
                continue
            headers.append([name, value])
        if "cf-ray" not in omit:
            headers.append(["CF-Ray", ray_id(n)])
        for name in sorted(omit - defaultable):
            msg = f"{where}: omitHeaders names {name}, which this reply wouldn't get by default"
            raise ExpandError(msg)
        replaced: set[str] = set()
        for name, value in given:
            # A given header replaces its default; a name given again is a repeated header.
            existing = next((pair for pair in headers if pair[0].lower() == name.lower()), None)
            if existing is not None and name.lower() not in replaced:
                existing[0], existing[1] = name, value
            else:
                headers.append([name, value])
            replaced.add(name.lower())
        out["headers"] = headers
        return out

    @staticmethod
    def request(request: dict[str, Any]) -> dict[str, Any]:
        """Expand one request's header expectations from its method's defaults.

        A request without `query` expects none, on every method, so a key or an input sent in the
        URL fails the run.
        """
        out = copy.deepcopy(request)
        if "query" not in out:
            ordered: dict[str, Any] = {}
            for name, value in out.items():
                ordered[name] = value
                if name == "path":
                    ordered["query"] = {}
            out = ordered
        if request["method"] in {"GET", "DELETE"} and "body" not in out:
            out["body"] = None
        if request.get("defaultHeaders") is False:
            return out
        source = request.get("headers", {})
        defaults = copy.deepcopy(
            REQUEST_HEADERS.get(request["method"], {"required": {}, "forbidden": []})
        )
        required: dict[str, Any] = defaults["required"]
        for name, value in source.get("required", {}).items():
            match = next((key for key in required if key.lower() == name.lower()), name)
            required.pop(match, None)
            if value is not None:
                required[name] = value
        names = {name.lower() for name in required}
        forbidden = [name for name in defaults["forbidden"] if name.lower() not in names]
        forbidden += [name for name in source.get("forbidden", []) if name not in forbidden]
        headers: dict[str, Any] = {"required": required, "forbidden": forbidden}
        exactly_once = list(source.get("exactlyOnce", []))
        if request["method"] == "POST" and "idempotency-key" in names:
            exactly_once = ["Idempotency-Key", *(n for n in exactly_once if n != "Idempotency-Key")]
        if exactly_once:
            headers["exactlyOnce"] = exactly_once
        out["headers"] = headers
        return out

    def exchanges(
        self, exchanges: list[dict[str, Any]], *, server_start: int, where: str
    ) -> list[dict[str, Any]]:
        """Expand a list of exchanges; the n-th (1-based) gets the n-th default IDs."""
        out = []
        offset = 0.0
        for n, exchange in enumerate(exchanges, start=1):
            window = exchange["request"].get("window")
            if window is not None:
                offset = window[0]
            expanded = copy.deepcopy(exchange)
            expanded["request"] = self.request(exchange["request"])
            expanded["reply"] = self.reply(
                exchange["reply"],
                method=exchange["request"]["method"],
                path=exchange["request"]["path"],
                n=n,
                server_now=server_start + int(offset),
                where=f"{where} exchange {exchange['id']}",
            )
            out.append(expanded)
        return out

    def scenario(self, source: dict[str, Any], where: str) -> dict[str, Any]:
        """Expand a scenario source."""
        clock = source.get("clock", {})
        server_start = epoch(clock.get("start", DEFAULT_CLOCK_START)) + int(
            clock.get("serverOffset", 0)
        )
        group_depth = source["id"].count("/") + 1
        out: dict[str, Any] = {
            "$schema": "../" * group_depth + "schema/scenario.schema.json",
            "$comment": (
                "Generated by `python tools/scenarios.py expand` from "
                f"scenarios/src/{source['id']}.json. Do not edit."
            ),
        }
        source = {"client": DEFAULT_CLIENT, "clock": DEFAULT_CLOCK, **source}
        unknown = set(source) - set(SCENARIO_KEYS)
        if unknown:
            msg = f"{where}: unknown keys {sorted(unknown)}"
            raise ExpandError(msg)
        for key in SCENARIO_KEYS:
            if key not in source:
                continue
            value = source[key]
            if key == "exchanges":
                out[key] = self.exchanges(value, server_start=server_start, where=where)
            elif key == "cases":
                out[key] = {
                    name: {
                        **copy.deepcopy(case),
                        **(
                            {
                                "exchanges": self.exchanges(
                                    case["exchanges"],
                                    server_start=server_start,
                                    where=f"{where} case {name}",
                                )
                            }
                            if "exchanges" in case
                            else {}
                        ),
                    }
                    for name, case in value.items()
                }
            else:
                out[key] = copy.deepcopy(value)
        from tools import derive  # noqa: PLC0415 - derive imports the reference checks

        derive.fill(out)
        return out

    def example(self, source: dict[str, Any], where: str) -> dict[str, Any]:
        """Expand an example source: each route's replies, numbered across the example."""
        server_start = epoch(DEFAULT_CLOCK_START)
        out: dict[str, Any] = {
            "$schema": "../example.schema.json",
            "$comment": (
                "Generated by `python tools/scenarios.py expand` from "
                f"examples/src/{source['name']}.json. Do not edit."
            ),
        }
        n = 0
        for key, value in source.items():
            if key in {"$schema", "$comment"}:
                continue
            if key != "routes":
                out[key] = copy.deepcopy(value)
                continue
            routes = []
            for route in value:
                replies = []
                for reply in route["replies"]:
                    n += 1
                    replies.append(
                        self.reply(
                            reply,
                            method=route["method"],
                            path=route["path"],
                            n=n,
                            server_now=server_start,
                            where=f"{where} {route['method']} {route['path']} reply {n}",
                        )
                    )
                routes.append({**copy.deepcopy(route), "replies": replies})
            out[key] = routes
        return out


def expander() -> Expander:
    """Return an expander over the pinned spec and the fixture library."""
    spec = load_json(SPEC_PATH)
    return Expander(spec, Fixtures(spec, load_json(FIXTURES_PATH)))


def expand_all() -> dict[Path, Any]:
    """Return every expanded file, keyed by its path."""
    expand = expander()
    out: dict[Path, Any] = {}
    for path in sorted(SCENARIO_SOURCES.rglob("*.json")):
        relative = path.relative_to(SCENARIO_SOURCES)
        source = load_json(path)
        expected = relative.with_suffix("").as_posix()
        if source.get("id") != expected:
            msg = f"scenarios/src/{relative.as_posix()}: id must be {expected}, the file's path"
            raise ExpandError(msg)
        out[SCENARIO_EXPANDED / relative] = expand.scenario(source, f"scenarios/src/{relative}")
    for path in sorted(EXAMPLE_SOURCES.glob("*.json")):
        source = load_json(path)
        if source.get("name") != path.stem:
            msg = f"examples/src/{path.name}: name must be {path.stem}"
            raise ExpandError(msg)
        out[EXAMPLE_EXPANDED / path.name] = expand.example(source, f"examples/src/{path.name}")
    return out


def drift() -> list[str]:
    """Return a problem for each expanded file that differs from its source or has none."""
    expected = expand_all()
    problems = []
    on_disk = {
        *SCENARIO_EXPANDED.rglob("*.json"),
        *EXAMPLE_EXPANDED.glob("*.json"),
    }
    for path in sorted(on_disk - set(expected)):
        problems.append(f"{path.relative_to(ROOT).as_posix()} has no source; delete it")
    for path, value in expected.items():
        if not path.is_file() or load_json(path) != value:
            problems.append(
                f"{path.relative_to(ROOT).as_posix()} differs from its source; "
                "run `python tools/scenarios.py expand`"
            )
    return problems


def write_all() -> None:
    """Write every expanded file and delete expanded files whose source is gone."""
    expected = expand_all()
    for path in {*SCENARIO_EXPANDED.rglob("*.json"), *EXAMPLE_EXPANDED.glob("*.json")} - set(
        expected
    ):
        path.unlink()
    for path, value in expected.items():
        write_json(path, value)
