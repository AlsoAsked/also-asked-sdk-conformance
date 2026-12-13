# Per-SDK review checklist

Worked by the independent review of contract: a fresh-context agent session that didn't write the SDK
and hasn't read the other SDKs' source, started by the build agent as headless `claude -p` in a scratch clone with no
`origin` remote. Each item gets a finding or "checked, nothing found", with the files and lines looked at. The owner
triages the findings from the build agent's recommendations. An item marked with a contract version is a rule that
version added or changed; CONTRACT.md has the full rule.

SDK: ______ Commit: ______ Contract tag: ______ Reviewer session: ______

## Requests and retries

- [ ] Every way a POST /search can be sent twice: SDK retries, the 409 loop, a resend after cancellation, a caller
  retry around the call, the stack's own resend (Go net/http). Each keeps the same Idempotency-Key and body (only
  `async` may change).
- [ ] Where the idempotency key is generated: once per call, from the OS CSPRNG, before the first attempt; exposed
  before the call is awaited where the language allows (Rust builder); never derived from the terms.
- [ ] Redirect handling: never followed, on the SDK-owned client and on every injected form the README shows; a 3xx
  is `UnexpectedResponseError` naming `Location`.
- [ ] Sleeps (backoff, 429, 409, polls) are cancellable and honour the native cancellation and the deadline.
- [ ] Body-size and streaming limits: the body inactivity limit, no default cap on API responses, the webhook cap on
  stream and request forms.
- [ ] Ambiguity (v1.2.0): a 2xx POST body that is cut off, fails to decompress or stalls past the body inactivity limit
  is ambiguous; the search ID counts as known only once a complete 2xx POST body has decoded (a page-1 200 of
  `iterateSearches` doesn't make one known); a 3xx after an ambiguous POST is `SearchOutcomeUnknownError` with the
  3xx's error as its cause.
- [ ] Bounds: a deadline or `waitTimeout` that ends a call gives the class "Retries, timeouts and deadlines" names on
  every path, with the last response's metadata, a 429 sleep that returns late included (v1.2.0, v1.3.0);
  `waitForSearch`'s first GET isn't capped by `waitTimeout`, and `startSearch` is never bound by `waitTimeout` or the
  20-minute limit (v1.3.0).
- [ ] Jitter: an attempt that ends the call draws nothing, and every other jittered sleep draws once, a sleep cut by a
  bound or by cancellation included (v1.3.0).
- [ ] The GET that confirms a DELETE's `not_found` follows the GET retry policy with its own budget (v1.2.0); a typed
  409 `idempotency_key_in_progress` without a usable `Retry-After` uses the conflict formula with 0 (v1.3.0).
- [ ] Terms are sent as given: exact duplicates too, which the server answers with a 422 on `terms` (v1.3.0).

## Construction and configuration

- [ ] `ConfigurationError` at construction (v1.2.0) for an API key with a character outside printable ASCII, a
  `userAgentSuffix` with a control or non-ASCII character, and a `requestTimeout` of zero or below.
- [ ] Base URL (v1.3.0): after removing one trailing slash, a path whose last segment is `v1`, an empty segment, userinfo,
  a query or a fragment, an empty or non-ASCII host, a port outside 1 to 65535, or leading or trailing whitespace is a
  `ConfigurationError` whose message never contains the key; plain `http` only to `localhost`, a four-part
  `127.x.y.z` and `[::1]`.
- [ ] A negative `maxRetries`, `maxRetryWait`, `waitTimeout`, `startSearchConflictBudget` or `webhookTolerance`, or a
  NaN or infinite duration, is a `ConfigurationError` for a client option and an `InvalidArgumentError` for a call
  option; zero stays valid (v1.3.0). After `close()` every call raises `ConfigurationError` before sending (v1.3.0).

## Response headers

- [ ] Rate-limit and credits headers (v1.2.0): `^[0-9]+$` and at most 9007199254740991 (limit, remaining, credits) or
  253402300799 (reset), else the whole `rateLimit`, or `credits`, is absent; never a partial value, a zero or an
  invalid date.
- [ ] A response header sent more than once counts as missing, and so does a comma-joined value where the stack joins
  repeats (Fetch); `X-Request-Id` and `CF-Ray` with a comma count as missing (v1.3.0).
- [ ] `Retry-After` (v1.3.0): delta-seconds of any length parsed without overflow or warning; an IMF-fixdate whose
  weekday or date is wrong is unparsable; a `Date` header that isn't a valid IMF-fixdate counts as absent; every delay
  is clamped to 0 to 31536000 s before use and before it is reported.
- [ ] `Idempotent-Replayed` is `true` only for a trimmed `true` in any case, and `replayed` is `false` when it is absent,
  on every call (v1.2.0, v1.3.0).

## Secrets and errors

- [ ] The API key in errors and logs: absent from every string, debug, JSON and serialised form, cause chain
  included; `X-Api-Key` redacted wherever headers are shown.
- [ ] Unknown fields at each decode site (search, query, result, account, page, error, webhook event) are ignored.
- [ ] Integer widths: credits, totals, pages and timestamps can't overflow (int64 where the spec says int64).
- [ ] Error classification by type only, every 429 a `RateLimitError` whatever its body (v1.3.0), `retryable` per
  contract, the outcome rule for POST /search.
- [ ] Decoding: a 2xx with a `Content-Encoding` the SDK can't decode is an `UnexpectedResponseError` naming it
  (v1.2.0); a 2xx body that starts with a UTF-8 BOM, or whose `id` isn't a JSON string, is an
  `UnexpectedResponseError`; a timestamp decodes only from an RFC 3339 date-time with `Z` or an offset, fractions
  truncated, and any other form decodes as missing, never as local time (v1.3.0).
- [ ] `UnknownEndpointError`'s message is the body's message alone, with no advice appended (v1.2.0).
- [ ] Go: `*SearchOutcomeUnknownError` unwraps only to `context.Canceled` or `context.DeadlineExceeded`, never to the
  last response's error, which is its `Cause` field; `SearchOptions.Depth` and `Fresh` are pointers (v1.3.0).

## Webhooks

- [ ] Check order: body read under the cap (stream and request forms), both headers present, timestamp format,
  signature format, signature, tolerance, JSON parse, format (v1.3.0).
- [ ] Missing and duplicated webhook headers; case-insensitive lookup; first value of a list, and the first element of a
  comma-joined value (v1.2.0); space and tab trimming; a header empty after trimming counts as missing (v1.3.0).
- [ ] An authentic body whose `event_id` or `id` isn't a JSON string (v1.2.0), or that starts with a UTF-8 BOM
  (v1.3.0), is `WebhookMalformedBodyError`.
- [ ] The signing key is a `ConfigurationError` when empty or when its first or last character is a space, a control
  character or outside printable ASCII (v1.3.0).
- [ ] v1 bodies keep every query whenever the search's status is `success`, and copies are removed as a multiset,
  largest subtree first (v1.3.0).
- [ ] Constant-time signature compare; no early exit.

## Concurrency

- [ ] Shared-client safety: immutable after construction, safe across threads and tasks; no shared mutable state in
  the transport wrapper.

## Surface and docs

- [ ] Every public symbol needed is exported and documented; nothing outside the names table is public.
- [ ] Every operation and helper in the names table has an example in its doc comment (contract).
- [ ] The skip list is empty (forbidden at 1.0).
- [ ] The dependency list and licences: only what contract allows, with compatible licences.

## Review hygiene

- [ ] This review ran in a fresh session that didn't write the SDK and hasn't read the other SDKs' source.
