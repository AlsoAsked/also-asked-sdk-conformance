"""Check each expanded scenario's expectations against its own exchanges, independently of the mock.

The mock server's self-test plays a scenario's script back and so can't notice an expectation that
contradicts the script. These checks derive what an SDK following CONTRACT.md must report from the
scripted replies and compare it with the expectation:

- `meta` and error IDs: `requestId`, `rayId`, `credits` and `rateLimit` come from the headers of the
  step's last response; `requestIds`, `rayIds` and `attempts` from every attempt of the failing
  request; `retryAfter` from its Retry-After (seconds, or an HTTP date minus the server's time).
- `present` and `absent`: every error expectation lists each of `requestId`, `rayId`, `credits`,
  `rateLimit` and `retryAfter` in one of them, consistently with the class's fields in errors.json
  and the last response's headers.
- `retryBefore` of SearchOutcomeUnknownError is the first attempt plus idempotencyKeyRetention.
- Hand-authored error fields: `fieldErrors` from the typed validation body, `contentType` and
  `location` from the last response's headers, `bodyExcerptLength` from the response body and the
  default body excerpt bound, `searchId` from the call argument or POST reply, `page` from the
  failing iterateSearches request, and `argument` from the call arguments the contract makes
  locally invalid; `stringFormsOmit` and `secretsAbsent` are shape- and consistency-checked.
- A defaults dump expected at construction (`expect.construct.value.defaults`) equals
  contract/defaults.json: every option with a default, every limit and iterateSearchesCount.
- Windows follow the timing model of CONTRACT.md, "Retries, timeouts and deadlines": backoff
  `min(backoffCap, backoffBase * 2^(n-1)) * (0.5 + 0.5 r)`, a 429's Retry-After plus jitter `r`,
  a 409's `min(conflictIntervalCap, max(Retry-After, conflictMinimumWait) * 2^(k-1)) + r`, the
  poll gaps, and a timeout fault's time to headers; `r` is the next value of `random`, drawn once
  per jittered sleep in order, the last value repeating once the list runs out. Backoff's n counts
  the request's retries that `maxRetries` covers (no response, 5xx and 429); 409s count apart.
  A 5xx's Retry-After never sets the wait. Retry-After dates are IMF-fixdates only.

Standard library only.
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from tools import expand
from tools.common import (
    LANGUAGES,
    ROOT,
    duration_seconds,
    headers_delayed_out,
    is_idempotency_conflict,
    load_json,
    new_page,
    replayed,
    reply_headers,
)
from tools.messages import MessageCheck, Messages, reply_ray_id

if TYPE_CHECKING:
    from collections.abc import Callable

IMF_FIXDATE = re.compile(
    r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun), ([0-9]{2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
    r"([0-9]{4}) ([0-9]{2}):([0-9]{2}):([0-9]{2}) GMT"
)
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# Every Retry-After delay is clamped to 365 days before use (CONTRACT.md, "Rate limits").
MAX_RETRY_AFTER = 31536000
META_NAMES = ("requestId", "rayId", "credits", "rateLimit", "retryAfter")
MAX_SAFE_INTEGER = 2**53 - 1
MAX_RESET_AT = 253402300799
IDEMPOTENCY_KEY_MAX_LENGTH = 255


def _usable(value: str, maximum: int) -> bool:
    """Whether a numeric header is `^[0-9]+$` and at most `maximum` (CONTRACT.md, "Rate limits")."""
    return re.fullmatch(r"[0-9]+", value) is not None and int(value) <= maximum


META_CALLS = {
    "op.getAccount",
    "op.listSearches",
    "op.performSearch",
    "op.startSearch",
    "op.getSearch",
    "helper.waitForSearch",
}
RETRY_FAULTS = {
    "reset-before-write",
    "reset-after-write",
    "timeout",
    "truncated-body",
    "bad-encoding",
    "short-encoded-body",
}
CONNECTION_FAULTS = {"reset-before-write", "reset-after-write", "timeout"}
TERMINAL = {"success", "no_results", "error"}
POLLING_CALLS = {"op.performSearch", "helper.waitForSearch"}
EPSILON = 1e-6
HTTP_OK = 200
HTTP_REDIRECT = 300


def iso(epoch: float) -> str:
    """Format epoch seconds as RFC 3339 UTC with Z and no fraction."""
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _headers(reply: dict[str, Any]) -> dict[str, str]:
    return reply_headers(reply)


def _is_success(status: int | None) -> bool:
    return status is not None and HTTP_OK <= status < HTTP_REDIRECT


def headers_received(
    reply: dict[str, Any], *, timed_out: bool = False, limit: float | None = None
) -> bool:
    """Whether the SDK reads a reply's headers.

    Not for a connection fault (the reset and timeout faults), nor for delayed headers that
    outlast the attempt (`headers_delayed_out`). A truncated or badly encoded body still came
    with its headers.
    """
    return (
        "status" in reply
        and reply.get("fault") not in CONNECTION_FAULTS
        and not headers_delayed_out(reply, timed_out=timed_out, limit=limit)
    )


def _succeeded(reply: dict[str, Any]) -> bool:
    return _is_success(reply.get("status")) and reply.get("fault") not in RETRY_FAULTS


def _is_literal(value: object) -> bool:
    return isinstance(value, (str, int, float)) and not (
        isinstance(value, str) and value.startswith("$")
    )


class Contract:
    """The parts of contract/*.json the reference checks need."""

    def __init__(self) -> None:
        """Read the defaults and the error classes."""
        defaults = load_json(ROOT / "contract" / "defaults.json")
        self.options = {entry["name"]: entry["default"] for entry in defaults["options"]}
        self.limits = {entry["name"]: entry["value"] for entry in defaults["limits"]}
        self.iterate_searches_count: int = defaults["iterateSearchesCount"]
        self.messages = Messages()
        errors = load_json(ROOT / "contract" / "errors.json")
        classes = {entry["name"]: entry for entry in errors["classes"]}
        names = load_json(ROOT / "contract" / "names.json")
        self.names: dict[str, dict[str, Any]] = {row["id"]: row for row in names["rows"]}
        models = load_json(ROOT / "spec" / "models.json")["models"]
        self.model_fields: dict[str, set[str]] = {
            name: {field["concept"] for field in model.get("fields", [])}
            for name, model in models.items()
        }
        # The names errors.json lists as error fields, apart from the base-class members.
        self.field_names: set[str] = {entry["name"] for entry in errors["fields"]} - {
            "message",
            "retryable",
        }
        self.fields: dict[str, set[str]] = {}
        for name, first in classes.items():
            fields: set[str] = set()
            entry: dict[str, Any] | None = first
            while entry is not None:
                fields |= set(entry.get("fields") or [])
                entry = classes.get(entry["parent"]) if entry["parent"] else None
            self.fields[name] = fields

    def backoff(self, n: int, r: float) -> float:
        """Return the wait before retry n (1-based) without a Retry-After."""
        base, cap = self.limits["backoffBase"], self.limits["backoffCap"]
        return float(min(cap, base * 2 ** (n - 1)) * (0.5 + 0.5 * r))

    def conflict(self, k: int, retry_after: float, r: float) -> float:
        """Return the wait before the k-th 409 retry (1-based)."""
        minimum, cap = self.limits["conflictMinimumWait"], self.limits["conflictIntervalCap"]
        jitter = self.limits["retryAfterJitter"][1] * r
        return float(min(cap, max(retry_after, minimum) * 2 ** (k - 1)) + jitter)

    def poll_gap(self, p: int) -> float:
        """Return the gap before the p-th poll (1-based) after the first request."""
        gaps = self.limits["pollGaps"]
        return float(gaps[p - 1] if p <= len(gaps) else self.limits["pollInterval"])

    def defaults_dump(self) -> dict[str, Any]:
        """Return the defaults dump a client built without options must give (CONTRACT.md).

        Every option with a default, every limit and iterateSearchesCount, keyed by name, with
        durations in seconds.
        """
        return {
            **{name: value for name, value in self.options.items() if value is not None},
            **self.limits,
            "iterateSearchesCount": self.iterate_searches_count,
        }


def imf_fixdate(value: str) -> float | None:
    """Return an IMF-fixdate's epoch seconds, or None when it isn't a valid one.

    The form must match exactly, the date and time must exist (no 31 Feb) and the weekday must be
    the date's own (CONTRACT.md, "Rate limits").
    """
    match = IMF_FIXDATE.fullmatch(value)
    if match is None:
        return None
    weekday, day, month, year, hour, minute, second = match.groups()
    try:
        parsed = datetime(
            int(year),
            MONTHS.index(month) + 1,
            int(day),
            int(hour),
            int(minute),
            int(second),
            tzinfo=UTC,
        )
    except ValueError:
        return None
    if WEEKDAYS[parsed.weekday()] != weekday:
        return None
    return parsed.timestamp()


def retry_after_seconds(value: str | None, server_now: float) -> float | None:
    """Return a Retry-After value in seconds from receipt (CONTRACT.md, "Rate limits").

    `^[0-9]+$` is seconds, whatever its length; a valid IMF-fixdate is measured against the
    response's `Date` (or the local clock) and a past one is zero; anything else is unusable
    (None), and backoff applies. Either form is clamped to 0 to MAX_RETRY_AFTER (365 days).
    """
    if value is None:
        return None
    if re.fullmatch(r"[0-9]+", value):
        # Compare as text, so a value of any length neither overflows nor turns into a float.
        digits = value.lstrip("0") or "0"
        if len(digits) > len(str(MAX_RETRY_AFTER)) or int(digits) > MAX_RETRY_AFTER:
            return float(MAX_RETRY_AFTER)
        return float(digits)
    epoch = imf_fixdate(value)
    if epoch is None:
        return None
    return min(float(MAX_RETRY_AFTER), max(0.0, epoch - server_now))


_UNKNOWN = object()


def _has_non_finite(value: Any) -> bool:  # noqa: ANN401 - JSON values have no fixed type
    """Whether a scenario value is or contains a tagged or plain non-finite number."""
    if isinstance(value, dict):
        if "$number" in value and value["$number"] in {"NaN", "Infinity", "-Infinity"}:
            return True
        return any(_has_non_finite(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_non_finite(item) for item in value)
    if isinstance(value, float):
        return not math.isfinite(value)
    return False


def _invalid_argument_concepts(args: dict[str, Any]) -> list[str]:  # noqa: C901
    """Return the names.json rows of the call arguments this script makes locally invalid."""
    found: list[str] = []
    if "terms" in args:
        terms = args["terms"]
        empty = isinstance(terms, list) and not terms
        unordered = isinstance(terms, dict) and ("$set" in terms or "$frozenset" in terms)
        if empty or unordered:
            found.append("input.terms")
    if "coordinates" in args and _has_non_finite(args["coordinates"]):
        found.append("input.coordinates")
    if "idempotencyKey" in args and isinstance(args["idempotencyKey"], str):
        key = args["idempotencyKey"]
        bad_length = not key or len(key) > IDEMPOTENCY_KEY_MAX_LENGTH
        bad_char = any(not "!" <= char <= "~" or char in '"\\,' for char in key)
        if bad_length or bad_char:
            found.append("input.idempotencyKey")
    if (
        "searchId" in args
        and isinstance(args["searchId"], str)
        and not re.fullmatch(r"[A-Za-z0-9]+", args["searchId"])
    ):
        found.append("arg.searchId")
    for name, concept in (("waitTimeout", "call.waitTimeout"), ("deadline", "call.deadline")):
        if name not in args:
            continue
        duration = args[name]
        if not isinstance(duration, dict) or "seconds" not in duration:
            continue
        seconds = duration["seconds"]
        invalid = isinstance(seconds, dict) and seconds.get("$number") in {
            "NaN",
            "Infinity",
            "-Infinity",
        }
        if isinstance(seconds, (int, float)) and not isinstance(seconds, bool):
            invalid = not math.isfinite(float(seconds)) or seconds < 0
        if invalid:
            found.append(concept)
    return found


def _reply_body_bytes(reply: dict[str, Any]) -> bytes | None:  # noqa: C901
    """Return the reply bytes the mock server sends, or None when they aren't derivable."""
    body = reply.get("body")
    if body is None:
        data = b""
    elif isinstance(body, dict) and "json" in body:
        data = json.dumps(body["json"], separators=(",", ":")).encode()
    elif isinstance(body, dict) and "text" in body:
        data = str(body["text"]).encode()
    elif isinstance(body, dict) and "file" in body:
        path = ROOT / "scenarios" / str(body["file"])
        if not path.is_file():
            return None
        data = path.read_bytes()
    elif isinstance(body, dict) and "generated" in body:
        generated = body["generated"]
        kind = generated.get("kind")
        size = int(generated.get("bytes", 0))
        if kind == "filler-html":
            data = (b"<html><body>" + b"<p>Bad gateway.</p>" * (size // 19 + 1))[:size]
        elif kind == "filler-bytes":
            data = b"x" * size
        else:
            return None
    else:
        return None
    if reply.get("encoding"):
        return None
    if reply.get("fault") == "truncated-body":
        data = data[: len(data) // 2]
    return data


class ScenarioReferences:
    """Derives and checks the reference values of one expanded scenario or case."""

    def __init__(self, contract: Contract, scenario: dict[str, Any], where: str) -> None:
        """Hold a scenario (with a case already merged in) and where to report problems."""
        self.contract = contract
        self.scenario = scenario
        self.where = where
        clock = scenario.get("clock", expand.DEFAULT_CLOCK)
        self.start: int = expand.epoch(clock["start"])
        self.server_start: float = self.start + float(clock.get("serverOffset", 0))
        self.problems: list[str] = []
        seam = scenario.get("client", {}).get("seams", {}).get("bodyInactivityLimit")
        self.inactivity_limit: float = (
            duration_seconds(seam)
            if isinstance(seam, dict)
            else float(self.contract.limits["bodyInactivityLimit"])
        )
        # The time-to-headers limit of an attempt that doesn't state one (tools/decisions.py).
        self.limit_of: Callable[[dict[str, Any]], float] = lambda _exchange: 0.0
        self.calls = {
            call["id"]: call.get("call")
            for step in scenario["steps"]
            for call in [step, *step.get("parallel", [])]
        }
        self.call_defs: dict[str, dict[str, Any]] = {
            call["id"]: call
            for step in scenario["steps"]
            for call in [step, *step.get("parallel", [])]
        }
        # Parallel calls whose lane the runner's interleaving decides, so their values are only
        # derived where every lane they could take agrees (`lane_assignments`).
        self.unfixed_lane_calls: list[list[str]] = []
        self.lane_calls = self._lanes()
        self.all_lanes = False
        # Steps whose script ends where a bound cuts the SDK's next retry sleep.
        self.cut_steps: set[str] = set()

    def _lanes(self) -> dict[str, list[dict[str, Any]]]:
        """Return each parallel call's lane of exchanges.

        A lane whose first request is a GET of a search a call waits for belongs to that call
        (the search ID in the path tells polls apart); the other lanes go to the remaining calls
        in order, since calls that differ only in their keys take free lanes as they come.
        """
        out: dict[str, list[dict[str, Any]]] = {}
        for step in self.scenario["steps"]:
            free = list(step.get("parallel", []))
            lanes: dict[int, list[dict[str, Any]]] = {}
            for exchange in self.scenario["exchanges"]:
                if exchange.get("step") == step["id"] and exchange.get("lane") is not None:
                    lanes.setdefault(int(exchange["lane"]), []).append(exchange)
            unmatched = []
            for lane in sorted(lanes):
                path = lanes[lane][0]["request"]["path"]
                call = next(
                    (
                        c
                        for c in free
                        if "searchId" in c.get("args", {})
                        and path == f"/search/{c['args']['searchId']}"
                    ),
                    None,
                )
                if call is None:
                    unmatched.append(lane)
                else:
                    out[call["id"]] = lanes[lane]
                    free.remove(call)
            for lane, call in zip(unmatched, free, strict=False):
                out[call["id"]] = lanes[lane]
            taking = [call["id"] for call in free[: len(unmatched)]]
            if len(taking) > 1:
                self.unfixed_lane_calls.append(taking)
        return out

    def lane_assignments(self) -> list[dict[str, list[dict[str, Any]]]]:
        """Return every way the runner may hand the free lanes to the calls that take them.

        A lane matched by its search ID belongs to its call; the other lanes go to the remaining
        calls in whatever order they send their first request, so each such call may take any of
        them. One assignment per rotation of each step's free lanes gives every call every lane.
        """
        rounds = max((len(group) for group in self.unfixed_lane_calls), default=1)
        out = []
        for shift in range(rounds):
            assignment = dict(self.lane_calls)
            for group in self.unfixed_lane_calls:
                lanes = [self.lane_calls[call] for call in group]
                for index, call in enumerate(group):
                    assignment[call] = lanes[(index + shift) % len(group)]
            out.append(assignment)
        return out

    def _lane_decided(self, step: str) -> bool:
        """Whether a step's exchanges are fixed: not a parallel call whose lane can vary."""
        return self.all_lanes or not any(step in group for group in self.unfixed_lane_calls)

    def body_stalled(self, reply: dict[str, Any]) -> bool:
        """Whether a reply's body stalls for the inactivity limit, so the read times out."""
        return float(reply.get("bodyGap", 0)) >= self.inactivity_limit

    def attempt_limit(self, exchange: dict[str, Any]) -> float:
        """Return an attempt's time-to-headers limit: its stated one, else the contract's."""
        return float(exchange["request"].get("timeToHeaders", self.limit_of(exchange)))

    def call_exchanges(self, call: str) -> list[dict[str, Any]]:
        """Return one call's exchanges: its step's, or its lane's for a parallel call."""
        return self.lane_calls.get(call) or self.step_exchanges(call)

    def problem(self, text: str) -> None:
        """Record a problem."""
        self.problems.append(f"{self.where}: {text}")

    def step_exchanges(self, step: str) -> list[dict[str, Any]]:
        """Return a step's exchanges in script order."""
        return [e for e in self.scenario["exchanges"] if e.get("step") == step]

    def server_time(self, exchanges: list[dict[str, Any]], index: int) -> float:
        """Return the time a Retry-After date is measured against at an exchange.

        That is its reply's Date, else the server's clock at the last window start in script
        order, across steps (0 without one), as the mock server sends it; a reply that omits Date,
        or sets one that isn't a valid IMF-fixdate, gives the SDK only its local clock
        (CONTRACT.md, "Rate limits" and "Runners").
        """
        reply = exchanges[index]["reply"]
        date = imf_fixdate(_headers(reply).get("date") or "")
        if date is not None:
            return date
        offset = 0.0
        everything = self.scenario["exchanges"]
        target = exchanges[index]
        position = next((i for i, e in enumerate(everything) if e is target), None)
        earlier = everything[: position + 1] if position is not None else exchanges[: index + 1]
        for exchange in earlier:
            window = exchange["request"].get("window")
            if window is not None:
                offset = float(window[0])
        omitted = {str(name).lower() for name in reply.get("omitHeaders", [])}
        if "date" in omitted or any(name.lower() == "date" for name, _ in reply.get("headers", [])):
            # No Date, or one that isn't a valid IMF-fixdate (or repeats): the local clock.
            return self.start + offset
        # The Date header the server sends carries whole seconds.
        return float(math.floor(self.server_start + offset))

    def check(self) -> list[str]:
        """Run every reference check on the scenario."""
        decisions = self._decisions()
        self.check_defaults()
        self.check_shapes()
        self.check_unique_request_ids()
        self.check_windows()
        decisions.check_time_to_headers(self.scenario["exchanges"])
        outcomes = self.scenario["expect"]["steps"]
        for step in self.calls:
            timed_out = outcomes.get(step, {}).get("error", {}).get("class") == "ApiTimeoutError"
            decisions.check_posts(step, self.call_exchanges(step), timed_out=timed_out)
        for step, outcome in outcomes.items():
            exchanges = self.outcome_exchanges(step)
            if "meta" in outcome:
                self.check_meta(step, outcome["meta"], exchanges)
            if "value" in outcome and self.calls.get(step) == "op.deleteSearch":
                self.check_meta(step, outcome["value"], exchanges)
            elif "value" in outcome:
                decisions.check_value(step, outcome["value"], exchanges)
            if "error" in outcome:
                self.check_error(step, outcome["error"], exchanges)
                decisions.check_error(step, outcome["error"], exchanges)
                MessageCheck(self, self.contract.messages).check(step, outcome["error"], exchanges)
        return self.problems

    def _decisions(self) -> Any:  # noqa: ANN401 - Decisions, imported late (it imports this module)
        from tools.decisions import Decisions  # noqa: PLC0415

        decisions = Decisions(self)
        self.limit_of = lambda exchange: decisions.time_to_headers(
            exchange, self.scenario["exchanges"]
        )
        return decisions

    def outcome_exchanges(self, step: str) -> list[dict[str, Any]]:
        """Return the exchanges a step's outcome is about."""
        exchanges = self.call_exchanges(step)
        if self.calls.get(step) == "op.deleteSearch":
            # The GET that confirms a not_found isn't one of the DELETE's attempts: the value
            # and an error carry the DELETE's response (CONTRACT.md, "Retries, timeouts and
            # deadlines").
            exchanges = [e for e in exchanges if e["request"]["method"] == "DELETE"]
        return exchanges

    def meta_references(self) -> dict[str, dict[str, Any]]:
        """Return, per step that succeeds with a ResponseMeta, the meta the script gives it."""
        self._decisions()
        out: dict[str, dict[str, Any]] = {}
        for step, outcome in self.scenario["expect"]["steps"].items():
            exchanges = self.outcome_exchanges(step)
            # Which reply a parallel call gets can depend on how the runner interleaves the lanes.
            if not self._lane_decided(step):
                continue
            if "value" in outcome and self.calls.get(step) in META_CALLS and exchanges:
                out[step] = self.meta_reference(exchanges)
        return out

    def meta_reference(self, exchanges: list[dict[str, Any]]) -> dict[str, Any]:
        """Return a successful call's meta: its last response's, and the POST's key and replay."""
        derived = self._derived(exchanges)
        posts = [
            e
            for e in exchanges
            if e["request"]["method"] == "POST" and _is_success(e["reply"].get("status"))
        ]
        if not posts:
            return {**derived, "replayed": False}
        post = posts[-1]
        derived["replayed"] = replayed(_headers(post["reply"]).get("idempotent-replayed"))
        key = post["request"].get("headers", {}).get("required", {}).get("Idempotency-Key")
        if _is_literal(key):
            derived["idempotencyKey"] = key
        return derived

    def delete_value_references(self) -> dict[str, dict[str, Any]]:
        """Return, per succeeding deleteSearch step, the DELETE's meta: its value (CONTRACT.md)."""
        self._decisions()
        out: dict[str, dict[str, Any]] = {}
        for step, outcome in self.scenario["expect"]["steps"].items():
            exchanges = self.outcome_exchanges(step)
            if (
                self.calls.get(step) == "op.deleteSearch"
                and isinstance(outcome.get("value"), dict)
                and exchanges
                and self._lane_decided(step)
            ):
                derived = self._derived(exchanges)
                out[step] = {
                    name: derived[name]
                    for name in ("requestId", "rayId", "credits", "rateLimit")
                    if name in derived
                }
        return out

    def error_references(self) -> dict[str, dict[str, Any]]:
        """Return, per step that expects an error, the values the script gives it."""
        decisions = self._decisions()
        out: dict[str, dict[str, Any]] = {}
        for step, outcome in self.scenario["expect"]["steps"].items():
            exchanges = self.outcome_exchanges(step)
            if "error" in outcome and exchanges and self._lane_decided(step):
                error_class = outcome["error"]["class"]
                derived, reference = self.error_reference(error_class, exchanges)
                classification = decisions.classification(
                    error_class,
                    exchanges[-1]["reply"],
                    search_known=decisions.search_known(step, exchanges),
                )
                out[step] = {**derived, **reference, **classification}
        return out

    def check_unique_request_ids(self) -> None:
        """Each exchange sends its own X-Request-Id, so a stale ID can't pass for a later one."""
        seen: dict[str, str] = {}
        for exchange in self.scenario["exchanges"]:
            value = _headers(exchange["reply"]).get("x-request-id")
            if value is None:
                continue
            if value in seen:
                self.problem(
                    f"exchange {exchange['id']}: X-Request-Id {value} repeats "
                    f"exchange {seen[value]}'s"
                )
            seen.setdefault(value, exchange["id"])

    def check_defaults(self) -> None:
        """Compare an expected defaults dump at construction with contract/defaults.json."""
        self.check_construct_error()
        value = self.scenario["expect"].get("construct", {}).get("value")
        if not isinstance(value, dict) or "defaults" not in value:
            return
        expected = self.contract.defaults_dump()
        dumped = value["defaults"]
        for name in sorted(set(expected) | set(dumped)):
            if name not in dumped:
                self.problem(f"expect.construct.value.defaults lacks {name} (defaults.json)")
            elif name not in expected:
                self.problem(f"expect.construct.value.defaults.{name} isn't in defaults.json")
            elif dumped[name] != expected[name]:
                self.problem(
                    f"expect.construct.value.defaults.{name} is {dumped[name]!r}; "
                    f"defaults.json gives {expected[name]!r}"
                )

    def _last_response(
        self, exchanges: list[dict[str, Any]], *, timed_out: bool = False
    ) -> tuple[int, dict[str, Any]] | None:
        for index in range(len(exchanges) - 1, -1, -1):
            reply = exchanges[index]["reply"]
            if headers_received(
                reply,
                timed_out=timed_out and index == len(exchanges) - 1,
                limit=self.attempt_limit(exchanges[index]),
            ):
                return index, reply
        return None

    def _derived(
        self, exchanges: list[dict[str, Any]], *, timed_out: bool = False
    ) -> dict[str, Any]:
        """Return the reference meta of the step's last response (names absent when not sent)."""
        found = self._last_response(exchanges, timed_out=timed_out)
        if found is None:
            return {}
        index, reply = found
        headers = _headers(reply)
        derived: dict[str, Any] = {}
        if "x-request-id" in headers:
            derived["requestId"] = headers["x-request-id"]
        if (ray := reply_ray_id(reply)) is not None:
            derived["rayId"] = ray
        if _usable(headers.get("x-alsoasked-credits", ""), MAX_SAFE_INTEGER):
            derived["credits"] = int(headers["x-alsoasked-credits"])
        usable = (
            _usable(headers.get("x-ratelimit-limit", ""), MAX_SAFE_INTEGER)
            and _usable(headers.get("x-ratelimit-remaining", ""), MAX_SAFE_INTEGER)
            and _usable(headers.get("x-ratelimit-reset", ""), MAX_RESET_AT)
        )
        if usable:
            derived["rateLimit"] = {
                "limit": int(headers["x-ratelimit-limit"]),
                "remaining": int(headers["x-ratelimit-remaining"]),
                "resetAt": iso(int(headers["x-ratelimit-reset"])),
            }
        if "retry-after" in headers:
            seconds = retry_after_seconds(
                headers["retry-after"], self.server_time(exchanges, index)
            )
            if seconds is not None:
                derived["retryAfter"] = seconds
        return derived

    def _compare_value(self, label: str, name: str, expected: object, derived: object) -> None:
        if name == "rateLimit" and isinstance(expected, dict) and isinstance(derived, dict):
            for key, value in expected.items():
                if derived.get(key) != value:
                    self.problem(
                        f"{label}.rateLimit.{key} is {value!r}; the headers give "
                        f"{derived.get(key)!r}"
                    )
        elif _is_literal(expected) and expected != derived:
            self.problem(f"{label}.{name} is {expected!r}; the headers give {derived!r}")

    def _compare(self, label: str, expected: dict[str, Any], derived: dict[str, Any]) -> None:
        for name in META_NAMES:
            if name not in expected:
                continue
            if name not in derived:
                self.problem(f"{label}.{name} is expected, but the last response doesn't send it")
            else:
                self._compare_value(label, name, expected[name], derived[name])
        for name in expected.get("present", []):
            if name in META_NAMES and name not in derived:
                self.problem(f"{label}.present lists {name}, which the last response doesn't send")
        for name in expected.get("absent", []):
            if name in derived:
                self.problem(f"{label}.absent lists {name}, which the last response sends")

    def check_meta(self, step: str, meta: dict[str, Any], exchanges: list[dict[str, Any]]) -> None:
        """Compare a value's meta with its last response and the POST it carries over."""
        label = f"expect.steps.{step}.meta"
        self._compare(label, meta, self._derived(exchanges))
        posts = [
            e
            for e in exchanges
            if e["request"]["method"] == "POST" and _is_success(e["reply"].get("status"))
        ]
        if not posts:
            if "idempotencyKey" in meta.get("present", []) or "idempotencyKey" in meta:
                self.problem(f"{label}.idempotencyKey is expected, but the call sent no POST")
            if meta.get("replayed") is True:
                self.problem(f"{label}.replayed is True, but the call sent no POST")
            return
        post = posts[-1]
        if "idempotencyKey" in meta.get("absent", []):
            self.problem(
                f"{label}.absent lists idempotencyKey, but the call sent a POST that set it"
            )
        if "replayed" in meta:
            sent = replayed(_headers(post["reply"]).get("idempotent-replayed"))
            if meta["replayed"] != sent:
                self.problem(
                    f"{label}.replayed is {meta['replayed']}; the POST's reply says {sent}"
                )
        key = post["request"].get("headers", {}).get("required", {}).get("Idempotency-Key")
        expected = meta.get("idempotencyKey")
        if _is_literal(expected) and _is_literal(key) and expected != key:
            self.problem(f"{label}.idempotencyKey differs from the POST's Idempotency-Key {key}")

    def failing_attempts(self, exchanges: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return the attempts of the request an error is about.

        That is every exchange after the step's last success (an earlier poll or page) with the
        last exchange's method and path. A 2xx whose headers came after its limit isn't a success.
        An error raised between requests (a bound reached in a
        poll gap, or SearchDeletedError on a 200) belongs to the request that got the step's last
        response, so its attempts end with that response.
        """
        if not exchanges:
            return []
        last = exchanges[-1]["request"]
        start = max(
            (
                i + 1
                for i, e in enumerate(exchanges[:-1])
                if _succeeded(e["reply"])
                and not self.body_stalled(e["reply"])
                and headers_received(e["reply"], limit=self.attempt_limit(e))
            ),
            default=0,
        )
        return [
            e
            for e in exchanges[start:]
            if (e["request"]["method"], e["request"]["path"]) == (last["method"], last["path"])
        ]

    def check_error(
        self, step: str, error: dict[str, Any], exchanges: list[dict[str, Any]]
    ) -> None:
        """Compare an error expectation with the attempts of the failing request.

        `requestIds`, `rayIds` and `attempts` come from those attempts; `requestId` is the last
        value of `requestIds`, and `rayId`, `credits`, `rateLimit` and `retryAfter` come from the
        last response among them (review), never from an earlier successful response.
        """
        label = f"expect.steps.{step}.error"
        fields = self.contract.fields.get(error["class"], set())
        derived, reference = self.error_reference(error["class"], exchanges)
        self._compare(label, error, derived)
        listed = set(error.get("present", [])) | set(error.get("absent", []))
        self._check_foreign_fields(label, error, fields)
        missing = [name for name in META_NAMES if name not in listed]
        if missing:
            self.problem(f"{label} lists none of present or absent for {', '.join(missing)}")
        for name in error.get("present", []):
            if name in META_NAMES and name not in fields:
                self.problem(f"{label}.present lists {name}, which {error['class']} doesn't have")
        for name, value in reference.items():
            if name in error and error[name] != value:
                self.problem(f"{label}.{name} is {error[name]!r}; the script gives {value!r}")
        self._check_search_inputs(label, error, reference)
        self._check_cause_keys(label, error, fields)
        if error["class"] == "SearchOutcomeUnknownError" and exchanges:
            window = exchanges[0]["request"].get("window")
            first = self.start + (window[0] if window else 0)
            expected = iso(first + self.contract.limits["idempotencyKeyRetention"])
            if error.get("retryBefore") != expected:
                self.problem(
                    f"{label}.retryBefore must be {expected}, the first attempt plus 24 hours"
                )
        self._check_error_expectations(label, step, error, exchanges)

    def error_reference(
        self, error_class: str, exchanges: list[dict[str, Any]]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return what the script gives an error of this class, from the failing request's attempts.

        The first dict holds the metadata of the last response (`requestId`, `rayId`, `credits`,
        `rateLimit`, `retryAfter`, each only when sent and the class has it); the second the lists
        and count of all attempts (`requestIds`, `rayIds`, `attempts`), likewise by class.
        """
        fields = self.contract.fields.get(error_class, set())
        timed_out = error_class == "ApiTimeoutError"
        attempts = self.failing_attempts(exchanges)
        received = [
            e["reply"]
            for i, e in enumerate(attempts)
            if headers_received(
                e["reply"],
                timed_out=timed_out and i == len(attempts) - 1,
                limit=self.attempt_limit(e),
            )
        ]
        sent = [_headers(reply) for reply in received]
        request_ids = [h["x-request-id"] for h in sent if "x-request-id" in h]
        derived = self._derived(attempts, timed_out=timed_out)
        derived.pop("requestId", None)
        if request_ids:
            derived["requestId"] = request_ids[-1]
        derived = {name: value for name, value in derived.items() if name in fields}
        reference: dict[str, Any] = {
            "requestIds": request_ids,
            "rayIds": [ray for ray in map(reply_ray_id, received) if ray is not None],
        }
        if exchanges:
            reference["attempts"] = len(attempts)
            window = exchanges[0]["request"].get("window")
            first = self.start + (window[0] if window else 0)
            reference["firstSentAt"] = iso(first)
            reference["retryBefore"] = iso(first + self.contract.limits["idempotencyKeyRetention"])
            body = (exchanges[0]["request"].get("body") or {}).get("json")
            if exchanges[0]["request"]["method"] == "POST" and isinstance(body, dict):
                reference["searchInputs"] = _search_inputs(body)
        reference = {name: value for name, value in reference.items() if name in fields}
        return derived, reference

    def _check_search_inputs(
        self, label: str, error: dict[str, Any], reference: dict[str, Any]
    ) -> None:
        """A stated `fields.searchInputs` is what the call's first POST sent."""
        stated = error.get("fields", {}).get("searchInputs")
        if isinstance(stated, dict) and "searchInputs" in reference:
            for name, wanted in reference["searchInputs"].items():
                if name in stated and stated[name] != wanted:
                    self.problem(
                        f"{label}.fields.searchInputs.{name} is {stated[name]!r}; "
                        f"the first POST sent {wanted!r}"
                    )

    def _check_cause_keys(self, label: str, error: dict[str, Any], fields: set[str]) -> None:
        """The cause and serialisation keys name only what the error's class has."""
        cls = error["class"]
        if "hasCause" in error and "cause" not in fields:
            self.problem(f"{label}.hasCause is stated, but {cls} has no cause")
        for key in ("serialisedKeeps", "serialisedDrops"):
            for name in error.get(key, []):
                if name not in fields:
                    self.problem(f"{label}.{key} names {name}, which {cls} doesn't have")
        if "searchInputsOmit" in error and "searchInputs" not in fields:
            self.problem(f"{label}.searchInputsOmit is stated, but {cls} has no searchInputs")

    def check_shapes(self) -> None:
        """Check the target fields that only have a shape or a consistency rule."""
        expect = self.scenario["expect"]
        construct = expect.get("construct")
        if isinstance(construct, dict):
            self._check_outcome_shape("expect.construct", construct, None)
        for step, outcome in expect["steps"].items():
            if isinstance(outcome, dict):
                self._check_outcome_shape(f"expect.steps.{step}", outcome, step)
                error = outcome.get("error")
                if isinstance(error, dict) and "class" in error:
                    self._check_error_shape(
                        f"expect.steps.{step}.error",
                        error,
                        self.contract.fields.get(error["class"], set()),
                        step,
                    )
        if isinstance(construct, dict):
            error = construct.get("error")
            if isinstance(error, dict) and "class" in error:
                self._check_error_shape(
                    "expect.construct.error",
                    error,
                    self.contract.fields.get(error["class"], set()),
                    None,
                )

    def _check_outcome_shape(self, label: str, outcome: dict[str, Any], step: str | None) -> None:  # noqa: C901
        if "secretsAbsent" in outcome:
            if not isinstance(outcome["secretsAbsent"], bool):
                self.problem(
                    f"{label}.secretsAbsent is {outcome['secretsAbsent']!r}; it is a boolean"
                )
            if "value" not in outcome:
                self.problem(
                    f"{label}.secretsAbsent is on an outcome without a value "
                    "(an error uses error.secretsAbsent)"
                )
        if "stringFormsOmit" not in outcome:
            return
        names = outcome["stringFormsOmit"]
        if not isinstance(names, list) or not names:
            self.problem(f"{label}.stringFormsOmit must be a non-empty list of field names")
            return
        if "value" not in outcome:
            self.problem(f"{label}.stringFormsOmit is on an outcome without a value")
        value = outcome.get("value")
        allowed: set[str] = set(value) if isinstance(value, dict) else set()
        if step is not None:
            from tools.decisions import MODEL_OF_CALL  # noqa: PLC0415 - circular import

            model = MODEL_OF_CALL.get(self.calls.get(step, ""))
            if model is not None:
                allowed |= self.contract.model_fields.get(model, set())
        seen: set[str] = set()
        for name in names:
            if not isinstance(name, str) or not name:
                self.problem(f"{label}.stringFormsOmit names {name!r}, not a field name")
                continue
            if name in seen:
                self.problem(f"{label}.stringFormsOmit lists {name} more than once")
            seen.add(name)
            if allowed and name not in allowed:
                self.problem(
                    f"{label}.stringFormsOmit names {name}, which isn't a field of the value"
                )

    def _check_error_shape(
        self, label: str, error: dict[str, Any], fields: set[str], step: str | None
    ) -> None:
        if "secretsAbsent" in error and not isinstance(error["secretsAbsent"], bool):
            self.problem(f"{label}.secretsAbsent is {error['secretsAbsent']!r}; it is a boolean")
        for name in ("contentType", "location", "searchId"):
            if name in error and not isinstance(error[name], str):
                self.problem(f"{label}.{name} is {error[name]!r}, not a string")
        for name in ("page", "bodyExcerptLength"):
            if name in error and (
                not isinstance(error[name], int) or isinstance(error[name], bool)
            ):
                self.problem(f"{label}.{name} is {error[name]!r}, not an integer")
        if "fieldErrors" in error and not isinstance(error["fieldErrors"], list):
            self.problem(f"{label}.fieldErrors is {error['fieldErrors']!r}, not a list")
        if "bodyExcerptLength" in error and "bodyExcerpt" not in fields:
            self.problem(
                f"{label}.bodyExcerptLength is expected, but {error.get('class')} "
                "has no bodyExcerpt"
            )
        if "argument" in error:
            candidates = (
                _invalid_argument_concepts(self.call_defs.get(step, {}).get("args", {}))
                if step is not None and error.get("class") == "InvalidArgumentError"
                else []
            )
            self._check_argument(label, error, candidates)

    def _argument_symbols(self, row_id: str, languages: tuple[str, ...]) -> list[str]:
        row = self.contract.names.get(row_id, {})
        cells = row.get("cells", {})
        return [
            symbol
            for language in languages
            if isinstance((cell := cells.get(language)), dict)
            and isinstance(symbol := cell.get("symbol"), str)
        ]

    def _check_argument(  # noqa: C901, PLR0911, PLR0912
        self, label: str, error: dict[str, Any], candidates: list[str]
    ) -> None:
        argument = error["argument"]
        languages = tuple(self.scenario.get("onlyFor", LANGUAGES))
        if isinstance(argument, str):
            placeholder = re.fullmatch(r"\{([^{}]+)\}", argument)
            if placeholder is not None:
                concept = placeholder.group(1)
                if concept not in self.contract.names:
                    self.problem(f"{label}.argument names {{{concept}}}, which isn't in names.json")
                elif candidates and concept not in candidates:
                    self.problem(
                        f"{label}.argument is {argument}; the call's arguments make "
                        f"{', '.join(candidates)} the invalid parameter"
                    )
                return
            if not candidates:
                return
            for candidate in candidates:
                symbols = self._argument_symbols(candidate, languages)
                if symbols and all(argument == symbol for symbol in symbols):
                    return
            wanted = sorted(
                {
                    symbol
                    for candidate in candidates
                    for symbol in self._argument_symbols(candidate, languages)
                }
            )
            self.problem(
                f"{label}.argument is {argument!r}; the call's invalid arguments give "
                f"{', '.join(candidates)} (spellings {wanted})"
            )
            return
        if not isinstance(argument, dict) or set(argument) != {"pattern"}:
            self.problem(f"{label}.argument has an invalid shape")
            return
        pattern = argument["pattern"]
        if not isinstance(pattern, str):
            self.problem(f"{label}.argument.pattern is {pattern!r}, not a string")
            return
        try:
            compiled = re.compile(pattern)
        except re.error as error_text:
            self.problem(f"{label}.argument.pattern {pattern!r} doesn't compile: {error_text}")
            return
        if not candidates:
            return
        for candidate in candidates:
            symbols = self._argument_symbols(candidate, languages)
            if symbols and all(compiled.search(symbol) for symbol in symbols):
                return
        wanted = sorted(
            {
                symbol
                for candidate in candidates
                for symbol in self._argument_symbols(candidate, languages)
            }
        )
        self.problem(
            f"{label}.argument.pattern {pattern!r} doesn't match the SDK spellings of "
            f"{', '.join(candidates)}: {wanted}"
        )

    def _last_error_reply(
        self, error_class: str, exchanges: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        attempts = self.failing_attempts(exchanges)
        timed_out = error_class == "ApiTimeoutError"
        found = self._last_response(attempts, timed_out=timed_out)
        return None if found is None else found[1]

    def _complete_json(self, reply: dict[str, Any]) -> object:
        if reply.get("fault") is not None or self.body_stalled(reply):
            return _UNKNOWN
        body = reply.get("body")
        if isinstance(body, dict) and "json" in body:
            return body["json"]
        if isinstance(body, dict) and "file" in body and str(body["file"]).endswith(".json"):
            path = ROOT / "scenarios" / str(body["file"])
            if path.is_file():
                return load_json(path)
        return _UNKNOWN

    def _body_excerpt(self, reply: dict[str, Any]) -> str | None:
        data = _reply_body_bytes(reply)
        if data is None:
            return None
        limit = int(self.contract.limits["bodyExcerptLength"])
        return data.decode("utf-8", "replace")[:limit]

    def _known_search_id(self, step: str, exchanges: list[dict[str, Any]]) -> object:  # noqa: C901
        call = self.calls.get(step)
        if call == "helper.waitForSearch":
            search_id = self.call_defs.get(step, {}).get("args", {}).get("searchId")
            if isinstance(search_id, str) and not search_id.startswith("$"):
                return search_id
            return _UNKNOWN
        if call != "op.performSearch":
            return _UNKNOWN
        for exchange in exchanges:
            reply = exchange["reply"]
            if exchange["request"]["method"] != "POST":
                continue
            if reply.get("fault") is not None or not _succeeded(reply) or self.body_stalled(reply):
                continue
            body = self._complete_json(reply)
            if isinstance(body, dict) and isinstance(body.get("id"), str):
                return body["id"]
        for exchange in exchanges:
            request = exchange["request"]
            if request["method"] == "GET" and request["path"].startswith("/search/"):
                search_id = request["path"].removeprefix("/search/")
                if search_id and "/" not in search_id:
                    return search_id
        return _UNKNOWN

    def _check_error_expectations(  # noqa: C901, PLR0912, PLR0915
        self,
        label: str,
        step: str,
        error: dict[str, Any],
        exchanges: list[dict[str, Any]],
    ) -> None:
        reply = self._last_error_reply(error["class"], exchanges)
        if reply is None:
            content_type: object = _UNKNOWN
            location: object = _UNKNOWN
        else:
            headers = _headers(reply)
            content_type = headers.get("content-type")
            location = headers.get("location")

        if "contentType" in error and isinstance(error["contentType"], str):
            if content_type is _UNKNOWN:
                self.problem(
                    f"{label}.contentType is expected, but the failing request got no response"
                )
            elif content_type is None:
                self.problem(
                    f"{label}.contentType is expected, but the last response has no Content-Type"
                )
            elif error["contentType"] != content_type:
                self.problem(
                    f"{label}.contentType is {error['contentType']!r}; the last response's "
                    f"Content-Type is {content_type!r}"
                )
        stated_content = error.get("fields", {}).get("contentType", _UNKNOWN)
        if stated_content is not _UNKNOWN and content_type is not _UNKNOWN:
            if stated_content == "$absent":
                if content_type is not None:
                    self.problem(
                        f"{label}.fields.contentType is $absent, but the last response sends "
                        f"{content_type!r}"
                    )
            elif isinstance(stated_content, str) and stated_content != content_type:
                self.problem(
                    f"{label}.fields.contentType is {stated_content!r}; the last response's "
                    f"Content-Type is {content_type!r}"
                )

        if "location" in error and isinstance(error["location"], str):
            if location is _UNKNOWN:
                self.problem(
                    f"{label}.location is expected, but the failing request got no response"
                )
            elif location is None:
                self.problem(
                    f"{label}.location is expected, but the last response has no Location header"
                )
            elif error["location"] != location:
                self.problem(
                    f"{label}.location is {error['location']!r}; the last response's Location "
                    f"is {location!r}"
                )

        if "fieldErrors" in error and error.get("class") == "ValidationError" and reply is not None:
            body = self._complete_json(reply)
            if isinstance(body, dict) and body.get("status") == "validation":
                errors = body.get("errors")
                if errors is None:
                    derived_field_errors: object = []
                elif isinstance(errors, list):
                    derived_field_errors = [
                        {"field": item.get("field"), "message": item.get("message")}
                        if isinstance(item, dict)
                        else item
                        for item in errors
                    ]
                else:
                    derived_field_errors = errors
                if error["fieldErrors"] != derived_field_errors:
                    self.problem(
                        f"{label}.fieldErrors is {error['fieldErrors']!r}; the last response's "
                        f"validation body gives {derived_field_errors!r}"
                    )

        if "bodyExcerptLength" in error and reply is not None:
            excerpt = self._body_excerpt(reply)
            if excerpt is not None and error["bodyExcerptLength"] != len(excerpt):
                self.problem(
                    f"{label}.bodyExcerptLength is {error['bodyExcerptLength']}; the body gives "
                    f"an excerpt of length {len(excerpt)}"
                )

        if "searchId" in error and isinstance(error["searchId"], str):
            search_id = self._known_search_id(step, exchanges)
            if search_id is _UNKNOWN:
                if self.calls.get(step) == "op.performSearch":
                    self.problem(
                        f"{label}.searchId is expected, but the script gives no known search ID"
                    )
            elif error["searchId"] != search_id:
                self.problem(
                    f"{label}.searchId is {error['searchId']!r}; the script gives {search_id!r}"
                )

        if (
            "page" in error
            and error.get("class") == "RateLimitError"
            and self.calls.get(step) == "helper.iterateSearches"
        ):
            attempts = self.failing_attempts(exchanges)
            last = attempts[-1] if attempts else (exchanges[-1] if exchanges else None)
            if last is not None:
                page = (last["request"].get("query") or {}).get("page")
                if (
                    isinstance(page, str)
                    and re.fullmatch(r"[0-9]+", page)
                    and error["page"] != int(page)
                ):
                    self.problem(
                        f"{label}.page is {error['page']}; the failing request asks for "
                        f"page {int(page)}"
                    )

    def check_construct_error(self) -> None:
        """An expected construct error names only fields its class has."""
        error = self.scenario["expect"].get("construct", {}).get("error")
        if isinstance(error, dict) and "class" in error:
            fields = self.contract.fields.get(error["class"], set())
            self._check_foreign_fields("expect.construct.error", error, fields)
            self._decisions().check_stated_retryable("expect.construct.error", error)

    def _check_foreign_fields(self, label: str, error: dict[str, Any], fields: set[str]) -> None:
        for name in sorted(self.contract.field_names - fields):
            if name in error:
                self.problem(f"{label}.{name} is expected, but {error['class']} has no such field")

    def check_windows(self) -> None:
        """Check every window, and every retry, against the timing model, step by step."""
        draws = _Draws(self.scenario.get("random", [0]))
        first_step = True
        for step in self.scenario["steps"]:
            if "cancel" in step:
                continue
            # The calls of a parallel step all start with it, each in its own lane.
            for call in [c["id"] for c in step.get("parallel", [])] or [step["id"]]:
                _StepModel(self, call, draws, first=first_step).run()
            first_step = False


SEARCH_INPUTS = {
    "language": "language",
    "region": "region",
    "depth": "depth",
    "fresh": "fresh",
    "notifyWebhooks": "notify_webhooks",
}


def _search_inputs(body: dict[str, Any]) -> dict[str, Any]:
    """Return the normalised `searchInputs` of a POST body: each input as sent, else `$absent`."""
    inputs: dict[str, Any] = {"terms": body.get("terms")}
    for concept, wire in SEARCH_INPUTS.items():
        inputs[concept] = body.get(wire, "$absent")
    coordinates = {name: body[name] for name in ("latitude", "longitude") if name in body}
    inputs["coordinates"] = coordinates or "$absent"
    return inputs


class _Draws:
    """The randomness seam: one draw per jittered sleep, in order, the last value repeating."""

    def __init__(self, values: list[float]) -> None:
        self.values = [float(value) for value in values]
        self.count = 0

    def peek(self) -> float:
        """Return the next draw without taking it."""
        return self.values[min(self.count, len(self.values) - 1)]

    def take(self) -> float:
        """Take the next draw."""
        value = self.peek()
        self.count += 1
        return value


class _StepModel:
    """Replays one call's exchanges through the timing and retry rules of CONTRACT.md.

    Each attempt is sent when the previous response arrived (its send time plus any delayed
    headers, or the time-to-headers limit when the delay or a timeout fault outlasted it, plus a
    body gap) plus the wait the rules give: backoff, a 429's or 409's Retry-After with jitter, or
    the poll gap. `maxRetries` counts no-response, 5xx and 429 retries of one request (a poll's
    429 excepted), `maxRetryWait` bounds a 429's delay (polls excepted), and no attempt starts
    after the call's bound: `waitTimeout` for the wait calls, the deadline, and for startSearch's
    409 retries `startSearchConflictBudget`, each from the call's start.
    """

    def __init__(self, refs: ScenarioReferences, step: str, draws: _Draws, *, first: bool) -> None:
        self.refs = refs
        self.contract = refs.contract
        self.step = step
        self.draws = draws
        self.exchanges = refs.call_exchanges(step)
        self.call = refs.calls.get(step)
        self.outcome: dict[str, Any] = refs.scenario["expect"]["steps"].get(step, {})
        self.timed_out = self.outcome.get("error", {}).get("class") == "ApiTimeoutError"
        options = refs.scenario.get("client", {}).get("options", {})
        self.max_retries = int(options.get("maxRetries", self.contract.options["maxRetries"]))
        wait = options.get("maxRetryWait")
        self.max_retry_wait = (
            duration_seconds(wait)
            if wait is not None
            else float(self.contract.options["maxRetryWait"])
        )
        self.start: float | None = 0.0 if first else self._first_window()
        self.bound = self._bound()
        self.overrun = float(refs.scenario.get("clock", {}).get("sleepOverrun", 0))

    def _first_window(self) -> float | None:
        window = self.exchanges[0]["request"].get("window") if self.exchanges else None
        return float(window[0]) if window is not None else None

    def _bound(self) -> float | None:
        args = self.refs.call_defs.get(self.step, {}).get("args", {})
        bounds = []
        if isinstance(args.get("deadline"), dict):
            bounds.append(duration_seconds(args["deadline"]))
        if self.call in POLLING_CALLS:
            wait = args.get("waitTimeout")
            bounds.append(
                duration_seconds(wait) if wait is not None else self.contract.options["waitTimeout"]
            )
        return min(bounds) if bounds else None

    def _lateness(self, begun: float, wait: float) -> float:
        """Return how late a sleep from `begun` returns: a cut sleep ends at its bound, on time."""
        if not self.overrun or wait <= 0:
            return 0.0
        beyond_bound = (
            self.bound is not None
            and self.start is not None
            and begun + wait > self.start + self.bound + EPSILON
        )
        return 0.0 if beyond_bound else self.overrun

    def arrival(self, exchange: dict[str, Any]) -> float:
        """Return how long after its send an exchange's response arrived (or timed out)."""
        request, reply = exchange["request"], exchange["reply"]
        limit = request.get("timeToHeaders", self.refs.limit_of(exchange))
        if reply.get("fault") == "timeout":
            return float(limit)
        delay = float(reply.get("delayHeaders", 0))
        if delay and (self._timed_out(exchange) or delay >= limit):
            return float(limit)
        if self.refs.body_stalled(reply):
            return delay + self.refs.inactivity_limit
        return delay + float(reply.get("bodyGap", 0))

    def _timed_out(self, exchange: dict[str, Any]) -> bool:
        """Whether the step's ApiTimeoutError ended on this exchange: its last attempt."""
        return bool(self.timed_out and exchange["id"] == self.exchanges[-1]["id"])

    def kind(self, exchange: dict[str, Any]) -> str | None:
        """Return how the SDK treats a failed reply: retry, rate (429), conflict (409) or None."""
        reply = exchange["reply"]
        fault, status = reply.get("fault"), reply.get("status")
        limit = exchange["request"].get("timeToHeaders", self.refs.limit_of(exchange))
        delayed = "delayHeaders" in reply and (
            self._timed_out(exchange) or reply["delayHeaders"] >= limit
        )
        if fault in CONNECTION_FAULTS or delayed or self.refs.body_stalled(reply):
            return "retry"
        if fault in RETRY_FAULTS and (status is None or _is_success(status)):
            return "retry"
        if status == 429:  # noqa: PLR2004
            return "rate"
        if is_idempotency_conflict(reply):
            return "conflict"
        from tools.decisions import server_error_retryable  # noqa: PLC0415 - circular import

        if server_error_retryable(status):
            return "retry"
        return None

    def run(self) -> None:  # noqa: C901, PLR0912, PLR0915 - one branch per timing rule
        """Walk the exchanges, checking windows, bounds and retry counts."""
        counted = conflicts = polls = streak = 0
        previous, wait = self.start, 0.0
        for index, exchange in enumerate(self.exchanges):
            request, reply = exchange["request"], exchange["reply"]
            window = request.get("window")
            if window is not None and previous is not None:
                expected = previous + wait + self._lateness(previous, wait)
                if abs(window[0] - expected) > EPSILON:
                    self.refs.problem(
                        f"exchange {exchange['id']}: window starts at {window[0]}; "
                        f"the timing model gives {expected:g}"
                    )
            if index and new_page(self.exchanges[index - 1], exchange):
                # Each page of iterateSearches is a call: its deadline counts from the page's start.
                self.start = None if window is None else float(window[0])
            self._check_bounds(exchange, conflicts)
            sent = float(window[0]) if window is not None else previous
            previous = None if sent is None else sent + self.arrival(exchange)
            last = index == len(self.exchanges) - 1
            kind = self.kind(exchange)
            poll = self.call in POLLING_CALLS and request["method"] == "GET"
            # A poll's 429s don't advance `counted`, so its own run of 429s sets n for the backoff.
            streak = streak + 1 if kind == "rate" and poll else 0
            seconds = retry_after_seconds(
                _headers(reply).get("retry-after"), self.refs.server_time(self.exchanges, index)
            )
            if kind is None:
                if _succeeded(reply) and self.call in POLLING_CALLS:
                    polls += 1
                    wait = self.contract.poll_gap(polls)
                else:
                    wait = 0.0
                counted = 0
                if not last and not _succeeded(reply) and self._same_request(index):
                    self.refs.problem(
                        f"exchange {self.exchanges[index + 1]['id']}: a {reply.get('status')} "
                        "is never retried"
                    )
                continue
            if kind == "conflict":
                conflicts += 1
                # A typed 409 without a usable Retry-After counts it as 0 in the conflict formula.
                wait = self.contract.conflict(conflicts, seconds or 0.0, self.draws.peek())
                if not last:
                    self.draws.take()
                    continue
                if self._sleeps(previous, kind, counted, counts=False, beyond=False):
                    self.draws.take()
                self._check_stopped(exchange, previous, wait, counted, kind=kind)
                break
            # n counts the retries maxRetries covers. A poll's 429 doesn't advance that count,
            # so its backoff counts the 429s the poll has had in a row instead.
            n = streak if kind == "rate" and poll else counted + 1
            if kind == "rate" and seconds is not None:
                jitter = self.contract.limits["retryAfterJitter"][1]
                wait = seconds + jitter * self.draws.peek()
            else:
                wait = self.contract.backoff(n, self.draws.peek())
            counts = not (kind == "rate" and poll)
            beyond = kind == "rate" and not poll and seconds is not None
            beyond = beyond and seconds > self.max_retry_wait  # type: ignore[operator]
            if last:
                # A sleep cut at a bound or by a cancel still takes its draw; an attempt that
                # ends the call takes none.
                if self._sleeps(previous, kind, counted, counts=counts, beyond=beyond):
                    self.draws.take()
                self._check_stopped(
                    exchange, previous, wait, counted, kind=kind, counts=counts, beyond=beyond
                )
                break
            self.draws.take()
            if not self._same_request(index):
                continue
            counted += counts
            if counted > self.max_retries:
                self.refs.problem(
                    f"exchange {self.exchanges[index + 1]['id']}: retry {counted} is beyond "
                    f"maxRetries {self.max_retries}"
                )
            if beyond:
                self.refs.problem(
                    f"exchange {self.exchanges[index + 1]['id']}: the 429's {seconds:g} s delay is "
                    f"beyond maxRetryWait {self.max_retry_wait:g} s, so the SDK raises instead"
                )

    def _same_request(self, index: int) -> bool:
        here, after = self.exchanges[index]["request"], self.exchanges[index + 1]["request"]
        return (here["method"], here["path"]) == (after["method"], after["path"])

    def _check_bounds(self, exchange: dict[str, Any], conflicts: int) -> None:
        window = exchange["request"].get("window")
        if window is None or self.start is None:
            return
        bounds = [] if self.bound is None else [self.bound]
        if self.call == "op.startSearch" and conflicts:
            bounds.append(self.contract.limits["startSearchConflictBudget"])
        for bound in bounds:
            if window[0] > self.start + bound + EPSILON:
                self.refs.problem(
                    f"exchange {exchange['id']}: window starts at {window[0]}, past the call's "
                    f"bound at {self.start + bound:g}; the SDK sleeps until the bound, then raises"
                )

    def _end(self, kind: str | None) -> float | None:
        """Return when the call's bound for this kind of retry passes, or None without one.

        `waitTimeout` and the deadline bound every retry; startSearch's 409 retries also stop at
        `startSearchConflictBudget`.
        """
        bounds = [] if self.bound is None else [self.bound]
        if kind == "conflict" and self.call == "op.startSearch":
            bounds.append(self.contract.limits["startSearchConflictBudget"])
        if not bounds or self.start is None:
            return None
        return self.start + min(bounds)

    def _cancel_at(self) -> float | None:
        """Return when a cancel step cancels this call, or None."""
        return next(
            (
                float(s["at"])
                for s in self.refs.scenario["steps"]
                if s.get("cancel") == self.step and "at" in s
            ),
            None,
        )

    def _sleeps(
        self, arrived: float | None, kind: str, counted: int, *, counts: bool, beyond: bool
    ) -> bool:
        """Whether the SDK starts a sleep after the call's last scripted response.

        Not when the attempt ends the call: no retry remains, a 429 beyond `maxRetryWait`, the
        bound already passed when the response arrived, or a cancel before it arrived. A sleep
        that the bound or a cancel cuts short is still a sleep, and takes its draw.
        """
        if "error" not in self.outcome and "cancelled" not in self.outcome:
            return False
        if beyond or (counts and counted >= self.max_retries) or arrived is None:
            return False
        end = self._end(kind)
        if end is not None and arrived >= end - EPSILON:
            return False
        cancel = self._cancel_at()
        return cancel is None or cancel >= arrived - EPSILON

    def _check_stopped(
        self,
        exchange: dict[str, Any],
        arrived: float | None,
        wait: float,
        counted: int,
        *,
        kind: str,
        counts: bool = False,
        beyond: bool = False,
    ) -> None:
        """Report a call whose script ends where the SDK would still retry.

        A script that ends on a retryable reply must end where the call does: no retry left, a
        429 beyond `maxRetryWait`, a cancel, or a next sleep that a bound cuts (`waitTimeout`,
        the deadline, or startSearch's 409 budget), which marks the step cut.
        """
        if "error" not in self.outcome or beyond:
            return
        if counts and counted >= self.max_retries:
            return
        end = self._end(kind)
        if (
            arrived is not None
            and end is not None
            and arrived + wait + self._lateness(arrived, wait) > end + EPSILON
        ):
            self.refs.cut_steps.add(self.step)
            return
        cancelled = any(s.get("cancel") == self.step for s in self.refs.scenario["steps"])
        if cancelled or self.outcome["error"]["class"] == "SearchWaitTimeoutError":
            return
        if kind == "conflict":
            self.refs.problem(
                f"exchange {exchange['id']}: the script ends on a 409, but the SDK's next sleep "
                "ends before the call's bound, so it sends another POST"
            )
            return
        self.refs.problem(
            f"exchange {exchange['id']}: the script ends here, but the SDK retries "
            f"(retry {counted + 1} of maxRetries {self.max_retries})"
        )


def _mock_server() -> Any:  # noqa: ANN401 - the mock server module, loaded from its file
    spec = importlib.util.spec_from_file_location("mock_server", ROOT / "mock" / "server.py")
    if spec is None or spec.loader is None:  # pragma: no cover - the file is in this repo
        msg = "can't load mock/server.py"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MOCK = _mock_server()


def merge_case(scenario: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """Merge a case over its scenario with the mock server's own rule (one shared helper)."""
    merged: dict[str, Any] = MOCK.merge_case(scenario, case)
    return merged


def check(scenario: dict[str, Any], where: str, contract: Contract | None = None) -> list[str]:
    """Return the reference problems of an expanded scenario and each of its cases."""
    contract = contract or Contract()
    problems = ScenarioReferences(contract, scenario, where).check()
    for name, case in scenario.get("cases", {}).items():
        merged = merge_case(scenario, case)
        problems.extend(ScenarioReferences(contract, merged, f"{where} case {name}").check())
    key = scenario.get("negativeControlProblem", scenario.get("negativeControlKey"))
    if key and "negative-control" in scenario.get("tags", []):
        # The control is wrong on purpose in this one key, and the checks rightly say so.
        problems = [
            problem
            for problem in problems
            if re.search(rf"\.{re.escape(key)}(?![A-Za-z0-9])", problem) is None
        ]
    return problems
