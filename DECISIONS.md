# Decision log

Dated history, measurements and rationale moved out of [CONTRACT.md](CONTRACT.md). The normative rules stay in
CONTRACT.md; this file records how they were reached.

## Contract review decisions

- 2026-12-07: the owner accepted every `(p)` recommendation, so none remain. The tables still mark proposals `(p)`,
  and docs tables reject that wording.
- 2026-12-06 (owner decision): a missing field decodes to null when the spec makes it nullable and is nullable in the
  model; a non-nullable field decodes to its type's default (`""` for strings and enums, `false`, `0`, an empty list,
  and the Unix epoch for timestamps) and is non-nullable in the model. A null where the spec doesn't allow one, an
  unusable timestamp, a wrong-typed scalar, a fractional number in an integer field and a number outside the declared
  range decode the same way; integrality and range are judged from the exact JSON token. `id` is the exception and
  fails decoding with `UnexpectedResponseError`. A null or wrong-typed scalar list item decodes to its item type's
  default. The webhook envelope's `eventId`, `type` and `environment` are null for a v1 body, and lists decode null
  and absent to an empty list.
- 2026-12-07: PHP SDK exceptions implement `__serialize()` keeping message, code, file, line and every error field
  (all scalars, lists or SDK value objects), dropping only `previous` and the trace, and `__unserialize()` restores
  them.
- 2026-12-16 (sensibleness review): integer fields take the standard JSON decoder's integer within the field's type
  range and anything else decodes as missing (accepting an integral float is optional and not pinned); timestamps use
  the language's standard RFC 3339/ISO 8601 parser with an offset required, converted to UTC, and rejected or
  unrepresentable values decode as missing; response compression is negotiated and decoded by the HTTP stack. This
  supersedes the exact-JSON-token and hand-parsed timestamp rules recorded above.
- 2026-12-16 (sensibleness review, contract items 4-6): `requestTimeout` maps to each HTTP stack's native per-attempt
  timeout, a read or idle timeout covers large bodies and each SDK's docs page states what its timeouts cover.
  `Retry-After` and `Date` parse with the language's standard HTTP-date parser, accepting IMF-fixdate, RFC 850 and
  asctime per RFC 9110, with the server-`Date` skew correction and 365-day clamp kept; rate-limit and credits headers
  parse into the language's integer type and overflow is unusable, so the 2^53-1 and year-9999 caps are gone. Base
  URLs parse with the standard URL parser, require https or loopback http, refuse userinfo, a query or a fragment and
  an empty path, keep the `/v1` hint and append paths. Other raw-text base URL refusals and the per-PHP-handler timeout
  matrix are no longer pinned.
- 2026-12-16 (sensibleness review, contract items 7-8): webhook bodies without `event_id` raise
  `WebhookMalformedBodyError` with a message saying the search was created through API v1, and v1
  normalisation, v1 vectors and the v1/v1.1 pair checks are gone. Jitter draw order is no longer
  pinned; a bound or deadline gives `SearchWaitTimeoutError` while waiting on a known search ID,
  `SearchOutcomeUnknownError` after an ambiguous POST and `ApiTimeoutError` otherwise. Messages are
  each SDK's own wording, with at most one scenario key phrase; the request-ID suffix templates and
  per-language call forms are gone. DELETE treats a typed `not_found` on a retry after an earlier
  no-response or 5xx as success with no confirming GET. This supersedes the older v1 envelope and
  message-suffix rules recorded above.
- Locale constants: the pinned spec dropped `cu` and `kp`; `tools/spec.py` fails if a pinned spec lists them again.
- Model helpers: a Python test asserts each helper is a property, because a bound method is always truthy.

## Review 3 contract decisions (2026-12-17)

