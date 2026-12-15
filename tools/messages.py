"""Render the error messages contract/errors.json defines and check scenarios' message parts.

A scenario's `messageContains` and `messageNotContains` are substrings of the message an SDK
builds from errors.json's templates, untyped shapes, call forms and request-ID sentence. This
module renders that message from the script with one SDK's names (Python's, `REFERENCE`), fills the
expectation's `{concept}` and `{call.<name>}` parts the same way, and reports a part the rendered
message doesn't hold, or holds when it mustn't. Where errors.json has no message for a situation
(a connection error, a redirect, local errors), only the request-ID sentence is rendered, and only
parts that name a request or Ray ID are checked against it. It also checks that each call form
names the SDK's own call and input (names.json). Standard library only.
"""

from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from tools.common import ROOT, encoded_json, is_idempotency_conflict, load_json, reply_headers

if TYPE_CHECKING:
    from tools.references import ScenarioReferences

REFERENCE = "python"
PLACEHOLDER = re.compile(r"\{([A-Za-z]+(?:\.[A-Za-z0-9_]+)*)\}")
# The names.json rows each call form must name in its language.
CALL_FORM_NAMES = {
    "performSearchWithKey": ("op.performSearch", "input.idempotencyKey"),
    "waitForSearch": ("helper.waitForSearch",),
}
CONNECTION_FAULTS = {"reset-before-write", "reset-after-write", "timeout"}
CUT_OFF = {"truncated-body", "bad-encoding", "short-encoded-body"}
NO_TEMPLATE = {
    "ApiConnectionError",
    "ApiTimeoutError",
    "ConfigurationError",
    "InvalidArgumentError",
    "WebhookVerificationError",
    "WebhookMalformedBodyError",
    "WebhookBodyTooLargeError",
}
HTTP_REDIRECT = 300
HTTP_ERROR = 400
# The first request each call sends, for the message of a call that sent none.
CALL_REQUESTS = {
    "op.getAccount": ("GET", "/account"),
    "op.listSearches": ("GET", "/search"),
    "op.getSearch": ("GET", "/search/{searchId}"),
    "op.deleteSearch": ("DELETE", "/search/{searchId}"),
    "helper.waitForSearch": ("GET", "/search/{searchId}"),
}
# Classes whose own message names the search already, or that prove it gone: no sentence sending
# the caller to waitForSearch (CONTRACT.md, "Message templates").
SEARCH_NAMED = {"SearchWaitTimeoutError", "SearchDeletedError", "NotFoundError"}
# Errors of a call that sent no request, or that no search belongs to.
NO_SEARCH_SENTENCE = {
    "ConfigurationError",
    "InvalidArgumentError",
    "SearchOutcomeUnknownError",
    "WebhookVerificationError",
    "WebhookMalformedBodyError",
    "WebhookBodyTooLargeError",
}
SEARCH_ID_OR_RAY = re.compile(r"^(req_|8f|Request IDs: |No request ID; |No response; )")


def _symbols() -> dict[str, dict[str, str]]:
    rows = load_json(ROOT / "contract" / "names.json")["rows"]
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        for lang, cell in row.get("cells", {}).items():
            if isinstance(cell, dict) and "symbol" in cell:
                out.setdefault(row["id"], {})[lang] = str(cell["symbol"]).rsplit(".", 1)[-1]
    return out


