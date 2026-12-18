# Changelog

Contract versions of the AlsoAsked SDKs, in [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format. Each
release entry names its tag, `contract-vX.Y.Z` (CONTRACT.md, "Versions"); breaking entries start with **Breaking:**.
Changes collect under `## [Unreleased]` and a release commit turns that section into the tag's entry. Planned SDK
releases are in [RELEASES.md](RELEASES.md).

## [Unreleased]

### Fixed

- RELEASES.md lists the released SDK versions and the contract tags they pin: contract-v7.0.7 changes only the docs tables renderer, so it needs no SDK release.
- The docs-table tests delete the tags their conformance clone copies, so they pass when a real release tag is near HEAD.

## [contract-v7.0.7] - 2026-12-18

### Fixed

- The docs options tables list the client options they left out: `logger` (not Rust, which has no logger option), and TypeScript's `fetch` and `dangerouslyAllowBrowser`.
- The docs options tables say that `requestTimeout`, `maxRetries` and `maxRetryWait` can also be set for one call, in each language's form: an argument of each call, `RequestOptions` in .NET, the `WithCall...` options in Go, and a copy of the client from the `with_...()` methods in Rust.
- The Go `ctx` row of the docs options tables reads "whose deadline or cancellation stops the call".

## [contract-v7.0.6] - 2026-12-18

### Changed

- Release template adds a shared `finish-sums` block that writes the build job's `SHA256SUMS` into the finish job, and `check_template.py` requires the attestation, artefact and checksum blocks of an upload-registry release workflow, so a release cannot ship without its attest job or release-note file hashes.

### Fixed

- `publish_draft.py` waits for a just-created draft release to appear in the releases list before publishing it, so the tag-is-publish PHP and Go workflows finish instead of failing on the list API's eventual consistency.

## [contract-v7.0.5] - 2026-12-18

### Changed

- `contract/packages.json` marks .NET, Rust and Go as released (NuGet `AlsoAsked` 2.0.0, crates.io `alsoasked` 1.0.0 and Go `v1.0.0`), so the docs' shared tables and `tools/sdks.json` list all six SDKs.
- `snippets.py docs` renders an SDK page's tables from the data of the contract tag the SDK pins, with the renderer of a clean checkout at that tag or a later `contract-v*` tag, and records both tags (`contract`, `renderer`), so a table wording fix needs no SDK release.

### Fixed

- `tools/docs_tables.py` renders the new languages' tables correctly: the Go module links to pkg.go.dev, the Go import line names the `alsoasked` package, .NET writes `Webhooks.Verify()`, Rust writes `ErrorKind::<Kind>` without a parent column and `verify_webhook()` without its crate path, and the cancellation row describes .NET's `CancellationToken` and Go's `context.Context` instead of an `AbortSignal`.

## [contract-v7.0.4] - 2026-12-17

### Added

- `loggerCalled` expectation and observation, set by `logging/throwing-logger`, so the scenario fails when the SDK never invokes the throwing logger.

### Changed

- `CONTRACT.md` now says Symfony's `HttpClientInterface` receives `max_redirects: 0` and the timeout options in `request()` rather than `withOptions()`.
- The `requests/deadline-below-request-timeout` description now covers Python's sync and async clients.
- Scenario provenance no longer cites internal review identifiers.

## [contract-v7.0.3] - 2026-12-17

### Added

- Scenario `idempotency/per-call-request-timeout-30-async-first`: a per-call `requestTimeout` of 30 s overrides the client's 130 s for a one-term `performSearch`, so its POST sends `async: true` and polls with the per-call limit.
- `requests/base-url-refused` now also refuses a non-decimal base URL port, matching the existing contract rule.

### Changed

- `CONTRACT.md` and `contract/names.json` now say Python's async client accepts the `deadline` option like the sync client; `deadline` scenarios apply to Python generally, and `contract/defaults.json` and the scenario descriptions no longer say only the sync Python client runs them.
- `CONTRACT.md` and `DECISIONS.md` reconcile PHP's timeout classification: Guzzle's transport and Symfony's native client fall back to monotonic elapsed time at `requestTimeout` only when their native exception doesn't distinguish a timeout from a reset, never from message text. `DECISIONS.md` also records Rust's 100-year read timeout instead of `Duration::MAX`.
- `CONTRACT.md` no longer says base URL ports are wholly unpinned while requiring a non-decimal port to raise `ConfigurationError`.

## [contract-v7.0.2] - 2026-12-17

### Changed

- `wire/slow-headers-body-inactivity` holds the headers for 2 s in real time (long enough to beat curl's whole-second low-speed rounding) and `expect.realTime` accepts an optional `min` floor, set to 1.5 s so a runner that scales the hold down fails the scenario.
- `ci-passed` now allows a skipped needed job on a same-repo pull request only for the named push-only `smoke` job; any other skipped job fails the check.

## [contract-v7.0.1] - 2026-12-17

### Changed

- `ci-passed` tolerates a needed job skipped on a same-repo pull request (such as a sandbox smoke job that runs only on push and the weekly schedule), while push still requires every job to succeed and fork pull requests still fail it on the hosted runner.

## [contract-v7.0.0] - 2026-12-17

### Added

- Scenarios `wire/slow-headers-body-inactivity` (headers delayed past a small `bodyInactivityLimit` in real time succeed), `logging/throwing-logger` (a throwing logger after a created search loses neither the search nor its key) and `options/per-call-overrides` (per-call `requestTimeout`, `maxRetries` and `maxRetryWait`), plus the `client.seams.logger` schema seam (`throwing`).
- The `tracing` Rust feature and the `resend_start` Rust helper, with `client` and `native-tls` Rust features and the re-exported `reqwest` type.
- TypeScript `dangerouslyAllowBrowser`, the .NET `RequestOptions` object for per-call overrides, and the native logger types: PHP PSR-3 `LoggerInterface` or callable, Python `logging.Logger`/`LoggerAdapter` or callable, .NET `ILogger`, Go `*slog.Logger`.
- `RELEASES.md` with the planned SDK releases and the contract's latest-pin rule.
- `tools/observations_schema.py`, standard-library validation of raw observations, and a `--serve` JSON-lines mode on `tools/check_observations.py` (`document`, `scenario`, `vector`, `vectors`, `quit`) so SDK runners need no private checker imports.

### Changed

- **Breaking:** `requestTimeout` is a total per-attempt timeout (connect, response headers and body) applied to every operation; its default is 130 s for every operation (it replaces the 30 s default for non-synchronous requests).
- **Breaking:** `bodyInactivityLimit` (30 s) applies only after the response headers arrive, to gaps between body bytes; it must never be a stack read timeout or idle timeout that also covers the wait for headers. The HTTP stack handles compression framing, including a truncated compressed stream; the dedicated rule and `wire/compressed-body-short` are removed.
- **Breaking:** the default `webhookMaxBodyBytes` cap is 32 MiB (33554432), not 1 GiB.
- **Breaking:** the logger option takes each language's native logger at debug level, one diagnostic per attempt, retry or response, with no API or webhook keys, request or response bodies, or full header maps; the SDK catches and drops logger exceptions. Rust removes its bespoke logger option and emits `tracing` debug events behind the `tracing` feature.
- **Breaking:** .NET per-call overrides are a `RequestOptions` object (`WaitTimeout`, `RequestTimeout`, `MaxRetries`, `MaxRetryWait`) passed before the `CancellationToken`, which stays last. Rust's `http_client` takes a `reqwest::ClientBuilder` and the SDK applies `Policy::none()` and its own timeout. Go's `WaitOption` and `RequestOption` stay distinct.
- **Breaking:** `Retry-After` seconds parse with the language's standard integer parser; overflow, malformed input and non-integers are unparsable (backoff), and the 400-digit and year-9999 cases are removed. Webhook tolerance uses whole-second clocks and timestamps and remains inclusive and symmetric.
- **Breaking:** the synthetic rules and cases for a late-returning sleep, `errors/method-not-allowed-with-allow`, `timestamp-plus-sign`, the signing-key U+001C/BOM wording and the comma-joined webhook header are removed. The realism bar is stated in CONTRACT.md and CONTRIBUTING.md.
- Webhook out-of-window messages and enum docs no longer call the request authentic, since tolerance is checked before the HMAC.
- CONTRACT.md documents the latest-pin rule for `ci/release/release.py` and no longer carries the empty generated "Message templates" and "Call forms" sections or the "no public reqwest type" and "no options in v1" notes.
- The observations checker validates observations against the schema, requires the in-process `requests` trace, rejects an unknown exchange ID, validates error and meta expectation field names against `contract/errors.json` and `spec/models.json`, and compares media types case-insensitively in step with `mock/server.py`.
- Conformance CI runs on pull requests: the required `ci-passed` check runs on a GitHub-hosted runner and fails fork pull requests with "a maintainer must push this branch" without checking out fork code. The shared `install-tools` action installs the pinned mise when missing, the separate `install-mise` CI step is gone from the template, `sync_shared.py` stops copying `biome.json` into SDK repos, the unused `COVERAGE_CRITICAL_FLOOR` template env is removed, and release jobs no longer re-verify SHA256SUMS on every artifact download.
- The LLM eval is advisory feedback only: `llm-eval/tasks.json` marks high-severity findings `highSeverity` (never `blocking`), and `llm-eval/PROTOCOL.md` drops pass-threshold, blocker and waiver wording while keeping the scores as comparison feedback.
- Stale plan, triage/spike and owner-handle references are removed from scenarios, DECISIONS.md, ci/release/notes.py and the workflows; README and CONTRACT.md describe the new checker, scripts, workflows, `RELEASES.md` and the realism bar.

### Removed

- `wire/compressed-body-short`, `helpers/verify-webhook-clock-fraction`, `errors/method-not-allowed-with-allow`, `idempotency/conflict-sleep-returns-late-perform-search`, `idempotency/conflict-sleep-returns-late-start-search`, and webhook vectors `tolerance-299-5-past`, `tolerance-300-4-past`, `tolerance-300-4-future`, `tolerance-300-5-past` and `timestamp-plus-sign`.
- The `short-encoded-body` fault and `encoding.cut` from the scenario schema, the mock server, `tools/common.py` and `faults/post-undecodable-2xx-then-replay`.
- The `clock.sleepOverrun` scenario seam.
- `contract/errors.json` message-template and call-form notes.

### Fixed

- Scenario timing for the 130 s `requestTimeout` default: `lifecycle/perform-search-poll-error-is-not-retryable`'s `timeouts` case now uses the 130 s attempt windows (first poll 135.5 s, `waitForSearch` at 396.5 s, ending at 788 s), and the affected scenario comments state 130 s.
- The mock server's `bad-encoding` fault now sends bytes with no valid gzip prefix, so every stack's decoder rejects them; `edge/bad-encoding-on-5xx`, `faults/bad-encoding` and `faults/post-undecodable-2xx-then-replay` state that.

## [contract-v6.0.0] - 2026-12-17

### Changed

- Rust's public HTTP-client injection is `http_client(reqwest::Client)`; the public `Transport` trait and `PartialFailure` type are removed.

## [contract-v5.0.0] - 2026-12-17

### Changed

- Scenario and webhook-vector expectations are written explicitly in their sources and recipes. Scenario expansion no longer derives expectations, the scenario check validates only the schema and simple structure (step and exchange IDs, step arguments, concept names, error classes, message key phrases and the defaults dump), and the observations checker fills message key phrases from names.json concept names and shares its partial-value matcher with the checker vectors (`tools/matching.py`).
- Server-supplied response text and headers are no longer rewritten or redacted. API and webhook keys still never appear in SDK-generated messages, logs, string, debug, JSON or serialised forms, and transport causes still don't leak request headers or keys; key-absence checks remain.

### Removed

- The seventh Python reference implementation: `tools/references.py`, `tools/decisions.py`, `tools/derive.py`, `tools/messages.py`, `tools/normalise.py` and their unit tests.
- The duplicate `helper.Search.isDeleted` and `helper.SearchSummary.isDeleted` model helpers from `contract/names.json`, CONTRACT.md, scenario expectations and webhook vectors; the wire field `deleted` stays.
- `rate-limits/repeated-response-headers`: repeated response headers still count as missing, but no producer emits them.

## [contract-v4.0.0] - 2026-12-16

### Changed

- Webhook bodies without `event_id` are searches created through API v1: `verifyWebhook` raises `WebhookMalformedBodyError` with a message saying so, and v1 normalisation, vectors and v1/v1.1 pair checks are gone.
- Jitter draw order is no longer pinned; a bound or deadline gives `SearchWaitTimeoutError` while waiting on a known search ID, `SearchOutcomeUnknownError` after an ambiguous POST /search attempt and `ApiTimeoutError` otherwise. Messages are each SDK's own wording, scenarios assert at most one key phrase, and the request-ID suffix templates and per-language call forms are gone.
- DELETE treats a typed `not_found` on a retry after an earlier no-response or 5xx as success with no confirming GET.
- `requestTimeout` maps to each HTTP stack's native per-attempt timeout; the body inactivity limit maps to its read or idle timeout where it has one, and each SDK's docs page states what its timeouts cover. The per-SDK PHP timeout matrix is gone, and `wire/injected-client-timeouts` now checks only the injected default client's stack timeout and the .NET `HttpClient.Timeout` case.
- `Retry-After` and `Date` parse with the language's standard HTTP-date parser, which accepts IMF-fixdate, RFC 850 and asctime per RFC 9110; the server-`Date` skew correction and the 365-day clamp stay. Rate-limit and credits headers parse into the language's integer type, and overflow is unusable: the 2^53-1 and year-9999 caps are gone.
- The base URL parses with the language's standard URL parser and requires https, or http to a host the parser reports as loopback; userinfo, a query or a fragment and an empty path are refused, the `/v1` hint stays, and paths are appended to its path.
- `decoding/wrong-typed-scalars` omits `X-AlsoAsked-Credits` on its out-of-range body so a now language-dependent header overflow isn't pinned.
- `rate-limits/malformed-rate-limit-headers-on-error` uses an unusable non-numeric `X-RateLimit-Reset` and credits value, so the error's `rateLimit` and `credits` are absent in every language.

### Added

- `rate-limits/http-date-forms` covers Retry-After and Date in the IMF-fixdate, RFC 850 and asctime forms.

### Removed

- API v1 webhook body normalisation and the `webhooks/v1-sandbox-plain-tree` vector; the other recorded v1 vectors and `webhooks/v1-*` scenarios now assert `WebhookMalformedBodyError`.
- `clock/jitter-draw-order`, `clock/cut-sleep-takes-its-jitter-draw`, `clock/no-jitter-draw-for-ending-attempt`, `clock/429-sleep-returns-late-after-ambiguous-post`, `clock/429-sleep-returns-late-past-wait-timeout`, `clock/429-sleep-returns-late-with-known-search-id`, `lifecycle/delete-confirming-get-retried`, `lifecycle/delete-not-found-after-lost-response-unconfirmed`, `controls/wrong-message-not-contains`, `lifecycle/wait-timeout-sentence-no-ids`, `lifecycle/wait-timeout-sentence-ray-id`, `lifecycle/wait-timeout-sentence-request-ids`, `errors/200-not-json-on-get-search`, `errors/200-not-json-with-ray-id-on-get-search`, `edge/reset-on-get-search`, `edge/html-502-on-get-account` and `edge/cloudflare-524-without-request-id`.
- `contract/errors.json` message templates, call forms and `messageNotContains` expectations, and the Go-only `member.APIError.unwrap` names row: a deadline that ends a 429 sleep raises `ApiTimeoutError`.
- `wire/trickled-headers`, the PHP timeout matrix in CONTRACT.md and DECISIONS.md, and `wire/injected-client-timeouts#request-timeout`.
- `rate-limits/malformed-retry-after` cases for an RFC 3339 value, an IMF-fixdate without GMT, decimal and negative seconds, RFC 850, asctime, a wrong weekday and a nonexistent date; the four cap cases of `rate-limits/malformed-rate-limit-headers`; and the `requires` conditions for raw Retry-After and raw Date header text and for bounding an injected client's time to headers per request.
- `requests/base-url-refused` cases for empty, dot and percent-encoded path segments, backslashes, whitespace, empty and non-ASCII hosts, ports, empty queries and fragments and userinfo's empty path; `requests/plain-http-non-loopback` shorthand and IPv4-mapped cases; and `requests/from-env-non-loopback-http#trailing-newline`.

## [contract-v3.0.0] - 2026-12-16

### Changed

- Integer fields take whatever the standard JSON decoder yields as an integer within the field's type range; anything else decodes as missing, and accepting an integral float is optional and not pinned. Coordinates still accept any finite standard-parser number. The exact-JSON-token rule, token scanners and derived expectations are gone.
- Timestamps decode with the language's standard RFC 3339 or ISO 8601 parser, with an offset required and the result converted to UTC; parser failures and times the type can't hold decode as missing. Lower case, long fractions, odd offsets and the 0001–9999 range are no longer pinned.
- Response compression is negotiated and decoded by the HTTP stack. Per-SDK `Accept-Encoding` rules, concatenated gzip members, trailing bytes, missing trailers and a truncated second gzip member are no longer pinned.

### Removed

- `decoding/exact-number-tokens`, the raw exact-token body files, and the integral-float, exponent-form and `1e400` cases of `decoding/wrong-typed-scalars`; deterministic plain-integer, wrong-type, fractional, out-of-range and coordinate cases remain.
- `decoding/timestamp-forms` cases for lower case, long and one-digit fractions, an extreme offset and the 0001–9999 bounds; `decoding/unusable-timestamps` keeps zone-less, date-only and not-a-string.
- `wire/compressed-body#gzip-concatenated`, `wire/compressed-body#gzip-trailing-bytes`, `wire/compressed-body-short#gzip-no-trailer`, `wire/compressed-body-short#gzip-second-member-truncated` and the Rust-only `edge/rust-br-on-200`.

## [contract-v2.0.4] - 2026-12-16

### Changed

- The central observation checker skips serialisation expectations for languages without a serialisation round trip, resolves `$ref` required headers from observed step outcomes, enforces `spec/requests.json` JSON types on request bodies, compares TypeScript numbers as IEEE doubles, checks `hasCause: false`, rejects unknown top-level expectation keys, and checks request-form webhook vector `reads`.

## [contract-v2.0.3] - 2026-12-16

### Added

- `tools/check_observations.py` and `scenarios/schema/observations.schema.json`: SDK runners dump raw observations of a scenario, case or webhook vector, and one standard-library checker compares them against the expectations and checker vectors and returns the results document `tools/check_results.py` validates.

## [contract-v2.0.2] - 2026-12-16

### Changed

- Every CI job installs only the mise tools its commands need, through the first-party `install-tools` composite action; the shared template and `tools/sync_shared.py` copy the action into every SDK repo.
- CONTRACT.md is substantially shorter and scan-friendly, with one rule per bullet and scenarios as the detail; dated history and decision rationale moved to DECISIONS.md.
- The webhook tolerance check order is stated consistently in the defaults table.

## [contract-v2.0.1] - 2026-12-16

### Changed

- The SDK names check is one-directional: every concept must exist under its name, and extra public surface is left to each language's baseline tool.
- The webhook vectors keep only deliveries the API, its edge or a plausible caller configuration can produce: basic signature, key, tamper, missing-header, tolerance and cap cases, unknown fields, and the recorded v1, v1.1 and website-search bodies. The 40 removed recipes covered exotic inputs (Arabic-Indic digits, a leading NBSP, 13-digit timestamps, non-ASCII and 95/97-character signatures, a signing key with a BOM or control character, duplicate and comma-joined headers, and most hand-written malformed bodies); CONTRACT.md no longer cites them and the `requests/webhook-key-absent-from-errors` scenario runs the kept vectors.
- The LLM eval is advisory feedback for the SDKs and their docs, never a release gate: `llm-eval/PROTOCOL.md`, `llm-eval/tasks.json` and the checklists no longer present a sweep result, a 90 % success rate or a `blocking` check as a release condition.
- The per-SDK review checklist is a short guide to where to look and what evidence to record, pointing to CONTRACT.md for the rules instead of restating them.

### Removed

- `duties.yaml`, `tools/duties.py` and the weekly duties report from the SDK health workflow: the unmaintained list had 32 of 34 duties open, including ones whose trigger had passed.
- Webhook verification checks the timestamp's tolerance before reading a stream or request body, so a body over the cap with missing or out-of-tolerance headers is a verification error and is not read (`over-cap-unsigned`).
- Rust gains `Client::resend(inputs, key)`, a safe-resend helper that copies every `SearchInputs` field and the error's idempotency key.
- Release checks no longer force an SDK version bump to match a contract tag bump; SDK SemVer follows the SDK's own API and behaviour.

## [contract-v2.0.0] - 2026-12-16

### Added

- A `logger` client option in every SDK: an optional logging hook receiving human-readable diagnostics, never containing the API key or signing key.
- Per-call `requestTimeout`, `maxRetries` and `maxRetryWait` overrides on every API operation (Rust returns a derived client from `with_request_timeout`, `with_max_retries` and `with_max_retry_wait`; Go exposes `WithCallRequestTimeout`, `WithCallMaxRetries` and `WithCallMaxRetryWait`).

### Changed

- The public contract, scenarios, vectors, examples and tooling no longer cite internal planning or review documents or personal account data. Wording only; no contract rule changes.
- The contract removes `close()` from PHP, TypeScript, .NET and Go; Python keeps it and Rust closes on drop. The webhook scenario `requests/use-after-close` runs only for Python.
- Versioning is decoupled: scenario, fixture, vector and tooling changes are contract patches and never force an SDK release; SDK versions follow each SDK's own API and behaviour. The Correction class is removed (a behaviour correction is a major), and after 1.0 contract changes are additive until an owner-approved major.
- The PHP install line is `composer require alsoasked/also-asked-php` now that Guzzle is a required dependency.
- The shared CI template skips `ci-passed` for fork pull requests, and the release template no longer copies the Go-only `GO_SUM` env into every SDK.

## [contract-v1.12.2] - 2026-12-16

Corrections from the Rust SDK review: Rust's built-in transport now owns gzip (the contract no longer asks for reqwest's gzip feature), the inclusive timestamp upper bound is jiff's maximum, the Rust resend form parses its key, and a Rust-only `PartialFailure` transport error carries a response whose body couldn't be read whole.

### Changed

- **Correction:** Rust sets `Accept-Encoding: gzip` and decodes multi-member gzip itself; reqwest's gzip feature is not used. The inclusive timestamp upper bound is `9999-12-30T22:00:00Z` (jiff's `Timestamp` maximum). The Rust resend form is `perform_search(terms).idempotency_key("{idempotencyKey}".parse()?)`.

