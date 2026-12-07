"""Reference decisions: what an SDK following CONTRACT.md must do with a scenario's script.

`tools/references.py` checks IDs, headers and timing; this module checks the decisions behind them,
from the retry table in CONTRACT.md, "Retries, timeouts and deadlines", and `contract/errors.json`:

- the error class, `type`, `statusCode` and `retryable` the last reply calls for, including
  SearchOutcomeUnknownError after an ambiguous POST /search attempt, an untyped ApiError (or a
  RateLimitError for a 429) for a non-2xx body cut off or failing to decompress, and
  UnexpectedResponseError for a complete 2xx text body that isn't JSON or a complete 2xx JSON
  body that isn't an object or has no `id` where the model needs one; `type` is the body's
  `status` string, an unknown type included;
- every POST /search attempt after the first of a call reuses its key, every attempt after an
  ambiguous one sends `async: true`, and the first POST of `performSearch` is synchronous exactly
  for one term with every effective bound at or above serverSynchronousWait + asyncFirstMargin;
- `timeToHeaders` is the configured `requestTimeout`, else the default for the attempt, or the
  call's remaining `deadline` when that is lower;
- an expected `value` is what the scripted reply decodes to (`tools/normalise.py`).

A decision the script can't settle (a local error, a wait-call error, a call without exchanges)
is skipped, never guessed. Standard library only.
"""

from __future__ import annotations

import base64
import itertools
import json
from typing import TYPE_CHECKING, Any

from tools.common import ROOT, CheckError, load_json
from tools.normalise import Normaliser, mismatches, webhook_event

if TYPE_CHECKING:
    from tools.references import ScenarioReferences

NO_RESPONSE = {"reset-before-write", "reset-after-write", "timeout"}
CUT_OFF = {"truncated-body", "bad-encoding"}
NEVER_RETRIED = {525, 526}
PROVES_NO_SEARCH = {(400, "invalid_body"), (402, "insufficient_credits")}
HTTP_OK = 200
HTTP_UNPROCESSABLE = 422
HTTP_CONFLICT = 409
HTTP_TOO_MANY = 429
HTTP_REDIRECT = 300
HTTP_ERROR = 400
HTTP_SERVER = 500
EPSILON = 1e-6
SEARCH_CALLS = {"op.getSearch", "op.performSearch", "op.startSearch", "helper.waitForSearch"}
WEBHOOK_CALLS = {"helper.verifyWebhook", "helper.verifyWebhook.request"}
MODEL_OF_CALL = {
    "op.getAccount": "Account",
    "op.listSearches": "SearchPage",
    **dict.fromkeys(SEARCH_CALLS, "Search"),
}


def _json_body(reply: dict[str, Any]) -> object:
    body = reply.get("body")
    if isinstance(body, dict) and "json" in body:
        return body["json"]
    if isinstance(body, dict) and "file" in body and str(body["file"]).endswith(".json"):
        return load_json(ROOT / "scenarios" / body["file"])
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


