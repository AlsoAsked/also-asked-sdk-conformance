"""The sandbox tests that run only in the conformance repo (plan section 4.6).

The real replay and the mismatch.

Run with the conformance repo's sandbox key in ALSOASKED_API_KEY (the `sandbox` environment secret):

    SANDBOX_MODE=push python3 -m unittest sandbox/test_sandbox.py

- Replay: one search sent twice with the same key returns the same ID with `Idempotent-Replayed:
  true`, and the credits are charged once.
- Mismatch: the same key with different terms gets 422 `idempotency_key_mismatch` with no `errors`
  field.

They read `X-RateLimit-Remaining` and the account's credits first. Below either threshold they skip
on a push and fail otherwise (`SANDBOX_MODE=weekly`). They touch only the search this run created,
delete it at the end, and never print a response body or the key. Standard library only.
"""

from __future__ import annotations

import json
import os
import unittest
import urllib.error
import urllib.request
import uuid
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from typing_extensions import override
else:

    def override(func: object) -> object:
        """Mark an override; typing.override needs Python 3.12."""
        return func


BASE_URL = "https://sandbox.alsoaskedapi.com/v1.1"
USER_AGENT = "also-asked-sdk-conformance/0 (sandbox tests)"
MIN_CREDITS = 20
MIN_REMAINING = 30
TIMEOUT = 30


class Response:
    """Status, headers and parsed JSON body of one response."""

    def __init__(self, status: int, headers: dict[str, str], body: Any) -> None:  # noqa: ANN401 - JSON
        """Hold one response."""
        self.status = status
        self.headers = headers
        self.body = body

    def header(self, name: str) -> str | None:
        """Return a header, matched case-insensitively."""
        return self.headers.get(name.lower())


def call(method: str, path: str, body: object = None, key: str | None = None) -> Response:
    """Send one request to the sandbox API."""
    api_key = os.environ.get("ALSOASKED_API_KEY", "")
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT, "X-Api-Key": api_key}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if key is not None:
        headers["Idempotency-Key"] = key
    request = urllib.request.Request(BASE_URL + path, data=data, method=method, headers=headers)  # noqa: S310 - fixed https URL
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
            raw = response.read()
            status, response_headers = response.status, response.headers
    except urllib.error.HTTPError as error:
        raw, status, response_headers = error.read(), error.code, error.headers
    parsed = json.loads(raw) if raw else None
    return Response(status, {k.lower(): v for k, v in response_headers.items()}, parsed)


class SandboxTests(unittest.TestCase):
    """Replay and mismatch against the real sandbox."""

    search_id: str | None = None

    @classmethod
    @override
    def setUpClass(cls) -> None:
        """Check the key, the rate limit and the credits before spending anything."""
        key = os.environ.get("ALSOASKED_API_KEY", "")
        if not key.startswith("aa-sandbox-"):
            msg = "ALSOASKED_API_KEY must hold the conformance repo's sandbox key"
            raise (
                unittest.SkipTest(msg)
                if os.environ.get("SANDBOX_MODE") == "push"
                else AssertionError(msg)
            )
        account = call("GET", "/account")
        if account.status != 200:  # noqa: PLR2004
            msg = f"GET /account returned {account.status}"
            raise AssertionError(msg)
        remaining = int(account.header("X-RateLimit-Remaining") or 0)
        balance = int(account.body.get("credits", 0))
        if remaining < MIN_REMAINING or balance < MIN_CREDITS:
            msg = f"below the thresholds: {remaining} requests left, {balance} sandbox credits"
            if os.environ.get("SANDBOX_MODE") == "push":
                raise unittest.SkipTest(msg)
            raise AssertionError(msg)

    @classmethod
    @override
    def tearDownClass(cls) -> None:
        """Delete the search this run created."""
        if cls.search_id is not None:
            call("DELETE", f"/search/{cls.search_id}")

    def test_replay_returns_the_same_search_and_charges_once(self) -> None:
        """Same key twice: one search, credits charged once."""
        key = str(uuid.uuid4())
        body = {
            "terms": [f"sdk conformance replay {uuid.uuid4().hex[:12]}"],
            "depth": 1,
            "async": True,
        }
        first = call("POST", "/search", body, key)
        self.assertEqual(first.status, 200, "the first POST must succeed")
        SandboxTests.search_id = first.body["id"]
        credits_after_first = first.header("X-AlsoAsked-Credits")
        second = call("POST", "/search", body, key)
        self.assertEqual(second.status, 200, "the repeat must succeed")
        self.assertEqual(second.header("Idempotent-Replayed"), "true")
        self.assertIsNone(first.header("Idempotent-Replayed"))
        self.assertEqual(
            second.body["id"], first.body["id"], "the repeat must return the same search"
        )
        self.assertEqual(
            second.header("X-AlsoAsked-Credits"),
            credits_after_first,
            "the repeat must not charge again",
        )

    def test_same_key_different_terms_is_a_mismatch(self) -> None:
        """Same key, other terms: 422 idempotency_key_mismatch, no errors field, no charge."""
        key = str(uuid.uuid4())
        body = {
            "terms": [f"sdk conformance mismatch {uuid.uuid4().hex[:12]}"],
            "depth": 1,
            "async": True,
        }
        first = call("POST", "/search", body, key)
        self.assertEqual(first.status, 200)
        created = first.body["id"]
        try:
            other = call(
                "POST", "/search", {**body, "terms": ["sdk conformance mismatch other terms"]}, key
            )
            self.assertEqual(other.status, 422)
            self.assertEqual(other.body.get("status"), "idempotency_key_mismatch")
            self.assertNotIn("errors", other.body)
            self.assertEqual(
                other.header("X-AlsoAsked-Credits"), first.header("X-AlsoAsked-Credits")
            )
        finally:
            call("DELETE", f"/search/{created}")


if __name__ == "__main__":
    unittest.main()