### Added

- The Rust-only `PartialFailure` struct and its `new` constructor, so a custom `Transport` can report a response whose headers arrived but whose body couldn't be read whole.

## [contract-v1.12.1] - 2026-12-16

### Added

- `ci/release/languages.json` names Rust's conformance jobs (`conformance results` and `coverage`); no contract rule changes.

## [contract-v1.12.0] - 2026-12-16

Follow-up review fixes for the 2026-12-16 comparison. A minor release (CONTRACT.md, "Versions"): it adds required
results for the new scenarios and corrections that change Python, PHP and Go behaviour. Each SDK ships it in at
least a minor release.

### Added

- `decoding/exact-number-tokens`, using raw body files: int32 bounds (`2147483647`, `-2147483648`) accepted and
  exact fractional/overflow tokens (`2147483647.0000000001`, `2147483648`) decoded as missing; int64 bounds
  (`9223372036854775807`, `-9223372036854775808`) accepted and exact fractional/overflow tokens
  (`52.0000000000000001`, `9223372036854775808.0`, `-9223372036854775809.0`) decoded to 0; position list items at
  int32 bounds and exact fractional tokens; coordinate `1.7976931348623157e308` accepted and `1e400` decoded as null.
- `wire/compressed-body-short#gzip-second-member-truncated`: a complete gzip member followed by a second member
  that starts with the gzip magic and is cut short is a read failure (`ApiConnectionError`).
- `wire/empty-compressed-body`: a DELETE 204 with `Content-Encoding: gzip` and no body bytes succeeds and returns
  the DELETE's `ResponseMeta`; the empty body isn't decompressed or rejected.

### Changed

- CONTRACT.md states that redaction applies only where server-controlled text becomes error text, while successful
  response values and metadata are returned as received and never rewritten; that an empty body stays empty even
  when `Content-Encoding` names an encoding; that Go sets and decodes `Accept-Encoding: gzip` itself while
  TypeScript lets the stack decode; that trailing bytes not starting another gzip member are ignored but a
  truncated or corrupt second gzip member is a read failure; that integer integrality and range are judged from the
  exact JSON token, not a double rounding; that coordinates accept any JSON number whose double value is finite;
  and that a null or wrong-typed scalar list item decodes to its item type's default.
- **Correction:** integer-field integrality and range are judged from the exact JSON number token and coordinates
  from their double value, and list items decode individually to their item type's default; Python, PHP and Go
  decoding follows these rules.
- **Correction:** Go sets `Accept-Encoding: gzip` itself, including with an injected transport and overriding
  `DisableCompression`, and decodes the body itself after the bounded read; an empty compressed body stays empty,
  and a second gzip member that starts with the magic and is truncated or corrupt is a read failure.
- `tools/normalise.py` and `tools/decisions.py` parse raw JSON body files with exact decimal tokens for integer
  checks and decode coordinates from their double value.

## [contract-v1.11.0] - 2026-12-16

### Added

- `requests/use-after-close` checks that `newIdempotencyKey` still returns a UUID v4 after close,
  sending no request.
- `requests/base-url-refused` cases for `.` and `..` path segments (including `%2e`, `%2E` and
  mixed forms), backslashes anywhere in the URL, and inner tabs, spaces and newlines.
- `decoding/wrong-typed-scalars`: wrong-typed scalars, fractions in integer fields and out-of-range
  integers decode like missing fields, while integral JSON numbers (including `52.0` and `1.1e2`)
  in integer fields and finite numeric coordinates are accepted.
- `decoding/null-non-nullable-fields`: nulls in non-nullable fields decode to their manifest
  defaults; nullable fields stay null.
- `decoding/timestamp-forms` and `decoding/unusable-timestamps` cases for lower-case `t` and `z`,
  extreme offsets, one-digit fractions, the year bounds, and malformed offsets, times and dates.
- `lifecycle/wait-timeout-cuts-final-body`, `lifecycle/delete-first-attempt-not-found`,
  `safety/redirect-without-location`, delete-confirmation cases where a 5xx and a 429 precede a
  typed `not_found` in either order, and `wire/compressed-body` cases for concatenated gzip
  members and trailing bytes.

### Changed

- CONTRACT.md states that every call after `close()` except `newIdempotencyKey` raises
  `ConfigurationError`, that an in-flight call finishes while the next `iterateSearches` page is a
  new call, what the checked .NET secret form is, that a 3xx without `Location` names the missing
  header, and the wrong-typed-scalar decoding rule, base-URL refusals and compressed-body shapes.
- `tools/normalise.py` decodes wrong-typed scalars, fractional or out-of-range integers and
  non-finite coordinates like missing fields, and rejects offsets with minutes past 59 or hours
  past 23.
- `mock/server.py`'s `plain_body_of` reads the body's provenance `of`, so encoded bodies need not
  share their plain body's name.

### Fixed

- Format and type-check the Python conformance checker tools and tests to satisfy the shared
  checks.

## [contract-v1.10.1] - 2026-12-15

Test-only patch: the scenario checker tests' intentionally invalid argument and field names no
longer trip the shared spelling linter.

## [contract-v1.10.0] - 2026-12-15

A minor (CONTRACT.md, "Versions"): conformance-review additions to the scenarios and test tooling. No SDK
behaviour must change.

### Added

- `helpers/new-idempotency-key` states `distinctSteps`, so runners check that both returned values
  differ.
- `edge/cloudflare-body-ray-id-rules` adds boolean, null, array and object body `ray_id` cases,
  and empty and repeated `CF-Ray` headers falling back to a usable body Ray ID.

### Changed

- The `helpers/sign-webhook-for-testing` scenario now expects the exact timestamp and signature
  from each vector, and includes a vector whose signed timestamp differs from its `now`.
- `tools/check_results.py` validates result entry shape, pass names, cell pass claims, and a
  wire-only result that left out all needed passes.
- `tools/check_results.py` validates the optional `trace` shape.
- Case-level scenario references are checked like top-level ones, and the mock server fails an
  unknown exchange in `distinctIdempotencyKeys`.
- The scenario checker validates step argument names and the remaining hand-authored expectations
  (`fieldErrors`, `argument`, `contentType`, `location`, `bodyExcerptLength`, `searchId`, `page`,
  `stringFormsOmit`, `secretsAbsent`).
- Removed the unused `client.seams.webhookNow` field from the scenario schema and contract text;
  the webhook clock is an internal SDK seam.
- Rust names no conformance job while its SDK is a signature-only stub, so the release gate refuses
  a Rust release until a conformance runner exists.

## [contract-v1.9.0] - 2026-12-15

Corrections and scenarios from the independent review of the Go SDK. A minor (CONTRACT.md, "Versions"): each SDK
ships it in at least a minor release.

### Added

- `idempotency/conflict-sleep-returns-late-start-search` and
  `idempotency/conflict-sleep-returns-late-perform-search`: a 409 conflict sleep that returns late past
  `startSearchConflictBudget` or `waitTimeout` sends no further POST and raises `SearchOutcomeUnknownError` with the
  typed-409 message.
- `idempotency/conflict-then-lost-response`: a typed 409 followed by a retry that got no response keeps the typed-409
  message.
- `lifecycle/wait-for-search-deadline-passed`: `waitForSearch` whose deadline has already passed sends no request,
  raises `SearchWaitTimeoutError`, and ends its message with `suffix.notSent`.
- `requests/bom-body-excerpt`: an untyped error body's leading UTF-8 byte order mark stays in `bodyExcerpt`.
- `decoding/unusable-timestamps` cases `offset-underflow` and `offset-overflow`: a timestamp whose offset conversion
  falls outside `0001-01-01T00:00:00Z` through `9999-12-31T23:59:59Z` decodes as missing.
- The Go-only names row `member.APIError.unwrap` and the `errorField.cause` note for it: `*APIError.Unwrap` returns
  `context.DeadlineExceeded` when the caller's context deadline ended a 429 sleep.

### Changed

- **Correction:** the retry table says explicitly that a 5xx is status 500 through 599, and `tools/decisions.py`
  follows it: a status of 600 or more is not a server error and is never retried.
- **Correction:** the 409 conflict rule states that a late-returning conflict sleep still ends the call before another
  POST, and `SearchOutcomeUnknownError.409` is used whenever the last response was the typed 409, including when a
  bound ends the call during its sleep.
- **Correction:** the deadline rule states what `waitForSearch` does when its deadline has already passed before its
  first attempt: it sends no request and its `SearchWaitTimeoutError` message ends with `suffix.notSent`.
- **Correction:** the body excerpt definition says explicitly that a leading UTF-8 byte order mark stays in the
  excerpt, and the decoding rule says an offset conversion outside years 0001 through 9999 counts as a missing
  timestamp. `tools/normalise.py` treats that conversion overflow as missing.

## [contract-v1.8.0] - 2026-12-15

The shared body Ray ID rules are stated in the contract, with scenarios covering per-attempt IDs, redirects and
invalid values. A minor (CONTRACT.md, "Versions"): each SDK ships it in at least a minor release.

### Added

- `edge/cloudflare-body-ray-id-per-attempt` (`body-only-then-body` and `header-then-body`) and
  `safety/redirect-with-body-ray-id`: a Cloudflare JSON error body's `ray_id` is a response's Ray ID when no usable
  `CF-Ray` header is sent, recorded for every attempt and on redirects. They cover the TypeScript, Go and .NET SDKs'
  body Ray ID gaps.
- `edge/cloudflare-body-ray-id-rules` (`empty-body`, `comma-body`, `fractional-body`, `numeric-body`,
  `unusable-header-uses-body`, `header-wins`, `2xx-body-ignored` and `2xx-decode-failure-ignores-body-ray-id`):
  CONTRACT.md now states the shared body Ray ID rules: the usable `CF-Ray` header wins, a body `ray_id` counts only
  on responses of 300 or above, and only as a non-empty string without a comma; numeric, boolean, null and array
  values count as absent. `tools/messages.py` derives Ray IDs by the same rule.

## [contract-v1.7.0] - 2026-12-14

Three corrections from the independent reviewer's feedback on contract-v1.6.0: a `NotFoundError` from `performSearch`
isn't told to wait for a search that is gone, `suffix.notSent` no longer repeats the time limit, and Go's
`SearchWaitTimeoutError.Unwrap` never returns `context.Canceled`. A minor (CONTRACT.md, "Versions"): each SDK ships it
in at least a minor release.

### Changed

- **Correction:** a `NotFoundError` that `performSearch` raises once the search ID is known (a typed `not_found` on a
  poll) no longer gets `suffix.searchKnown`: the search is gone from the history, so the sentence's advice to call
  `waitForSearch` would only 404 again. Its `retryable` stays false (`NotFoundError`'s own); only the message changes,
  and it keeps just the class's message and the request-ID sentence. `SearchDeletedError` and
  `SearchWaitTimeoutError` already had their own messages. `lifecycle/poll-fails-after-retried-post` (base,
  `typed-404`, `untyped-502-first-post`) and `faults/failures-on-perform-search-poll#typed-404` assert
  `messageNotContains: ["was created"]`, and their derived message parts lose the sentence. `tools/messages.py`
  models it.

- **Correction:** `suffix.notSent` reads "No request was sent, {method} {path}." and no longer repeats the time limit:
  the class's own message (`ApiTimeoutError`'s, for a passed deadline) already says it, and the old text read twice
  over once the two were joined. `lifecycle/deadline-passed-before-first-attempt` and `tools/messages.py`
  (`check_not_sent`) follow.

- **Correction:** Go's `(*SearchWaitTimeoutError).Unwrap` returns `context.DeadlineExceeded` when the caller's context
  deadline ended the wait, and nil when `WithWaitTimeout` did; it never returns `context.Canceled`, because a cancel
  ends the call with the context's own error (and `*SearchOutcomeUnknownError` after an ambiguous POST), not with a
  `SearchWaitTimeoutError`. This corrects the v1.6.0 row `member.SearchWaitTimeoutError.unwrap`, its generated table
  and CONTRACT.md's Go names bullet.

## [contract-v1.6.0] - 2026-12-14

Four corrections from the owner-triaged independent review of the Go SDK: a `performSearch` error after the search
exists is not retryable, Go's `SearchWaitTimeoutError` wraps the context error, a call that sent nothing says so, and
an empty port in a base URL is refused. A minor (CONTRACT.md, "Versions"): each SDK ships it in at least a minor
release.

### Added

- `requests/base-url-refused#empty-port` and `#empty-port-http-loopback`: `https://api.example.test:/v1.1` and
  `http://127.0.0.1:/v1.1` are refused as a `ConfigurationError`, with no request, for every SDK that runs the other
  port cases, .NET included.