- **Versioning and releases:** changes collect under `[Unreleased]` and are tagged once per batch; user-visible breaks carry `**Breaking:**`; the `**Correction:**` preamble is gone. `ci/release/release.py` keeps the latest-pin rule (an SDK release pins the latest `contract-v*` tag unless `--urgent-patch` and the CHANGELOG entry says why), now documented in CONTRACT.md, and `RELEASES.md` records the planned releases: PHP 3.0, TypeScript 2.0, Python 2.0, .NET 2.0, Rust first release, Go first release (v1.0.0, no `/vN`). Released history is not rewritten, and no tag is moved or forced.
- **Timeouts:** `requestTimeout` is the total per-attempt timeout (connect, response headers and body) for every operation, default 130 s everywhere; it replaces the earlier per-operation split and supersedes the 2026-12-16 timeout entry. `bodyInactivityLimit` (30 s) applies only after response headers arrive, to gaps between body bytes, and must never be a stack read or idle timeout that also covers the wait for headers. `bodyInactivityLimit` is never applied as a fraction of its value; timeouts are classified from native stack exception types or codes where the stack distinguishes them. PHP's Guzzle transport and Symfony native client fall back to monotonic elapsed time at `requestTimeout` when the native exception doesn't distinguish a timeout from a reset (see Review 4); classification never uses message text. PHP's plain PSR-18 client cannot reveal its timeout, so the first `POST /search` is sent `async: true`; Rust restores a post-headers per-chunk timeout. `wire/slow-headers-body-inactivity` pins the header-wait rule in real, unscaled time and `wire/slow-body` keeps the body-gap case.
- **Logging:** the logger is each language's native logger at debug level: PHP PSR-3 `LoggerInterface` or callable, Python `logging.Logger`/`LoggerAdapter` or callable, .NET `ILogger`, Go `*slog.Logger`, TypeScript callback. Rust has no logger option and emits `tracing` debug events behind the `tracing` feature. One diagnostic per attempt, retry or response; never API or webhook keys, request or response bodies or full header maps. The SDK catches and drops logger exceptions, so a throwing logger can't lose a created search or its key; `logging/throwing-logger` covers it.
- **Webhooks and realism:** out-of-window messages and enum docs no longer call the request authentic, because tolerance runs before the HMAC. The default `webhookMaxBodyBytes` is 32 MiB (33554432). The truncated-compressed-stream rule and `wire/compressed-body-short` (with the `short-encoded-body` fault and `encoding.cut`) are removed; the HTTP stack handles compression framing. `Retry-After` seconds parse with the language's standard integer parser and overflow, malformed input and non-integers are unparsable, so the 400-digit and year-9999 cases are gone. Tolerance uses whole-second clocks and timestamps and stays inclusive and symmetric; fractional clock vectors and the fractional-clock scenario are gone. The late-sleep idempotency scenarios and their special-outcome sentence are dropped, as are `errors/method-not-allowed-with-allow`, `timestamp-plus-sign`, the signing-key U+001C/BOM wording and the comma-joined webhook header rule. The realism bar is stated in CONTRACT.md and CONTRIBUTING.md.
- **API and defaults:** .NET's per-call overrides are one `RequestOptions` object before the `CancellationToken`, which stays last. Rust's `http_client` takes a `reqwest::ClientBuilder`, the SDK applies `Policy::none()` and its own timeout, and `reqwest` is re-exported; features split into `client`, `rustls` and `native-tls`, plus `tracing`. Go's `WaitOption` and `RequestOption` are distinct types, and Go shares one default transport. TypeScript declares its own fetch signature and adds `dangerouslyAllowBrowser`; Python validates a non-numeric base URL port at construction. Rust gains `resend_start` beside `resend` and teaches the right message. The public `Transport`/`PartialFailure` Rust surface stays removed. `option.logger`, `option.httpClient`, `option.dangerouslyAllowBrowser`, `type.RequestOptions`, `helper.resendStart` and the feature rows carry these decisions in `contract/names.json`.
- **Reference implementation and `close()`:** the seventh Python reference implementation (`tools/references.py`, `tools/decisions.py`, `tools/derive.py`, `tools/messages.py`, `tools/normalise.py`) is gone; expectations are explicit in scenario sources and the central checker holds the shared matching rules. `close()` stays removed from PHP, TypeScript, .NET and Go; Python keeps it (and its context manager) and Rust closes on drop.
- **Advisory eval:** the LLM eval is advisory feedback for SDKs and docs, never a release gate. `llm-eval/tasks.json` marks high-severity findings `highSeverity` (advisory, never blocking), and `llm-eval/PROTOCOL.md` drops waivers and any pass-threshold release condition; scoring stays useful for comparing conditions and tasks.
- **Central checker:** `tools/check_observations.py` validates observations against the schema with standard-library code, requires the in-process `requests` trace, rejects unknown exchange IDs, validates error and meta field names against `contract/errors.json` and `spec/models.json`, compares media types case-insensitively in step with `mock/server.py`, and offers a JSON-lines `--serve` mode (`document`, `scenario`, `vector`, `vectors`, `quit`) so runners stop importing private checker functions.
- **CI:** conformance CI runs on `pull_request`; the required `ci-passed` job runs on a GitHub-hosted runner and fails for a fork pull request with "a maintainer must push this branch" instead of being skipped, and never checks out fork code. The shared template carries the same guard. The shared `install-tools` action installs the pinned mise when it is missing so CI workflows drop the separate `install-mise` step (older workflows keep it as a legacy block); `sync_shared.py` no longer copies `biome.json` into SDK repos (Go needs none); the unused `COVERAGE_CRITICAL_FLOOR` template env is gone; release workflows no longer re-verify SHA256SUMS on every artifact download.
- **CI follow-up:** `ci-passed` tolerates a needed job skipped on a same-repo pull request (sandbox smoke moves to push and the weekly schedule), while push still requires every job to succeed and fork pull requests still fail it on the hosted runner.

## Review 4 follow-ups (2026-12-17)