class Messages:
    """errors.json's message parts, with one language's names filled in."""

    def __init__(self, language: str = REFERENCE) -> None:
        """Read errors.json and names.json."""
        self.language = language
        self.errors = load_json(ROOT / "contract" / "errors.json")
        self.templates = {name: entry["text"] for name, entry in self.errors["templates"].items()}
        self.forms = {k: v for k, v in self.errors["callForms"].items() if k != "$comment"}
        self.symbols = _symbols()

    def fill(self, text: str, values: dict[str, Any]) -> str:
        """Fill a template's placeholders: values first, then call forms and names.json names."""

        def replace(match: re.Match[str]) -> str:
            name = match.group(1)
            if name in values:
                return str(values[name])
            if name.startswith("call.") and name[5:] in self.forms:
                return self.fill(self.forms[name[5:]][self.language], values)
            symbol = self.symbols.get(name, {}).get(self.language)
            return symbol if symbol is not None else match.group(0)

        return PLACEHOLDER.sub(replace, text)

    def call_form_problems(self) -> list[str]:
        """Each call form exists in every language and names that language's call and input."""
        problems = []
        languages = load_json(ROOT / "contract" / "names.json")["languages"]
        for name, rows in CALL_FORM_NAMES.items():
            forms = self.forms.get(name, {})
            for lang in languages:
                form = forms.get(lang)
                if form is None:
                    problems.append(f"contract/errors.json callForms.{name} has no {lang} form")
                    continue
                for row in rows:
                    symbol = self.symbols.get(row, {}).get(lang)
                    if symbol is not None and symbol not in form:
                        problems.append(
                            f"contract/errors.json callForms.{name}.{lang} doesn't name {symbol}"
                        )
        for name in self.forms:
            if name not in CALL_FORM_NAMES:
                problems.append(f"contract/errors.json callForms.{name} has no names check")
        return problems


def _host(url: object) -> str | None:
    """Return the host of a literal URL, or None for a placeholder such as `$mockBaseUrl`."""
    if not isinstance(url, str) or url.startswith("$"):
        return None
    return urlsplit(url).hostname


def _names_injected_redirect(error: dict[str, Any]) -> bool:
    """Whether an expectation's message parts are the injected-redirect message's."""
    return any(
        "{sentHost}" in part or "{finalHost}" in part or "followed a redirect" in part
        for part in error.get("messageContains", [])
    )


def _headers(reply: dict[str, Any]) -> dict[str, str]:
    return reply_headers(reply)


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
    if status is not None and status < HTTP_REDIRECT:
        return None
    return _body_ray_id(body)


def reply_ray_id(reply: dict[str, Any]) -> str | None:
    """Return a reply's Ray ID: its usable CF-Ray header, else a 300+ body's `ray_id`."""
    return _ray_id(_headers(reply), _json(reply), reply.get("status"))