- `lifecycle/deadline-passed-before-first-attempt`: `getAccount` with a deadline of 0 s sends no request and raises
  `ApiTimeoutError` with `attempts` 0, `retryable: true` and the `suffix.notSent` sentence, not `suffix.noResponse`.
  PHP, sync Python and Go run it (Rust's `getAccount` has no deadline option).
- `lifecycle/perform-search-poll-error-is-not-retryable`: the same failing poll under `performSearch` (s1) and
  `waitForSearch` (s2), for three typed 500s, three untyped 502s, three resets, three timeouts and a 200 that isn't
  JSON. s1's error is `retryable: false` and its message holds `suffix.searchKnown`; s2's keeps the class's own
  `retryable` and has no such sentence.

### Changed

- **Correction:** an error `performSearch` raises once the search ID is known (a poll failed after the POST's 2xx, so
  the error carries `searchId`) has `retryable: false` whatever its class (`ServerError`, `RateLimitError`,
  `ApiError`, `ApiConnectionError`, `ApiTimeoutError`, `UnexpectedResponseError`), because calling `performSearch`
  again generates a new key and creates and charges a second search. The class, its parent, `type` and `statusCode`
  are unchanged, and the errors of `waitForSearch` and of every other call keep the class's own `retryable`
  (calling `waitForSearch(id)` again is safe). The message gains the new template `suffix.searchKnown` ("Search
  {searchId} was created. To keep waiting for it, call {call.waitForSearch}; don't perform it again.") after the
  class's message and before the request-ID sentence, which stays the last; `SearchWaitTimeoutError` and
  `SearchDeletedError` keep their own messages. `lifecycle/poll-three-typed-500`,
  `lifecycle/poll-fails-after-retried-post` (`three-typed-500s`, `three-resets`), `lifecycle/poll-faults-after-success`,
  `lifecycle/poll-after-retried-poll` and `faults/failures-on-perform-search-poll` now expect it (the last through
  derived expectations), and `tools/decisions.py`, `tools/messages.py` and `tools/derive.py` model it.
  `{searchId}` joins the placeholder table, and the error table has a note under its `retryable` column.

- **Correction:** Go's `*SearchWaitTimeoutError` wraps the context error. `call.deadline` already said a Go deadline
  gives the deadline option's error classes, wrapping `context.DeadlineExceeded`, but `SearchWaitTimeoutError` had no
  `Unwrap`, so `errors.Is(err, context.DeadlineExceeded)` was false when a context deadline ended a `PerformSearch` or
  `WaitForSearch` wait. The new Go-only names row `member.SearchWaitTimeoutError.unwrap` gives it: `Unwrap` returns
  `context.Canceled` or `context.DeadlineExceeded` when the caller's context ended the wait, and nil when
  `WithWaitTimeout` ended it. CONTRACT.md's Go names bullet and the `errorField.cause` note say so.

- **Correction:** the request-ID sentence of a call that ended with no request sent (`attempts` 0: its deadline or
  context had already passed before the first attempt) is the new template `suffix.notSent` ("No request was sent: the
  call's time limit had passed, {method} {path}.") instead of `suffix.noResponse`, which would claim a last attempt
  was sent. `tools/messages.py` checks the sentence of a step with no exchanges and `attempts` 0.

- **Correction:** a base URL with an empty port (`https://api.example.test:/v1.1`, `http://127.0.0.1:/v1.1`) is a
  `ConfigurationError` at construction, like port 0 or 65536, and not the scheme's default port. CONTRACT.md,
  "Requests", lists it with the other port refusals. .NET runs these cases: `System.Uri` accepts the text, so its SDK
  must read `Uri.OriginalString`.

## [contract-v1.5.0] - 2026-12-14

A correction found by the independent review of the Go SDK. A minor (CONTRACT.md, "Versions"): each SDK ships it in at
least a minor release.

### Added

- `rate-limits/poll-429-backoff-grows`: a poll that gets three 429s without `Retry-After` waits 0.5 s, 1.5 s and 3 s
  (random 0, 0.5, 0.5), so the polls are at 5, 5.5, 7 and 10 s.

### Changed

- **Correction:** the backoff of a poll's 429 without a usable `Retry-After` grows with the 429s that poll has had in a
  row. A poll's 429 doesn't count against `maxRetries`, so the old text, which counted only the retries `maxRetries`
  covers, left n at 1 for every one of them, and an SDK that followed it retried the poll about once a second for the
  whole 20-minute wait (about 1,600 requests against a limit of 200 per 5 minutes). `tools/references.py` models it.
  A poll's 429 with a usable `Retry-After` is unchanged.

## [contract-v1.4.0] - 2026-12-14

The release check of the tag-is-publish SDKs, and a correction of the class of contract-v1.3.4. A minor
(CONTRACT.md, "Versions"): an SDK whose tag is the publish (Go and PHP) must add a block to its `release.yml`.

contract-v1.3.4 was released as a patch, but its new scenario `requests/empty-idempotency-key` is a result that PHP,
TypeScript, .NET, Python and Rust must now report, and it renumbers the steps of `requests/malformed-idempotency-key`
to s1 to s8, which a runner reads. That is a minor (a newly required result), and an SDK that pins this release
takes both as one.

### Changed

- `ci/release/check_template.py` requires the shared `install-gh` block in the `release.yml` of an SDK whose tag is
  the publish (the languages with a `smokeJob` in `ci/release/languages.json`: Go and PHP), so that its `gh` is the
  release `mise.lock` pins and not the runner image's. Go's `release.yml` has it. PHP's has not: the PHP SDK adds it
  before it moves its pin to this release.

## [contract-v1.3.4] - 2026-12-14

Fixes found while building the Go SDK. A patch (CONTRACT.md, "Versions"): the new scenario runs for the five other
SDKs, which already follow the text, and no SDK must act on the rest.

### Fixed

- `requests/malformed-idempotency-key` no longer has the empty key as its first step: Go's `SearchOptions.IdempotencyKey`
  `""` means that the SDK generates a key, so Go can't send an empty one. The step is its own scenario,
  `requests/empty-idempotency-key`, for the five other SDKs (`onlyFor`), and the other steps are renumbered s1 to s8.
- The Go names table's informative text: the `ctor.SearchOptions` note writes `Depth: new(3)`, since `Depth` is a
  pointer, and `member.Account.format` is `func (a Account) Format(...)`, a value receiver, so that an `Account` value
  and not only a pointer leaves out its email and name.
- The tag-is-publish SDKs' release notes carry the module's `h1:` hash: the shared `finish-notes` block passes
  `$GO_SUM` to `notes.py` (`--go-sum` defaults to it), which the Go release job sets from `same_bytes.py go`. Other
  SDKs leave it unset. Go's `release.yml` also uses the shared `install-gh` block, so it runs the `gh` of `mise.lock`.

### Changed

- The README's SDK table is regenerated: PHP, TypeScript, .NET and Python pin contract-v1.3.3.

## [contract-v1.3.3] - 2026-12-13

One scenario for text that was already there: `startSearch` has no wait bound. A patch (CONTRACT.md, "Versions"): no
runner change is needed, and an SDK that already follows the text passes it.

### Added

- `lifecycle/start-search-has-no-wait-bound` pins that `startSearch` has no wait bound: with `maxRetryWait` 3600 s, a
  429 with Retry-After 1500 s (above the 1200 s `waitTimeout` default) is slept in full, plus the jitter, and the
  resend's running search is returned. An SDK that carries the 20-minute wait limit onto the start path raises a
  timeout error at 1200 s.

### Changed

- The README's SDK table is regenerated: PHP, TypeScript, .NET and Python pin contract-v1.3.2.

## [contract-v1.3.2] - 2026-12-13

The two socket passes .NET Framework 4.8.1 couldn't run, and the README's SDK table. A patch (CONTRACT.md,
"Versions"): a runner that doesn't know the new condition runs the case as before.

### Fixed

- `clock/429-sleep-returns-late-after-ambiguous-post` now `requires` "the HTTP stack doesn't resend a request after a
  connection reset", as every other scenario that counts the requests after a `reset-before-write` does. .NET
  Framework's `HttpWebRequest` resends the reset POST itself, so the SDK saw no ambiguous attempt and sent a third POST
  the script doesn't have.
- A new runtime condition, "the HTTP stack gives the raw Date header text" (socket pass, .NET only), which
  `rate-limits/retry-after-with-malformed-date-header#rfc850-date` now `requires`. .NET Framework's `System.Net.Http`
  has no `NonValidated` view and hands over the RFC 850 `Date` as a valid IMF-fixdate, so the SDK measured the
  `Retry-After` date against it. A runner that doesn't know the condition runs the case, as before.

### Changed

- The README's SDK table is regenerated: PHP, TypeScript, .NET and Python pin contract-v1.3.1, and it shows their
  latest releases.

## [contract-v1.3.1] - 2026-12-13

Fixes for the problems the SDKs found while moving to contract-v1.3.0. A patch (CONTRACT.md, "Versions"): no SDK or runner must act on it.

### Fixed

- `tools/snippets.py check` checked the comment that must explain an example's `maxRetries: 0` or `maxRetryWait: 0`
  (contract-v1.1.19) only with concept coverage on, and every SDK runs it with `--no-coverage`, so the rule was never
  enforced. It now runs either way. Every SDK's examples pass it at this commit.
- `options/wait-timeout-refused` and `options/wait-timeout-non-finite` matched the argument with `(?i)wait_?timeout`,
  an inline flag ECMAScript's `RegExp` refuses, although CONTRACT.md ("Construction, arguments and forms") limits
  patterns to the syntax RE2 and ECMAScript share. They now use `[Ww]ait_?[Tt]imeout`, and `tools/scenarios.py check`
  fails a pattern with a group extension (`(?`), `\A`, `\z`, `\Z`, `\Q`, `\E`, `\p`, `\P` or a POSIX bracket.
- CONTRACT.md said "the first GET" of `waitForSearch` isn't capped by `waitTimeout`, which could be read as covering its
  retries too. It now says the first attempt of that GET, and that a retry of it is capped like any later attempt, as
  the reference checks already had it. The `wait_timeout` example session's description now says that
  `performSearch` raises before the first poll and that `waitForSearch(id)` then reads the search even with a
  `waitTimeout` of 0.
- `requests/base-url-refused#empty-host` and `#port-too-large` no longer run for .NET: its `baseUrl` option is a
  `System.Uri`, and `new Uri(...)` refuses both URLs with a `UriFormatException`, so a caller can never pass them and
  the runner failed before the SDK was reached.
- CONTRACT.md now says that `/_mock/connects` lists every proxy `CONNECT` the server saw, not one session's, and that no
  result depends on it because `wire/proxy-connect` only records `proxySawConnect`.
- CONTRACT.md's mock route table now documents `POST /_mock/deliver`'s optional `base64` field (the body to sign for
  kind `valid`, `tampered` or `stale`) and says that any other kind is refused.

## [contract-v1.3.0] - 2026-12-13

The fixes and additions of the review of contract-v1.2.0. Most SDK-facing entries are **Correction:**
(CONTRACT.md, "Versions"): each SDK ships this release in at least a minor release.

### Added

- `helpers/sample-webhook-body` pins `helper.sampleWebhookBody` to exactly the bytes of
  `webhooks/bodies/server-test/full-success-depth-3-v1.1.json`: the step's value is `{"sha256": ...}`, the lowercase
  hex SHA-256 of the bytes it returns (CONTRACT.md, "Webhooks" and "Normalised values"), and the reference checks
  compare it with the file. A runner adds the `helper.sampleWebhookBody` step.

- Vector `search-created`, the first to use `search_created`: a queued v1.1 body with `queries: null` decodes to an
  incomplete search with no queries (fixture `webhook-event-created`).

- Webhook vectors for the verification edges above: `signed-bom-body`, `signing-key-leading-bom`,
  `signing-key-trailing-control`, `timestamp-comma-joined` and `timestamp-duplicated` (first value, verifies),
  `timestamp-empty-value` and `signature-blank-value` (`missing_header`), `both-headers-malformed`
  (`invalid_timestamp`), `signature-trailing-tab` (trimmed, verifies), `tolerance-300-4-future` (a fractional clock
  300.4 s behind the timestamp is outside), and `over-cap-unsigned` (stream and request forms, `onlyFor` TypeScript,
  .NET and Go). `webhooks/bodies.php` takes a `prefix` for the BOM body.

- Vector `v1-sandbox-plain-tree`: the sandbox's API v1 body is a plain tree with no top-level copies (the sandbox
  presenter only drops `position` for v1), and every result stays. CONTRACT.md, "Webhooks", says copies are removed
  when present, never assumed, and the v1 pair check pairs it with `valid-sandbox-environment`.

- `python tools/contract.py check-tag <tag>` and the `contract-tag.yml` workflow, which runs it on every pushed
  `contract-v*` tag: the run fails unless the tagged commit's newest CHANGELOG section and CONTRACT.md's `Contract
  version:` line both name the tag, the slip of contract-v1.1.22 and contract-v1.2.0. CONTRACT.md, "Versions", gives
  the release-commit steps.

- Deadline scenarios for the calls that had none: `lifecycle/start-search-deadline` (an ambiguous attempt, a cut
  429 sleep, a typed 500 and an ambiguous attempt then a 429), `lifecycle/wait-for-search-deadline` (a poll gap and a
  poll's retry sleep), `faults/deadline-on-delete-search` and `faults/deadline-on-iterate-searches-page`, which
  fails an SDK whose `deadline` option bounds the whole walk instead of each page. They are `onlyFor` the languages
  with a `deadline` option for the call, plus Go through its context deadline (not for `iterateSearches`, whose
  context spans the walk), and Rust only for its request builders' calls.
  `clock/429-sleep-returns-late-after-ambiguous-post` and `clock/429-sleep-returns-late-with-known-search-id` pin
  that a 429 sleep returning late past the bound keeps both exceptions below.

- Cancellation scenarios beyond the 429 sleep: `cancel/cancel-during-in-flight-request` (a GET waiting for its
  headers), `cancel/cancel-during-body-read`, `cancel/cancel-during-conflict-sleep` and
  `cancel/cancel-during-perform-search-poll-gap`. Each expects `cancelled` and no further request, and CONTRACT.md
  ("Runners") says a cancelled step excuses neither an unconsumed reply nor an unexpected request.
  `clock/cut-sleep-takes-its-jitter-draw` and `rate-limits/conflict-without-usable-retry-after` pin the two rules
  below.

- `rate-limits/retry-after-clamped-to-a-year` (a 400-digit value, 31536001 and a year-9999 date, each reported as
  `retryAfter` 31536000 with a `RateLimitError` at once), `rate-limits/retry-after-with-malformed-date-header` (an
  RFC 850, RFC 3339 or wrong-weekday `Date` counts as absent, so the local clock measures the Retry-After) and
  `rate-limits/repeated-response-headers`. `rate-limits/malformed-retry-after` gains `+30`, `0x1e`, `1e1`, `3_0`, a
  wrong weekday and 31 Feb; `rate-limits/malformed-rate-limit-headers` gains the same lenient number forms for
  `X-RateLimit-*` and `X-AlsoAsked-Credits`. A source that lists a reply header twice now expands to a repeated
  header (it replaced the first), and a reply that sets `Date` itself gets no other ("Scenario sources").

- `decoding/timestamp-forms`, `decoding/unusable-timestamps`, `decoding/2xx-with-bom`,
  `idempotency/replayed-header-values` and the `number` case of `decoding/2xx-without-id` (see Changed).

- `contract/defaults.json` records the spec's `results_format` default, `tree`, among the server defaults
  (`getSearch.resultsFormat`), since no SDK sends the parameter and every search decodes the tree form, and a new
  `environments` block with the two key prefixes and inferred base URLs. `python tools/spec.py check` fails when a base
  URL isn't the spec's server URL or a key prefix isn't named in its security scheme; CONTRACT.md's options and
  defaults tables list them.

- `requests/exact-duplicate-terms` pins that `performSearch(["a", "a"])` sends both terms unchanged and surfaces the
  server's 422 as a `ValidationError` with one field error on `terms` ("terms: all array items must be unique.").

- `requests/use-after-close` (not for Rust, which closes by dropping) and a new step call, `method.close`: a runner
  that doesn't know it fails the scenario, so each runner adds it (CONTRACT.md, "Construction, arguments and forms").

- `options/negative-client-options`, `options/non-finite-durations`, `options/wait-timeout-refused` and
  `options/wait-timeout-non-finite` (see Changed). The scenario schema lets `maxRetries` be negative and
  `maxRetryWait` take a negative or tagged `{"$number": "NaN"}` duration, as `requestTimeout` already could; a
  duration's `seconds` may now be a `$number` tag, which a runner converts with its own arithmetic like any other.

- `edge/untyped-403-without-content-type` pins the untyped-403 message for an empty 403 with no `Content-Type`: the
  request was blocked before it reached the API, "(403, no content type)", with `contentType` absent. Every other 403
  scenario sent `text/html`, and Python said "(403, None)".

- **Correction:** `clock/429-sleep-returns-late-past-wait-timeout` pins that a 429 sleep which isn't cut by the bound but returns late,
  past it, still raises that 429's `RateLimitError` (CONTRACT.md, "Retries, timeouts and deadlines": whenever the bound
  has passed by the time the next attempt would start and the last response was a 429; other cases keep their classes).
  It adds a scenario field, `clock.sleepOverrun` (seconds, default 0, "Scenario sources", Seams): the runner's sleep
  seam returns every sleep of positive length that late, except a sleep cut at a bound. The reference checks add it to
  the windows and treat a sleep that returns past the bound as a cut call. Runners that don't read the field run every
  existing scenario unchanged.

- **Correction:** `clock/no-jitter-draw-for-ending-attempt` makes the rule "never a draw for an attempt that ends the call"
  observable: a call that ends on a 429 with no retry left must leave its draw for the next call's first jittered
  sleep (0.5 s, not 0.75 s). An SDK that draws before it checks whether a retry remains fails it.

- **Correction:** `lifecycle/wait-for-search-zero-timeout` pins `waitForSearch` with `waitTimeout` 0: one GET, then the complete search
  is returned (`complete`) or `SearchWaitTimeoutError` carries the last search (`running`), with no poll gap slept.
  CONTRACT.md, "Searching and waiting", states it.

- **Correction:** CONTRACT.md, "Retries, timeouts and deadlines", states that `startSearch` has no wait bound of its own: its retries
  (409 handling included) are bounded by `startSearchConflictBudget`, `maxRetryWait` and `maxRetries`, never by
  `waitTimeout`, and an SDK must not apply the 20-minute wait limit to it.

- Three gaps from the .NET SDK review are known and deliberately not specified: invalid UTF-8 in a v1 webhook body
  (D2), bad bytes or repeated names inside an unknown webhook field (D3), and integer fields given `3.0` (D9).

- **Correction:** `decoding/unfinished-status-with-queries` pins that a known unfinished status (`queueing`, `pending`, `running`,
  `fetching`) is never complete, even with `"queries": []` on the wire, one case per status; CONTRACT.md, "Decoding",
  says so in one sentence and that the wait helper stops on the same rule.

### Changed

- CONTRACT.md, "Versions", has a correction category: a change that makes an SDK do what the contract already meant,
  or what the real API needs, where following the old text would misbehave against the API, is a minor release even
  when an existing call then returns or throws something different for the same input, and its entry starts with
  **Correction:**. Any other same-input change stays major. A change a conformance runner must adopt (a new scenario
  field, a results-format change, a newly required result) is at least a minor. The same-input entries of
  contract-v1.2.0 below now carry the label; the **Breaking:** on the `UnknownEndpointError` message was one.

- `ci/release/release.py` refuses an SDK release whose version bump is smaller than the contract's bump between the
  pins of the SDK's previous release and this one: a contract minor needs at least an SDK minor, a contract major an
  SDK major (or, before 1.0.0, a minor). It skips a `contract-v*` tag that isn't X.Y.Z instead of crashing, and a
  failed git command or GitHub request is a refusal with its message, not a traceback.

- The release gate names jobs Rust's and Go's CI have: Rust's `test` and Go's `test (Go 1.27)`, in which their
  conformance runners and results checks must run before the first release. Go's version constant is the unexported
  `const version` in `version.go`, which the Go repo adds before its first tag (`version.go` didn't exist). A
  language's `smokeJob` in `ci/release/languages.json` (`sandbox smoke` for PHP and Go, whose tag is the publish) is
  what `ci_green.py` requires when no `--smoke-job` is given, so the verify job's `ci-green` block now needs the smoke
  job as the release task does; Go's CI has no `sandbox smoke` job yet and needs one before its first tag.

- `ci/release/check_template.py` fails a ci.yml whose `ci-passed` job doesn't need every other job, because branch
  protection requires only `ci-passed`. The .NET ci.yml leaves out `conformance` and the Python one `smoke`: each
  adds it when it moves its pin.

- **Correction:** Go's `SearchOptions.Depth` and `Fresh` are `*int` and `*bool`, like `NotifyWebhooks`, so Go can send
  `depth: 0` and `fresh: false` as "Requests" requires (`requests/golden-body-every-field` sends `fresh: false`).
  `ListSearches` and `IterateSearches` keep `page, count int` with 0 leaving the input out, since the server rejects 0
  for both; `names.json` and CONTRACT.md ("Names", "Requests") record it, and `errors/validation-two-errors` now sends
  `page=-1&count=101`, which every language can send, instead of zeros.

- **Correction:** Go's `*SearchOutcomeUnknownError` no longer unwraps to the last response's error: `Unwrap` returns
  only `context.Canceled` or `context.DeadlineExceeded` when the call ended by its context, and the last attempt's
  error is the new `Cause` field (`member.SearchOutcomeUnknownError.cause`). With the old chain,
  `errors.Is(err, alsoasked.ErrServer)` was true for an outcome-unknown error, and a retry loop built on the sentinels
  resent the search without its key, which can charge twice. CONTRACT.md, "Names", says so.

- CONTRACT.md, "Retries, timeouts and deadlines", now states two rules that were only in these notes: a 2xx POST whose
  body stalls past the body inactivity limit is ambiguous (the retry table and the outcome rule), and a search ID
  counts as known only once a complete 2xx from POST /search in that call has decoded. No SDK change beyond what
  these notes already asked.

- `tools/derive.py` covers parallel lanes: a call whose lane its search ID fixes gets every derived value, and one
  whose lane the runner's interleaving decides gets the values every lane it could take gives (`credits`,
  `rateLimit`, `replayed` in `parallel/concurrent-perform-search-distinct-keys`). `tests/` covers `clock.sleepOverrun`,
  the draw rules, the late-429 classes, the 409 end check, the Retry-After parsing and the first-GET time-to-headers
  rule directly.

- **Correction:** the first GET of `waitForSearch` isn't capped by `waitTimeout`: its time-to-headers limit is the
  smaller of `requestTimeout` (or its default) and the remaining deadline, and `waitTimeout` doesn't cut its body
  read, so `lifecycle/wait-for-search-zero-timeout` (whose GET now states `timeToHeaders` 30) is reachable on every
  stack. Every later attempt is capped as before. A zero limit gave up at once in Go, .NET and httpx and meant no
  limit in Guzzle.

- **Correction:** a 429 sleep that returns late past the bound raises that 429's `RateLimitError` only when no
  earlier POST /search attempt was ambiguous and the call isn't waiting on a known search ID; otherwise
  `SearchOutcomeUnknownError` or `SearchWaitTimeoutError`, as for a cut sleep. The sentence read as overriding both
  exceptions, which invites a resend that pays twice.

- **Correction:** a deadline that ends `startSearch` gives `SearchOutcomeUnknownError` after an ambiguous attempt,
  the 429's `RateLimitError` when it ends a 429 sleep, and `ApiTimeoutError` otherwise; the prose said any other case
  was `ApiTimeoutError`. CONTRACT.md also says that Rust's calls other than its request builders' have no `deadline`
  option. The reference checks measure an `iterateSearches` deadline from each page's start.

- **Correction:** a jittered sleep that starts and is then cut, at a bound or by cancellation, takes its draw
  (CONTRACT.md, "Retries, timeouts and deadlines", jitter): the SDK needs the jittered length to know whether the
  sleep passes the bound. Only an attempt that ends the call draws nothing, now including one whose bound has
  already passed, or that a cancel ended, when its response arrives. The reference timing model draws the same way;
  no committed scenario relied on the old model, so none changed.

- **Correction:** a typed 409 `idempotency_key_in_progress` without a usable `Retry-After` counts it as 0 in the
  conflict formula, so `conflictMinimumWait` sets the floor; "Rate limits" said backoff applies, which the reference
  checks never did.

- **Correction:** `Retry-After` (CONTRACT.md, "Rate limits"): a delta-seconds value of any length is parsed without
  overflow or warning, and every delay, either form, is clamped to 0 … 31536000 s (365 days) before it is used and
  before it is reported as `retryAfter`; an IMF-fixdate whose weekday isn't its date's, or whose date doesn't exist,
  is unparsable; and a `Date` header that isn't a valid IMF-fixdate is treated as absent, so the local clock is used.
  The `^[0-9]+$` and strict IMF-fixdate grammar stays. PHP raised an `ErrorException` on a 21-digit value under an
  error handler, TypeScript reported `Infinity`, Python backed off, and the SDKs read a malformed `Date` three ways.

- **Correction:** a response header that occurs more than once counts as missing (CONTRACT.md, "Responses"). A
  stack that joins repeats with a comma and a space gives a value the numeric headers and `Retry-After` refuse, and an
  `X-Request-Id` or `CF-Ray` value with a comma counts as missing. TypeScript saw the joined value; PHP and Python
  took the first.

- CONTRACT.md, "Idempotency keys", states what the server fingerprints under a key, in place of "The server compares
  terms in order": the terms as it searches them (trimmed, de-duplicated, in order), every option with its default
  filled in, the coordinates to 7 decimal places and the API version, never `async`; the mismatch check comes before
  any replay. "History" states that history is a rolling date window filtered by the team member's role, so a walk
  that crosses the window's edge can miss its oldest items without an error; each SDK's search history docs page says
  so. Wording only: no scenario changes.

- **Correction:** a timestamp decodes only from an RFC 3339 date-time with `Z` or a numeric offset, converted to UTC,
  with a fraction of any length truncated (never rounded) to the language's precision. A zone-less value, a date
  alone, another format, a date that doesn't exist or a non-string decodes as if the field were missing: the epoch,
  or null where nullable (CONTRACT.md, "Responses"). TypeScript read a zone-less time as local time. **For runners:**
  the normalised dump truncates times to milliseconds, with no trailing zeros (CONTRACT.md, "Normalised values"); no
  earlier scenario has a fraction, so only the new ones see it.

- **Correction:** a 2xx body that starts with a UTF-8 BOM is an `UnexpectedResponseError` (TypeScript's
  `TextDecoder` stripped it), and an `id` that isn't a JSON string fails like a missing one.

- **Correction:** `meta.replayed` is `true` only when `Idempotent-Replayed`, trimmed of spaces and tabs, is `true`
  compared ASCII case-insensitively; anything else, an absent header included, is `false`. The four built SDKs
  compared case-sensitively, so `True` and `TRUE` change. CONTRACT.md no longer credits the OpenAPI spec with
  `ResponseMeta`, which is `spec/models.json`'s.

- **Correction:** base URL edges are specified (CONTRACT.md, "Requests"; `requests/base-url-refused`). After the one
  trailing slash is removed, a base URL is a `ConfigurationError` at construction, whose message never contains the
  key or the URL's userinfo, when its path's last segment is exactly `v1` (new template
  `ConfigurationError.v1BasePath`, which says to use `/v1.1`: the API serves v1 there, with depth 3 by default and no
  query status), its path has an empty segment, it has userinfo, a query or a fragment (empty ones included), its
  host is empty or not ASCII, its port is outside 1 to 65535, or it has leading or trailing whitespace, which is never
  trimmed (from `ALSOASKED_BASE_URL` either, `requests/from-env-non-loopback-http#trailing-newline`). Loopback for
  plain `http` is decided on the host as written: `localhost`, a four-part dotted-decimal `127.x.y.z` or `[::1]`, so
  `127.1` and `[::ffff:127.0.0.1]` are refused (`requests/plain-http-non-loopback`). The SDKs disagreed on most of
  these, and every one of PHP, TypeScript and Python trimmed whitespace.

- **Correction:** identical terms are a 422, not a merge. CONTRACT.md said the server merges terms that are equal
  after trimming; it checks the body as sent against the spec's `uniqueItems` first, so only terms that become equal
  after its trimming are merged ("Requests", and the credit-cost sentence of "Names"). The PHP, Go and TypeScript doc
  comments that repeat the old claim change.

- **Correction:** a negative `maxRetries` or `maxRetryWait`, or a NaN or infinite duration where the language takes a
  plain number, is a `ConfigurationError` at construction; a negative, NaN or infinite `waitTimeout` is an
  `InvalidArgumentError` naming it, and nothing is sent. An SDK that exposes `startSearchConflictBudget` or
  `webhookTolerance` refuses a negative value the same way. Zero stays valid wherever it was.

- **Correction:** after `close()` every call raises `ConfigurationError` before sending anything, with a message that
  says the client is closed (CONTRACT.md, "Configuration and secrets"). Python raised a bare `RuntimeError`, and
  TypeScript and PHP stayed usable.

- **Correction:** every 429 is a `RateLimitError`, whatever its body: no type, an unknown type, or another known type
  such as `not_found`. It is retryable and retried as a 429, and its `type` keeps the body's raw type (CONTRACT.md,
  "Errors"; `errors.json` replaces `classification.statusFallbacks` with `statusClasses`, and the error types table
  reads "any 429, whatever its type"). The prose said only an untyped 429 fell back to `RateLimitError` while the
  class table said any 429, and .NET gave an unknown-typed 429 `ApiError` with `retryable` false yet retried it.
  `errors/any-429-is-rate-limit` pins both cases.

- `edge/html-502-on-get-search` is now `edge/html-502-on-get-account`: it repeated `edge/html-502` exactly, so it now
  sends its HTML 502s to `GET /account`. A runner's skip or allow list that names the old ID names the new one.

- A `requires` condition can leave out only the passes it affects, and `not-applicable` is no longer self-certified.
  The conditions live in `contract/requires.json` (the generated "Runtime conditions" table in CONTRACT.md,
  "Runners", and the manifest's new `conditions`), each with the passes it may leave out and, where it names them, the
  languages that may claim it; a `requires` the file doesn't list fails the scenario check. Every condition in use
  concerns the real HTTP stack, so it affects only the socket pass. `tools/check_results.py` now refuses a wholly
  `not-applicable` result unless its conditions cover every pass the result needs (a `wire-only` scenario), any
  not-applicable negative control, and a pass left out that no claimable condition affects. The three negative
  controls `controls/wrong-credits`, `wrong-rate-limit` and `wrong-retryable` lose their `requires`.
  `wire/injected-client-timeouts#request-timeout` requires "the SDK can bound an injected client's time to headers
  per request", which only PHP may claim (an injected Guzzle 7 client), so that cell reports it not-applicable instead
  of dropping it. A runner must adopt this: apply a condition to the passes the manifest's `conditions` give (today
  the socket pass only), run and pass the in-process pass of every scenario and negative control whatever its
  `requires`, and in the socket-pass cell report a socket pass its stack can't run as
  `{"status": "passed", "pass": ["in-process"], "notApplicable": {"socket": "<reason>"}}`. The .NET Framework runner
  (32 cases, every `secrets-redaction` case among them) and TypeScript's 407 case now run in process.

- Every request expectation has a `query`: expansion writes `{}` where the source gives none, and the scenario schema
  requires it, so a query string on a POST /search or a DELETE fails (before, 259 POST and 48 DELETE expectations had
  none, and the mock server compared the query only when one was given; it now treats a missing one as `{}`). A
  header the scenario requires (`Accept`, `User-Agent`, `X-Api-Key`, a POST's `Content-Type` and `Idempotency-Key`)
  fails when it is sent more than once, even when its first value is right (CONTRACT.md, "Scenario sources" and
  "Runners"). A runner must adopt both in process: compare the request's query with `query` on every method, and fail
  a required header that occurs more than once. An SDK that sends neither needs no change.

- Every error expectation of a call that sent a request now ends its `messageContains` with the request-ID sentence the
  script gives (`Request IDs: …`, `No request ID; …` or `No response; …`), derived on expansion by
  `tools/derive.py` from `MessageCheck.suffix`. It was asserted in about 12 of about 360 expectations; now it is in
  every one but the few whose script doesn't fix the sentence's time to the second (an attempt without a window, or
  one whose window spans a second boundary). The reference renders `No request ID; … last response at` from the last
  attempt that got a response, not the last attempt. A runner needs no change (it already checks every
  `messageContains` part); an SDK that leaves the sentence off a typed error, joins only the last ID, counts an
  earlier successful poll's ID or prints the wrong time now fails.

- An error expectation may state `hasCause`, `serialisedKeeps`, `serialisedDrops` and `searchInputsOmit`
  (CONTRACT.md, "Scenario sources"; the scenario schema), and expansion derives them: on every
  SearchOutcomeUnknownError whose last attempt got a response or a reset, `hasCause: true`, `serialisedKeeps`
  `[idempotencyKey, searchInputs, requestIds, attempts, retryBefore]`, `serialisedDrops: [cause]` and
  `searchInputsOmit` with its idempotency key (37 expectations); on every ApiConnectionError a reset ended,
  `hasCause: true`, `serialisedKeeps: [requestIds, attempts]` and `serialisedDrops: [cause]` (26). The serialised
  form is the language's round trip (PHP `serialize`, Python `pickle`, TypeScript `JSON.stringify`), read by concept
  name with null fields left out; .NET, Rust and Go have none and skip those two keys. A runner must adopt the four
  keys, which its checker-vector matcher already implements, against the SDK's error: PHP's runner, which skips their
  vectors as unreachable, must implement them. The checker vectors stay.

- **Correction:** a v1 webhook body keeps every query whenever the search's status is `success`, the one status the
  server lists v1 queries for (web `LivePublicApiGetSearchRequestResource.php:113-120`), so a successful search with a
  failed or no-results term no longer arrives as `success` with `queries: []`. A query with results gets `success`; one
  without gets a null status, which decodes to `""`, and no results, because v1 can't tell `error` from `no_results`.
  For any other status `queries` is null when the wire's is null and empty otherwise. This re-decides:
  CONTRACT.md, "Webhooks", drops " 'whole search succeeded' means exactly that",
  `tools/normalise.py` (`normalise_v1`, `v1_view_of`) follows the new rule, the `v1-partial-failure` vector and
  `webhooks/v1-partial-failure` expect both queries, and the v1 pair check now decodes both bodies of each pair.

- **Correction:** v1 top-level copies are removed by multiset subtraction: the top-level results are taken from the
  largest subtree down (among equal sizes, the last listed first), and one is a copy only while a kept root still owes
  an equal strict descendant, which it then pays. A root whose content equals a result nested under another root used
  to be removed as a copy; it now stays (vector `v1-root-equals-nested-result`). Bodies with no two equal results
  normalise as before.

- **Correction:** webhook verification edges the contract left open. The signing key is a
  `ConfigurationError` when it is empty or its first or last character is a space or outside printable ASCII, so a
  leading BOM or a trailing U+001C is refused in every SDK (it used to depend on the language's trim). A header whose
  value is empty after trimming counts as missing (`missing_header`, not `invalid_timestamp` or
  `invalid_signature_format`). The check order names its steps: both headers present, the timestamp's format, the
  signature's format, then signature, tolerance, JSON parse and format, so both headers malformed is
  `invalid_timestamp`. The stream and request forms read the body under the cap before that order, so an over-cap body
  is `WebhookBodyTooLargeError` even with the headers missing. An authentic body that starts with a UTF-8 BOM is a
  `WebhookMalformedBodyError`, never stripped. CONTRACT.md, "Webhooks" and "Large bodies", and the per-SDK checklist
  say so.

- CONTRACT.md "Runners": a runner builds each client through the public constructor (or `fromEnv()`), passes only
  the options the scenario states and never a default of its own, and `expect.construct`'s `defaults` is the
  constructed client's resolved options, not module constants (`requests/defaults-dump` and
  `requests/default-timeouts` say so). A runner must adopt it: one that fills in `maxRetries` 2 or `maxRetryWait` 60
  itself, builds its config without the constructor, or dumps constants hides a constructor whose default drifted.

### Fixed

- `queries-null` sent `X-AlsoAsked-Webhook-Event: search_succeeded` with a `search_started` body, a delivery the API
  can't send. `tools/vectors.py` now takes the header from the body's `event_type` unless a recipe sets it, and the
  vector check fails a vector whose header names another event than its body. The expected event doesn't change: `type`
  comes from the signed body only.

- Stale names and docs: CONTRACT.md's README table pointed at a "Webhook handlers" section (it is "Webhook frameworks"),
  and "Webhook frameworks" said each SDK ships all 16 handlers (16 is the total across the six); the README still said
  "v0, before the contract freeze", named `contract-v1.0.0` as the tag to check out, left `tools/docs_tables.py`,
  `tools/checker_vectors.py` and `tools/derive.py` out of the scripts table and listed the removed Python 3.12.10 job,
  and its pins table is now captioned as the 2026-12-06 copy it is; three sources cited sections that don't exist
  ("Checker vectors", "Compression", "Retries"), and a test now fails on such a citation in a scenario, example or
  checker-vector source. The per-SDK review checklist gains the rules of contract-v1.2.0 and of this release. The
  contract-v1.2.0 notes below no longer contradict themselves on `searchInputs`, the stalled body and the release
  gate's jobs.

- `ci/release/publish_draft.py` marked a `-beta.0` release as the latest, because it read the beta number's
  truthiness: every beta is now a pre-release and never the latest.

- `faults/deadline-after-answered-attempt` is no longer `onlyFor` Rust, whose `getAccount`, `listSearches` and
  `getSearch` have no `deadline` option, and the negative cases of `options/request-timeout-not-positive` aren't for
  Rust, whose `std::time::Duration` can't be negative. A Rust runner had no legal result for either.

- The reference checks now fail a script that ends on a typed 409 before the call would end: the next 409 sleep must
  pass `waitTimeout`, the deadline or startSearch's `startSearchConflictBudget`, which marks the step cut. A script
  that dropped its last two 409s used to pass when its IDs agreed.

- The untyped-403 row of "Messages for untyped responses" held its note ("With no `Content-Type`, `{contentType}` reads
  `no content type`") inside the message text, so the reference message carried the note itself. `errors.json` gives
  the shape an `absent` value for `{contentType}` and a separate `note`.

- `idempotency/keyed-sync-repeat-wait-fails-untyped-500` said its untyped 500 carries no credits. The app's own 500
  does (the credits middleware runs inside the live route group); only nginx's `refuse()` 500 has none. The
  description says so; the script and its outcome are unchanged.

- The mock server judged or served several things wrongly. `POST /_mock/deliver` reported a failed delivery when the
  handler answered before the body was sent (a 413 on the `Content-Length`, or a final status to `Expect:
  100-Continue`); it now reports the handler's status, and an unknown `kind` is a 400 instead of a valid delivery. An
  eval session answered a repeat under a held key with a 409 and compared only the terms: it now compares the inputs
  as the server does and replays the search, holding a synchronous repeat like the first POST, and its 429 says
  `X-RateLimit-Remaining: 0`. A `timeScale` that isn't a number in (0, 1], or a session body that isn't an object, is
  a 400; the session's placeholder values now include `$liveKey`, `$apiKey` and `$closedPortBaseUrl`. A
  `reset-before-write` request's headers are now checked (only its body goes unchecked), an API key is redacted
  wherever it occurs in the verdict (a target, a body, a failure), and `trickleHeaders` sends the reply's own header
  lines one at a time instead of padding lines. A case's own `distinctIdempotencyKeys` now replaces the scenario's.
  The self-test now checks each reply's `Date` and headers, that each negative control fails on its own key, and the
  request checks that no scenario exercised. A runner adopts nothing; an LLM eval harness that expected the 409 on a
  repeat now sees a replay.

## [contract-v1.2.0] - 2026-12-13

The tag was cut before its release commit, so this section was written in contract-v1.3.0's release
commit; it holds the entries that were under `[Unreleased]` at the tag, as v1.3.0 corrected them.

### Added

- The release gate names .NET's `conformance results` job, which runs both builds and checks their results files, in
  place of its `test` job.

- `lifecycle/poll-fails-after-retried-post#three-resets` `requires` that the HTTP stack doesn't resend a request after
  a connection reset: Symfony's curl client resends a reset GET, so the three attempts never happen. The release gate
  names PHP's `php (8.5)` job, which runs `mise run results`, instead of its test job.

- A webhook vector's `onlyFor` narrows the languages that owe its `webhook-vector/<name>` result, as a scenario's does
  (the manifest's `vectors` are now `{name, onlyFor?}`), so the two TypeScript-only `request-over-cap-*` vectors need no
  skip entry in the other SDKs. `body-exactly-at-cap` and `body-over-cap` use the stream or request form, which PHP,
  Python and Rust don't have, so they are `onlyFor` TypeScript, .NET and Go.

- **Correction:** a search ID counts as known to a bound-cut error only after a complete, decodable 2xx from
  `POST /search` inside `performSearch` (or in `waitForSearch`): a page-1 200 of `iterateSearches` no longer demands
  `SearchWaitTimeoutError` when a deadline cuts page 2, and a stalled 2xx POST stays `SearchOutcomeUnknownError`. A
  negative control's reason is no longer a catch when it starts with an exception class (`TypeError: …`) or has the key
  followed by `(`. The `$absent` checker vectors now run a nested `"$absent"` through the runner's own matcher (the
  `match` key); the cause and serialisation vectors still need each runner to feed them to its matcher. A stated
  `retryable` is checked on the webhook-helper steps too.

- `errors/typed-bodies-on-other-statuses#invalid-api-key-on-407` `requires` "the HTTP stack delivers a 407 response":
  Node's `fetch` turns a 407 into a network error before the SDK sees it, as the Fetch spec has it. The reference
  `secretsAbsent` matcher ignores a whitespace-only secret (`blank-secret-is-not-a-leak`): its raw form is in any text,
  so the `whitespace-signing-key` vector could never pass.

- **Breaking for runners:** every webhook vector is now a result, `webhook-vector/<name>` (the manifest's new
  `vectors`, with the `in-process` pass), so a runner that only ran the vectors a scenario names fails
  `check_results.py`: PHP and Python skipped 34 of 61. `$absent` matches a missing key as well as null at any depth
  (CONTRACT.md, "Placeholders"), which the derived `fields.searchInputs` relies on: .NET's and TypeScript's matchers
  required the key, so the new checker vectors `absent-matches-a-missing-key`, `absent-matches-null` and
  `absent-fails-a-value` catch that in each runner's unit test.

- **Correction:** a bound that cuts a retry sleep gives the class CONTRACT.md's deadline rule calls for on every path,
  derived by the reference checks and no longer only when the scenario states `ApiTimeoutError` or
  `SearchWaitTimeoutError`: `SearchWaitTimeoutError` for `waitForSearch` or a known search ID,
  `SearchOutcomeUnknownError` after an ambiguous POST, `RateLimitError` for a cut 429 sleep, `ApiTimeoutError`
  otherwise. A stalled 2xx as the last POST attempt is ambiguous, so it is `SearchOutcomeUnknownError`, not
  `ApiTimeoutError`. A stated `retryable` is checked against the class for errors no response decides, construct errors
  included. A negative control's reason must open with the key after a step ID (`s1:`, `c1:`, `p1:`), so
  `TypeError: replayed() missing…` no longer counts as catching it.

- The whole of an error's `searchInputs` is derived into every `SearchOutcomeUnknownError` expectation: `terms`, and
  `language`, `region`, `depth`, `fresh`, `notifyWebhooks` and `coordinates` as the call's first POST sent them, or
  `$absent` when it didn't. CONTRACT.md ("Normalised values") fixes that flat dump for every language, so the SDKs'
  own shapes (an `options` object, or flat fields) stay as they are. A resend that drops an option, or fills in a
  default the caller never set, fails.

- `requests/injected-client-is-used` and the `marker-header` value of `client.options.httpClient`: the stack's client
  wrapped so each request carries `X-Injected-Client: 1`, a header the SDK never sets. A runner that drops the
  `httpClient` option, as the TypeScript and Python runners did, no longer passes the injected-client scenarios by
  using the SDK's own client.

- **Correction:** two webhook vectors for an authentic body that is malformed (`signed-search-id-number`,
  `signed-event-id-number`): an `event_id` or `id` that isn't a JSON string is a `WebhookMalformedBodyError`
  (CONTRACT.md, "Webhooks"). A repeated property name stays implementation-defined: the body is signature-checked before
  it is decoded, so no delivery can carry one, and refusing it would need a custom JSON decoder on the webhook path.

- **Correction:** `lifecycle/delete-confirming-get-retried`: the GET that confirms a DELETE's `not_found` follows the
  GET retry policy (CONTRACT.md, "Retries, timeouts and deadlines"), with its own `maxRetries` budget. A 5xx or a reset
  on it is retried and a later `deleted: true` confirms the deletion; three 5xx answers leave the DELETE's
  `NotFoundError`. The Python SDK, which sends the GET once, fails all three cases.

- The reference checks model a stalled body: a reply whose `bodyGap` reaches the body inactivity limit (30 s, or the
  scenario's seam) fails the read with a timeout, so a stalled 2xx POST is ambiguous and its retry sends `async: true`.
  `faults/post-undecodable-2xx-then-replay` has the `stalled-body` case, and the checks derive `ApiTimeoutError` for a
  stalled final reply. `typed-404` cases join `faults/failures-on-get-search` and `-perform-search-poll` (a poll's
  404 is one attempt, `NotFoundError`; the history has no 404 in the spec, so not `listSearches` or the pages).

- `fields.searchInputs.terms` is derived into every `SearchOutcomeUnknownError` expectation (the terms of the call's
  first POST), so a resend that drops or reorders the terms fails. Checker vectors prove each runner's matcher for
  four more error keys, which scenarios now state too (see Changed): an error that dropped its `cause` (`hasCause`), a serialised error that lost a field or kept the
  transport cause (`serialisedKeeps`, `serialisedDrops`; CONTRACT.md's "serialised error keeps the fields and drops
  the transport cause"), and `searchInputs` that holds the idempotency key (`searchInputsOmit`; PHP 2684bfe). Each
  runner feeds them to its own matcher, as with the other vectors.

- `lifecycle/wait-timeout-in-first-poll-gap`: a `waitTimeout` that ends in the first poll gap (3 s of a 5 s gap, no poll
  sent) raises `SearchWaitTimeoutError` with the POST's metadata, the last response of the call. The Python SDK passes.

- `firstSentAt` (when the first attempt was sent) and `retryBefore` are derived into every `SearchOutcomeUnknownError`
  expectation, and the scenario schema takes `firstSentAt`. Nothing asserted `firstSentAt` before. The error's
  `searchInputs` is derived too, in the flat form CONTRACT.md's "Normalised values" fixes (the entry on `searchInputs`
  above); its `cause` stays unasserted by the scenarios, and the checker vectors cover it (`hasCause`).

- Three negative controls for gaps the review proved in the runners: `controls/wrong-construct-retryable` and
  `controls/wrong-construct-present` (a construct error expecting `retryable: true`, or a `requestId`), and
  `controls/wrong-string-forms-omit` (string forms expected to omit the account's `id`, which they show). The Python
  runner reports all three as passed: it checks a construct error only for its class, `messageContains` and
  `secretsAbsent`, and ignores `stringFormsOmit`, so its results fail the check until those are fixed in the Python
  repo (the other runners have the construct-error gap too). Still without a control: the webhook signing key in
  `secretsAbsent` and requests in cancel scenarios, which need the checker vectors in each runner's own tests.

- More scenarios for the gaps the review's second round found:
  - `idempotency/perform-search-typed-bodies-on-other-statuses`: the `performSearch` twin of the `startSearch` one (a
    typed `invalid_body` on a 503, or `insufficient_credits` on a 404, after a lost POST leaves the outcome unknown).
    The Python SDK raises the typed class there too, in the call most users make.
  - `faults/post-undecodable-2xx-then-replay` (wire only): a corrupt gzip stream or one cut inside its encoding on a
    2xx POST is ambiguous and retried with `async: true` and the same key, like a cut body. Its `stalled-body` case,
    a body that stalls past the inactivity limit, is ambiguous the same way (the entry on the stalled body above).
  - `faults/recovery-after-answered-attempt`: `getSearch` after a typed 500, `listSearches` after a 429, `getSearch`
    after a cut 2xx body and `deleteSearch` after a typed 500 each return the second attempt's metadata, and a typed 404
    is one attempt.
  - `faults/timeouts-on-every-attempt` (in process): `getSearch`, `listSearches` and `deleteSearch` time out three
    times and raise `ApiTimeoutError` with no metadata.
  The reset cases of `faults/failures-on-*` and three negative controls now require "the HTTP stack doesn't resend a
  request after a connection reset", as the other reset scenarios do (the .NET Framework socket pass can resend on a
  reused connection; run its job before the next tag).

- Bound-cut scenarios for the paths .NET was proven to break: `idempotency/lost-after-typed-500-wait-timeout` (a typed
  500, a lost retry and a `waitTimeout` that cuts the next backoff: `SearchOutcomeUnknownError` with the 500's
  metadata), `lifecycle/typed-500-wait-timeout-cut` (a typed 500 on the POST and the backoff cut: `ApiTimeoutError`,
  whose `requestId` is the last of `requestIds`, with the 500's `rayId` and `credits`) and its `deadline` twin
  `lifecycle/typed-500-deadline-cut` (PHP, Python's sync client, Rust and Go). Python passes them.

- `wire/compressed-error-body` (wire only): a gzip-compressed typed 404 reaches `getSearch` and `waitForSearch` as a
  `NotFoundError` with the body's message. The real nginx gzips every 403 and 404 when the request allows it, and an
  SDK that decodes gzip only on a 2xx loses the type, which breaks "a 404 while waiting means the search is gone" and
  the DELETE confirmation. `scenarios/bodies/not-found.json` and its gzip form are new, with provenance. The reference
  checks now read a complete encoded body through `bodies-provenance.json`.

- Three webhook vectors for header and cap edges nothing exercised: `missing-signature-header` (a missing signature
  header alone is `missing_header`, as a missing timestamp already was), `signature-comma-joined` (a signature joined
  to another by `, `, which is what Fetch's `Headers` gives for a repeated header, uses its first element, like the
  duplicated-header vector) and
  `body-exactly-at-cap` (a body as long as the cap is read, through a stream or request form). A repeated JSON
  property and a wrong-typed one are left out: CONTRACT.md doesn't say what each language's decoder does with them
  (a lenient one reads `"id": 12345` as a string), so they need a rule first.

- Scenarios for typed bodies on other statuses, polls after a retried poll and a few server behaviours no scenario sent:
  - `errors/typed-bodies-on-other-statuses`: the class follows the body's `status` and `statusCode` is the reply's, on a
    typed `not_found` 410, `invalid_api_key` 407, `missing_api_key` 400 and `internal_server` 503 (PHP had a hard-coded
    status per class until 6ee50dd).
  - `idempotency/start-search-typed-bodies-on-other-statuses`: after a lost response only a typed 400 `invalid_body`, 402
    `insufficient_credits` or 422 proves no search exists; the same types on a 503 or a 404 leave the outcome unknown,
    and a typed `internal_server` on a 502 isn't ambiguous. The Python SDK raises the typed class in the first two
    (PHP's dc89bc6 bug), which invites a resend under a new key.
  - `lifecycle/poll-after-retried-poll`: the next poll gap counts from a retried poll's own response, a
    poll's 429 doesn't advance the backoff of a later 500 and, with `maxRetries` 1, doesn't spend the retry.
  - `rate-limits/zero-remaining-on-200` (no client-side limiting), `rate-limits/429-carries-credits`,
    `idempotency/synchronous-post-shows-deleted-search` (a POST 200 that shows the search deleted, with no replay) and
    `idempotency/caller-keys-any-visible-ascii` (punctuation, one character, 255 characters, a version 1 UUID, sent
    unchanged).
  `requests/base-url-without-version` and `operations/delete-search` also state `rayId` now. The mock server's own client
  sends any literal `Idempotency-Key` a scenario states, not only a version 4 UUID.

- `scenarios/checker-vectors.json` and its reference matcher `tools/checker_vectors.py`: fourteen vectors for what a
  negative control can't reach because a correct SDK never produces it. A secret in a message or string form (the API
  key trimmed or raw, the webhook signing key in a step error), a string form that shows an omitted field, a message
  with forbidden text, a header sent twice under `exactlyOnce`, an Idempotency-Key that isn't a version 4 UUID, an
  unknown expectation key, a wrong `replayed`, and request IDs in the wrong order, each with a passing twin where one
  matters. Each runner feeds them to its own matcher in a unit test; the repository's checks prove them against the
  reference matcher. The review found that the TypeScript and Python runners never search a step error for the webhook
  signing key, Python ignores `stringFormsOmit`, and all four runners search a construct error only for the untrimmed
  API key.

- **Correction:** rules and scenarios for three decisions of 2026-12-13, each of which at least one released SDK breaks:
  - **Unusable rate-limit and credits headers are missing** (CONTRACT.md, "Rate limits"). A header that isn't
    `^[0-9]+$`, or is beyond 9007199254740991 (limit, remaining, credits) or 253402300799 (reset, the last date every
    language formats), leaves the whole `rateLimit` absent, or `credits` absent: no partial value, no zero, no Invalid
    Date. `rate-limits/malformed-rate-limit-headers` (nine cases) and `-on-error`. TypeScript 1.0.1 gave `resetAt` an
    Invalid Date; the Python SDK takes values beyond 2^53 - 1. The two bounds are the contract's choice, the widest
    every language holds exactly.
  - **Construction refuses what would corrupt a header or can't finish** (CONTRACT.md, "Configuration and secrets" and
    "Requests"): an API key with any character outside printable ASCII (`requests/api-key-non-ascii`), a
    `userAgentSuffix` with a control or non-ASCII character (`requests/user-agent-suffix-invalid`), and a
    `requestTimeout` of zero or below (`options/request-timeout-not-positive`) are a `ConfigurationError`. The Python
    SDK accepts a `requestTimeout` of 0.
  - **A 2xx with a `Content-Encoding` the SDK can't decode is an `UnexpectedResponseError` naming it, in every SDK**
    (`edge/unknown-content-encoding-on-200`); only Rust's `edge/rust-br-on-200` said so before. The Python SDK returns
    the search.
  The scenario schema takes a `signedDuration` for `requestTimeout`, so a case can give zero or a negative value.

- Eight negative controls, one per expectation key a runner must compare (`retryable`, `requestIds`, `attempts`,
  `message` for `messageNotContains`, `elapsed`, `credits`, `rateLimit` and `replayed`), and a `negativeControlKey` on
  every control. `tools/check_results.py` now fails a control whose reported reason doesn't open with its key (after a
  step prefix such as `s1: `), so a runner crash (`KeyError: 'credits'`) or the coarsest check no longer counts as
  catching it. The two controls that existed name `error` and `method`. **Breaking for runners:** each runner's failure
  reason must open with the expectation key it failed on; the Python runner's reasons already do for all ten. A runner
  that can't yet doesn't move its contract pin.

- **Correction:** two scenarios for a bound that ends a call after an answered attempt, and the contract rule they rest
  on:
  - `lifecycle/wait-timeout-cuts-poll-retry-sleep` (every language): `performSearch` with a `waitTimeout` that cuts
    the retry sleep of a first poll that got a typed 500 or a 429 raises `SearchWaitTimeoutError` with the ID, the key
    and the failed poll's metadata. .NET's `Deadline()` path dropped it.
  - `faults/deadline-after-answered-attempt` (PHP, Python's sync client, Rust and Go): a `deadline` that ends a backoff
    sleep outside `performSearch` raises `ApiTimeoutError` with the last response's metadata, and one that ends a 429
    sleep the 429's `RateLimitError`, for `getAccount`, `listSearches` and `getSearch`. CONTRACT.md, "Retries,
    timeouts and deadlines", now says so (the owner's decision of 2026-12-13; PHP and Python already do it). A mutated
    Python SDK whose deadline error drops `credits` and `rateLimit` passed every earlier scenario (PHP's 07ec37f
    escaped the same way); the typed-500 case fails it.

- `lifecycle/wait-timeout-ends-perform-search` (in process): the `waitTimeout` counterpart of
  `lifecycle/deadline-option-error-carries-key`, which only PHP, Python's sync client, Rust and Go run because it
  passes the `deadline` option. A `waitTimeout` ends `performSearch` the same three ways in every SDK: after an
  ambiguous synchronous POST (`SearchOutcomeUnknownError`), in a 429 sleep (`RateLimitError`) and in a poll sleep
  (`SearchWaitTimeoutError` with the key and the last poll's metadata). TypeScript, .NET and async Python never saw
  `waitTimeout` end a `performSearch`; a mutated Python SDK that ignores `waitTimeout` in bounded sleeps fails the new
  429-sleep case in both lanes.

- Five scenarios, one per request kind, for a failure after an answered attempt: `faults/failures-on-get-search`,
  `-list-searches`, `-delete-search`, `-iterate-searches-page-2` and `-perform-search-poll`. Each has cases for a
  typed 500 then two lost responses, a 429 then two lost responses (not on the poll), three lost responses, three
  typed 500s and three untyped 502s, and each expects the class the retry table gives and the metadata of the last
  response among that request's attempts (later pages and polls keep their own attempts, never the earlier request's).
  Before, a `GET` got only 200, 500 and a reset on a poll, 200 and 429 on a page, and so on, so a code path of its own
  for one kind went unchecked. A mutated Python SDK whose errors carry the first attempt's Ray ID fails 20 of these
  cases in its in-process pass.

- The expander also writes an error's `present` and `absent` lists from what its script gives it, so an author lists
  only the names where variants differ.

- Scenarios for `startSearch` and for a POST /search that times out or is cut off, none of which had any:
  - `idempotency/start-search-ends-without-2xx`, `idempotency/start-search-last-validation` and
    `idempotency/start-search-timeouts` (in process): the outcome-rule scenarios of `performSearch` run through
    `startSearch` (every POST sends `async: true` with the 30 s limit from the first attempt and the same key), plus
    three lost responses and three timeouts. A call that ends without a 2xx raises `SearchOutcomeUnknownError`
    unless the last response proves no search exists. A `startSearch` path of its own that gave up with
    `ApiConnectionError` or `ApiTimeoutError`, or retried under a new key, would invite a resend that charges twice.
  - `faults/post-timeout-then-replay` (in process): a synchronous POST cut by its 130 s limit is retried after 0.5 s
    with the same key, `async: true` and the 30 s limit, and the replay is returned. With a timeout treated as not
    ambiguous, only `lifecycle/deadline-option-error-carries-key` failed before; now these do too.
  - `faults/post-truncated-body-then-replay`: a 2xx POST body that is cut off is ambiguous the same way.

  The Python SDK passes all of them.

- `lifecycle/poll-fails-after-retried-post`: a lost POST (or an untyped 502) whose retry returns the search, then a
  poll that fails. The call raises the poll's own error with the search ID (a typed 404, a `ServerError` after three
  typed 500s, an `ApiConnectionError` after three resets, `SearchDeletedError`) and its message never says a search
  may have been created and charged, since the caller would then resend a search that already exists. Python
  1.0.0-beta.1 had that bug and TypeScript's fix a8b91fc was unit-tested only: with Python's fix (c6239ed) reverted,
  every other scenario still passed and these fail. `lifecycle/poll-cut-by-wait-timeout-after-retried-post` adds the
  case where a `waitTimeout` ends the first poll after the retry (an attempt cut, or a retry sleep after a typed 500):
  the error is `SearchWaitTimeoutError` with the ID, never `SearchOutcomeUnknownError`, and both cases fail with the
  fix reverted.

- The expander now writes into each expectation every value `tools/references.py` works out from the script
  (`tools/derive.py`). An error expectation gets `requestId`, `rayId`, `credits`, `rateLimit` and `retryAfter` (the
  last response's, each when sent), `requestIds`, `rayIds` and `attempts`. A step that succeeds with a ResponseMeta
  (`getAccount`, `listSearches`, `performSearch`, `startSearch`, `getSearch`, `waitForSearch`) gets a `meta` with the
  last response's `requestId`, `rayId`, `credits` and `rateLimit` (and `absent` for each it doesn't send), the POST's
  `idempotencyKey` when the scenario states it, and `replayed`. A value an author states is kept and the reference
  checks still compare it. Before, a runner compared only what a scenario typed: `rayId` was listed as present
  without a value in 108 of 128 error expectations, `credits` in 39 of 62, and `performSearch` success steps stated
  none of `rayId`, `credits` or `rateLimit` beyond one. A value shared by a scenario and its cases is written only
  when every variant gives it. In a mutated Python SDK's in-process pass, a `performSearch` that returns the first
  response's `credits`, Ray ID and rate limit instead of the final poll's passed all 512 results before and fails 15
  now, and an error that carries the first attempt's Ray ID fails 40, up from 14. An error expectation also gets its
  `retryable`, and its `statusCode` and `type` where the class has them and the last reply gives one. The two
  negative controls are left as written. An SDK that follows CONTRACT.md passes; one that returns an earlier
  response's value fails.

- Four scenarios for the metadata of an error without a response of its own. CONTRACT.md already gives such an error
  `requestId` as the last value in `requestIds`, and `rayId`, `credits`, `rateLimit` and `retryAfter` from the last
  response among the failing request's attempts, never an earlier poll's, but no scenario had an answered
  attempt followed by an unanswered one.
  - `faults/timeout-after-answered-attempt` (in process): a `429` then two timeouts, and two `500`s, the second with
    only `X-Request-Id`, then a timeout. The error carries the last response's fields and none of an earlier one's.
  - `faults/reset-after-answered-attempt`: a typed `500` then two resets; the `ApiConnectionError` carries the `500`'s.
  - `idempotency/lost-after-typed-500`: a typed `500` on POST /search, then two lost responses;
    `SearchOutcomeUnknownError` carries the `500`'s.
  - `lifecycle/wait-timeout-after-poll-attempts` (in process): a wait timeout during a poll whose only attempt timed
    out carries none of the five, though the poll before had them all; after a `500` and a timeout, the `500`'s.

  The released PHP SDK 2.0.1, TypeScript SDK 1.0.1 and Python SDK 1.0.1 fail all four (TypeScript only the second
  step of the last). Their fixes are on `main`, unreleased (PHP `07ec37f`, `19c0792` and `f536c42`; TypeScript
  `080029a`; Python `70e720a` and `b6e359d`), and pass all four in both passes.
  The Go, Rust and .NET SDKs haven't run them: a contract tag that includes them needs each SDK to pass them before it
  moves its pin.

### Changed

- The Q3 rule for a deadline outside `performSearch` is scoped to calls that send no POST /search and wait on no
  search ID (`getAccount`, `listSearches`, `getSearch`, `deleteSearch`, a page of `iterateSearches`). `startSearch`
  follows the outcome rule and `waitForSearch` raises `SearchWaitTimeoutError`, as before. The reference checks derive
  the class of a deadline or `waitTimeout` that cuts a sleep after a retryable 5xx: `SearchWaitTimeoutError` once the
  search ID is known, `ApiTimeoutError` otherwise; they used to accept `ApiTimeoutError` anywhere.

- **Correction:** the `webhooks/signature-comma-joined` vector now expects the first element to verify (see Added).

- **A release needs the SDK's conformance jobs to have succeeded.** `ci/release/ci_green.py`, which the release
  task and each release's verify job already run, now also requires each of the language's `conformanceJobs`
  (`ci/release/languages.json`) in the CI push run on the commit to have concluded success, and fails when a language
  names none. They are the test job of Python's newest runtime (where it checks its results), TypeScript's conformance
  job, PHP's `php (8.5)` job (`mise run results`), .NET's `conformance results` job (both builds and their results
  files), and for Go and Rust `conformance results`, a job their CI doesn't have, so neither can release until it has
  a runner (both are signature-only stubs). Neither has a release workflow: a release.yml built on `ci/release/template.yml` carries the
  gate, because `check_template.py` requires its `ci-green` block.

- **Correction:** the `UnknownEndpointError` message is the body's message alone. The template appended "Check that the
  base URL includes the API version, for example `https://alsoaskedapi.com/v1.1`.", but the API's own message already
  says "Check that the URL includes the API version, for example `https://alsoaskedapi.com/v1.1/search`.", so the advice
  appeared twice (the owner's decision of 2026-12-13). `requests/base-url-without-version` now uses the real message and
  the headers the real 404 carries: it reaches `/index.php`, where the rate limiter runs, so `X-RateLimit-*` are present
  (the scenario listed `rateLimit` as absent), and a `messageNotContains` fails an SDK that still appends its own
  advice. Every SDK drops the template.

- **Correction:** `ResponseMeta.replayed` is a value in a scenario, never a `present` or `absent` name: the spec has it
  as a non-optional boolean that decodes a missing `Idempotent-Replayed` to `false`, so a call that sent no POST has
  `replayed: false` (CONTRACT.md, "Searching and waiting" and the scenario rules; `metaNames` in the scenario schema
  lost `replayed`). `rate-limits/429-during-wait` states `"replayed": false` and keeps `idempotencyKey` in `absent`. An
  SDK that already decodes it as the spec says needs no change.

- The memory budget is gone: no SDK decodes a generated 1,000-term depth-3 body in a weekly run or a release verify
  job, and the weekly health workflow has no `memory-budget` job or `health:memory` task. The figure each docs page
  states stays, as a measurement taken once. Release tooling and wording only: an SDK that still has the job and the
  task needs no change, and may delete them.

- The weekly health workflow no longer has a `dotnet-net481` job. The .NET repo runs `net481.yml` on a push to `main`
  that touches code, tests, tools or build files, and in its release verify job.

### Removed

- The docs no longer name the lookalike package names AlsoAsked doesn't publish (`also-asked`, `alsoasked-sdk`,
  `@alsoasked/sdk`): the list told anyone which names to register. `contract/packages.json` drops
  `lookalikesNotPublished`, `docs_tables.py` drops the `all/lookalikes` block, and the developer docs' `sdks.json`
  drops the field. The SDKs page says only to install the packages in its table. The weekly lookalike watch
  (`ci/health/registries.json`) still looks these names up.

### Fixed

- The reference tools' derivation (and so the values written into expanded scenarios) had five gaps, none of which any
  committed scenario hit. A Ray ID comes from a Cloudflare JSON body's `ray_id` when the reply has no `CF-Ray`, and
  `rayIds` counts it. A reply delayed in time but answered is no longer treated as timed out because the step ends in
  `ApiTimeoutError`: only the last attempt, the one the timeout ended, is. A 2xx whose headers came after its limit isn't
  the step's last success, so `attempts` counts the attempts before it. A stated `retryable`, `statusCode` and `type`
  are checked on every path, including the early returns for a bound-cut error and `SearchWaitTimeoutError`. A
  succeeding `deleteSearch`'s value gets its `rayId`, `credits` and `rateLimit` like other meta. The checks now also
  fail a complete 2xx with a `Content-Encoding` no stack decodes unless it is an `UnexpectedResponseError`, a construct
  error that names a field its class lacks, and a negative control without `negativeControlKey`; a control hides only
  the problems about its own key, not any key that starts with it.

- The reference checks judged three things wrongly. A POST /search whose headers outlast its time-to-headers limit is a
  timeout whatever the step ends in, so the retry sends `async: true` and the attempt is ambiguous (before, only a step
  ending in `ApiTimeoutError` did, and the checks rejected a correct retry). A poll's 429 no longer counts towards the
  backoff of a later retry on that poll, as CONTRACT.md "Retries, timeouts and deadlines" says. An error expectation
  naming a field its class doesn't have now fails the check; `idempotency/outcome-rule-last-validation` no longer
  expects `fieldErrors` on `IdempotencyKeyMismatchError`. No SDK result changes: the runners all ignored the
  invented field.

- `faults/failures-on-*`: each untyped 502 now sends its own `X-Request-Id` (they all sent `req_…01`, the POST's and
  page 1's included, so a stale ID passed), and the reference checks fail a scenario in which two exchanges send the
  same one.

- CONTRACT.md's `Contract version:` line said `contract-v1.1.14` through the releases since. `python tools/contract.py
  check` now fails when the line isn't the newest release in this changelog, so a release commit updates both.

## [contract-v1.1.23] - 2026-12-12

The TypeScript `httpClient` default in the SDK page's options table, and .NET in the Linux health jobs. A tooling
change: no SDK release is needed, and an SDK that pins this version needs no change.

### Changed

- The `<language>/options` table gives the TypeScript `httpClient` default as the runtime's `fetch`, not a client the
  SDK creates.
- The weekly SDK health workflow's Linux `sdk` and `memory-budget` jobs set up .NET from the SDK's `global.json` and
  fetch the conformance tags for the .NET repo, and a test compares the `dotnet-net481` job's actions and commands
  with also-asked-dotnet's `net481.yml`.

## [contract-v1.1.22] - 2026-12-12

Runtime conditions for cases that assume no HTTP stack resend, a raw `Retry-After` text or no followed redirect (for
.NET Framework), the .NET message for an injected client that followed a redirect, the .NET Framework 4.8.1 health
job, and zstd cases gated on what the runtime asks for. The PHP runner must match the new `resend a request` wording
when it pins this version.

### Added

- The message template `UnexpectedResponseError.injectedRedirect`, used only by .NET, for an injected `HttpClient` that
  followed a redirect: "An injected HttpClient followed a redirect from {sentHost} to {finalHost}; its API key was sent
  to the other host. Set AllowAutoRedirect = false on its handler." plus the request-ID sentence, with the placeholders
  `{sentHost}` and `{finalHost}`. CONTRACT.md "Redirected requests in .NET" names it. No scenario asserts it: the
  mock server fails a session that gets a request on the redirect's other host, and an injected default client ends
  in `ApiConnectionError` when the redirect's host doesn't resolve. `tools/messages.py` renders it for a scenario
  whose `messageContains` uses it. Other SDKs need no change.
- The weekly SDK health workflow runs the .NET SDK's netstandard2.0 build under .NET Framework 4.8.1 on Windows
  (`dotnet-net481`, with the steps of also-asked-dotnet's `net481.yml`) while that repo is public. A tooling change:
  no SDK needs to change.

### Changed

- Cases that assume the HTTP stack doesn't resend a request after a connection reset `require` exactly that, instead of
  "the HTTP client doesn't resend a GET itself after a connection reset": `edge/reset-on-get-search`,
  `faults/reset-before-write`, `idempotency/first-request-never-arrived` (new), `lifecycle/poll-faults-after-success`,
  `requests/secrets-redaction` (the scenario, and its `sdk` and `readme-form` cases), `wire/reset-after-write` and
  `wire/reset-before-write`. .NET Framework's `HttpWebRequest` resends any request after a reset, and a keyed POST
  stays safe because the resend carries the same `Idempotency-Key` (CONTRACT.md "Retries, timeouts and deadlines").
  The `asctime`, `rfc850` and `imf-fixdate-without-gmt` cases of `rate-limits/malformed-retry-after` require that the
  HTTP stack gives the raw `Retry-After` header text. The `injected` case of `requests/secrets-redaction` requires that
  the stack's default HTTP client doesn't follow a redirect: .NET's follows the scripted 302 to an unresolvable host and
  raises `ApiConnectionError`, and `wire/redirect-other-host#injected` still covers the injected-client redirect there.
  CONTRACT.md "Runners" lists the conditions. A runner that doesn't know a condition runs the case, as before. The PHP
  runner matches the old wording (`resend a GET`) and must match `resend a request` when it pins this version. The
  .NET runner reads a scenario's `requires` too, not only a case's, and reports `not-applicable` with the condition as
  the reason.
- The `zstd` cases of `wire/compressed-body` and `wire/compressed-body-short` require that httpx2 asks for zstd
  (Python 3.14 or later, or backports.zstd), not `compression.zstd`: a runner gates each encoding case on what the
  runtime asks for, as the API answers. CONTRACT.md "Responses" says the Python SDK decodes every encoding httpx2
  asks for. The Python SDK 1.0.0 asked for zstd with backports.zstd installed and couldn't decode it; 1.0.1 fixes
  that. The mock server checks zstd bodies with backports.zstd too.

## [contract-v1.1.21] - 2026-12-12

Each SDK's page in the developer docs gets its tables from the contract data. A tooling change: no SDK release is
needed, and an SDK that pins this version needs no change.

### Added

- `tools/docs_tables.py` renders each SDK page's tables (`<language>/install`, `methods`, `options`, `errors` and
  `blocking`) and the `all/errors` table that maps each API error type to each SDK's class. `tools/snippets.py docs`
  fills a page's `<language>/` tables with its examples, only from the contract tag the SDK pins, and records
  them; `docs-check` lists the tables the next sync changes (CONTRACT.md "Docs pages").

## [contract-v1.1.20] - 2026-12-12

The developer docs get their tables of SDKs and methods from the contract data. A tooling change: no SDK release is
needed, and an SDK that pins this version needs no change.

### Added

- `tools/docs_tables.py` and `tools/snippets.py docs-shared`: the developer docs' tables of released SDKs (install, import,
  requirements, registry, source), of the methods that send each endpoint's request, and of the package names
  AlsoAsked doesn't publish, rendered from `contract/packages.json`, `contract/names.json` and `spec/openapi.json`
  between `<!-- contract: all/<name> -->` and `<!-- contract:end -->` markers, from a checkout at a `contract-v*`
  tag; and the released SDKs as JSON for the spec repo's `llms.txt` (CONTRACT.md "Docs pages").

### Changed

- `tools/snippets.py verify-record` checks the recorded tables and files too, and a per-language `docs` sync keeps
  their record entries.

## [contract-v1.1.19] - 2026-12-11

The snippet sync is ready for the developer docs pages, and examples that turn retries off must say why. A tooling
change: no SDK release is needed, but an SDK that pins this version needs a comment on each example line that turns
retries off.

### Changed

- `tools/snippets.py docs` copies one language's regions and leaves the other languages' blocks on a page as they
  are; before, it emptied them. A marker whose region is missing keeps its block and is reported. It copies only from
  a clean SDK checkout at a release tag, or at a later commit that changes none of the package's `packagePaths`, on
  which CI passed, and records the release and the commit, not a tag name alone.
- `tools/snippets.py verify-record` checks every block on the recorded pages, and with `--pages` fails on a marker
  without a record entry, or a recorded marker that is gone.
- `tools/snippets.py` reports an indented marker, an unclosed code block and a marker without a code block.
- `tools/snippets.py check` fails on a region that sets `maxRetries` or `maxRetryWait` to 0 without a comment on that
  line or the line before (CONTRACT.md "Examples").
- `tools/readme_check.py` checks the install block against the `install` line exactly, not as a substring.
- `contract/packages.json`: PHP's `install` adds `guzzlehttp/guzzle`, as the README has it, since the SDK needs an
  HTTP client.

### Added

- `tools/snippets.py docs-check`, run by each SDK's CI against the spec repo's docs pages: it lists the blocks the
  next docs sync changes and fails on a marker whose region the SDK no longer has (CONTRACT.md "Docs pages").
- `contract/packages.json`: `runtimes` (every runtime a docs page lists), `released` (whether the docs list the SDK)
  and `packagePaths` (what the package ships).
- `ci/release/release.py` prints the docs sync command after it pushes a release tag.

## [contract-v1.1.18] - 2026-12-11

The README template is new: eleven short sections led by tasks, in place of the fourteen of, and
CONTRACT.md's "README" section now holds it. Reference detail (transport and timeouts, blocking times, body sizes,
webhook delivery rules) moves to each SDK's docs page, and release verification and the support policy to SECURITY.md.
An SDK repo no longer has an `llms.txt`. A wording and tooling change: no SDK release is needed, but an SDK that pins
this version needs its README in the new template first.

### Changed

- `contract/packages.json`: `readmeSections` is Install, Quick start, What the client does, Search options, Start
  now, collect later, Webhooks, Errors, Retrying without paying twice, Configuration, Testing, More. `preReleaseNotice`
  no longer ends with a version, so PHP's README can say 2.0.0.
- `tools/readme_check.py` no longer asks for the "Package `X`, import `Y`" line or a construction block after the
  install block. It checks the pre-release notice anywhere above the first section, the install block in the Install
  section, and in the Quick start section the key line, the import, the `fromEnv()` construction and the statement
  count.
- `tools/snippets.py check` and `write` read `README.md` only by default.
- CONTRACT.md: the facts that other sections asked each README to state (the proxy result, the header-phase bound of
  an injected Guzzle 7 client, the inactivity-limit exceptions, the scope of an idempotency key, the memory figure)
  are asked of the SDK's docs page. The README's Webhooks section still names the body-limit setting for its handler's
  framework, and the literal setting line for each framework goes on the docs page.
- `llm-eval/PROTOCOL.md`: the README condition gives the model the README only.
- CONTRACT.md: the README's `httpClient` row says what happens to redirects with an injected client for that
  language. Where the SDK turns redirects off on every request (Python), it says so; the warning to turn them off is
  for a client that keeps its own setting.

### Added

- The example scenarios `search_options`, `catch_errors` and `configuration`, for the short examples the new README
  copies; `sign_webhook`, the fourth, needs no server.

### Removed

- `llms.txt` from the SDK repos, with the snippet sync's `llms.txt` target.

## [contract-v1.1.17] - 2026-12-10

"Runners" describes the optional `trace` of an in-process `passed` result, which PHP, Python and TypeScript now write:
the elapsed virtual time, the requests in order with their virtual time (a lane request counts from its lane's first
request), and each step's outcome, with `{"cancelled": true}` for a step the caller's cancellation ended. A test-only
change: no SDK release is needed, and each SDK's next release pins it.

### Added

- `tools/review_artefacts.py traces` compares the traces of the SDKs that write one, with requests sorted by time and
  then request, as an advisory section (a problem with `--strict-traces`).

## [contract-v1.1.16] - 2026-12-10

The README's Webhooks section must state, before its handler, that a delivery can be hundreds of megabytes and that the
framework's default body limit must be raised for it, with the literal setting line for each framework and, for an app
that already parses JSON globally, the variant that keeps the raw bytes. The reduced eval's `large-body` check fails for
PHP and TypeScript with and without the README, so the rule is stated where a model reads first. A wording change: each
SDK's next release pins it.

### Added

- `tools/review_artefacts.py` renders the cross-SDK review's artefacts (defaults, the error table, scenario
  verdicts, User-Agents and package contents) from each SDK's own files, with each command a view over the check that
  owns the rule (`surface.compare`, `check_results.check`). `tools/common.py` holds the language registry and the table
  and `<lang>=<file>` helpers it shares with `tools/surface.py` and `tools/check_results.py`.

## [contract-v1.1.15] - 2026-12-10

An untyped 409 on `POST /search` (a proxy's HTML, or JSON without `status` `idempotency_key_in_progress`) is no longer retried as an idempotency conflict: it is the last response of the outcome rule, so one request ends in `ApiError` 409, or in `SearchOutcomeUnknownError` with the generic message after a lost response. "Retries, timeouts and deadlines" and the `ApiError` row say so, and the scenario `idempotency/untyped-409-is-not-a-conflict` pins it. The retry table already limited the conflict wait to the typed response, so this is a clarification with a scenario, a patch; an SDK that retried any 409 must narrow the loop to the typed response.

## [contract-v1.1.14] - 2026-12-10

The `after-lost-response-then-429` case of `lifecycle/delete-not-found-after-lost-response-confirmed` fixes the 429's `Date` at the server's whole second, so its `Retry-After` date gives the same 2 s wait on the wire as in the timing model (the request after it comes at 2.5 s). A scenario fix to `contract-v1.1.13`, so a patch.

## [contract-v1.1.13] - 2026-12-10

The retried DELETE rule says that any earlier attempt without a response or with a 5xx is enough to confirm a typed `not_found`, whatever order a 429 came in, and `lifecycle/delete-not-found-after-lost-response-confirmed` gains the case `after-lost-response-then-429`. The reference was already the rule; this pins it. A scenario only, so a patch.

## [contract-v1.1.12] - 2026-12-10

The case `wire/compressed-body-short#gzip-no-trailer` is not run for TypeScript (`onlyFor`), and "Responses" says why: Node, Bun and Deno decode gzip inside `fetch` with a lenient final flush, so a stream that lacks only its trailer can't be told from a whole body. Test-only, so a patch.

The health check's reminder suggests a dated commit to `INTERNAL_CHANGELOG.md`, the development log each SDK repo now keeps beside its user-facing `CHANGELOG.md`. Wording only.

## [contract-v1.1.11] - 2026-12-09

The mock server's `large` webhook delivery is its own event: its `event_id` now differs from the valid delivery's. Before, a handler that queues each event ID once (as the READMEs advise) dropped the large delivery after the valid one, which an eval run counted as a failure. Test infrastructure only, so it is a patch release.

## [contract-v1.1.10] - 2026-12-09

The shared `.gitattributes` block and the two Vale config files no longer cite internal planning documents, so the SDK repos that copy them carry no reference to a document outside the repository. Comments only, so it is a patch release.

## [contract-v1.1.9] - 2026-12-09

Go and PHP no longer have a memory-budget job or a release check for it. `mise run release` for Go and PHP no longer reads the weekly memory-budget run, and the weekly workflow skips both. The other SDKs keep the budget in their release verify jobs. Release tooling and wording only, so it is a patch release.

## [contract-v1.1.8] - 2026-12-09

The mock server's eval kind is restructured and its trace is complete, and the contract states what a PHP error's `previous` is. Test infrastructure and wording only, so it is a patch release. Pin this one, not v1.1.6 or v1.1.7.

### Added

- Webhook vector `tolerance-300-4-past` (an event 300.4 s old is rejected) and a step of `helpers/verify-webhook-clock-fraction` that runs it, so a clock that rounds to the nearest second fails too.
- A mock self-test that a scenario session's requests carry `t` and `duration` as soon as the reply is read.

### Changed

- Mock server: every session kind sets a request's `duration` when the first reply byte goes out (it was set after the reply for scenario and example sessions, so a verdict read straight away could show `null`). The eval kind is its own session class with its own route table, with no placeholder fields on the scripted sessions and no complexity suppressions. Its replies carry the account's credits (110) in `X-AlsoAsked-Credits`.
- CONTRACT.md: the `cause` field says the stack's error is kept as is, except that where it holds the request (and so the `X-Api-Key`) PHP keeps a request-free copy that has the original class name and message, as `previous`; the history behaviour's wording matches its data (three of five ages are over 30 days).

## [contract-v1.1.7] - 2026-12-09

Only the eval sessions' duration was set before the reply, so scenario and example sessions could still show `null`. Use v1.1.8.

### Fixed

- The mock server sets a request's `duration` before it sends an eval reply, so a verdict read straight after the reply has it (the self-test failed on a slower machine).

## [contract-v1.1.6] - 2026-12-09

Do not pin this tag: it was made on a commit whose CI failed (its mock self-test of request durations is flaky). Use v1.1.8.

The mock server gets the session kind the LLM eval needs, and the eval's blocking rule follows the plan. Both are test infrastructure and protocol wording, so it is a patch release.

### Added

- Eval sessions, `POST /_mock/sessions {"eval": behaviour}`: an unscripted API with the behaviours the eval tasks use (a lost first response, a search that stays running, `async` and synchronous POSTs, history pages, injected 402, 429 and 422, an untyped 500, unknown statuses), per-key creation counts, and self-tests for each. The eval harness uses it instead of a server of its own.
- Every request in a session verdict carries `t` (arrival, seconds since the session opened) and `duration`.

### Changed

- `llm-eval/tasks.json` and `PROTOCOL.md`: only a double charge (`one-search`) and an accepted unverified webhook (`rejects-bad`) block a release. The `blocking` flags on `raw-bytes`, `no-key-printed`, `outcome-unknown` and `releases-job` are gone; those checks count against the 90 % task success. A handler that never verifies, or verifies by hand, is a task failure or a bypass, not a block.

## [contract-v1.1.5] - 2026-12-09

Wording and two webhook vectors from the independent PHP review. The vectors are new files and no existing one changes, so it is a patch release.

The release landed in two commits (`3969412`, then `e2b0d02` with the scenario that runs the vectors), and the tag `contract-v1.1.5` was moved to the second.

### Added

- Webhook vectors `tolerance-300-5-past` (an event 300.5 s old is rejected) and `tolerance-299-5-past` (299.5 s old verifies), whose `now` is fractional, and the scenario `helpers/verify-webhook-clock-fraction` that runs them, so a runner proves that an SDK keeps the clock's fraction.

### Changed

- The PHP secret forms in "Configuration and secrets" list `print_r`, `var_dump`, `var_export`, `json_encode`, the trace arguments, the `previous` chain and `__debugInfo`, as `stringFormsOmit` already did.
- The webhook vector text says `now` may be fractional and a runner sets its clock as given.
- The runner rules say that an unknown key in a step's expectation or at the top level of `expect` fails a runner.

## [contract-v1.1.4] - 2026-12-08

The release gate for a skipped smoke test, and wording fixes from the PHP review. No scenario changes, so it is a patch release.

### Changed

- `ci/release/ci_green.py` takes `--smoke-job`, and the release task passes it for Go and PHP: the smoke job of the push run must have succeeded and carry no check-run annotation titled `sandbox-smoke-skipped`, which a smoke test emits when it skips for lack of credits or rate limit. A skipped smoke test no longer counts.
- `ci/release/languages.json` reads the PHP version from `src/Internal/Defaults.php`, where the constant lives, so the client carries no public version member.
- The injected-client rule says an injected Guzzle 7 client has no header-phase bound except the deadline on the stream handler as well as on curl.
- An untyped 403 with no `Content-Type` names `no content type` in its message.

## [contract-v1.1.3] - 2026-12-08

A runtime requirement for a whole scenario. No behaviour changes for an SDK whose HTTP client satisfies it, so it is a patch release.

### Added

- A scenario may carry a top-level `requires`, like a case: where the condition doesn't hold, the runner reports the scenario not-applicable with the reason, and `tools/check_results.py` accepts that. Six scenarios use it for "the HTTP client doesn't resend a GET itself after a connection reset" (`edge/reset-on-get-search`, `faults/reset-before-write`, `lifecycle/poll-faults-after-success`, `requests/secrets-redaction`, `wire/reset-after-write`, `wire/reset-before-write`): Symfony's curl client resends a `GET` up to twice before any response bytes arrive, so the server sees more requests than the SDK made attempts.

## [contract-v1.1.2] - 2026-12-08

The wording and mock fixes the Python pilot's fix check and final verification found. No scenario changes, so it is a patch release.

### Changed

- `CONTRACT.md` names its own version: the title line and the results-file example said `contract-v1.1.0` in v1.1.1.
- The mock server writes its `--port-file` by rename, so a runner that polls for the file never reads an empty one; a Python CI cell failed with `int('')` for that reason.
- The wording of the cut-off redirect and the injected sync Python client: a 3xx whose body is cut off or fails to decompress is the redirect error and isn't retried (the "1 attempt" claim is gone, since an earlier attempt can precede it), and the injected client's exception covers a body read as well as the header phase.

## [contract-v1.1.1] - 2026-12-08

The contract changes the second independent review of the Python pilot found. Every item is a wording fix, a test-only addition or an additive check, so it is a patch release.

### Added

- The scenario `safety/redirect-with-cut-body`: a 302 whose body is cut off is still an `UnexpectedResponseError` with one attempt, not an `ApiConnectionError` and not retried.
- The keyword-argument check in `tools/surface.py`: an unlisted keyword argument, option property or call option fails like an unlisted member. Only positional parameters stay unchecked.

### Changed

- The "Runners" rule says an in-process pass checks what the socket pass checks on the wire (listed headers, the `Idempotency-Key` value, `sameIdempotencyKeyAs`, `distinctIdempotencyKeys`, `exactlyOnce` and `forbidden`), and fails a message in which a sentence occurs twice.
- The injected-sync-client exception names `deadline` and `waitTimeout` as well as `requestTimeout`, `iterateSearches`' `deadline` bounds each page, and the webhook tolerance keeps the clock's fraction (300.5 s is outside).
- The `timeouts_and_cancellation` example scenario says what it does at the examples' time scale.

### Fixed

- The mock records a request outside the base URL's path before it answers, so a verdict fetched straight after the 404 always holds the failure; the self-test's base-path check failed about one run in several hundred on a slow runner.

## [contract-v1.1.0] - 2026-12-08

The contract changes the Python pilot's independent review found. Every item is a wording fix, a test-only addition or an additive form, so it is a minor release; each SDK pins it in its next release.

### Added

- The `short-encoded-body` fault with `encoding.cut` (`keep` a fraction of the compressed stream, or `dropTail` bytes), and the scenario `wire/compressed-body-short` (gzip cut in half, gzip without its trailer, brotli and zstd cut in half): the mock sends the short stream under a matching Content-Length, so the HTTP framing is intact and only the SDK's decoder can tell the stream is short. `truncated-body` cuts the framing, which the HTTP stack catches whatever the encoding.
- The reply field `trickleHeaders` (with `delayHeaders`) and the scenario `wire/trickled-headers`: the header block arrives a line every half second for 6 s, so no per-read timeout fires, and the call must end near `requestTimeout`. It runs on the SDK's own HTTP client and not for PHP, whose `requestTimeout` is an inactivity limit.
- `expect.realTime.max`, a real-seconds ceiling for wire-only scenarios, where `elapsed` (virtual time, in process) doesn't apply. `wire/slow-headers` and `wire/trickled-headers` use it, so a call that only fails after the headers arrive no longer passes.
- Scenarios `safety/redirect-after-ambiguous-post` and `safety/redirect-on-first-post-attempt`, `safety/outcome-unknown-one-attempt`, `lifecycle/start-search-429-sleeps-past-the-conflict-budget`, the request-ID sentence on `GET /search/{id}` in all four forms (`edge/html-502-on-get-search`, `errors/200-not-json-with-ray-id-on-get-search`, `errors/200-not-json-on-get-search`, `edge/reset-on-get-search`), and on a wait timeout (`lifecycle/wait-timeout-sentence-request-ids`, `-ray-id` and `-no-ids`).

### Changed

- A 3xx on `POST /search` after an ambiguous attempt is a `SearchOutcomeUnknownError`, not an `UnexpectedResponseError`: the search may exist, so the caller must be told to resend with the key. CONTRACT.md, the error table and `tools/decisions.py` agree.
- One attempt reads `1 attempt` in the outcome-unknown and 409 messages (`{attempts} attempts` is the template for every other count).
- CONTRACT.md says that `requestTimeout` bounds the time to the response headers in total, that PHP's inactivity limit and an injected sync Python client's per-read limit are the exceptions, and that a native deadline spans whatever the caller wraps, usually the whole iteration of `iterateSearches`.
- The mock's generated depth-3 search body is 244,421,168 bytes for 1,000 terms (depth 3 adds three children under each depth-2 result, not eight; it was 540,901,168 bytes). Depth 2 stays 66,838 bytes per term, which `wire/large-streamed-body` uses.
- The version labels in CONTRACT.md read `contract-v1.1.0`.

## [contract-v1.0.1] - 2026-12-08

### Added

- Scenario `idempotency/conflict-retries-keep-max-retries`: two 409 replies then a reset, with
  `maxRetries: 2`, prove the separate 409 budget doesn't spend the connection/5xx/429 budget.

## [contract-v1.0.0] - 2026-12-07

The frozen contract v1: the complete scenario set of, the names table proven by the six signature-only stubs and accepted by the owner, the error table, options and defaults, the README template, the CI and release templates, and the eval tasks. From here a contract change goes through the versioned process in CONTRACT.md, "Versions".

### Added

- Names-table rows the six stubs need, all proposed for the owner's review: the arguments `arg.searchId`, `arg.page`, `arg.count`, `arg.rawBody`, `arg.headers`, `arg.signingKey` and `arg.timestamp`; the constructors of `SearchOptions`, .NET's options and `Coordinates`; `helper.sampleWebhookBody`, the sample body the test helper ships with; .NET's `WebhookSigner` class; `SearchInputs` for .NET, Go and Rust; and the other members (`member.*`): PHP's v1 `Client::create`, Go's `APIError.Is` and `Account.Format`, Rust's `ClientBuilder::build`, `Transport::send`, `SearchPager::try_next`, the builders' `key()`, `as_str()` and `Error::kind()`, TypeScript's `WebhookRequest` members, and Rust's default features `rustls` and `webhooks`.
- Rust's enum-constant form, proposed: wire enums are open newtypes with associated constants (`Language::ZH_CN`, `SearchStatus::NO_RESULTS`); `WebhookFormat` and `WebhookVerificationReason`, which the SDK produces, stay `#[non_exhaustive]` enums (`WebhookFormat::V1_1`).
- `tools/surface.py`, the SDK names check: it compares an SDK's exported names (a surface file each SDK's own extractor writes) with `contract/names.json` both ways, after inheritance and with every enum value, and renders the concept-by-language matrix from the six SDKs' surface files.
- `tools/snippets.py --target` and `--no-coverage`, so the stub step's README drafts (quick start, errors and the webhook handler) are checked against their example regions before every concept has one.
- `alsoOwners` in `contract/names.json`: the client options are also arguments of `fromEnv()` in PHP and Python, the search inputs also belong to `startSearch`, `waitTimeout` also to `performSearch`, and the cancellation and `deadline` arguments to every operation.
- Webhook vectors for the recorded server-test bodies: the API v1 bodies of a depth-3 success, a partly failed, a failed and a no-results search, the v1.1 bodies of the same searches and a website search's v1.1 body, each signed by openssl over the recorded bytes. `tools/normalise.py` normalises a v1 body (query status from its results, top-level copies of child results removed by comparing subtrees, positions rebuilt, no queries unless every query succeeded), each recorded vector's expected event is the whole decoded model, and `tools/vectors.py check` requires each v1 event to equal its v1.1 event apart from the documented v1 differences and every `WebhookMalformedBodyError` vector to have an undecodable body.
- Two TypeScript-only request-overload vectors over a 1024-byte cap, with and without `Content-Length`, and the optional vector fields `onlyFor` and `reads` (chunk size, the most chunks that may be read, a cancelled reader), whose `maxChunksRead` the check derives from the cap.
- Scenarios `webhooks/v1-full-success-depth-3`, `webhooks/v1-partial-failure` (with the failed search), `webhooks/v1-no-results`, `webhooks/v1-1-same-search`, `webhooks/website-search-v1-1` and the TypeScript-only `webhooks/typescript-request-overload-cap`, which run those vectors through `verifyWebhook` and its request overload; the webhook backlog entries are gone.
- Decoding scenarios with every field but `id` missing on Search, SearchSummary and Account and every field missing on Query, Result and SearchPage, each field decoding to its CONTRACT.md "Decoding" value, and a 2xx without `id` (missing or null) or with a JSON array body, an `UnexpectedResponseError`. `tools/decisions.py` now derives that class for a complete 2xx JSON body that doesn't decode, and `tools/normalise.py` builds `resultsDepthFirst` from the decoded results, so a result without `position` lists `[]` instead of failing the check.
- Decoding scenarios for unknown fields of every JSON type on Search, Query, Result, Account, SearchPage, SearchSummary, an error body and a FieldError; null lists, allowed by the spec or not; a `success` query with `results: null`; an `error` query that carries results; the terms `" a"` and `"a "` sent untrimmed and merged by the server into one query; integer and zero coordinates, set only when both are non-null; and deleted history items and a deleted search.
- History scenarios for `iterateSearches` from a start page, past a `total` smaller than its items until a short page, after a full last page until an empty one, across a page shift that repeats an item, and from a page past the end, which `listSearches` also decodes to an empty page; with the fixtures `search-list-newest-two`, `search-list-oldest-two` and `search-list-empty`.
- 17 `edge/` scenarios for responses from in front of the app or without a usable body: nginx's HTML 502 and 504 (with nginx's request ID), the ALB's HTML 503, Cloudflare's HTML 524 without a request ID (the message gives the Ray ID, the time and the endpoint), Cloudflare's RFC 9457 JSON 500, 502, 524, 530 (error 1033) and 526 (one request on GET and on POST /search), the 1015 429 with a seconds `Retry-After`, Laravel's untyped 500 `{message}` on GET, nginx's HTML 403 and 404, an empty 502, a cut-off 500 body, a 502 gzip body that fails to decompress, and, for Rust only, `Content-Encoding: br` on a 200. Each persistent 5xx on GET takes three attempts with the default backoff.
- 16 `errors/` scenarios for the API's own error bodies: 422 `validation` with `field` null, a header field (`Content-Type`), a path field (`searchId`), a dotted path (`terms.3`), two errors and a query field (`count`, in process); the 422 `idempotency_key_mismatch` without `errors`; 401 `api_access_disabled`; 402 `insufficient_plan` on GET (no credits header) and `insufficient_credits` on POST; an unknown type under a known status and an undocumented type on a 503 (both an `ApiError` keeping the raw type); the limiter's typed 500 without rate-limit or credits headers; a typed 405 with `Allow`; a 200 whose body isn't JSON; and the 400 `invalid_body`.
- Fixtures for the spec's `idempotency_key_mismatch`, `api_access_disabled` (with an example.com support address), `insufficient_plan`, `insufficient_credits` and `invalid_body` examples.
- `tools/messages.py`: it renders each scenario error's message from `errors.json` (templates, untyped shapes, call forms and the request-ID sentence) with Python's names and fails on a `messageContains` part the message doesn't hold or a `messageNotContains` part it does, and checks that every call form names the language's own call and input. Message parts may use `{call.<name>}`.
- `spec/requests.json`: each request field's JSON type by JSON pointer into the body (`/latitude` `number`, `/depth` `integer`, array items at `/terms/*`) and each query parameter's, derived from `spec/openapi.json` by `tools/spec.py derive` and checked for drift, so runners compare request bodies without parsing OpenAPI.