- **Injected clients and the 30 s cut-off:** on Guzzle 8 and 7 the SDK sets `read_timeout` to `requestTimeout` and applies the body inactivity limit to the response body after the headers, so a default-constructed injected Guzzle client (`new GuzzleHttp\Client()`) no longer becomes an HTTP library read timeout over the header wait. Rust overrides an injected `reqwest::ClientBuilder`'s own `read_timeout` with a 100-year value, alongside `Policy::none()`. Every SDK's stacks under test include a default-constructed injected client (PHP's `guzzle-default` stack and the default injected forms in the others). Timeout classification on PHP's Guzzle transport (all handlers) and Symfony native client falls back to monotonic elapsed time >= the transport's `requestTimeout` when the native exception doesn't distinguish timeout from reset; Symfony also passes `max_duration` to bound the whole attempt.
- **Real-time scenario:** `wire/slow-headers-body-inactivity` holds the headers for 2 s against a 0.2 s body inactivity limit, and `expect.realTime` has an optional `min` floor (1.5 s there) so a runner that scales the hold down fails the observations check.
- **CI and release traceability:** `ci-passed` allows a skipped needed job on a same-repo pull request only for the named push-only `smoke` job; any other skipped job fails the check. `ci-passed` stays on `ubuntu-latest` so a fork pull request fails without checking out fork code (the one exception besides npm publish, now recorded here). Released tags keep pointing at the pre-rewrite history; the Python API-break baseline maps the released tags to their rewritten commits instead of treating the missing reachable tag as no baseline.

## Redirected requests in .NET

Settled at the stub step: both .NET handlers rewrite the request's URI when they follow a redirect, so the SDK
compares the sent URI with `response.RequestMessage.RequestUri` and uses the `UnexpectedResponseError.injectedRedirect`
template. No scenario asserts that template: the mock server fails a session that receives a request on the redirect's
other host, and an injected default client following a redirect to an unresolvable name ends in `ApiConnectionError`.
The stub's tests and CI carry the evidence.

## Webhook framework checks

Limits were checked on 2026-12-05, and the cells left to confirm were checked on 2026-12-06 at the stub step (evidence
is in each stub's findings). Framework names are the rows of CONTRACT.md's "Webhook frameworks" table:

- 2026-12-05: Express, Cloudflare Workers, Django, Flask, axum, actix-web, Go `net/http`.
- 2026-12-06: Laravel, Symfony, Fastify, Hono, Next.js App Router, ASP.NET Core minimal APIs, FastAPI, chi, gin.

## Job libraries and test transports

Checked 2026-12-06: each library in CONTRACT.md's "Job libraries and test transports" table was released before the
7-day cooldown on that date.

## Settled at the stub step

The signature-only stubs left these decisions to their SDKs. Each SDK's stub (its repo's `main` at the contract
freeze) carries the evidence in its tests or CI.

- Names: every stub's exported names pass `tools/surface.py` against the names table with no problem, and the
  concept-by-language matrix renders from their surface files.
- Rust enum constants: see the names table (`caseRules` for Rust). Wire enums are open newtypes holding the raw string
  with one associated constant per known value (`Language::ZH_CN`, `SearchStatus::NO_RESULTS`), over a private
  structural representation so the constants work as `match` patterns from another crate; `WebhookFormat` and
  `WebhookVerificationReason`, which the SDK produces, and `ErrorKind` are `#[non_exhaustive]` enums.
- Rust packaging: `cargo package --no-verify --locked` of one commit on the pinned toolchain gave the same `.crate`
  SHA-256 on two RunsOn runners (m7a and m7i) and on the owner's machine, so the crates.io first publish can compare
  the local package with the CI-attested one.
- TypeScript build: tsdown's dual build gives `dist/index.js` with `index.d.ts` and `dist/index.cjs` with a
  self-contained `index.d.cts`, and the same for `alsoasked/testing`. Each exported error class's
  `Symbol.for("alsoasked.<ClassName>")` brand and `Symbol.hasInstance` make `instanceof` hold across the ESM and CJS
  copies loaded in one process, for every class and subclass. Source files import each other with `.ts` specifiers
  under `allowImportingTsExtensions` with `noEmit` (tsdown emits, tsc only checks, and the bundled declarations have
  no relative specifiers).
- TypeScript consumers: the packed tarball type-checks for both entries on TypeScript 5.0, 5.4, 5.9, 6.0 and 7.0
  under `nodenext` from ESM and CommonJS projects and under `bundler`, so the floor is 5.0 for both. The SDK's own
  declarations pass with `skipLibCheck: false`; `@types/node` and `bun-types` themselves need `skipLibCheck` on 5.0
  and 5.4 (they declare TypeScript 5.6 as their minimum). The platform `Request` of the DOM lib, `@types/node`,
  `bun-types` and workers-types is assignable to `WebhookRequest` in every fixture.
- .NET package validation in strict mode (`EnableStrictModeForCompatibleFrameworksInPackage`) passes with identical
  APIs in the `net10.0` and `netstandard2.0` assets.
- .NET redirects and PHP timeouts: see "Injected clients" and the two sections above.
- Webhook framework limits: see "Webhook framework checks".
- CodeQL: GitHub accepted the uploaded results of also-asked-php's first run in a public repository (analysis of
  2026-12-06, 0 results, 17 rules) and of every run since.
