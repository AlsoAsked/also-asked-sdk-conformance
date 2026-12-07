# Changelog

Contract versions of the AlsoAsked SDKs, in [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format. Each
release entry names its tag, `contract-vX.Y.Z` (CONTRACT.md, "Versions"), and breaking entries start with
**Breaking:**.

## [Unreleased]

### Added

- `tools/surface.py`, the SDK names check: it compares an SDK's exported names (a surface file each SDK's own extractor writes) with `contract/names.json` both ways, after inheritance and with every enum value, and renders the concept-by-language matrix from the six SDKs' surface files.
- `tools/snippets.py --target` and `--no-coverage`, so the stub step's README drafts (quick start, errors and the webhook handler) are checked against their example regions before every concept has one.
- `alsoOwners` in `contract/names.json`: the client options are also arguments of `fromEnv()` in PHP and Python, the search inputs also belong to `startSearch`, `waitTimeout` also to `performSearch`, and the cancellation and `deadline` arguments to every operation.
- Webhook vectors for the recorded server-test bodies: the API v1 bodies of a depth-3 success, a partly failed, a failed and a no-results search, the v1.1 bodies of the same searches and a website search's v1.1 body, each signed by openssl over the recorded bytes. `tools/normalise.py` normalises a v1 body (query status from its results, top-level copies of child results removed by comparing subtrees, positions rebuilt, no queries unless every query succeeded), each recorded vector's expected event is the whole decoded model, and `tools/vectors.py check` requires each v1 event to equal its v1.1 event apart from the documented v1 differences and every `WebhookMalformedBodyError` vector to have an undecodable body.
- Two TypeScript-only request-overload vectors over a 1024-byte cap, with and without `Content-Length`, and the optional vector fields `onlyFor` and `reads` (chunk size, the most chunks that may be read, a cancelled reader), whose `maxChunksRead` the check derives from the cap.
- Scenarios `webhooks/v1-full-success-depth-3`, `webhooks/v1-partial-failure` (with the failed search), `webhooks/v1-no-results`, `webhooks/v1-1-same-search`, `webhooks/website-search-v1-1` and the TypeScript-only `webhooks/typescript-request-overload-cap`, which run those vectors through `verifyWebhook` and its request overload; the webhook backlog entries are gone.
- Decoding scenarios with every field but `id` missing on Search, SearchSummary and Account and every field missing on Query, Result and SearchPage, each field decoding to its CONTRACT.md "Decoding" value, and a 2xx without `id` (missing or null) or with a JSON array body, an `UnexpectedResponseError`. `tools/decisions.py` now derives that class for a complete 2xx JSON body that doesn't decode, and `tools/normalise.py` builds `resultsDepthFirst` from the decoded results, so a result without `position` lists `[]` instead of failing the check.
- Decoding scenarios for unknown fields of every JSON type on Search, Query, Result, Account, SearchPage, SearchSummary, an error body and a FieldError; null lists, allowed by the spec or not; a `success` query with `results: null`; an `error` query that carries results; the terms `" a"` and `"a "` sent untrimmed and merged by the server into one query; integer and zero coordinates, set only when both are non-null; and deleted history items and a deleted search.
- History scenarios for `iterateSearches` from a start page, past a `total` smaller than its items until a short page, after a full last page until an empty one, across a page shift that repeats an item, and from a page past the end, which `listSearches` also decodes to an empty page; with the fixtures `search-list-newest-two`, `search-list-oldest-two` and `search-list-empty`.

## [contract-v0.2.0] - 2026-12-06

The spec without `cu` and `kp`, `locales.json`, and the first `server-test` provenance, which the web repo's replay test selects its scenarios by. Not frozen: `contract-v1.0.0` is the freeze.

### Added

- `webhooks/bodies/server-test/`: the v1 and v1.1 webhook bodies of the same searches (full success at depth 3, a partly failed, a failed and a no-results search) and a website search's v1.1 body, recorded byte for byte by the web repo's `ConformanceWebhookBodiesTest`, with their provenance. The vectors that decode them are still in the backlog.
- `spec/locales.json`, the 46 language and 234 region codes with their reviewed English names, which the SDKs generate their locale constants from. The spec is pinned to also-asked-api-specification e5b11fb, which drops the regions `cu` and `kp` (plan section 7 (i)); a stored search with either still decodes, as a raw string.

### Changed

- The replies of eleven scenarios (the operations, `iterateSearches`, `waitForSearch`, the 409 conflict and the 422 on a list) now have `server-test` provenance: the web repo's `ConformanceFixtureReplayTest` replays their requests against the app and checks each response's status, headers and JSON shape against the fixture.
- The weekly lookalike watch knows our registry accounts: PyPI `AlsoAsked`, npm `alsoasked`, crates.io `AlsoAskedDevs` (crates.io uses the GitHub login) and NuGet `AlsoAsked`. The tag-ruleset probe repo is gone, so both duties are done.

## [contract-v0.1.0] - 2026-12-06

The v0 contract the web repo's replay test reads (plan section 6 step 2). Not frozen: `contract-v1.0.0` is the freeze.

### Added

- The shared lint configs, Vale config and shared blocks of `mise.toml`, `.editorconfig` and `.gitattributes` in `shared/`, with `tools/sync_shared.py` to copy and check them.
- The pinned spec (also-asked-api-specification 6e806b8) as JSON with its source commit, termbase and Vale styles, the model manifest derived from it, the SDK variant of the Vale style, and the reviewed English names of the language and region codes. `locales.json` follows once the spec drops `cu` and `kp`.
- CONTRACT.md, with its names, errors, defaults, decoding and blocking-time tables generated from `contract/names.json`, `errors.json`, `defaults.json`, `packages.json` and the model manifest.
- `tools/names.py`, which generates the field, enum-constant and PHP value-object rows of `contract/names.json` from the model manifest and the table's casing and case rules, and checks every cell: an exact symbol or a note, an owner the language has, the symbol's form, no two alike symbols under one owner, and rows for every model, enum, error class and error field.
- CONTRACT.md states the expansion rules, the reference checks, the `Date` rule, that `iterateSearches` sends `page=1`, that `waitForSearch`'s immediate first GET is this contract's decision, when `locales.json` appears, `timeScale` and the delivery error; value columns show `true` and `false`; the blocking-time table takes the worst case over every attempt ordering; `httpClient` is an enum.
- Every error now has the optional `requestId`, `rayId`, `credits`, `rateLimit` and `retryAfter` of the last response it read (plan section 2.4), and `searchId` when a wait call knows the search (plan section 2.8); `attempts`, `requestIds` and `rayIds` count the failing request's attempts after the step's last success.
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
