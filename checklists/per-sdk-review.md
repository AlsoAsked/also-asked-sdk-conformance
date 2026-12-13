# Per-SDK review checklist

Worked by the independent review of contract: a fresh-context agent session that didn't write the SDK
and hasn't read the other SDKs' source, started by the build agent as headless `claude -p` in a scratch clone with no
`origin` remote. Each item gets a finding or "checked, nothing found", with the files and lines looked at. The owner
triages the findings from the build agent's recommendations.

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

## Secrets and errors

- [ ] The API key in errors and logs: absent from every string, debug, JSON and serialised form, cause chain
  included; `X-Api-Key` redacted wherever headers are shown.
- [ ] Unknown fields at each decode site (search, query, result, account, page, error, webhook event) are ignored.
- [ ] Integer widths: credits, totals, pages and timestamps can't overflow (int64 where the spec says int64).
- [ ] Error classification by type only, the untyped-429 fallback, `retryable` per contract, the outcome rule for
  POST /search.

## Webhooks

- [ ] Check order: body read under the cap (stream and request forms), both headers present, timestamp format,
  signature format, signature, tolerance, JSON parse, format.
- [ ] Missing, empty and duplicated webhook headers; case-insensitive lookup; first value of a list or a comma join;
  space and tab trimming.
- [ ] Signing key refused when empty or its first or last character is a space or outside printable ASCII; a body
  starting with a BOM is malformed.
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
