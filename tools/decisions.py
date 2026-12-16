"""Reference decisions: what an SDK following CONTRACT.md must do with a scenario's script.

`tools/references.py` checks IDs, headers and timing; this module checks the decisions behind them,
from the retry table in CONTRACT.md, "Retries, timeouts and deadlines", and `contract/errors.json`:

- the error class, `type`, `statusCode` and `retryable` the last reply calls for, including
  SearchOutcomeUnknownError after an ambiguous POST /search attempt that ended without a 2xx
  (a complete 2xx that doesn't decode stays UnexpectedResponseError), an untyped ApiError (or a
  RateLimitError for a 429) for a non-2xx body cut off or failing to decompress, and
  UnexpectedResponseError for a complete 2xx text body that isn't JSON or a complete 2xx JSON
  body that isn't an object or has no string `id` where the model needs one; `type` is the body's
  `status` string, an unknown type included;
- every POST /search attempt after the first of a call reuses its key, every attempt after an
  ambiguous one sends `async: true`, and the async-first rule is re-checked before every POST
  attempt of `performSearch`: an attempt is synchronous exactly for one term with the effective
  `requestTimeout`, the remaining `waitTimeout` and the remaining `deadline` all at or above
  serverSynchronousWait + asyncFirstMargin;
- `timeToHeaders` is the smallest of the configured `requestTimeout` (else the default for the
  attempt), the remaining `waitTimeout` of performSearch and waitForSearch (never for
  waitForSearch's first GET), and the remaining `deadline`;
- an expected `value` is what the scripted reply decodes to (`tools/normalise.py`).

A decision the script can't settle (a local error, a wait-call error, a call without exchanges)
is skipped, never guessed. Standard library only.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import TYPE_CHECKING, Any

from tools.common import (
    ROOT,
    CheckError,
    duration_seconds,
    encoded_json,
    headers_delayed_out,
    is_idempotency_conflict,
    load_json,
    load_json_exact,
    new_page,
)
from tools.normalise import Normaliser, mismatches, webhook_event

if TYPE_CHECKING:
    from tools.references import ScenarioReferences


NO_RESPONSE = {"reset-before-write", "reset-after-write", "timeout"}
CUT_OFF = {"truncated-body", "bad-encoding", "short-encoded-body"}
NEVER_RETRIED = {525, 526}
PROVES_NO_SEARCH = {(400, "invalid_body"), (402, "insufficient_credits")}
HTTP_OK = 200
HTTP_UNPROCESSABLE = 422
HTTP_TOO_MANY = 429
HTTP_REDIRECT = 300
HTTP_ERROR = 400
HTTP_SERVER = 500
EPSILON = 1e-6


def server_error_retryable(status: int | None) -> bool:
    """Whether an `ApiError` with this status is retryable: a 5xx (500-599) except 525 and 526."""
    return (
        status is not None
        and HTTP_SERVER <= status < HTTP_SERVER + 100
        and status not in NEVER_RETRIED
    )


def _succeeded_reply(reply: dict[str, Any]) -> bool:
    """Whether a reply is a complete 2xx (a search ID is known from it)."""
    status = reply.get("status")
    return (
        status is not None
        and HTTP_OK <= status < HTTP_REDIRECT
        and reply.get("fault") not in CUT_OFF
        and "delayHeaders" not in reply
    )


WAIT_CALLS = {"op.performSearch", "helper.waitForSearch"}
SEARCH_CALLS = {"op.getSearch", "op.performSearch", "op.startSearch", "helper.waitForSearch"}
WEBHOOK_CALLS = {"helper.verifyWebhook", "helper.verifyWebhook.request"}
# The bytes helper.sampleWebhookBody returns (CONTRACT.md, "Webhooks").
SAMPLE_WEBHOOK_BODY = (
    ROOT / "webhooks" / "bodies" / "server-test" / "full-success-depth-3-v1.1.json"
)
MODEL_OF_CALL = {
    "op.getAccount": "Account",
    "op.listSearches": "SearchPage",
    "helper.iterateSearches": "SearchPage",
    **dict.fromkeys(SEARCH_CALLS, "Search"),
}


def _json_body(reply: dict[str, Any]) -> object:
    body = reply.get("body")
    if isinstance(body, dict) and "json" in body:
        return body["json"]
    if isinstance(body, dict) and "file" in body and str(body["file"]).endswith(".json"):
        return load_json_exact(ROOT / "scenarios" / body["file"])
    encoding = reply.get("encoding")
    if isinstance(encoding, dict):
        return encoded_json(reply)
    return None


def _status_type(reply: dict[str, Any]) -> str | None:
    if reply.get("fault") in CUT_OFF:
        return None
    body = _json_body(reply)
    if isinstance(body, dict) and isinstance(body.get("status"), str):
        return str(body["status"])
    return None


def _text_not_json(reply: dict[str, Any]) -> bool:
    """Whether a reply's complete body is text that isn't JSON (a 2xx like that can't decode)."""
    body = reply.get("body")
    if reply.get("fault") is not None or not isinstance(body, dict) or "text" not in body:
        return False
    try:
        json.loads(body["text"])
    except ValueError:
        return True
    return False


def _undecodable_encoding(reply: dict[str, Any]) -> bool:
    """Whether a complete 2xx names a Content-Encoding that no SDK's stack decodes."""
    if reply.get("fault") is not None or "encoding" in reply:
        return False
    for name, value in reply.get("headers", []):
        if name.lower() == "content-encoding":
            return str(value).strip().lower() not in {"identity", "gzip", "br", "zstd", "deflate"}
    return False


def _seconds(value: object) -> float | None:
    if isinstance(value, dict) and "seconds" in value:
        return duration_seconds(value)
    return None


class Decisions:
    """Checks the decisions in one scenario (with a case merged in)."""

    def __init__(self, refs: ScenarioReferences) -> None:
        """Share the scenario, contract and problem list of the reference checks."""
        self.refs = refs
        self.errors = load_json(ROOT / "contract" / "errors.json")
        self.classes = {entry["name"]: entry for entry in self.errors["classes"]}
        self.normaliser = Normaliser()
        options = refs.scenario.get("client", {}).get("options", {})
        self.request_timeout = _seconds(options.get("requestTimeout"))
        self.steps = {
            call["id"]: call
            for step in refs.scenario["steps"]
            for call in [step, *step.get("parallel", [])]
        }

    def ambiguous(
        self, reply: dict[str, Any], *, timed_out: bool = False, limit: float | None = None
    ) -> bool:
        """Whether a POST /search attempt's reply leaves the outcome unknown (the retry table).

        `limit` is the attempt's time-to-headers limit: delayed headers that reach it are a
        timeout whatever the step ends in.
        """
        fault = reply.get("fault")
        status = reply.get("status", 0)
        if (
            fault in NO_RESPONSE
            or (fault in CUT_OFF and status < HTTP_REDIRECT)
            or headers_delayed_out(reply, timed_out=timed_out, limit=limit)
            or self.refs.body_stalled(reply)
        ):
            return True
        if is_idempotency_conflict(reply):
            return True
        return (
            HTTP_SERVER <= status < HTTP_SERVER + 100
            and status not in NEVER_RETRIED
            and _status_type(reply) != "internal_server"
        )

    def undecodable(self, step: str, reply: dict[str, Any]) -> str | None:
        """Return why a complete 2xx JSON body doesn't decode as the call's model, or None.

        None also when the script can't tell: no JSON body, a fault, or a call without a model.
        """
        model = MODEL_OF_CALL.get(self.steps.get(step, {}).get("call", ""))
        status = reply.get("status")
        if model is None or status is None or not HTTP_OK <= status < HTTP_REDIRECT:
            return None
        if "fault" in reply:
            return None
        body = _json_body(reply)
        if body is None:
            return None
        if not isinstance(body, dict):
            kind = "array" if isinstance(body, list) else type(body).__name__
            return f"the reply's body is a JSON {kind}, not a {model} object"
        try:
            self.normaliser.model(model, body)
        except CheckError as error:
            return f"the reply doesn't decode ({error})"
        return None

    def response_class(
        self, reply: dict[str, Any], *, timed_out: bool, limit: float | None = None
    ) -> str | None:
        """Return the error class a final reply calls for on its own (no POST rule)."""
        fault = reply.get("fault")
        status = reply.get("status")
        if (
            fault == "timeout"
            or headers_delayed_out(reply, timed_out=timed_out, limit=limit)
            or (timed_out and "bodyGap" in reply)
            or self.refs.body_stalled(reply)
        ):
            return "ApiTimeoutError"
        # A 2xx body cut off or failing to decompress is a broken transfer; a non-2xx one keeps its
        # status and loses its type (_status_type), so the status fallbacks below classify it.
        if fault in NO_RESPONSE or (fault in CUT_OFF and (status or 0) < HTTP_REDIRECT):
            return "ApiConnectionError"
        if status is None or status < HTTP_REDIRECT:
            return (
                "UnexpectedResponseError"
                if _text_not_json(reply) or _undecodable_encoding(reply)
                else None
            )
        if status < HTTP_ERROR:
            return "UnexpectedResponseError"
        # A status class (any 429) wins over the body's type (errors.json statusClasses).
        by_status = self.errors["classification"]["statusClasses"].get(str(status))
        if by_status is not None:
            return str(by_status)
        typed = self.errors["types"].get(_status_type(reply) or "")
        return "ApiError" if typed is None else str(typed)

    def _bound_cut(self, step: str, exchanges: list[dict[str, Any]]) -> str | None:
        """Return the class a bound that cut the call's next retry sleep calls for, or None.

        CONTRACT.md, "Retries, timeouts and deadlines": `waitForSearch` raises
        SearchWaitTimeoutError; otherwise an ambiguous POST attempt gives
        SearchOutcomeUnknownError, a known search ID SearchWaitTimeoutError, a cut 429 sleep the
        429's RateLimitError and anything else ApiTimeoutError. None when the script doesn't end
        in a cut sleep (`ScenarioReferences.cut_steps`).
        """
        if step not in self.refs.cut_steps:
            return None
        if self.steps.get(step, {}).get("call") == "helper.waitForSearch":
            return "SearchWaitTimeoutError"
        if self._search_id_known(step, exchanges[:-1]):
            return "SearchWaitTimeoutError"
        posts = [e for e in exchanges if e["request"]["method"] == "POST"]
        if any(self.ambiguous(e["reply"], limit=self.refs.attempt_limit(e)) for e in posts):
            return "SearchOutcomeUnknownError"
        if exchanges[-1]["reply"].get("status") == HTTP_TOO_MANY:
            return "RateLimitError"
        return "ApiTimeoutError"

    def _search_id_known(self, step: str, earlier: list[dict[str, Any]]) -> bool:
        """Whether performSearch holds a search ID: a complete, decodable 2xx from POST /search."""
        if self.steps.get(step, {}).get("call") != "op.performSearch":
            return False
        return any(
            e["request"]["method"] == "POST"
            and _succeeded_reply(e["reply"])
            and not self.refs.body_stalled(e["reply"])
            and self.undecodable(step, e["reply"]) is None
            for e in earlier
        )

    def _bound_cut_checked(
        self, label: str, step: str, error: dict[str, Any], exchanges: list[dict[str, Any]]
    ) -> bool:
        """Check the class of a bound-cut error; True when the step is one."""
        bound = self._bound_cut(step, exchanges)
        if bound is None:
            return False
        if error["class"] != bound:
            self.refs.problem(
                f"{label}.class is {error['class']}; a bound that cuts a retry sleep calls for "
                f"{bound}"
            )
        return True

    def check_stated_retryable(self, label: str, error: dict[str, Any]) -> None:
        """A stated `retryable` is the class's own, for an error no response decides."""
        entry = self.classes.get(error.get("class", ""))
        if entry is None or "retryable" not in error or not isinstance(entry["retryable"], bool):
            return
        if error["retryable"] != entry["retryable"]:
            self.refs.problem(
                f"{label}.retryable is {error['retryable']}; {error['class']} gives "
                f"{entry['retryable']}"
            )

    def check_error(
        self, step: str, error: dict[str, Any], exchanges: list[dict[str, Any]]
    ) -> None:
        """Compare the error class and its classification fields with the script."""
        vector_name = self.steps.get(step, {}).get("args", {}).get("vector")
        if vector_name is not None:
            vector = load_json(ROOT / "webhooks" / "vectors" / f"{vector_name}.json")
            wanted = vector["expect"].get("error", {})
            for name in ("class", "reason"):
                if error.get(name) != wanted.get(name):
                    self.refs.problem(
                        f"expect.steps.{step}.error.{name} is {error.get(name)!r}; "
                        f"vector {vector_name} expects {wanted.get(name)!r}"
                    )
            self.check_stated_retryable(f"expect.steps.{step}.error", error)
            return
        if not exchanges:
            self.check_stated_retryable(f"expect.steps.{step}.error", error)
            return
        label = f"expect.steps.{step}.error"
        timed_out = error["class"] == "ApiTimeoutError"
        last = exchanges[-1]["reply"]
        last_limit = self.refs.attempt_limit(exchanges[-1])
        expected = self.response_class(last, timed_out=timed_out, limit=last_limit)
        if expected is None and self.undecodable(step, last) is not None:
            expected = "UnexpectedResponseError"
        posts = [e for e in exchanges if e["request"]["method"] == "POST"]
        # The outcome rule covers a POST /search that ended without a 2xx; a complete 2xx that
        # doesn't decode stays an UnexpectedResponseError carrying the key (review).
        complete_2xx = (
            HTTP_OK <= (last.get("status") or 0) < HTTP_REDIRECT
            and "fault" not in last
            and not headers_delayed_out(last, timed_out=timed_out, limit=last_limit)
            and not self.refs.body_stalled(last)
        )
        if posts and exchanges[-1]["request"]["method"] == "POST" and not complete_2xx:
            proved = (last.get("status"), _status_type(last)) in PROVES_NO_SEARCH or (
                last.get("status") == HTTP_UNPROCESSABLE and _status_type(last) is not None
            )
            if (
                any(
                    self.ambiguous(
                        e["reply"],
                        timed_out=timed_out and e is exchanges[-1],
                        limit=self.refs.attempt_limit(e),
                    )
                    for e in posts
                )
                and not proved
            ):
                expected = "SearchOutcomeUnknownError"
        known = self.search_known(step, exchanges)
        if (
            self._bound_cut_checked(label, step, error, exchanges)
            or expected is None
            or error["class"] in {"SearchWaitTimeoutError", "SearchDeletedError"}
        ):
            self._check_classification(label, error, last, known=known)
            return
        if error["class"] != expected:
            self.refs.problem(f"{label}.class is {error['class']}; the script calls for {expected}")
            return
        self._check_classification(label, error, last, known=known)

    def search_known(self, step: str, exchanges: list[dict[str, Any]]) -> bool:
        """Whether the step's error is performSearch's, raised once the search ID is known.

        True when the call's POST /search got its 2xx before the failing request.
        """
        return self._search_id_known(step, exchanges[:-1])

    def retryable(self, error_class: str, status: int | None, *, search_known: bool) -> bool:
        """Return the `retryable` an error of this class gets.

        The class's own, unless performSearch raises it once the search ID is known: calling
        performSearch again would create and charge a second search (CONTRACT.md, "Errors").
        """
        if search_known:
            return False
        retryable = self.classes[error_class]["retryable"]
        if isinstance(retryable, bool):
            return retryable
        return server_error_retryable(status)

    def classification(
        self, error_class: str, last: dict[str, Any], *, search_known: bool = False
    ) -> dict[str, Any]:
        """Return the `retryable`, `statusCode` and `type` an error of this class gets.

        `statusCode` and `type` only when the class has the field and the last reply gives one;
        `type` is the body's `status` string, an unknown type included.
        """
        fields = self.refs.contract.fields.get(error_class, set())
        status = last.get("status")
        out: dict[str, Any] = {
            "retryable": self.retryable(error_class, status, search_known=search_known)
        }
        if "statusCode" in fields and status is not None:
            out["statusCode"] = status
        wire_type = _status_type(last)
        if "type" in fields and wire_type is not None:
            out["type"] = wire_type
        return out

    def _check_classification(
        self, label: str, error: dict[str, Any], last: dict[str, Any], *, known: bool
    ) -> None:
        fields = self.refs.contract.fields.get(error["class"], set())
        status = last.get("status")
        retryable = self.retryable(error["class"], status, search_known=known)
        if error["retryable"] != retryable:
            self.refs.problem(
                f"{label}.retryable is {error['retryable']}; {error['class']} gives {retryable}"
            )
        if "statusCode" in error and "statusCode" in fields and error["statusCode"] != status:
            self.refs.problem(
                f"{label}.statusCode is {error['statusCode']}; the last reply is {status}"
            )
        if "type" in error and "type" in fields:
            # The body's status when it is a string, an unknown type included (errors.json fields).
            wire_type = _status_type(last)
            if error["type"] != wire_type:
                self.refs.problem(
                    f"{label}.type is {error['type']!r}; the last reply gives {wire_type!r}"
                )

    def check_posts(self, step: str, exchanges: list[dict[str, Any]], *, timed_out: bool) -> None:
        """Check key reuse and `async` across one call's POST /search attempts.

        The async-first rule is re-checked before every attempt (CONTRACT.md, "Searching and
        waiting"), so a retry of a one-term search switches to `async: true` once the remaining
        `waitTimeout` or deadline drops below the threshold, even after an attempt that wasn't
        ambiguous.
        """
        posts = [
            e
            for e in exchanges
            if e["request"]["method"] == "POST" and e["request"]["path"] == "/search"
        ]
        if not posts:
            return
        call = self.steps.get(step, {})
        first = posts[0]
        ambiguous = False
        for index, attempt in enumerate(posts):
            request = attempt["request"]
            if index > 0 and (
                request.get("sameIdempotencyKeyAs") != first["id"]
                and request.get("headers", {}).get("required", {}).get("Idempotency-Key")
                != first["request"].get("headers", {}).get("required", {}).get("Idempotency-Key")
            ):
                self.refs.problem(
                    f"exchange {attempt['id']}: a retry must reuse {first['id']}'s key"
                )
            sent = (request.get("body") or {}).get("json", {}).get("async")
            if ambiguous:
                if sent is not True:
                    self.refs.problem(
                        f"exchange {attempt['id']}: after an ambiguous attempt, POST sends async "
                        "true"
                    )
            else:
                expected = self.expected_async(call, attempt, exchanges)
                if expected is not None and sent is not expected:
                    which = "the first POST" if index == 0 else f"POST attempt {index + 1}"
                    self.refs.problem(
                        f"exchange {attempt['id']}: {which} sends async {sent}; "
                        f"the contract gives {expected}"
                    )
            ambiguous = ambiguous or self.ambiguous(
                attempt["reply"],
                timed_out=timed_out and attempt is exchanges[-1],
                limit=self.refs.attempt_limit(attempt),
            )

    def expected_async(
        self, call: dict[str, Any], attempt: dict[str, Any], exchanges: list[dict[str, Any]]
    ) -> bool | None:
        """Return the `async` a POST attempt sends when no earlier attempt was ambiguous.

        None when the call isn't a search, or when a retry's remaining bounds can't be derived
        (no windows).
        """
        if call.get("call") == "op.startSearch":
            return True
        if call.get("call") != "op.performSearch":
            return None
        limits = self.refs.contract.limits
        threshold = limits["serverSynchronousWait"] + limits["asyncFirstMargin"]
        terms = call.get("args", {}).get("terms", [])
        one_term = isinstance(terms, str) or len(terms) == 1  # a bare string is one term
        if not one_term:
            return True
        remaining = self.remaining_bounds(attempt, exchanges)
        if remaining is None:
            return None
        bounds = [self.request_timeout, *remaining]
        return not all(bound is None or bound >= threshold for bound in bounds)

    def remaining_bounds(
        self, exchange: dict[str, Any], exchanges: list[dict[str, Any]], *, wait: bool = True
    ) -> list[float] | None:
        """Return the call's bounds left when an attempt is sent: `waitTimeout` and `deadline`.

        `waitTimeout` (given, else its default) bounds performSearch and waitForSearch, unless
        `wait` is False; the `deadline` argument bounds any call. Both count from the call's
        start, its first exchange's window start. None when the attempt isn't the call's first
        and the windows that would place it are missing.
        """
        step = exchange.get("step") or ""
        call = self.steps.get(step, {})
        args = call.get("args", {})
        first = next((e for e in exchanges if e.get("step") == step), exchange)
        if call.get("call") == "helper.iterateSearches":
            # Each page is a call, so its deadline counts from the page's first attempt.
            own = [e for e in exchanges if e.get("step") == step]
            index = next((i for i, e in enumerate(own) if e is exchange), 0)
            while index and not new_page(own[index - 1], own[index]):
                index -= 1
            first = own[index] if own else exchange
        bounds = [_seconds(args.get("deadline"))]
        if wait and call.get("call") in WAIT_CALLS:
            given = _seconds(args.get("waitTimeout"))
            bounds.append(self.refs.contract.options["waitTimeout"] if given is None else given)
        if first is exchange:
            elapsed = 0.0
        else:
            window = exchange["request"].get("window")
            start = first["request"].get("window")
            if window is None or start is None:
                return None
            elapsed = float(window[0]) - float(start[0])
        return [bound - elapsed for bound in bounds if bound is not None]

    def time_to_headers(self, exchange: dict[str, Any], exchanges: list[dict[str, Any]]) -> float:
        """Return the time-to-headers limit the contract gives an attempt.

        The first GET of waitForSearch isn't capped by `waitTimeout`, only by `requestTimeout`
        and the deadline, so a `waitTimeout` of 0 still reads one search (CONTRACT.md,
        "Searching and waiting").
        """
        request = exchange["request"]
        step = exchange.get("step") or ""
        first_wait_get = (
            self.steps.get(step, {}).get("call") == "helper.waitForSearch"
            and next((e for e in exchanges if e.get("step") == step), None) is exchange
        )
        defaults = self.refs.contract.options["requestTimeout"]
        synchronous = (
            request["method"] == "POST"
            and (request.get("body") or {}).get("json", {}).get("async") is False
        )
        limit = self.request_timeout or (
            defaults["synchronousPerformSearchPost"] if synchronous else defaults["other"]
        )
        remaining = self.remaining_bounds(exchange, exchanges, wait=not first_wait_get)
        return float(min([limit, *(remaining or [])]))

    def check_time_to_headers(self, exchanges: list[dict[str, Any]]) -> None:
        """Check each attempt's time-to-headers limit against the options, defaults and bounds.

        The limit is the configured `requestTimeout` or the attempt's default, capped by the
        remaining `waitTimeout` (except on waitForSearch's first GET) and deadline (CONTRACT.md,
        "Retries, timeouts and deadlines").
        """
        for exchange in exchanges:
            request = exchange["request"]
            if "timeToHeaders" not in request:
                continue
            expected = self.time_to_headers(exchange, exchanges)
            if abs(request["timeToHeaders"] - expected) > EPSILON:
                self.refs.problem(
                    f"exchange {exchange['id']}: timeToHeaders is {request['timeToHeaders']}; "
                    f"the options give {expected:g}"
                )

    def history_pages(
        self, step: str, exchanges: list[dict[str, Any]]
    ) -> list[dict[str, Any]] | None:
        """Return the pages a successful iterateSearches walk read, checking how it walked.

        Pages are requested in turn from the start page, and the walk stops on the first page
        shorter than `count` by its length on the wire, however many of its items were new
        (CONTRACT.md, "History"). None when a page doesn't decode: the call fails as a whole.
        """
        args = self.steps.get(step, {}).get("args", {})
        count = int(args.get("count", self.refs.contract.iterate_searches_count))
        pages = [e for e in exchanges if e["reply"].get("status") == HTTP_OK]
        start = args.get("page", 1)
        if not isinstance(start, int):
            # A binding (an earlier error's page): the walk starts where the script's first page is.
            first = pages[0]["request"].get("query", {}).get("page", "1") if pages else "1"
            start = int(first)
        page_number = start
        out = []
        for index, exchange in enumerate(pages):
            reason = self.undecodable(step, exchange["reply"])
            if reason is not None:
                self.refs.problem(
                    f"expect.steps.{step}.value: exchange {exchange['id']}: {reason}, so the walk "
                    "raises UnexpectedResponseError"
                )
                return None
            body = _json_body(exchange["reply"])
            results = body.get("results") if isinstance(body, dict) else None
            results = results if isinstance(results, list) else []
            sent = exchange["request"].get("query", {}).get("page")
            if sent is not None and sent != str(page_number):
                self.refs.problem(
                    f"exchange {exchange['id']}: asks for page {sent}; the walk is at page "
                    f"{page_number}"
                )
            full = len(results) >= count
            last = index == len(pages) - 1
            if not last and not full:
                self.refs.problem(
                    f"exchange {exchange['id']}: page {page_number} holds {len(results)} of "
                    f"{count} items, which ends the walk; the script asks for another page"
                )
            if last and full:
                self.refs.problem(
                    f"exchange {exchange['id']}: page {page_number} is full ({count} items on "
                    "the wire), so the walk asks for the next page"
                )
            out.append(body if isinstance(body, dict) else {})
            page_number += 1
        return out

    def history_items(
        self, step: str, exchanges: list[dict[str, Any]]
    ) -> list[dict[str, Any]] | None:
        """Return the items an iterateSearches walk yields: each ID once, in page order."""
        pages = self.history_pages(step, exchanges)
        if pages is None:
            return None
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for page in pages:
            for item in page.get("results", []):
                if item["id"] not in seen:
                    seen.add(item["id"])
                    items.append(self.normaliser.model("SearchSummary", item))
        return items

    def check_value(self, step: str, value: object, exchanges: list[dict[str, Any]]) -> None:
        """Compare an expected value with what the scripted reply or vector decodes to."""
        call = self.steps.get(step, {})
        concept = call.get("call")
        decoded: object
        if concept in WEBHOOK_CALLS and "vector" in call.get("args", {}):
            vector = load_json(ROOT / "webhooks" / "vectors" / f"{call['args']['vector']}.json")
            decoded = webhook_event(base64.b64decode(vector["body"]["base64"]), self.normaliser)
        elif concept == "helper.sampleWebhookBody":
            decoded = {"sha256": hashlib.sha256(SAMPLE_WEBHOOK_BODY.read_bytes()).hexdigest()}
        elif concept == "helper.iterateSearches":
            items = self.history_items(step, exchanges)
            if items is None:
                return
            decoded = items
        elif concept in MODEL_OF_CALL and exchanges:
            reason = self.undecodable(step, exchanges[-1]["reply"])
            if reason is not None:
                self.refs.problem(
                    f"expect.steps.{step}.value: {reason}, so the step raises "
                    "UnexpectedResponseError"
                )
                return
            body = _json_body(exchanges[-1]["reply"])
            if not isinstance(body, dict):
                return
            decoded = self.normaliser.model(MODEL_OF_CALL[concept], body)
        else:
            return
        for problem in mismatches(decoded, value, f"expect.steps.{step}.value"):
            self.refs.problem(f"{problem} (decoded from the script)")