class MessageCheck:
    """Renders the message one error expectation calls for and checks its message parts."""

    def __init__(self, refs: ScenarioReferences, messages: Messages) -> None:
        """Share the reference checks' scenario and problem list."""
        self.refs = refs
        self.messages = messages

    def check(self, step: str, error: dict[str, Any], exchanges: list[dict[str, Any]]) -> None:
        """Compare an error's messageContains and messageNotContains with its message."""
        wants = error.get("messageContains", [])
        refuses = error.get("messageNotContains", [])
        if not exchanges:
            self.check_not_sent(step, error)
            return
        if not (wants or refuses):
            return
        attempts = self.refs.failing_attempts(exchanges)
        values = self.values(error, exchanges, attempts)
        suffix = self.suffix(values, attempts)
        known = self.search_known_sentence(step, error, exchanges, values)
        tail = suffix if known is None else f"{known} {suffix}"
        main = self.main(error, exchanges, values)
        label = f"expect.steps.{step}.error"
        if main is None:
            # No template for this situation: only the closing sentences are known.
            for part in wants:
                filled = self.messages.fill(part, values)
                if (
                    SEARCH_ID_OR_RAY.match(filled)
                    or (known is not None and filled.startswith("Search "))
                ) and filled not in tail:
                    self.refs.problem(
                        f"{label}.messageContains {part!r} isn't in the closing sentences {tail!r}"
                    )
            return
        # One attempt reads "1 attempt" (CONTRACT.md, "Message rules"); only the message is
        # rewritten, never an expectation's parts.
        message = re.sub(r"\b1 attempts\b", "1 attempt", f"{main} {tail}")
        for part in wants:
            filled = self.messages.fill(part, values)
            if filled not in message:
                self.refs.problem(
                    f"{label}.messageContains {part!r} isn't in the message errors.json gives: "
                    f"{message!r}"
                )
        for part in refuses:
            filled = self.messages.fill(part, values)
            if filled in message:
                self.refs.problem(
                    f"{label}.messageNotContains {part!r} is in the message errors.json gives: "
                    f"{message!r}"
                )

    def check_not_sent(self, step: str, error: dict[str, Any]) -> None:
        """Check the message of a call that sent nothing: `attempts` 0 ends in `suffix.notSent`."""
        from tools.decisions import Decisions  # noqa: PLC0415 - imports references

        if error.get("attempts") != 0:
            return
        call = Decisions(self.refs).steps.get(step, {})
        request = CALL_REQUESTS.get(call.get("call", ""))
        if request is None:
            return
        try:
            path = request[1].format(**call.get("args", {}))
        except KeyError:
            return
        sentence = self.messages.fill(
            self.messages.templates["suffix.notSent"], {"method": request[0], "path": path}
        )
        label = f"expect.steps.{step}.error"
        for part in error.get("messageContains", []):
            if part.startswith("No request was sent") and part != sentence:
                self.refs.problem(f"{label}.messageContains {part!r} isn't {sentence!r}")
        for part in error.get("messageNotContains", []):
            if part in sentence:
                self.refs.problem(
                    f"{label}.messageNotContains {part!r} is in the sentence errors.json gives: "
                    f"{sentence!r}"
                )

    def values(
        self,
        error: dict[str, Any],
        exchanges: list[dict[str, Any]],
        attempts: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Return the placeholder values the script gives."""
        from tools.references import iso, retry_after_seconds  # noqa: PLC0415 - imports this

        last = exchanges[-1]
        reply = last["reply"]
        headers = _headers(reply)
        body = _json(reply)
        values: dict[str, Any] = {
            "statusCode": reply.get("status"),
            "attempts": len(attempts),
            "method": last["request"]["method"],
            "path": last["request"]["path"],
        }
        if "content-type" in headers:
            values["contentType"] = headers["content-type"]
        if isinstance(body, dict):
            for key in ("message", "error_code"):
                if key in body:
                    values[f"body.{key}"] = body[key]
        values.update(self.hosts(headers))
        ray = _ray_id(headers, body, reply.get("status"))
        if ray is not None:
            values["rayId"] = ray
        index = exchanges.index(last)
        seconds = retry_after_seconds(
            headers.get("retry-after"), self.refs.server_time(exchanges, index)
        )
        if seconds is not None:
            values["retryAfterSeconds"] = math.ceil(seconds)
        sent_key = self.key(error, exchanges)
        if sent_key is not None:
            values["idempotencyKey"] = sent_key
        if "searchId" in error:
            values["searchId"] = error["searchId"]
        elif (found := self.found_search_id(body, exchanges)) is not None:
            values["searchId"] = found
        first = exchanges[0]["request"].get("window")
        start = self.refs.start + (first[0] if first else 0)
        values["retryBefore"] = iso(start + self.refs.contract.limits["idempotencyKeyRetention"])
        return values

    def found_search_id(self, body: object, exchanges: list[dict[str, Any]]) -> str | None:
        """Return the last reply's body ID, else the ID of the call's 2xx POST /search."""
        if isinstance(body, dict) and isinstance(body.get("id"), str):
            return str(body["id"])
        return self.created_search_id(exchanges)

    @staticmethod
    def created_search_id(exchanges: list[dict[str, Any]]) -> str | None:
        """Return the ID in the 2xx body of the call's POST /search, when the script has one."""
        for exchange in exchanges:
            reply = exchange["reply"]
            status = reply.get("status")
            if exchange["request"]["method"] != "POST" or status is None or status >= HTTP_REDIRECT:
                continue
            body = _json(reply)
            if isinstance(body, dict) and isinstance(body.get("id"), str):
                return str(body["id"])
        return None

    def search_known_sentence(
        self,
        step: str,
        error: dict[str, Any],
        exchanges: list[dict[str, Any]],
        values: dict[str, Any],
        *,
        keep_call: bool = False,
    ) -> str | None:
        """Return `suffix.searchKnown` for a performSearch error raised once the search ID is known.

        `keep_call` leaves `{call.waitForSearch}` unfilled, as an expectation's part carries it.
        None for any other error, and for the classes whose own messages already name the search or
        that prove it gone (`SEARCH_NAMED`).
        """
        from tools.decisions import Decisions  # noqa: PLC0415 - imports references

        if error["class"] in SEARCH_NAMED or error["class"] in NO_SEARCH_SENTENCE:
            return None
        if not Decisions(self.refs).search_known(step, exchanges) or "searchId" not in values:
            return None
        filled = {**values, "call.waitForSearch": "{call.waitForSearch}"} if keep_call else values
        return self.messages.fill(self.messages.templates["suffix.searchKnown"], filled)

    def hosts(self, headers: dict[str, str]) -> dict[str, str]:
        """Return the redirect hosts the script names literally; the others stay placeholders."""
        base = self.refs.scenario.get("client", {}).get("options", {}).get("baseUrl")
        found = {"sentHost": _host(base), "finalHost": _host(headers.get("location"))}
        return {name: host for name, host in found.items() if host is not None}

    def key(self, error: dict[str, Any], exchanges: list[dict[str, Any]]) -> str | None:
        """Return the idempotency key a call sent: the expectation's, the script's or the seam's."""
        key = error.get("idempotencyKey")
        if isinstance(key, str):
            return key
        post = next((e for e in exchanges if e["request"]["method"] == "POST"), None)
        sent = (post or {}).get("request", {}).get("headers", {}).get("required", {})
        key = sent.get("Idempotency-Key")
        if isinstance(key, str) and not key.startswith("$"):
            return key
        keys = self.refs.scenario.get("keys") or []
        return str(keys[0]) if keys else None

    def suffix(self, values: dict[str, Any], attempts: list[dict[str, Any]]) -> str:
        """Return the request-ID sentence that ends the message."""
        from tools.references import headers_received, iso  # noqa: PLC0415 - imports this

        templates = self.messages.templates
        answered = [
            e for e in attempts if headers_received(e["reply"], limit=self.refs.attempt_limit(e))
        ]
        ids = [
            _headers(e["reply"])["x-request-id"]
            for e in answered
            if "x-request-id" in _headers(e["reply"])
        ]
        times = dict(values)
        if ids:
            return self.messages.fill(
                templates["suffix.requestIds"], {"requestIds": ", ".join(ids)}
            )
        # The time of the last response is when the last answered attempt's headers arrived,
        # even when a later attempt got none; the time of the last attempt is when it was sent.
        last = answered[-1] if answered else (attempts[-1] if attempts else None)
        window = last["request"].get("window") if last else None
        sent_at = self.refs.start + (float(window[0]) if window else 0.0)
        if answered:
            reply = answered[-1]["reply"]
            arrived = sent_at + float(reply.get("delayHeaders", 0))
            times["lastResponseAt"] = iso(math.floor(arrived))
            name = "suffix.noRequestId" if "rayId" in values else "suffix.noRequestOrRayId"
            return self.messages.fill(templates[name], times)
        times["lastAttemptAt"] = iso(math.floor(sent_at))
        return self.messages.fill(templates["suffix.noResponse"], times)

    def main(  # noqa: PLR0911 - one branch per template
        self, error: dict[str, Any], exchanges: list[dict[str, Any]], values: dict[str, Any]
    ) -> str | None:
        """Return the message before the request-ID sentence, or None without a template."""
        from tools.decisions import Decisions  # noqa: PLC0415 - imports references

        templates = self.messages.templates
        fill = self.messages.fill
        cls = error["class"]
        last = exchanges[-1]
        reply = last["reply"]
        if cls in NO_TEMPLATE:
            return None
        if cls == "SearchOutcomeUnknownError":
            last_response = next(
                (
                    exchange["reply"]
                    for exchange in reversed(exchanges)
                    if exchange["reply"].get("status") is not None
                ),
                reply,
            )
            name = (
                "SearchOutcomeUnknownError.409" if is_idempotency_conflict(last_response) else cls
            )
            return fill(templates[name], values)
        if cls == "SearchWaitTimeoutError":
            return fill(templates[cls], values)
        if cls == "SearchDeletedError":
            replayed = last["request"]["method"] == "POST"
            return fill(templates["SearchDeletedError.replayed" if replayed else cls], values)
        if cls == "UnexpectedResponseError":
            if _names_injected_redirect(error):
                return fill(templates["UnexpectedResponseError.injectedRedirect"], values)
            decisions = Decisions(self.refs)
            posts = [e for e in exchanges if e["request"]["method"] == "POST"]
            if posts and any(
                decisions.ambiguous(e["reply"], limit=self.refs.attempt_limit(e))
                for e in posts[:-1]
            ):
                return fill(templates["UnexpectedResponseError.afterAmbiguous"], values)
            return None
        status = reply.get("status")
        if status is None or reply.get("fault") in CONNECTION_FAULTS or status < HTTP_ERROR:
            return None
        return self.response_message(cls, reply, values)

    def response_message(self, cls: str, reply: dict[str, Any], values: dict[str, Any]) -> str:
        """Return the message of a response error: typed by template, untyped by shape."""
        templates = self.messages.templates
        fill = self.messages.fill
        body = _json(reply)
        typed = isinstance(body, dict) and isinstance(body.get("status"), str)
        known = typed and str(body["status"]) in self.messages.errors["types"]  # type: ignore[index]
        if known:
            if cls == "RateLimitError":
                name = (
                    "RateLimitError"
                    if "retryAfterSeconds" in values
                    else "RateLimitError.noRetryAfter"
                )
                return fill(templates[name], values)
            return fill(templates.get(cls, "{body.message}"), values)
        shape = self.shape(reply, body, values)
        # A shape's `absent` gives the text a placeholder reads when the reply lacks its value.
        return fill(shape["message"], {**shape.get("absent", {}), **values})

    def shape(  # noqa: PLR0911 - one return per shape, in the table's order
        self, reply: dict[str, Any], body: object, values: dict[str, Any]
    ) -> dict[str, Any]:
        """Return the first untyped shape that matches a reply."""
        shapes: dict[str, dict[str, Any]] = {
            entry["shape"]: entry for entry in self.messages.errors["untypedMessages"]
        }
        status = reply.get("status")
        has_message = isinstance(body, dict) and isinstance(body.get("message"), str)
        string_status = isinstance(body, dict) and isinstance(body.get("status"), str)
        integer_status = isinstance(body, dict) and isinstance(body.get("status"), int)
        if has_message and not string_status:
            return shapes["laravel-json"]
        if has_message and string_status:
            return shapes["unknown-type"]
        if integer_status and status == 429 and "retryAfterSeconds" in values:  # noqa: PLR2004
            return shapes["cloudflare-json-429"]
        if integer_status:
            return shapes["cloudflare-json"]
        if status in {404, 405}:
            return shapes["untyped-404-405"]
        if status == 403:  # noqa: PLR2004
            return shapes["untyped-403"]
        if "contentType" not in values:
            return shapes["no-content-type"]
        return shapes["html-or-empty"]


def check() -> list[str]:
    """Return the call-form problems."""
    return Messages().call_form_problems()
