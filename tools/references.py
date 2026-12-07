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

import email.utils
import re
from datetime import UTC, datetime
from typing import Any

from tools import expand
from tools.common import ROOT, load_json

IMF_FIXDATE = re.compile(
    r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun), [0-9]{2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
    r"[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT"
)
META_NAMES = ("requestId", "rayId", "credits", "rateLimit", "retryAfter")
RETRY_FAULTS = {
    "reset-before-write",
    "reset-after-write",
    "timeout",
    "truncated-body",
    "bad-encoding",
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
    return {name.lower(): value for name, value in reply.get("headers", [])}


def _is_success(status: int | None) -> bool:
    return status is not None and HTTP_OK <= status < HTTP_REDIRECT


def headers_received(reply: dict[str, Any], *, timed_out: bool = False) -> bool:
    """Whether the SDK reads a reply's headers.

    Not for a connection fault (the reset and timeout faults), nor for delayed headers when the
    step ends in ApiTimeoutError (the delay is what timed out). A truncated or badly encoded body
    still came with its headers.
    """
    return (
        "status" in reply
        and reply.get("fault") not in CONNECTION_FAULTS
        and not (timed_out and "delayHeaders" in reply)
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
        classes = {
            entry["name"]: entry
            for entry in load_json(ROOT / "contract" / "errors.json")["classes"]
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


def retry_after_seconds(value: str | None, server_now: float) -> float | None:
    """Return a Retry-After value in seconds from receipt (CONTRACT.md, "Rate limits").

    `^[0-9]+$` is seconds; an IMF-fixdate is measured against the response's `Date` (or the
    server's time) and a past one is zero; anything else is unusable (None), and backoff applies.
    """
    if value is None:
        return None
    if re.fullmatch(r"[0-9]+", value):
        return float(value)
    if not IMF_FIXDATE.fullmatch(value):
        return None
    return max(0.0, email.utils.parsedate_to_datetime(value).timestamp() - server_now)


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
        self.calls = {
            call["id"]: call.get("call")
            for step in scenario["steps"]
            for call in [step, *step.get("parallel", [])]
        }

    def problem(self, text: str) -> None:
        """Record a problem."""
        self.problems.append(f"{self.where}: {text}")

    def step_exchanges(self, step: str) -> list[dict[str, Any]]:
        """Return a step's exchanges in script order."""
        return [e for e in self.scenario["exchanges"] if e.get("step") == step]

    def server_time(self, exchanges: list[dict[str, Any]], index: int) -> float:
        """Return the time a Retry-After date is measured against at an exchange.

        That is its reply's Date, else the server's clock at the last window start; a reply that
        omits Date gives the SDK only its local clock (CONTRACT.md, "Rate limits").
        """
        reply = exchanges[index]["reply"]
        date = _headers(reply).get("date")
        if date is not None and IMF_FIXDATE.fullmatch(date):
            return email.utils.parsedate_to_datetime(date).timestamp()
        offset = 0.0
        for exchange in exchanges[: index + 1]:
            window = exchange["request"].get("window")
            if window is not None:
                offset = float(window[0])
        omitted = {str(name).lower() for name in reply.get("omitHeaders", [])}
        return (self.start if "date" in omitted else self.server_start) + offset

    def check(self) -> list[str]:
        """Run every reference check on the scenario."""
        from tools.decisions import Decisions  # noqa: PLC0415 - decisions imports this module

        decisions = Decisions(self)
        self.check_defaults()
        self.check_windows()
        decisions.check_time_to_headers(self.scenario["exchanges"])
        outcomes = self.scenario["expect"]["steps"]
        for step in self.calls:
            timed_out = outcomes.get(step, {}).get("error", {}).get("class") == "ApiTimeoutError"
            decisions.check_posts(step, self.step_exchanges(step), timed_out=timed_out)
        for step, outcome in outcomes.items():
            exchanges = self.step_exchanges(step)
            if self.calls.get(step) == "op.deleteSearch":
                # The GET that confirms a not_found isn't one of the DELETE's attempts: the value
                # and an error carry the DELETE's response (CONTRACT.md, "Retries, timeouts and
                # deadlines").
                exchanges = [e for e in exchanges if e["request"]["method"] == "DELETE"]
            if "meta" in outcome:
                self.check_meta(step, outcome["meta"], exchanges)
            if "value" in outcome and self.calls.get(step) == "op.deleteSearch":
                self.check_meta(step, outcome["value"], exchanges)
            elif "value" in outcome:
                decisions.check_value(step, outcome["value"], exchanges)
            if "error" in outcome:
                self.check_error(step, outcome["error"], exchanges)
                decisions.check_error(step, outcome["error"], exchanges)
        return self.problems

    def check_defaults(self) -> None:
        """Compare an expected defaults dump at construction with contract/defaults.json."""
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
            if headers_received(reply, timed_out=timed_out):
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
        if "cf-ray" in headers:
            derived["rayId"] = headers["cf-ray"]
        if headers.get("x-alsoasked-credits", "").isdigit():
            derived["credits"] = int(headers["x-alsoasked-credits"])
        names = ("x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-reset")
        if all(headers.get(name, "").isdigit() for name in names):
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
            return
        post = posts[-1]
        if "replayed" in meta:
            replayed = _headers(post["reply"]).get("idempotent-replayed") == "true"
            if meta["replayed"] != replayed:
                self.problem(
                    f"{label}.replayed is {meta['replayed']}; the POST's reply says {replayed}"
                )
        key = post["request"].get("headers", {}).get("required", {}).get("Idempotency-Key")
        expected = meta.get("idempotencyKey")
        if _is_literal(expected) and _is_literal(key) and expected != key:
            self.problem(f"{label}.idempotencyKey differs from the POST's Idempotency-Key {key}")

    def check_error(
        self, step: str, error: dict[str, Any], exchanges: list[dict[str, Any]]
    ) -> None:
        """Compare an error expectation with the attempts of the failing request."""
        label = f"expect.steps.{step}.error"
        fields = self.contract.fields.get(error["class"], set())
        timed_out = error["class"] == "ApiTimeoutError"
        derived = {
            name: value
            for name, value in self._derived(exchanges, timed_out=timed_out).items()
            if name in fields
        }
        self._compare(label, error, derived)
        listed = set(error.get("present", [])) | set(error.get("absent", []))
        missing = [name for name in META_NAMES if name not in listed]
        if missing:
            self.problem(f"{label} lists none of present or absent for {', '.join(missing)}")
        for name in error.get("present", []):
            if name in META_NAMES and name not in fields:
                self.problem(f"{label}.present lists {name}, which {error['class']} doesn't have")
        if exchanges:
            # The failing request's attempts: after the step's last success (an earlier poll or
            # page), with the failing request's method and path.
            last = exchanges[-1]["request"]
            start = max(
                (i + 1 for i, e in enumerate(exchanges[:-1]) if _succeeded(e["reply"])), default=0
            )
            attempts = [
                e
                for e in exchanges[start:]
                if (e["request"]["method"], e["request"]["path"]) == (last["method"], last["path"])
            ]
            sent = [
                _headers(e["reply"])
                for e in attempts
                if headers_received(e["reply"], timed_out=timed_out)
            ]
            reference = {
                "attempts": len(attempts),
                "requestIds": [h["x-request-id"] for h in sent if "x-request-id" in h],
                "rayIds": [h["cf-ray"] for h in sent if "cf-ray" in h],
            }
        else:
            # No scripted exchange: the attempt never reached the server, so only the IDs are known.
            reference = {"requestIds": [], "rayIds": []}
        for name, value in reference.items():
            if name in error and name in fields | {"attempts"} and error[name] != value:
                self.problem(f"{label}.{name} is {error[name]!r}; the script gives {value!r}")
        if error["class"] == "SearchOutcomeUnknownError" and exchanges:
            window = exchanges[0]["request"].get("window")
            first = self.start + (window[0] if window else 0)
            expected = iso(first + self.contract.limits["idempotencyKeyRetention"])
            if error.get("retryBefore") != expected:
                self.problem(
                    f"{label}.retryBefore must be {expected}, the first attempt plus 24 hours"
                )

    def check_windows(self) -> None:  # noqa: C901 - one branch per timing rule
        """Check every window against the timing model, step by step."""
        randoms = list(self.scenario.get("random", [0]))
        draws = 0

        def draw() -> float:
            nonlocal draws
            value = randoms[min(draws, len(randoms) - 1)]
            draws += 1
            return float(value)

        first_step = True
        for step in [s["id"] for s in self.scenario["steps"] if "call" in s]:
            exchanges = self.step_exchanges(step)
            retries = conflicts = polls = 0
            previous: float | None = 0.0 if first_step else None
            wait = 0.0
            first_step = False
            for index, exchange in enumerate(exchanges):
                window = exchange["request"].get("window")
                if window is not None and previous is not None:
                    expected = previous + wait
                    if abs(window[0] - expected) > EPSILON:
                        self.problem(
                            f"exchange {exchange['id']}: window starts at {window[0]}; "
                            f"the timing model gives {expected:g}"
                        )
                start = window[0] if window is not None else previous
                reply = exchange["reply"]
                duration = 0.0
                if reply.get("fault") == "timeout":
                    duration = float(exchange["request"].get("timeToHeaders", 0))
                status = reply.get("status")
                previous = None if start is None else start + duration
                if index == len(exchanges) - 1:
                    break
                headers = _headers(reply)
                # A non-2xx reply with a cut-off body is retried (or not) by its status.
                retried_fault = reply.get("fault") in CONNECTION_FAULTS or (
                    reply.get("fault") in RETRY_FAULTS and (status is None or _is_success(status))
                )
                if retried_fault or (status is not None and status >= 500):  # noqa: PLR2004
                    retries += 1
                    wait = self.contract.backoff(retries, draw())
                elif status == 429:  # noqa: PLR2004
                    retries += 1
                    seconds = retry_after_seconds(
                        headers.get("retry-after"), self.server_time(exchanges, index)
                    )
                    jitter = self.contract.limits["retryAfterJitter"][1]
                    wait = (
                        self.contract.backoff(retries, draw())
                        if seconds is None
                        else seconds + jitter * draw()
                    )
                elif status == 409:  # noqa: PLR2004
                    conflicts += 1
                    seconds = retry_after_seconds(
                        headers.get("retry-after"), self.server_time(exchanges, index)
                    )
                    wait = self.contract.conflict(conflicts, seconds or 0.0, draw())
                elif _is_success(status) and self.calls.get(step) in POLLING_CALLS:
                    retries = 0
                    polls += 1
                    wait = self.contract.poll_gap(polls)
                else:
                    retries = 0
                    wait = 0.0


def check(scenario: dict[str, Any], where: str, contract: Contract | None = None) -> list[str]:
    """Return the reference problems of an expanded scenario and each of its cases."""
    contract = contract or Contract()
    problems = ScenarioReferences(contract, scenario, where).check()
    for name, case in scenario.get("cases", {}).items():
        merged = {**scenario, **{k: v for k, v in case.items() if k != "description"}}
        problems.extend(ScenarioReferences(contract, merged, f"{where} case {name}").check())
    return problems