### Changed

- A non-2xx response whose body is cut off or fails to decompress keeps its status and has no type, so it is an untyped `ApiError` (or `RateLimitError` for a 429) retried by its status, never `ApiConnectionError`, which stays for a 2xx body (`errors.json`, CONTRACT.md "Errors"). The reference checks follow it, keep an unknown error type as the body's `status` string, as the `type` field says, and expect `UnexpectedResponseError` for a complete 2xx text body that isn't JSON.
- A scripted reply may send a header the spec doesn't declare for its status (Cloudflare's `Retry-After` on a 500) when `outsideSpec` says why.
- Idempotency scenarios for replays and 500s on POST /search: a replay on the first POST; replays of an errored search (returned, not raised) and of a deleted search (`SearchDeletedError` at once, without polling); a typed 500 then a new search, whose retry stays synchronous; a typed 500 then a replay with mixed query statuses; a first request that never arrived; a keyed synchronous repeat whose wait fails with an untyped 500, then a replay of the running search; a Cloudflare 524 on the synchronous POST; and POST retries exhausted on typed 500s (`ServerError`) and untyped ones (`SearchOutcomeUnknownError`).
- Scenarios for the 409 rule and the async-first rule: `startSearch` raising `SearchOutcomeUnknownError` when its 15 s 409 budget runs out, a 409 retried under `maxRetries: 0` and then replayed, a 409 whose `Retry-After` is at or before `Date` on a server clock 120 s ahead, and `requestTimeout: 30` and `waitTimeout: 30` each making a one-term `performSearch` start with `async: true`.
- Scenarios for the outcome rule of a failed POST /search: a lost response followed by 429s, by the limiter's typed 500 or by a 526; after an ambiguous attempt, a last 400 `invalid_body`, 402 `insufficient_credits` or 422 (validation and key mismatch) giving that response's error, and a last 429, typed 500, 525, edge 403, 401 or 402 `insufficient_plan` giving `SearchOutcomeUnknownError`; and calls with no ambiguous attempt giving the last response's error. New fixtures: `invalid-body`, `insufficient-credits`, `insufficient-plan`, `api-access-disabled` (its support address replaced by an example.com one) and `idempotency-key-mismatch`.
- A scenario reply's `omitHeaders` may name `Date`: the mock server and in-process runners then send no `Date`, and the reference checks measure an HTTP-date `Retry-After` on that reply against the local clock.
- The reply header check accepts the security headers the web origin's nginx adds to every response (`X-Content-Type-Options`, `Referrer-Policy`, `Strict-Transport-Security`, `X-Frame-Options`, `Permissions-Policy`, `Content-Security-Policy` and `X-XSS-Protection`).
- The GET that confirms a DELETE's `not_found` isn't one of the DELETE's attempts: `deleteSearch` returns the DELETE's ResponseMeta, and raises the DELETE's `NotFoundError` when the GET doesn't show `deleted: true`; the reference checks derive both from the DELETE's exchanges.
- CONTRACT.md states how scenarios give durations (`{"seconds": n}`, converted by the runner's own arithmetic, never an SDK helper) and `deadline` (from the step's start, in scenarios only for PHP, Python's sync client and Rust).
- The 13 `rate-limits/*` scenarios of: `Retry-After` exactly at and one second over `maxRetryWait`, `maxRetryWait: 0`, a missing, malformed or Date-equal `Retry-After`, an HTTP date without `Date`, no or two of the three `X-RateLimit-*` headers, a 429 while waiting, a 429 on page N of the iterator within and beyond `maxRetryWait`, and the real nginx limiter 429, built from the web image's `default.conf` and the rate limiter it pins, with its body byte for byte in `scenarios/bodies/nginx/`. The fixture `search-list-page-2` is a short second page.
- The 17 `lifecycle/*` scenarios of: a term that turns `error` at 17 minutes, `deleted: true` and a 404 while waiting, an unknown status with `queries` null and set, the sandbox's `[timeout]` term, DELETE `not_found` after a lost response with and without the confirming GET, DELETE 429 then `not_found`, `waitTimeout` ending mid-sleep and a poll's `Retry-After` running past it, a deadline ending a 429 sleep before and after an ambiguous POST, three typed 500s on a poll, cancels during a poll sleep and a synchronous POST, and the `deadline` option's error carrying the key; and `options/duration-wrong-unit`. The fixtures `not-found` and `search-deleted` are the spec's 404 example and a deleted search.
- Scenario features for the request scenarios: the `$mockSessionUrl` placeholder, and base URLs built on it or on `$mockBaseUrl` with a path after it, which the mock server serves; tagged argument values (`{"$number": "NaN"}`, Python's `{"$set": [...]}`); construction errors that stop before the steps; `secretsAbsent` and `stringFormsOmit` on outcomes; an `argument` given as a `{concept}` or a pattern; the injected client `default-with-headers`; and a defaults dump at construction, which `tools/references.py` compares with `defaults.json`. `timeToHeaders` is the call's remaining `deadline` when that is lower than `requestTimeout`.
- `requests/` scenarios for request bodies and base URLs: golden bodies (minimal, every field, and coordinates 0,0 with `notifyWebhooks: false`), a bare-string `terms`, a base URL with a path prefix, with a trailing slash, without the version path and with an empty path, plain `http` to a host that isn't loopback, and `fromEnv()` with a non-loopback `ALSOASKED_BASE_URL` and with a `baseUrl` that wins over it.
- `requests/` scenarios for keys, configuration and local validation, each sending nothing: an API key with a newline or other whitespace or a control character, an unknown key prefix, an environment that doesn't match the key, a Python `set` of terms, an empty `terms`, malformed idempotency keys, bad search IDs and non-finite coordinates; and a custom `baseUrl` that accepts any key, which sends its request.
- `requests/` scenarios for headers, secrets, error bodies, timeouts and defaults: the headers of every kind of request in one run, User-Agent and Accept exactly once on injected clients, the API key absent from the client and its errors on each client form, the webhook signing key absent from every webhook error, Account's string forms without email and name, a 200 KB HTML 502 whose `bodyExcerpt` stops at `bodyExcerptLength`, an untyped HTML 405, the 130 s and 30 s time-to-headers defaults, `requestTimeout` 45 s, a deadline below `requestTimeout`, and a defaults dump compared with `defaults.json`; and the fixture `invalid-api-key`.
- `ci/ci-template.yml` lists the one pinned SHA per action (`# PIN` lines), and `check_template.py` fails on any `uses:` in a repo's workflows that isn't one of them; plus the `runner-large` block (4 vCPU, 16 GiB) for the Rust and .NET build jobs.
- CONTRACT.md "Settled at the stub step": the answers the stubs gave to the questions left open (Rust's enum constants and package hash, the TypeScript dual build, brands and consumer floor, .NET's strict package validation), PHP's timeout options per client, .NET's check of a redirected request URI, the job libraries and test transports of the examples, and the confirmed cells of the webhook framework table.
- The owner accepted every proposed names-table cell (2026-12-07): the stub step's new rows, Rust's enum constants, PHP's value objects and TypeScript's `WebhookRequest`; `SearchInputs` is a named type in all six SDKs, and `client.environment` is null when neither the option nor the key prefix gives it.
- Each attempt's time-to-headers limit is the smallest of `requestTimeout` (or its default), the remaining `waitTimeout` of `performSearch` and `waitForSearch`, and the remaining deadline, and `performSearch` re-checks the async-first rule before every POST attempt, so a retry after a 429 or a typed 500 can switch to `async: true`. The transport seam takes that limit as a duration in every language, Go included, never a context deadline. `tools/decisions.py` derives both; `idempotency/wait-timeout-30-async-first`, `safety/conflict-until-wait-timeout` and `options/duration-wrong-unit` assert the capped limits, and the new `idempotency/async-first-rechecked-on-retry` asserts a retry that turns async.
- Retry rules the owner settled: a 5xx's `Retry-After` never sets the wait (backoff does) but is still reported as `retryAfter`; `maxRetryWait: 0` retries a 429 whose delay is 0; `Retry-After` dates are IMF-fixdates only, so the RFC 850 and asctime forms are unparsable (two new `rate-limits/malformed-retry-after` cases); the SDK draws once per jittered sleep (backoff, 429, 409; never a poll gap), in order, and the last value of a scenario's `random` repeats once the list runs out (the schema said "cycled"); backoff's retry n counts the request's earlier no-response, 5xx and 429 retries, not its 409s. The new `clock/jitter-draw-order` asserts the draw order.
- Poll and 409 timing the owner settled: poll gaps start when the previous response arrived (the POST's, or the previous poll's after its retries), a poll's 429 doesn't count against `maxRetries`, and `startSearch`'s 409 budget runs from the call's start with its last sleep cut at the bound. `tools/references.py` now replays each call's retries: every attempt is sent when the previous response arrived (delayed headers and body gaps included) plus its wait, no retry goes past `maxRetries` or `maxRetryWait`, no reply is retried that the retry table never retries, no script ends where the SDK would still retry, and no attempt starts past the call's bound. New: `lifecycle/poll-gap-from-slow-response` and the `rate-limits/429-during-wait` case `three-429s-on-one-poll`; `lifecycle/deadline-option-error-carries-key` asserts the 120 s remaining deadline as each POST's time to headers.
- POST /search outcomes the owner settled: the stop rules apply to the POST's own 200, so a replayed deleted search ends `performSearch` with `SearchDeletedError` at once, with the new `SearchDeletedError.replayed` template asking for a new key, while `startSearch` returns it (`idempotency/replay-deleted-search` gains that step); a POST the SDK's own deadline cuts after it was sent is ambiguous; and a complete 2xx that doesn't decode after an ambiguous attempt is `UnexpectedResponseError` carrying the key, with the safe resend in its `UnexpectedResponseError.afterAmbiguous` message, not `SearchOutcomeUnknownError`. `tools/decisions.py` applies the outcome rule only to a POST that ended without a complete 2xx; new scenario `idempotency/undecodable-2xx-after-ambiguous`.
- Go runs the `deadline` scenarios: its context deadline gives the error classes, wrapping `context.DeadlineExceeded`, and the SDK tells a deadline from a cancel by comparing its clock seam with `ctx.Deadline()`; CONTRACT.md says how a Go runner builds that context on the virtual clock. .NET tokens, `AbortSignal` and asyncio timeouts end a call like a cancellation, so those SDKs skip the `deadline` scenarios, and Python runs them on its sync client. `go` joins the `onlyFor` of the three `lifecycle/deadline-*` scenarios.
- History and response rules the owner settled: an unknown error type stays the raw string in `type`; one history item without `id` fails the whole call, `iterateSearches` included (a new `decoding/2xx-without-id` step), and a history page is full by its length on the wire, not by its count of new items; Rust's leftover `Content-Encoding` is an `UnexpectedResponseError`, never retried, naming the encoding; and a confirming GET that fails leaves `deleteSearch` raising the DELETE's `NotFoundError` (the new `get-fails` case). `tools/decisions.py` checks how an `iterateSearches` walk pages (each page in turn, stopping on the first page shorter than `count` on the wire) and decodes its pages through `SearchPage`.
- Decoding helpers the owner settled: `Result.resultsDepthFirst` lists the result's descendants in pre-order, without the result itself, and `Search.resultsDepthFirst` is its queries' lists one after another (`tools/normalise.py` adds the Result helper, `decoding/extra-field-every-level` asserts it, and the vectors that decode recorded bodies were rebuilt with it); a null `Search.status` counts as unknown for `isComplete`; `Account.credits` comes from the body only, never from `X-AlsoAsked-Credits` (new `decoding/account-credits-from-body`). `$absent` matches a null value as well as a missing key, as CONTRACT.md says, in `normalise.mismatches`.
- An error's `requestId` is the last value in its `requestIds`, and its `rayId`, `credits`, `rateLimit` and `retryAfter` come from the last response among the failing request's attempts, never from an earlier successful poll or page; an error raised between requests belongs to the request that got the call's last response. `tools/references.py` derives them that way, and the new `lifecycle/poll-faults-after-success` asserts a poll whose attempts all fail after a successful one.
- Messages the owner settled: every message of an error from a call that sent a request ends with a request-ID sentence (`Request IDs:...`, or without any the Ray ID, the time the last response arrived and `METHOD /path`, or the time of the last attempt when nothing answered); Cloudflare's JSON message drops "before the request reached the AlsoAsked API" and its 1015 429 adds the wait; an unknown type with a `message` gives that message; a response without `Content-Type` says it had an empty body; a typed 429 without a usable `Retry-After` has its own template; `InvalidArgumentError` names the argument in the SDK's spelling; `startSearch`'s `SearchOutcomeUnknownError` still points to `performSearch`; and templates fill `{call.performSearchWithKey}` and `{call.waitForSearch}` from a new per-language "Call forms" table in `errors.json`, so they read as valid calls (Go `WaitForSearch(ctx, "<id>")`). CONTRACT.md renders the message rules and call forms; the edge, errors, rate-limits, idempotency, lifecycle and requests scenarios assert the new texts.
- Configuration rules the owner settled: a custom `baseUrl` turns off only base-URL inference and the prefix check, so `client.environment` is still inferred from a known key prefix (else null: Python `None`, Go `""`, dumped as null) and a mismatched `environment` is still a `ConfigurationError`; `ALSOASKED_BASE_URL` isn't read at all when `fromEnv()` gets a `baseUrl`; the SDK's User-Agent and Accept replace an injected client's own, each sent once; a control character is Unicode category Cc, DEL included, and `http://0.0.0.0` isn't loopback. `requests/custom-base-url-any-key` asserts `environment` null for unknown prefixes and sandbox in a new `known-prefix` case, and `requests/environment-mismatch` gains a `custom-base-url` case.
- Webhook rules the owner settled: CONTRACT.md "Webhooks" words the v1 normalisation as the tools do it (no queries unless the search's status is `success` and every query has results; a top-level result is a copy when its whole subtree equals a nested result's); the TypeScript request overload cancels the body's reader when it refuses on `Content-Length` too, so `request-over-cap-content-length`'s `reads` has `cancelled: true` and the vector check requires it; and a new vector, `unknown-fields-every-level`, signs a v1.1 body with unknown fields of every JSON type at every level (fixture `webhook-event-unknown-fields`), exempt from the strict overlay through the recipe's `overlayExempt` reason, which the check requires the body to break; `helpers/verify-webhook` runs it.
- Scenario format rules for bindings and lanes: a binding may read `stepId.meta.<name>` (the schema's grammar and the mock server accept it), and a binding to a value the step didn't produce fails the run; in a parallel step a keyed request takes the next free lane as before, and a request without a key (a poll) takes the lane whose next exchange has its method and path, so the search ID tells concurrent waits apart. The mock server routes polls that way (a new self-test feature sends them out of order), `tools/references.py` checks each parallel call against its own lane, and the new `parallel/concurrent-wait-for-search` runs two `waitForSearch` calls at once.
- The rest of the scenario-format rules: a cancel step's `at` is virtual seconds since the scenario start, a cancel is an event rather than a step in the sequence, a call step's `at` before the previous step's end fails the run, and `elapsed` ends with the last call step; error classes match exactly (the most specific class of the error itself, the outermost error in Go); an SDK that asks for more `keys` than listed fails the run; patterns use the syntax RE2 and ECMAScript share, with search semantics, and the User-Agent pattern now requires `(<runtime>/<version>)`; `meta.present` and `meta.absent` may name `replayed` as well as `idempotencyKey`, which `tools/references.py` checks against the POST; and the results file may carry a 40-hex `contractCommit`, with `--language` in CONTRACT.md's usage line.
- **Breaking:** `expect.noFurtherRequests` is gone from the schema and every scenario: a runner always fails on an unexpected request, and no scenario ever set it false.
- Cases and `Date` follow one written rule in both tools: a case merges over its scenario with its `client` one level deep and its `exchanges`, `expect` and `onlyFor` replacing the scenario's, through one function, `merge_case` in `mock/server.py`, which `tools/references.py` now uses instead of replacing the client wholesale; and the `Date` of an exchange without a window is the last earlier window's in script order across steps, else the scenario's start, which `tools/references.py` now derives as the mock server does.
- The descriptions of `edge/cloudflare-json-1015`, `edge/empty-error-body`, `edge/rust-br-on-200`, `edge/truncated-error-body` and `errors/unknown-type-under-known-status` state the answers the owner settled instead of pointing at open contract questions.

### Fixed

- The contract text follows the owner's answers on the last points the stubs raised: PHP exceptions serialise every error field and drop only `previous` and the trace; `SearchInputs` never holds the idempotency key; .NET's options classes have settable properties (C# 7.3) and `Webhooks.Verify` and `VerifyAsync` take plain string-valued headers too; the `caseRules` comment and the Rust carrier name the settled constant form.
- `wire/html-413` expects the X-Request-Id nginx adds to its own 413 (web `RequestIdDeploymentTest`), and `idempotency/keyed-sync-repeat-wait-fails-untyped-500` uses the app's real untyped 500 body, `{"message": "Server Error"}`.
- `tools/sync_shared.py` writes an SDK's `biome.json` in Biome's own format, so `biome ci` accepts it.
- `tools/readme_check.py` doesn't count a C# brace on its own line as a statement, and counts a `using var` declaration.
- CONTRACT.md's "Construction, arguments and forms" had the `filler-html` sentence split in two around the `httpClient` bullet; it is whole again and states the `filler-bytes` body.
- `requests/api-key-trailing-newline`'s source keeps the DEL in its `control-character` key escaped as `\u007f` again, after a rewrite of the sources had written it raw.

## [contract-v0.2.0] - 2026-12-06

The spec without `cu` and `kp`, `locales.json`, and the first `server-test` provenance, which the web repo's replay test selects its scenarios by. Not frozen: `contract-v1.0.0` is the freeze.

### Added

- `webhooks/bodies/server-test/`: the v1 and v1.1 webhook bodies of the same searches (full success at depth 3, a partly failed, a failed and a no-results search) and a website search's v1.1 body, recorded byte for byte by the web repo's `ConformanceWebhookBodiesTest`, with their provenance. The vectors that decode them are still in the backlog.
- `spec/locales.json`, the 46 language and 234 region codes with their reviewed English names, which the SDKs generate their locale constants from. The spec is pinned to also-asked-api-specification e5b11fb, which drops the regions `cu` and `kp`; a stored search with either still decodes, as a raw string.

### Changed

- The replies of eleven scenarios (the operations, `iterateSearches`, `waitForSearch`, the 409 conflict and the 422 on a list) now have `server-test` provenance: the web repo's `ConformanceFixtureReplayTest` replays their requests against the app and checks each response's status, headers and JSON shape against the fixture.
- The weekly lookalike watch knows our registry accounts: PyPI `AlsoAsked`, npm `alsoasked`, crates.io `AlsoAskedDevs` (crates.io uses the GitHub login) and NuGet `AlsoAsked`. The tag-ruleset probe repo is gone, so both duties are done.

## [contract-v0.1.0] - 2026-12-06

The v0 contract the web repo's replay test reads. Not frozen: `contract-v1.0.0` is the freeze.

### Added

- The shared lint configs, Vale config and shared blocks of `mise.toml`, `.editorconfig` and `.gitattributes` in `shared/`, with `tools/sync_shared.py` to copy and check them.
- The pinned spec (also-asked-api-specification 6e806b8) as JSON with its source commit, termbase and Vale styles, the model manifest derived from it, the SDK variant of the Vale style, and the reviewed English names of the language and region codes. `locales.json` follows once the spec drops `cu` and `kp`.
- CONTRACT.md, with its names, errors, defaults, decoding and blocking-time tables generated from `contract/names.json`, `errors.json`, `defaults.json`, `packages.json` and the model manifest.
- `tools/names.py`, which generates the field, enum-constant and PHP value-object rows of `contract/names.json` from the model manifest and the table's casing and case rules, and checks every cell: an exact symbol or a note, an owner the language has, the symbol's form, no two alike symbols under one owner, and rows for every model, enum, error class and error field.
- CONTRACT.md states the expansion rules, the reference checks, the `Date` rule, that `iterateSearches` sends `page=1`, that `waitForSearch`'s immediate first GET is this contract's decision, when `locales.json` appears, `timeScale` and the delivery error; value columns show `true` and `false`; the blocking-time table takes the worst case over every attempt ordering; `httpClient` is an enum.
- Every error now has the optional `requestId`, `rayId`, `credits`, `rateLimit` and `retryAfter` of the last response it read, and `searchId` when a wait call knows the search; `attempts`, `requestIds` and `rayIds` count the failing request's attempts after the step's last success.
- The reference checks parse `Retry-After` strictly (seconds or an IMF-fixdate, a past date as zero, anything else as unusable, so a 429 backs off) and treat delayed headers as unread when the step times out; expansion sets `X-AlsoAsked-Credits` on GET /account to the account's own credits; example sessions send `Date` from the fixed clock their rate-limit headers assume; and the results check compares the file's `sdk` and `sdkVersion`, requires `--contract` and a reason on a failed negative control.
- Owner review (2026-12-06): a missing or null non-nullable field decodes to its type's default (`""`, `false`, `0`, an empty list, the Unix epoch for timestamps) and only spec-nullable fields are nullable in the models; `id` still fails decoding. The other recommendations are accepted, so their `(p)` marks are gone; the PHP value objects, TypeScript's `WebhookRequest` and Rust's constant form stay proposed. The locale names are reviewed.
- The scenario schema (version 0.1), the first scenarios and wire cases with their manifest, byte-exact and pre-encoded bodies with provenance, the strict spec overlay and header-set checks, and the backlog of scenarios to write before the freeze.
- Authored scenario and example sources under `scenarios/src/` and `examples/src/`, with reply bodies taken from the spec's examples through the fixture library `scenarios/fixtures.json` and RFC 6902 patches. `tools/expand.py` fills the spec's response headers for each operation and status and each method's request headers, and writes the files runners read to `scenarios/expanded/` and `examples/expanded/`; the check fails when they drift. The virtual clock starts at 2026-12-01T12:00:00Z (epoch 1796126400) and `X-RateLimit-Reset` follows the server's time at each exchange.
- Reference checks (`tools/references.py`) that derive what each scenario's expectations must say from its own script: meta and error IDs, credits, rate limits and `resetAt`, attempts, `retryAfter`, `retryBefore`, `present` and `absent` (now required on every error expectation), and every window from the timing model. Reply headers are checked against the spec both ways with their values, with `outsideSpec` for deliberate departures; request bodies and example replies against the strict overlay; and `spec.py check` covers the bundle's canonical hash, the server defaults and the error types (`errors.json` `unmapped`).
- `tools/decisions.py` and `tools/normalise.py`: the reference checks now also derive the error class, `type`, `statusCode` and `retryable`, key reuse and `async` across POST /search attempts, `timeToHeaders`, and every expected value (scenario and webhook vector) from what the script decodes to.
- The webhook vectors: bodies from PHP `json_encode`, signatures from openssl, re-checked with hmac.
- The webhook vector bodies are fixtures (the spec's webhook example and patches of it), encoded by `webhooks/bodies.php`; vectors use the scenario clock (`now` 1796126400) and record in `signedWith` how each signature was made, and the check recomputes every one with hmac and validates verifiable bodies against the strict overlay. The fixture check accepts a signature only when it is an HMAC under a synthetic key of a body in the same file, and scans decoded and gunzipped bodies.
- The mock server (`mock/server.py`, standard library only) with sessions, faults, wire cases, the proxy case, pre-encoded bodies, example mode and webhook delivery, its self-test, and one example scenario per runnable example.
- The mock server compares request bodies under the spec's request body schema (`number` by value, `integer` as integers), takes its webhook header names and each call's operations from the spec, sends `Date` from the last earlier window for an exchange without one, answers a failed delivery with a JSON 502, and tampers deliveries without relying on a substring; negative controls declare `negativeControlKind`.
- The fixture check, the README check, the snippet script, the results check for SDK runners, `duties.yaml` with its check, and `tools/check_all.py`.
- The results check keys cases as `id#case` with a case-level `onlyFor`, accepts `not-applicable` only for a case with a runtime `requires`, requires the passes each scenario needs (`--socket-pass` for the socket-pass cell), and compares the results' contract with the pinned tag (`--contract`); the manifest lists each case with its `onlyFor` and `requires`.
- The CI and release workflow templates with their check, and the release scripts `release.py`, `ci_green.py`, `notes.py`, `same_bytes.py`, `publish_draft.py` and `retire_betas.py`.
- The weekly SDK health workflow fails when an SDK repo has a release workflow but no `health:memory` task, and reports zizmor's online audits as advisory; the lint task runs zizmor with an empty `GH_TOKEN` unset.
- The weekly SDK health workflow and its checks, and the sandbox replay and mismatch tests.
- The LLM eval protocol and tasks, the per-SDK and cross-SDK review checklists, and the README's contract-pin table, inventory and sandbox credit budgets.
- Cleanups: the overlay allow-list check is a set difference, `wire/request-headers` requires the literal User-Agent suffix, `faults/bad-encoding` drops a no-op `onlyFor`, the mock records a reset-before-write request as unchecked, the release and health scripts drop the `__all__` lines that kept unused imports, and the vector check refuses a PHP older than 8.1.
- CI runs `mise run lint` and `mise run test`, and CodeQL also analyses the Python.