def _seconds(value: object) -> float | None:
    if isinstance(value, dict) and "seconds" in value:
        return float(value["seconds"])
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

    def ambiguous(self, reply: dict[str, Any], *, timed_out: bool = False) -> bool:
        """Whether a POST /search attempt's reply leaves the outcome unknown (the retry table)."""
        fault = reply.get("fault")
        status = reply.get("status", 0)
        if (
            fault in NO_RESPONSE
            or (fault in CUT_OFF and status < HTTP_REDIRECT)
            or (timed_out and "delayHeaders" in reply)
        ):
            return True
        if status == HTTP_CONFLICT:
            return True
        return (
            status >= HTTP_SERVER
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

    def response_class(self, reply: dict[str, Any], *, timed_out: bool) -> str | None:
        """Return the error class a final reply calls for on its own (no POST rule)."""
        fault = reply.get("fault")
        status = reply.get("status")
        if fault == "timeout" or (timed_out and ("delayHeaders" in reply or "bodyGap" in reply)):
            return "ApiTimeoutError"
        # A 2xx body cut off or failing to decompress is a broken transfer; a non-2xx one keeps its
        # status and loses its type (_status_type), so the status fallbacks below classify it.
        if fault in NO_RESPONSE or (fault in CUT_OFF and (status or 0) < HTTP_REDIRECT):
            return "ApiConnectionError"
        if status is None or status < HTTP_REDIRECT:
            return "UnexpectedResponseError" if _text_not_json(reply) else None
        if status < HTTP_ERROR:
            return "UnexpectedResponseError"
        typed = self.errors["types"].get(_status_type(reply) or "")
        if typed is not None:
            return str(typed)
        return str(self.errors["classification"]["statusFallbacks"].get(str(status), "ApiError"))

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
            return
        if not exchanges:
            return
        label = f"expect.steps.{step}.error"
        timed_out = error["class"] == "ApiTimeoutError"
        last = exchanges[-1]["reply"]
        expected = self.response_class(last, timed_out=timed_out)
        if expected is None and self.undecodable(step, last) is not None:
            expected = "UnexpectedResponseError"
        posts = [e for e in exchanges if e["request"]["method"] == "POST"]
        if posts and exchanges[-1]["request"]["method"] == "POST":
            proved = (last.get("status"), _status_type(last)) in PROVES_NO_SEARCH or (
                last.get("status") == HTTP_UNPROCESSABLE and _status_type(last) is not None
            )
            if any(self.ambiguous(e["reply"], timed_out=timed_out) for e in posts) and not proved:
                expected = "SearchOutcomeUnknownError"
        if expected is None or error["class"] in {"SearchWaitTimeoutError", "SearchDeletedError"}:
            return
        if error["class"] != expected:
            self.refs.problem(f"{label}.class is {error['class']}; the script calls for {expected}")
            return
        self._check_classification(label, error, last)

    def _check_classification(
        self, label: str, error: dict[str, Any], last: dict[str, Any]
    ) -> None:
        fields = self.refs.contract.fields.get(error["class"], set())
        status = last.get("status")
        retryable = self.classes[error["class"]]["retryable"]
        if not isinstance(retryable, bool):
            retryable = status is not None and status >= HTTP_SERVER and status not in NEVER_RETRIED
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
        """Check key reuse and `async` across one call's POST /search attempts."""
        posts = [
            e
            for e in exchanges
            if e["request"]["method"] == "POST" and e["request"]["path"] == "/search"
        ]
        if not posts:
            return
        call = self.steps.get(step, {})
        first = posts[0]
        body = (first["request"].get("body") or {}).get("json", {})
        expected_first = self.first_async(call)
        if expected_first is not None and body.get("async") is not expected_first:
            self.refs.problem(
                f"exchange {first['id']}: the first POST sends async {body.get('async')}; "
                f"the contract gives {expected_first}"
            )
        ambiguous = False
        for previous, attempt in itertools.pairwise(posts):
            ambiguous = ambiguous or self.ambiguous(previous["reply"], timed_out=timed_out)
            request = attempt["request"]
            if request.get("sameIdempotencyKeyAs") != first["id"] and request.get(
                "headers", {}
            ).get("required", {}).get("Idempotency-Key") != first["request"].get("headers", {}).get(
                "required", {}
            ).get("Idempotency-Key"):
                self.refs.problem(
                    f"exchange {attempt['id']}: a retry must reuse {first['id']}'s key"
                )
            sent = (request.get("body") or {}).get("json", {})
            if ambiguous and sent.get("async") is not True:
                self.refs.problem(
                    f"exchange {attempt['id']}: after an ambiguous attempt, POST sends async true"
                )

    def first_async(self, call: dict[str, Any]) -> bool | None:
        """Return the `async` a call's first POST sends, or None when the call isn't a search."""
        if call.get("call") == "op.startSearch":
            return True
        if call.get("call") != "op.performSearch":
            return None
        limits = self.refs.contract.limits
        threshold = limits["serverSynchronousWait"] + limits["asyncFirstMargin"]
        args = call.get("args", {})
        bounds = [
            _seconds(args.get("waitTimeout")),
            _seconds(args.get("deadline")),
            self.request_timeout,
        ]
        terms = args.get("terms", [])
        one_term = isinstance(terms, str) or len(terms) == 1  # a bare string is one term
        return not (one_term and all(bound is None or bound >= threshold for bound in bounds))

    def remaining_deadline(
        self, exchange: dict[str, Any], exchanges: list[dict[str, Any]]
    ) -> float | None:
        """Return the call's deadline left when an attempt is sent, or None without one.

        The `deadline` argument counts from the call's start, which is its first exchange's
        window start; without windows the remaining time can't be derived.
        """
        step = exchange.get("step")
        deadline = _seconds(self.steps.get(step or "", {}).get("args", {}).get("deadline"))
        window = exchange["request"].get("window")
        first = next((e for e in exchanges if e.get("step") == step), exchange)
        start = first["request"].get("window")
        if deadline is None or window is None or start is None:
            return None
        return deadline - (float(window[0]) - float(start[0]))

    def check_time_to_headers(self, exchanges: list[dict[str, Any]]) -> None:
        """Check each attempt's time-to-headers limit against the options, defaults and deadline."""
        defaults = self.refs.contract.options["requestTimeout"]
        for exchange in exchanges:
            request = exchange["request"]
            if "timeToHeaders" not in request:
                continue
            synchronous = (
                request["method"] == "POST"
                and (request.get("body") or {}).get("json", {}).get("async") is False
            )
            expected = self.request_timeout or (
                defaults["synchronousPerformSearchPost"] if synchronous else defaults["other"]
            )
            remaining = self.remaining_deadline(exchange, exchanges)
            if remaining is not None:
                expected = min(expected, remaining)
            if abs(request["timeToHeaders"] - expected) > EPSILON:
                self.refs.problem(
                    f"exchange {exchange['id']}: timeToHeaders is {request['timeToHeaders']}; "
                    f"the options give {expected:g}"
                )

    def check_value(self, step: str, value: object, exchanges: list[dict[str, Any]]) -> None:
        """Compare an expected value with what the scripted reply or vector decodes to."""
        call = self.steps.get(step, {})
        concept = call.get("call")
        decoded: object
        if concept in WEBHOOK_CALLS and "vector" in call.get("args", {}):
            vector = load_json(ROOT / "webhooks" / "vectors" / f"{call['args']['vector']}.json")
            decoded = webhook_event(base64.b64decode(vector["body"]["base64"]), self.normaliser)
        elif concept == "helper.iterateSearches":
            items: list[Any] = []
            seen: set[str] = set()
            for exchange in exchanges:
                page = (
                    _json_body(exchange["reply"])
                    if exchange["reply"].get("status") == HTTP_OK
                    else None
                )
                for item in (page or {}).get("results", []) if isinstance(page, dict) else []:
                    if item["id"] not in seen:
                        seen.add(item["id"])
                        items.append(self.normaliser.model("SearchSummary", item))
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
