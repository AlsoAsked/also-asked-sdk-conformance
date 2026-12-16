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

Plan section 6 step 3 left these to the signature-only stubs. Each SDK's stub (its repo's `main` at the contract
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
