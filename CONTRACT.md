# AlsoAsked SDK contract

Contract version: `contract-v2.0.2`. Spec pin: `spec/SOURCE.json`.

This file is the shared contract of the six AlsoAsked SDKs (PHP, TypeScript, .NET, Python, Rust and Go). Each SDK is written by hand against it and pins this repository as a git submodule at a tag. The tables marked "generated" come from `contract/names.json`, `contract/errors.json`, `contract/defaults.json` and `spec/models.json`; edit the JSON, then run `python tools/contract.py write`. `python tools/contract.py check` fails when this file differs from them.

Each language keeps its idioms (casing, async style, error mechanism, cancellation). Names and behaviour are otherwise the same. Dated history and decision rationale are in [DECISIONS.md](DECISIONS.md).

## Versions

- One commit updates this file, JSON sources, scenarios and a `CHANGELOG.md` entry.
- Contract versions are full SemVer tags, `contract-vX.Y.Z`, from `contract-v1.0.0` at the freeze. SDK versions are independent; each release pins the contract tag it builds against, and SDK SemVer follows its own API and behaviour.
- Patch: conformance data, wording, shared config or release-script changes with no SDK public API/behaviour change; scenario, fixture, vector, test-only and tooling changes are patches.
- Minor: additive SDK-facing surface/behaviour (optional behaviour, option, field, error subtype or response enum value).
- Major: changed result/error for the same input, changed default, or removed option/field/method/type; a behaviour-changing correction is major, not minor.
- Once any SDK is at 1.0, contract changes are additive until an owner-approved major; new behaviour changing an existing call needs an opt-in option or a major.
- The release commit turns `[Unreleased]` into `## [contract-vX.Y.Z] - YYYY-MM-DD`, sets `Contract version:` to that tag, and tags that commit only.
- `python tools/contract.py check` fails unless the version line is the newest CHANGELOG release. The contract-tag workflow runs `check-tag <tag>` on each pushed `contract-v*` tag and fails unless that commit's newest section and version line name it.
- `ci/release/release.py` refuses an SDK bump smaller than the contract bump between the previous release pin and this one: contract minor needs SDK minor; contract major needs SDK major (or minor before 1.0.0).

## Names

- Casing: snake_case in Python/Rust, PascalCase in .NET/exported Go; .NET I/O methods end `Async`. The tables give all other per-language forms.
- Each SDK's names check is one-directional: every concept in `contract/names.json` exists under its name and kind. Extra surface is left to the language's baseline tool.
- A `names.json` cell is `{symbol, kind?, owner?, signature?, note?}`. `symbol` is a member name when the cell or row has an `owner`, else the qualified name; cell `kind`/`owner` override the row's. A cell without `symbol` only states what stands in. `signature` is informative; checks compare `symbol`, `kind`, `owner`.
- `python tools/names.py write` generates `field.*`, `const.*` and PHP `valueObject.*` rows from `spec/models.json`, `fieldRules`, `caseRules`; exceptions such as Rust's `event_type` sit in `fieldRules.exceptions`. `python tools/names.py check` fails on drift, a missing owner, duplicate symbols under one owner, two enum values mapping to one constant, or model/enum/error rows differing from `spec/models.json` and `contract/errors.json`.
- Field names are mechanical case conversion, except "Decoding" exceptions: Account's `web_credits`/`api_credits` → `planCredits`/`payAsYouGoCredits`; `WebhookEvent` is an envelope (`event_id` → `eventId`, `event_type` → `type`, rest → `search`, `format` derived); `latitude`/`longitude` → nullable `coordinates`. Child field is `results`.
- Initialisms: Python/TypeScript/Go types use `API`; Go uses `URL`/`ID` in every exported name; .NET/Rust/PHP use `Api`/`Url`/`Id`; camelCase/snake_case members unchanged.
- Collisions use native forms: Rust `error_type()`/`WebhookEvent.event_type`; .NET `ErrorType`; PHP/.NET read through `getMessage()`/`Exception.Message`.
- Go has no catch-all error type: responses are `*alsoasked.APIError`, `Err...` sentinels for `errors.Is`, typed errors with data for `errors.As`. `*SearchOutcomeUnknownError.Unwrap` returns `context.Canceled`/`context.DeadlineExceeded` when the call ended by its context, else nil; its `Cause` is the last attempt's error; sentinels and `errors.As` never match it. `*SearchWaitTimeoutError.Unwrap` returns `context.DeadlineExceeded` only for the caller's context deadline; a cancel ends with the context error or `*SearchOutcomeUnknownError` after an ambiguous POST, never `SearchWaitTimeoutError`.
- Go's `SearchOptions.Depth`/`Fresh`/`NotifyWebhooks` are pointers (nil omits; set `0`/`false` sends); `ListSearches`/`IterateSearches` take `page`/`count` as plain `int`s where 0 omits.
- `isComplete`/`isDeleted`/`isSuccess` are readonly properties in TypeScript/.NET/Python and methods in PHP/Go/Rust. `resultsDepthFirst` is a method everywhere returning pre-order results: a `Result`'s descendants; a `Query`'s results and descendants; a `Search`'s queries' lists in order.
- Durations use `time.Duration`/`TimeSpan`/`std::time::Duration` (Go/.NET/Rust), seconds as numbers (PHP/Python), milliseconds (TypeScript); docs name the unit.
- Messages, doc comments and READMEs use SDK spelling for calls and inputs.
- `performSearch`/`startSearch` doc comments open with credit cost: one credit per unique term without stored results at depth 1–2, four at depth 3, `fresh` charges every term. On sandbox every term costs sandbox credits regardless of `fresh`; terms equal after server trimming count once; identical terms are refused ("Requests"). `depth`/`fresh` repeat their part; no local estimator.
- Optional inputs' doc comments state the server default relied on by omission.
- `idempotencyKey` sits beside search inputs, never in a generic options bag; its doc comment covers storing a key for caller retries, queue redelivery and cron re-runs, same terms/order on resend, and `IdempotencyKeyMismatchError` for a different search.
- `alsoOwners` lists other owners: client options are also `fromEnv()` arguments in PHP/Python, search inputs also belong to `startSearch`, `waitTimeout` to `performSearch`, cancellation/`deadline` to every operation.
- Each SDK writes exported names to a surface file with a language extractor; `python3 conformance/tools/surface.py check --language <lang> --actual <file>` compares it. Types/callables/values match by owner and kind category; extra names allowed; all enum values expected; inheritance counts; error classes extend the expected parent; arguments are presence-checked only. Base-error members (`getMessage()`, `Exception.Message`, TypeScript `message`/`cause`, `__cause__`, Rust `to_string()`/`source()`) aren't required. `surface.py matrix` renders the matrix.
- "Also defined by" lists names standard libraries and README frameworks define. Error names stay; README/examples catch clashes via the package namespace (PHP `use AlsoAsked\Api\Exception as AlsoAsked;`; Python `import alsoasked`).

### Names table (generated)

<!-- BEGIN generated: names -->
`(p)` marks a cell that is a recommendation awaiting the owner's review. An empty cell means the member doesn't exist in that language. A symbol is a member name when the row or cell has an owner, otherwise the fully qualified name; a kind or owner after the symbol overrides the row's for that language.

#### Client and construction

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `type.AlsoAskedClient` | class |  | `AlsoAsked\Api\AlsoAskedClient` | `AlsoAskedClient` | `AlsoAsked.AlsoAskedClient` | `alsoasked.AlsoAskedClient` | `alsoasked::Client` | `alsoasked.Client` |
| `type.AsyncAlsoAskedClient` | class |  |  |  |  | `alsoasked.AsyncAlsoAskedClient` |  |  |
| `ctor.new` | constructor | `type.AlsoAskedClient` | `__construct` | `constructor` | `.ctor` | `__init__` | `new` | `alsoasked.NewClient` (function) top level |
| `ctor.fromEnv` | static method | `type.AlsoAskedClient` | `fromEnv` | `fromEnv` | `FromEnvironmentVariables` | `from_env` (class method) | `from_env` | `alsoasked.NewClientFromEnv` (function) top level |
| `ctor.builder` | static method | `type.AlsoAskedClient` |  |  |  |  | `builder` |  |
| `prop.environment` | property | `type.AlsoAskedClient` | `environment` (method) | `environment` | `Environment` | `environment` | `environment` (method) | `Environment` (method) |
| `method.close` | method | `type.AlsoAskedClient` |  |  |  | `close`; the client is also a context manager | dropping the client closes it |  |
| `ctor.SearchOptions` | constructor | `type.SearchOptions` | `__construct` |  | `.ctor` |  |  | none: a struct literal, &alsoasked.SearchOptions{Depth: new(3)}; nil for no options |
| `ctor.ClientOptions` | constructor | `type.ClientOptions` |  |  | `.ctor` |  |  |  |
| `ctor.Coordinates` | constructor | `model.Coordinates` | `__construct` | an object literal, { latitude, longitude } | `.ctor` | the dataclass constructor, Coordinates(latitude=..., longitude=...), keyword-only | `new` (static method) | a struct literal, &alsoasked.Coordinates{Latitude: 51.5, Longitude: -0.12} |

#### Client options

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `option.environment` | client option | `ctor.new` | `environment` (named argument) also on `ctor.fromEnv` | `environment` (property) on `type.ClientOptions` | `Environment` (property) on `type.ClientOptions` | `environment` (keyword argument) also on `ctor.fromEnv` | `environment` (method) on `type.ClientBuilder` | `alsoasked.WithEnvironment` (function) top level; returns a ClientOption |
| `option.baseUrl` | client option | `ctor.new` | `baseUrl` (named argument) also on `ctor.fromEnv` | `baseUrl` (property) on `type.ClientOptions` | `BaseUrl` (property) on `type.ClientOptions` | `base_url` (keyword argument) also on `ctor.fromEnv` | `base_url` (method) on `type.ClientBuilder` | `alsoasked.WithBaseURL` (function) top level; returns a ClientOption |
| `option.requestTimeout` | client option | `ctor.new` | `requestTimeout` (named argument) also on `ctor.fromEnv` | `requestTimeout` (property) on `type.ClientOptions` | `RequestTimeout` (property) on `type.ClientOptions` | `request_timeout` (keyword argument) also on `ctor.fromEnv` | `request_timeout` (method) on `type.ClientBuilder` | `alsoasked.WithRequestTimeout` (function) top level; returns a ClientOption |
| `option.maxRetries` | client option | `ctor.new` | `maxRetries` (named argument) also on `ctor.fromEnv` | `maxRetries` (property) on `type.ClientOptions` | `MaxRetries` (property) on `type.ClientOptions` | `max_retries` (keyword argument) also on `ctor.fromEnv` | `max_retries` (method) on `type.ClientBuilder` | `alsoasked.WithMaxRetries` (function) top level; returns a ClientOption |
| `option.maxRetryWait` | client option | `ctor.new` | `maxRetryWait` (named argument) also on `ctor.fromEnv` | `maxRetryWait` (property) on `type.ClientOptions` | `MaxRetryWait` (property) on `type.ClientOptions` | `max_retry_wait` (keyword argument) also on `ctor.fromEnv` | `max_retry_wait` (method) on `type.ClientBuilder` | `alsoasked.WithMaxRetryWait` (function) top level; returns a ClientOption |
| `option.httpClient` | client option | `ctor.new` | `httpClient` (named argument) also on `ctor.fromEnv` | `httpClient` (property) on `type.ClientOptions` | `HttpClient` (property) on `type.ClientOptions` | `http_client` (keyword argument) also on `ctor.fromEnv` | `http_client` (method) on `type.ClientBuilder` | `alsoasked.WithHTTPClient` (function) top level; returns a ClientOption |
| `option.fetch` | client option | `ctor.new` |  | `fetch` (property) on `type.ClientOptions` |  |  |  |  |
| `option.userAgentSuffix` | client option | `ctor.new` | `userAgentSuffix` (named argument) also on `ctor.fromEnv` | `userAgentSuffix` (property) on `type.ClientOptions` | `UserAgentSuffix` (property) on `type.ClientOptions` | `user_agent_suffix` (keyword argument) also on `ctor.fromEnv` | `user_agent_suffix` (method) on `type.ClientBuilder` | `alsoasked.WithUserAgentSuffix` (function) top level; returns a ClientOption |
| `option.logger` | client option | `ctor.new` | `logger` (named argument) also on `ctor.fromEnv` | `logger` (property) on `type.ClientOptions` | `Logger` (property) on `type.ClientOptions` | `logger` (keyword argument) also on `ctor.fromEnv` | `logger` (method) on `type.ClientBuilder` | `alsoasked.WithLogger` (function) top level; returns a ClientOption |
| `option.maxBodyBytes` | call option | `helper.verifyWebhook.request` |  | `maxBodyBytes` (option property) | `maxBodyBytes` (parameter) |  |  | `alsoasked.WithMaxBodyBytes` (function) top level; returns a WebhookOption |

#### Operations and helpers

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `op.getAccount` | method | `type.AlsoAskedClient` | `getAccount` | `getAccount` | `GetAccountAsync` | `get_account` | `get_account` | `GetAccount` |
| `op.listSearches` | method | `type.AlsoAskedClient` | `listSearches` | `listSearches` | `ListSearchesAsync` | `list_searches` | `list_searches` | `ListSearches` |
| `op.getSearch` | method | `type.AlsoAskedClient` | `getSearch` | `getSearch` | `GetSearchAsync` | `get_search` | `get_search` | `GetSearch` |
| `op.deleteSearch` | method | `type.AlsoAskedClient` | `deleteSearch` | `deleteSearch` | `DeleteSearchAsync` | `delete_search` | `delete_search` | `DeleteSearch` |
| `op.performSearch` | method | `type.AlsoAskedClient` | `performSearch` | `performSearch` | `PerformSearchAsync` | `perform_search` | `perform_search` | `PerformSearch` |
| `op.startSearch` | method | `type.AlsoAskedClient` | `startSearch` | `startSearch` | `StartSearchAsync` | `start_search` | `start_search` | `StartSearch` |
| `helper.waitForSearch` | method | `type.AlsoAskedClient` | `waitForSearch` | `waitForSearch` | `WaitForSearchAsync` | `wait_for_search` | `wait_for_search` | `WaitForSearch` |
| `helper.iterateSearches` | method | `type.AlsoAskedClient` | `iterateSearches` | `iterateSearches` | `IterateSearchesAsync` | `iterate_searches` | `iterate_searches`; advance with try_next() | `IterateSearches` |
| `helper.newIdempotencyKey` | method | `type.AlsoAskedClient` | `newIdempotencyKey` | `newIdempotencyKey` | `NewIdempotencyKey` | `new_idempotency_key` | `new_idempotency_key` | `NewIdempotencyKey` |
| `helper.resend` | method | `type.AlsoAskedClient` |  |  |  |  | `resend` (method) on `type.AlsoAskedClient` |  |

#### Search inputs and call options

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `input.terms` | search input | `op.performSearch`, `op.startSearch` | `terms` (parameter) | `terms` (parameter) | `terms` (parameter) | `terms` (parameter) | `terms` (parameter) | `terms` (parameter) |
| `input.language` | search input | `type.SearchOptions` | `language` (property) | `language` (property) | `Language` (property) | `language` (keyword argument) on `op.performSearch` also on `op.startSearch` | `language` (method) on `type.PerformSearchRequest` also on `type.StartSearchRequest` | `Language` (field) |
| `input.region` | search input | `type.SearchOptions` | `region` (property) | `region` (property) | `Region` (property) | `region` (keyword argument) on `op.performSearch` also on `op.startSearch` | `region` (method) on `type.PerformSearchRequest` also on `type.StartSearchRequest` | `Region` (field) |
| `input.depth` | search input | `type.SearchOptions` | `depth` (property) | `depth` (property) | `Depth` (property) | `depth` (keyword argument) on `op.performSearch` also on `op.startSearch` | `depth` (method) on `type.PerformSearchRequest` also on `type.StartSearchRequest` | `Depth` (field); a pointer, like NotifyWebhooks: nil leaves the input out, and a pointer to 0 sends 0 |
| `input.fresh` | search input | `type.SearchOptions` | `fresh` (property) | `fresh` (property) | `Fresh` (property) | `fresh` (keyword argument) on `op.performSearch` also on `op.startSearch` | `fresh` (method) on `type.PerformSearchRequest` also on `type.StartSearchRequest` | `Fresh` (field); a pointer, like NotifyWebhooks: nil leaves the input out, and new(false) sends false |
| `input.notifyWebhooks` | search input | `type.SearchOptions` | `notifyWebhooks` (property) | `notifyWebhooks` (property) | `NotifyWebhooks` (property) | `notify_webhooks` (keyword argument) on `op.performSearch` also on `op.startSearch` | `notify_webhooks` (method) on `type.PerformSearchRequest` also on `type.StartSearchRequest` | `NotifyWebhooks` (field) |
| `input.coordinates` | search input | `type.SearchOptions` | `coordinates` (property) | `coordinates` (property) | `Coordinates` (property) | `coordinates` (keyword argument) on `op.performSearch` also on `op.startSearch` | `coordinates` (method) on `type.PerformSearchRequest` also on `type.StartSearchRequest` | `Coordinates` (field) |
| `input.idempotencyKey` | search input | `type.SearchOptions` | `idempotencyKey` (property) | `idempotencyKey` (property) | `IdempotencyKey` (property) | `idempotency_key` (keyword argument) on `op.performSearch` also on `op.startSearch` | `idempotency_key` (method) on `type.PerformSearchRequest` also on `type.StartSearchRequest` | `IdempotencyKey` (field) |
| `type.SearchOptions` | class |  | `AlsoAsked\Api\SearchOptions` | `SearchOptions` (type) | `AlsoAsked.SearchOptions` | keyword arguments of perform_search and start_search | request builders: PerformSearchRequest, StartSearchRequest | `alsoasked.SearchOptions` |
| `type.PerformSearchRequest` | type |  |  |  |  |  | `alsoasked::PerformSearchRequest` (struct) |  |
| `type.StartSearchRequest` | type |  |  |  |  |  | `alsoasked::StartSearchRequest` (struct) |  |
| `type.WaitForSearchRequest` | type |  |  |  |  |  | `alsoasked::WaitForSearchRequest` (struct) |  |
| `call.waitTimeout` | call option | `helper.waitForSearch`, `op.performSearch` | `waitTimeout` (named argument) | `waitTimeout` (option property) | `waitTimeout` (parameter) | `wait_timeout` (keyword argument) | `wait_timeout` (method) on `type.WaitForSearchRequest` also on `type.PerformSearchRequest` | `alsoasked.WithWaitTimeout` (function) top level also on ; returns a WaitOption |
| `call.requestTimeout` | call option | `op.getAccount` | `requestTimeout` (named argument) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `requestTimeout` (option property) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `requestTimeout` (parameter) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `request_timeout` (keyword argument) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `with_request_timeout` (method) on `type.AlsoAskedClient` | `alsoasked.WithCallRequestTimeout` (function) top level; returns a call option |
| `call.maxRetries` | call option | `op.getAccount` | `maxRetries` (named argument) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `maxRetries` (option property) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `maxRetries` (parameter) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `max_retries` (keyword argument) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `with_max_retries` (method) on `type.AlsoAskedClient` | `alsoasked.WithCallMaxRetries` (function) top level; returns a call option |
| `call.maxRetryWait` | call option | `op.getAccount` | `maxRetryWait` (named argument) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `maxRetryWait` (option property) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `maxRetryWait` (parameter) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `max_retry_wait` (keyword argument) also on `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.waitForSearch`, `helper.iterateSearches` | `with_max_retry_wait` (method) on `type.AlsoAskedClient` | `alsoasked.WithCallMaxRetryWait` (function) top level; returns a call option |
| `call.deadline` | call option | `helper.waitForSearch` | `deadline` (named argument) also on `op.getAccount`, `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.iterateSearches` | pass an AbortSignal, for example AbortSignal.timeout() | pass a CancellationToken | `deadline` (keyword argument) also on `op.getAccount`, `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.iterateSearches`; sync client only; the async client uses asyncio timeouts | `deadline` (method) on `type.WaitForSearchRequest` also on `type.PerformSearchRequest`, `type.StartSearchRequest` | use the context.Context deadline; it gives the deadline option's error classes, wrapping context.DeadlineExceeded |
| `call.cancellation` | call option | `helper.waitForSearch` | none: PHP calls are synchronous | `signal` (option property) also on `op.getAccount`, `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.iterateSearches` | `cancellationToken` (parameter) also on `op.getAccount`, `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.iterateSearches` | asyncio task cancellation | drop the future | `ctx` (parameter) also on `op.getAccount`, `op.listSearches`, `op.getSearch`, `op.deleteSearch`, `op.performSearch`, `op.startSearch`, `helper.iterateSearches`; the first parameter, a context.Context |
| `arg.searchId` | parameter | `op.getSearch`, `op.deleteSearch`, `helper.waitForSearch` | `searchId` (named argument) | `searchId` | `searchId` | `search_id` | `search_id` | `searchID` |
| `arg.page` | parameter | `op.listSearches`, `helper.iterateSearches` | `page` (named argument) | `page` (option property) | `page` | `page` (keyword argument) | `page` | `page`; a plain int: 0 leaves the input out, since the server rejects 0 |
| `arg.count` | parameter | `op.listSearches`, `helper.iterateSearches` | `count` (named argument) | `count` (option property) | `count` | `count` (keyword argument) | `count` | `count`; a plain int: 0 leaves the input out, since the server rejects 0 |
| `arg.rawBody` | parameter | `helper.verifyWebhook`, `helper.signWebhookForTesting` | `rawBody` (named argument) | `rawBody` | `rawBody` | `raw_body` | `raw_body` | `rawBody` |
| `arg.headers` | parameter | `helper.verifyWebhook` | `headers` (named argument) | `headers` | `headers` also on `helper.verifyWebhook.request` | `headers` | `headers` | `headers` |
| `arg.signingKey` | parameter | `helper.verifyWebhook`, `helper.signWebhookForTesting` | `signingKey` (named argument) | `signingKey` also on `helper.signWebhookForTesting`, `helper.verifyWebhook.request` | `signingKey` also on `helper.signWebhookForTesting`, `helper.verifyWebhook.request` | `signing_key` | `signing_key` | `signingKey` also on `helper.signWebhookForTesting`, `helper.verifyWebhook.request` |
| `arg.timestamp` | parameter | `helper.signWebhookForTesting` | `timestamp` (named argument) | `timestamp` | `timestamp` | `timestamp` | `timestamp` | `timestamp` |

#### Webhooks and testing

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `helper.verifyWebhook` | free function |  | `verify` (static method) on `type.Webhooks` | `verifyWebhook` | `Verify` (static method) on `type.Webhooks` | `alsoasked.verify_webhook` | `alsoasked::verify_webhook` | `alsoasked.VerifyWebhook` |
| `helper.verifyWebhook.request` | free function |  |  | `verifyWebhook` overloads `helper.verifyWebhook` | `VerifyAsync` (static method) on `type.Webhooks` |  |  | `alsoasked.VerifyWebhookRequest` |
| `type.Webhooks` | class |  | `AlsoAsked\Api\Webhooks` |  | `AlsoAsked.Webhooks` |  |  |  |
| `type.WebhookRequest` | type |  |  | `WebhookRequest` |  |  |  |  |
| `helper.signWebhookForTesting` | free function |  | `sign` (static method) on `module.testing` | `signWebhookForTesting` on `module.testing` | `SignWebhookForTesting` (static method) on `type.WebhookSigner` | `alsoasked.testing.sign_webhook_for_testing` | `alsoasked::testing::sign_webhook_for_testing` | `alsoaskedtest.SignWebhookForTesting` |
| `module.testing` | module |  | `AlsoAsked\Api\Testing\WebhookSigner` (class) | `alsoasked/testing` (subpath export) | `AlsoAsked.Testing` (namespace) | `alsoasked.testing` | `alsoasked::testing` | `github.com/AlsoAsked/also-asked-go/alsoaskedtest` (package) |
| `helper.sampleWebhookBody` | free function |  | `sampleBody` (static method) on `module.testing` | `sampleWebhookBody` on `module.testing` | `SampleBody` (property) on `type.WebhookSigner` | `alsoasked.testing.SAMPLE_WEBHOOK_BODY` (constant) | `alsoasked::testing::SAMPLE_WEBHOOK_BODY` (constant) | `alsoaskedtest.SampleWebhookBody` (function) |
| `type.WebhookSigner` | class |  |  |  | `AlsoAsked.Testing.WebhookSigner` |  |  |  |

#### Models

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `model.Search` | model |  | `AlsoAsked\Api\Model\Search` | `Search` | `AlsoAsked.Search` | `alsoasked.Search` | `alsoasked::Search` | `alsoasked.Search` |
| `model.SearchSummary` | model |  | `AlsoAsked\Api\Model\SearchSummary` | `SearchSummary` | `AlsoAsked.SearchSummary` | `alsoasked.SearchSummary` | `alsoasked::SearchSummary` | `alsoasked.SearchSummary` |
| `model.SearchPage` | model |  | `AlsoAsked\Api\Model\SearchPage` | `SearchPage` | `AlsoAsked.SearchPage` | `alsoasked.SearchPage` | `alsoasked::SearchPage` | `alsoasked.SearchPage` |
| `model.Query` | model |  | `AlsoAsked\Api\Model\Query` | `Query` | `AlsoAsked.Query` | `alsoasked.Query` | `alsoasked::Query` | `alsoasked.Query` |
| `model.Result` | model |  | `AlsoAsked\Api\Model\Result` | `Result` | `AlsoAsked.Result` | `alsoasked.Result` | `alsoasked::SearchResult` | `alsoasked.Result` |
| `model.Account` | model |  | `AlsoAsked\Api\Model\Account` | `Account` | `AlsoAsked.Account` | `alsoasked.Account` | `alsoasked::Account` | `alsoasked.Account` |
| `model.WebhookEvent` | model |  | `AlsoAsked\Api\Model\WebhookEvent` | `WebhookEvent` | `AlsoAsked.WebhookEvent` | `alsoasked.WebhookEvent` | `alsoasked::WebhookEvent` | `alsoasked.WebhookEvent` |
| `model.Coordinates` | model |  | `AlsoAsked\Api\Model\Coordinates` | `Coordinates` | `AlsoAsked.Coordinates` | `alsoasked.Coordinates` | `alsoasked::Coordinates` | `alsoasked.Coordinates` |
| `model.RateLimit` | model |  | `AlsoAsked\Api\Model\RateLimit` | `RateLimit` | `AlsoAsked.RateLimit` | `alsoasked.RateLimit` | `alsoasked::RateLimit` | `alsoasked.RateLimit` |
| `model.FieldError` | model |  | `AlsoAsked\Api\Model\FieldError` | `FieldError` | `AlsoAsked.FieldError` | `alsoasked.FieldError` | `alsoasked::FieldError` | `alsoasked.FieldError` |
| `model.ResponseMeta` | model |  | `AlsoAsked\Api\Model\ResponseMeta` | `ResponseMeta` | `AlsoAsked.ResponseMeta` | `alsoasked.ResponseMeta` | `alsoasked::ResponseMeta` | `alsoasked.ResponseMeta` |

#### Model fields

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `field.Search.id` | property | `model.Search` | `id` | `id` | `Id` | `id` | `id` (field) | `ID` (field) |
| `field.Search.language` | property | `model.Search` | `language` | `language` | `Language` | `language` | `language` (field) | `Language` (field) |
| `field.Search.region` | property | `model.Search` | `region` | `region` | `Region` | `region` | `region` (field) | `Region` (field) |
| `field.Search.coordinates` | property | `model.Search` | `coordinates` | `coordinates` | `Coordinates` | `coordinates` | `coordinates` (field) | `Coordinates` (field) |
| `field.Search.status` | property | `model.Search` | `status` | `status` | `Status` | `status` | `status` (field) | `Status` (field) |
| `field.Search.deleted` | property | `model.Search` | `deleted` | `deleted` | `Deleted` | `deleted` | `deleted` (field) | `Deleted` (field) |
| `field.Search.depth` | property | `model.Search` | `depth` | `depth` | `Depth` | `depth` | `depth` (field) | `Depth` (field) |
| `field.Search.cached` | property | `model.Search` | `cached` | `cached` | `Cached` | `cached` | `cached` (field) | `Cached` (field) |
| `field.Search.createdAt` | property | `model.Search` | `createdAt` | `createdAt` | `CreatedAt` | `created_at` | `created_at` (field) | `CreatedAt` (field) |
| `field.Search.updatedAt` | property | `model.Search` | `updatedAt` | `updatedAt` | `UpdatedAt` | `updated_at` | `updated_at` (field) | `UpdatedAt` (field) |
| `field.Search.cachedAt` | property | `model.Search` | `cachedAt` | `cachedAt` | `CachedAt` | `cached_at` | `cached_at` (field) | `CachedAt` (field) |
| `field.Search.queries` | property | `model.Search` | `queries` | `queries` | `Queries` | `queries` | `queries` (field) | `Queries` (field) |
| `field.Search.meta` | property | `model.Search` | `meta` | `meta` | `Meta` | `meta` | `meta` (field) | `Meta` (field) |
| `field.SearchSummary.id` | property | `model.SearchSummary` | `id` | `id` | `Id` | `id` | `id` (field) | `ID` (field) |
| `field.SearchSummary.language` | property | `model.SearchSummary` | `language` | `language` | `Language` | `language` | `language` (field) | `Language` (field) |
| `field.SearchSummary.region` | property | `model.SearchSummary` | `region` | `region` | `Region` | `region` | `region` (field) | `Region` (field) |
| `field.SearchSummary.coordinates` | property | `model.SearchSummary` | `coordinates` | `coordinates` | `Coordinates` | `coordinates` | `coordinates` (field) | `Coordinates` (field) |
| `field.SearchSummary.status` | property | `model.SearchSummary` | `status` | `status` | `Status` | `status` | `status` (field) | `Status` (field) |
| `field.SearchSummary.deleted` | property | `model.SearchSummary` | `deleted` | `deleted` | `Deleted` | `deleted` | `deleted` (field) | `Deleted` (field) |
| `field.SearchSummary.depth` | property | `model.SearchSummary` | `depth` | `depth` | `Depth` | `depth` | `depth` (field) | `Depth` (field) |
| `field.SearchSummary.cached` | property | `model.SearchSummary` | `cached` | `cached` | `Cached` | `cached` | `cached` (field) | `Cached` (field) |
| `field.SearchSummary.createdAt` | property | `model.SearchSummary` | `createdAt` | `createdAt` | `CreatedAt` | `created_at` | `created_at` (field) | `CreatedAt` (field) |
| `field.SearchSummary.updatedAt` | property | `model.SearchSummary` | `updatedAt` | `updatedAt` | `UpdatedAt` | `updated_at` | `updated_at` (field) | `UpdatedAt` (field) |
| `field.SearchSummary.cachedAt` | property | `model.SearchSummary` | `cachedAt` | `cachedAt` | `CachedAt` | `cached_at` | `cached_at` (field) | `CachedAt` (field) |
| `field.SearchSummary.terms` | property | `model.SearchSummary` | `terms` | `terms` | `Terms` | `terms` | `terms` (field) | `Terms` (field) |
| `field.SearchPage.results` | property | `model.SearchPage` | `results` | `results` | `Results` | `results` | `results` (field) | `Results` (field) |
| `field.SearchPage.total` | property | `model.SearchPage` | `total` | `total` | `Total` | `total` | `total` (field) | `Total` (field) |
| `field.SearchPage.page` | property | `model.SearchPage` | `page` | `page` | `Page` | `page` | `page` (field) | `Page` (field) |
| `field.SearchPage.meta` | property | `model.SearchPage` | `meta` | `meta` | `Meta` | `meta` | `meta` (field) | `Meta` (field) |
| `field.Query.term` | property | `model.Query` | `term` | `term` | `Term` | `term` | `term` (field) | `Term` (field) |
| `field.Query.status` | property | `model.Query` | `status` | `status` | `Status` | `status` | `status` (field) | `Status` (field) |
| `field.Query.languageFallback` | property | `model.Query` | `languageFallback` | `languageFallback` | `LanguageFallback` | `language_fallback` | `language_fallback` (field) | `LanguageFallback` (field) |
| `field.Query.regionFallback` | property | `model.Query` | `regionFallback` | `regionFallback` | `RegionFallback` | `region_fallback` | `region_fallback` (field) | `RegionFallback` (field) |
| `field.Query.results` | property | `model.Query` | `results` | `results` | `Results` | `results` | `results` (field) | `Results` (field) |
| `field.Result.question` | property | `model.Result` | `question` | `question` | `Question` | `question` | `question` (field) | `Question` (field) |
| `field.Result.position` | property | `model.Result` | `position` | `position` | `Position` | `position` | `position` (field) | `Position` (field) |
| `field.Result.answerExcerpt` | property | `model.Result` | `answerExcerpt` | `answerExcerpt` | `AnswerExcerpt` | `answer_excerpt` | `answer_excerpt` (field) | `AnswerExcerpt` (field) |
| `field.Result.answerHref` | property | `model.Result` | `answerHref` | `answerHref` | `AnswerHref` | `answer_href` | `answer_href` (field) | `AnswerHref` (field) |
| `field.Result.answerPageTitle` | property | `model.Result` | `answerPageTitle` | `answerPageTitle` | `AnswerPageTitle` | `answer_page_title` | `answer_page_title` (field) | `AnswerPageTitle` (field) |
| `field.Result.aiOverview` | property | `model.Result` | `aiOverview` | `aiOverview` | `AiOverview` | `ai_overview` | `ai_overview` (field) | `AiOverview` (field) |
| `field.Result.aiOverviewHrefs` | property | `model.Result` | `aiOverviewHrefs` | `aiOverviewHrefs` | `AiOverviewHrefs` | `ai_overview_hrefs` | `ai_overview_hrefs` (field) | `AiOverviewHrefs` (field) |
| `field.Result.aiOverviewPageTitles` | property | `model.Result` | `aiOverviewPageTitles` | `aiOverviewPageTitles` | `AiOverviewPageTitles` | `ai_overview_page_titles` | `ai_overview_page_titles` (field) | `AiOverviewPageTitles` (field) |
| `field.Result.results` | property | `model.Result` | `results` | `results` | `Results` | `results` | `results` (field) | `Results` (field) |
| `field.Account.id` | property | `model.Account` | `id` | `id` | `Id` | `id` | `id` (field) | `ID` (field) |
| `field.Account.name` | property | `model.Account` | `name` | `name` | `Name` | `name` | `name` (field) | `Name` (field) |
| `field.Account.email` | property | `model.Account` | `email` | `email` | `Email` | `email` | `email` (field) | `Email` (field) |
| `field.Account.planType` | property | `model.Account` | `planType` | `planType` | `PlanType` | `plan_type` | `plan_type` (field) | `PlanType` (field) |
| `field.Account.credits` | property | `model.Account` | `credits` | `credits` | `Credits` | `credits` | `credits` (field) | `Credits` (field) |
| `field.Account.planCredits` | property | `model.Account` | `planCredits` | `planCredits` | `PlanCredits` | `plan_credits` | `plan_credits` (field) | `PlanCredits` (field) |
| `field.Account.payAsYouGoCredits` | property | `model.Account` | `payAsYouGoCredits` | `payAsYouGoCredits` | `PayAsYouGoCredits` | `pay_as_you_go_credits` | `pay_as_you_go_credits` (field) | `PayAsYouGoCredits` (field) |
| `field.Account.creditsResetAt` | property | `model.Account` | `creditsResetAt` | `creditsResetAt` | `CreditsResetAt` | `credits_reset_at` | `credits_reset_at` (field) | `CreditsResetAt` (field) |
| `field.Account.registeredAt` | property | `model.Account` | `registeredAt` | `registeredAt` | `RegisteredAt` | `registered_at` | `registered_at` (field) | `RegisteredAt` (field) |
| `field.Account.meta` | property | `model.Account` | `meta` | `meta` | `Meta` | `meta` | `meta` (field) | `Meta` (field) |
| `field.FieldError.field` | property | `model.FieldError` | `field` | `field` | `Field` | `field` | `field` (field) | `Field` (field) |
| `field.FieldError.message` | property | `model.FieldError` | `message` | `message` | `Message` | `message` | `message` (field) | `Message` (field) |
| `field.WebhookEvent.eventId` | property | `model.WebhookEvent` | `eventId` | `eventId` | `EventId` | `event_id` | `event_id` (field) | `EventID` (field) |
| `field.WebhookEvent.format` | property | `model.WebhookEvent` | `format` | `format` | `Format` | `format` | `format` (field) | `Format` (field) |
| `field.WebhookEvent.type` | property | `model.WebhookEvent` | `type` | `type` | `Type` | `type` | `event_type` (field) | `Type` (field) |
| `field.WebhookEvent.environment` | property | `model.WebhookEvent` | `environment` | `environment` | `Environment` | `environment` | `environment` (field) | `Environment` (field) |
| `field.WebhookEvent.search` | property | `model.WebhookEvent` | `search` | `search` | `Search` | `search` | `search` (field) | `Search` (field) |
| `field.Coordinates.latitude` | property | `model.Coordinates` | `latitude` | `latitude` | `Latitude` | `latitude` | `latitude` (field) | `Latitude` (field) |
| `field.Coordinates.longitude` | property | `model.Coordinates` | `longitude` | `longitude` | `Longitude` | `longitude` | `longitude` (field) | `Longitude` (field) |
| `field.RateLimit.limit` | property | `model.RateLimit` | `limit` | `limit` | `Limit` | `limit` | `limit` (field) | `Limit` (field) |
| `field.RateLimit.remaining` | property | `model.RateLimit` | `remaining` | `remaining` | `Remaining` | `remaining` | `remaining` (field) | `Remaining` (field) |
| `field.RateLimit.resetAt` | property | `model.RateLimit` | `resetAt` | `resetAt` | `ResetAt` | `reset_at` | `reset_at` (field) | `ResetAt` (field) |
| `field.ResponseMeta.requestId` | property | `model.ResponseMeta` | `requestId` | `requestId` | `RequestId` | `request_id` | `request_id` (field) | `RequestID` (field) |
| `field.ResponseMeta.rayId` | property | `model.ResponseMeta` | `rayId` | `rayId` | `RayId` | `ray_id` | `ray_id` (field) | `RayID` (field) |
| `field.ResponseMeta.credits` | property | `model.ResponseMeta` | `credits` | `credits` | `Credits` | `credits` | `credits` (field) | `Credits` (field) |
| `field.ResponseMeta.rateLimit` | property | `model.ResponseMeta` | `rateLimit` | `rateLimit` | `RateLimit` | `rate_limit` | `rate_limit` (field) | `RateLimit` (field) |
| `field.ResponseMeta.idempotencyKey` | property | `model.ResponseMeta` | `idempotencyKey` | `idempotencyKey` | `IdempotencyKey` | `idempotency_key` | `idempotency_key` (field) | `IdempotencyKey` (field) |
| `field.ResponseMeta.replayed` | property | `model.ResponseMeta` | `replayed` | `replayed` | `Replayed` | `replayed` | `replayed` (field) | `Replayed` (field) |

#### Model helpers

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `helper.Search.isComplete` | read-only property | `model.Search` | `isComplete` (method) | `isComplete` | `IsComplete` | `is_complete` | `is_complete` (method) | `IsComplete` (method) |
| `helper.Search.isDeleted` | read-only property | `model.Search` | `isDeleted` (method) | `isDeleted` | `IsDeleted` | `is_deleted` | `is_deleted` (method) | `IsDeleted` (method) |
| `helper.SearchSummary.isDeleted` | read-only property | `model.SearchSummary` | `isDeleted` (method) | `isDeleted` | `IsDeleted` | `is_deleted` | `is_deleted` (method) | `IsDeleted` (method) |
| `helper.Query.isSuccess` | read-only property | `model.Query` | `isSuccess` (method) | `isSuccess` | `IsSuccess` | `is_success` | `is_success` (method) | `IsSuccess` (method) |
| `helper.Search.resultsDepthFirst` | method | `model.Search` | `resultsDepthFirst` | `resultsDepthFirst` | `ResultsDepthFirst` | `results_depth_first` | `results_depth_first` | `ResultsDepthFirst` |
| `helper.Query.resultsDepthFirst` | method | `model.Query` | `resultsDepthFirst` | `resultsDepthFirst` | `ResultsDepthFirst` | `results_depth_first` | `results_depth_first` | `ResultsDepthFirst` |
| `helper.Result.resultsDepthFirst` | method | `model.Result` | `resultsDepthFirst` | `resultsDepthFirst` | `ResultsDepthFirst` | `results_depth_first` | `results_depth_first` | `ResultsDepthFirst` |

#### Enums and constants

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `enum.SearchStatus` | enum |  | `AlsoAsked\Api\Enum\SearchStatus` | `SearchStatus` | `AlsoAsked.SearchStatus` | `alsoasked.SearchStatus` | `alsoasked::SearchStatus` | `alsoasked.SearchStatus` |
| `enum.QueryStatus` | enum |  | `AlsoAsked\Api\Enum\QueryStatus` | `QueryStatus` | `AlsoAsked.QueryStatus` | `alsoasked.QueryStatus` | `alsoasked::QueryStatus` | `alsoasked.QueryStatus` |
| `enum.WebhookEventType` | enum |  | `AlsoAsked\Api\Enum\WebhookEventType` | `WebhookEventType` | `AlsoAsked.WebhookEventType` | `alsoasked.WebhookEventType` | `alsoasked::WebhookEventType` | `alsoasked.WebhookEventType` |
| `enum.Environment` | enum |  | `AlsoAsked\Api\Enum\Environment` | `Environment` | `AlsoAsked.ApiEnvironment` | `alsoasked.Environment` | `alsoasked::Environment` | `alsoasked.Environment` |
| `enum.PlanType` | enum |  | `AlsoAsked\Api\Enum\PlanType` | `PlanType` | `AlsoAsked.PlanType` | `alsoasked.PlanType` | `alsoasked::PlanType` | `alsoasked.PlanType` |
| `enum.WebhookFormat` | enum |  | `AlsoAsked\Api\Enum\WebhookFormat` | `WebhookFormat` | `AlsoAsked.WebhookFormat` | `alsoasked.WebhookFormat` | `alsoasked::WebhookFormat` | `alsoasked.WebhookFormat` |
| `enum.WebhookVerificationReason` | enum |  | `AlsoAsked\Api\Enum\WebhookVerificationReason` | `WebhookVerificationReason` | `AlsoAsked.WebhookVerificationReason` | `alsoasked.WebhookVerificationReason` | `alsoasked::WebhookVerificationReason` | `alsoasked.WebhookVerificationReason` |
| `enum.Language` | enum |  | `AlsoAsked\Api\Enum\Language` | `Language` | `AlsoAsked.Language` | `alsoasked.Language` | `alsoasked::Language` | `alsoasked.Language` |
| `enum.Region` | enum |  | `AlsoAsked\Api\Enum\Region` | `Region` | `AlsoAsked.Region` | `alsoasked.Region` | `alsoasked::Region` | `alsoasked.Region` |
| `valueObject.Language` | class |  | `AlsoAsked\Api\Enum\LanguageValue` |  |  |  |  |  |
| `valueObject.Region` | class |  | `AlsoAsked\Api\Enum\RegionValue` |  |  |  |  |  |
| `valueObject.SearchStatus` | class |  | `AlsoAsked\Api\Enum\SearchStatusValue` |  |  |  |  |  |
| `valueObject.QueryStatus` | class |  | `AlsoAsked\Api\Enum\QueryStatusValue` |  |  |  |  |  |
| `valueObject.PlanType` | class |  | `AlsoAsked\Api\Enum\PlanTypeValue` |  |  |  |  |  |
| `valueObject.WebhookFormat` | class |  | `AlsoAsked\Api\Enum\WebhookFormatValue` |  |  |  |  |  |
| `valueObject.WebhookEventType` | class |  | `AlsoAsked\Api\Enum\WebhookEventTypeValue` |  |  |  |  |  |
| `valueObject.Environment` | class |  | `AlsoAsked\Api\Enum\EnvironmentValue` |  |  |  |  |  |
| `const.Language.zh-CN` | enum case | `enum.Language` | `ZhCN` | `ZH_CN` | `ZhCN` | `ZH_CN` | `ZH_CN` | `alsoasked.LanguageZhCN` (constant) top level |
| `const.Region.gb` | enum case | `enum.Region` | `Gb` | `GB` | `Gb` | `GB` | `GB` | `alsoasked.RegionGB` (constant) top level |
| `const.SearchStatus.no_results` | enum case | `enum.SearchStatus` | `NoResults` | `NO_RESULTS` | `NoResults` | `NO_RESULTS` | `NO_RESULTS` | `alsoasked.SearchStatusNoResults` (constant) top level |
| `const.QueryStatus.no_results` | enum case | `enum.QueryStatus` | `NoResults` | `NO_RESULTS` | `NoResults` | `NO_RESULTS` | `NO_RESULTS` | `alsoasked.QueryStatusNoResults` (constant) top level |
| `const.PlanType.free` | enum case | `enum.PlanType` | `Free` | `FREE` | `Free` | `FREE` | `FREE` | `alsoasked.PlanTypeFree` (constant) top level |
| `const.WebhookFormat.v1.1` | enum case | `enum.WebhookFormat` | `V11` | `V1_1` | `V11` | `V1_1` | `V1_1` | `alsoasked.WebhookFormatV11` (constant) top level |
| `const.WebhookEventType.search_created` | enum case | `enum.WebhookEventType` | `SearchCreated` | `SEARCH_CREATED` | `SearchCreated` | `SEARCH_CREATED` | `SEARCH_CREATED` | `alsoasked.WebhookEventTypeSearchCreated` (constant) top level |
| `const.Environment.live` | enum case | `enum.Environment` | `Live` | `LIVE` | `Live` | `LIVE` | `LIVE` | `alsoasked.EnvironmentLive` (constant) top level |
| `const.WebhookVerificationReason.missing_header` | enum case | `enum.WebhookVerificationReason` | `MissingHeader` | `MISSING_HEADER` | `MissingHeader` | `MISSING_HEADER` | `MissingHeader` | `alsoasked.WebhookVerificationReasonMissingHeader` (constant) top level |
| `valueObjectMember.value` | property | `valueObject.*` | `value` |  |  |  |  |  |
| `valueObjectMember.case` | property | `valueObject.*` | `case` |  |  |  |  |  |
| `valueObjectMember.is` | method | `valueObject.*` | `is` |  |  |  |  |  |

#### Errors

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `error.AlsoAskedError` | error class |  | `AlsoAsked\Api\Exception\AlsoAskedException` | `AlsoAskedError` | `AlsoAsked.AlsoAskedException` | `alsoasked.AlsoAskedError` | `alsoasked::Error` (struct); inspect kind() for the ErrorKind | none: Go has no catch-all error type |
| `type.ErrorKind` | enum |  |  |  |  |  | `alsoasked::ErrorKind` |  |
| `error.ConfigurationError` | error class |  | `AlsoAsked\Api\Exception\ConfigurationException` | `ConfigurationError` | `AlsoAsked.ConfigurationException` | `alsoasked.ConfigurationError` | `Configuration` (enum variant) on `type.ErrorKind` | `alsoasked.ConfigurationError` (struct); returned as a pointer |
| `error.InvalidArgumentError` | error class |  | `AlsoAsked\Api\Exception\InvalidArgumentException` | `InvalidArgumentError` | `AlsoAsked.InvalidArgumentException` | `alsoasked.InvalidArgumentError` | `InvalidArgument` (enum variant) on `type.ErrorKind` | `alsoasked.InvalidArgumentError` (struct); returned as a pointer |
| `error.ApiError` | error class |  | `AlsoAsked\Api\Exception\ApiException` | `APIError` | `AlsoAsked.ApiException` | `alsoasked.APIError` | `Api` (enum variant) on `type.ErrorKind` | `alsoasked.APIError` (struct); returned as a pointer |
| `error.AuthenticationError` | error class |  | `AlsoAsked\Api\Exception\AuthenticationException` | `AuthenticationError` | `AlsoAsked.AuthenticationException` | `alsoasked.AuthenticationError` | `Authentication` (enum variant) on `type.ErrorKind` | `alsoasked.ErrAuthentication` (sentinel error); match with errors.Is on *APIError |
| `error.InsufficientPlanError` | error class |  | `AlsoAsked\Api\Exception\InsufficientPlanException` | `InsufficientPlanError` | `AlsoAsked.InsufficientPlanException` | `alsoasked.InsufficientPlanError` | `InsufficientPlan` (enum variant) on `type.ErrorKind` | `alsoasked.ErrInsufficientPlan` (sentinel error); match with errors.Is on *APIError |
| `error.InsufficientCreditsError` | error class |  | `AlsoAsked\Api\Exception\InsufficientCreditsException` | `InsufficientCreditsError` | `AlsoAsked.InsufficientCreditsException` | `alsoasked.InsufficientCreditsError` | `InsufficientCredits` (enum variant) on `type.ErrorKind` | `alsoasked.ErrInsufficientCredits` (sentinel error); match with errors.Is on *APIError |
| `error.BadRequestError` | error class |  | `AlsoAsked\Api\Exception\BadRequestException` | `BadRequestError` | `AlsoAsked.BadRequestException` | `alsoasked.BadRequestError` | `BadRequest` (enum variant) on `type.ErrorKind` | `alsoasked.ErrBadRequest` (sentinel error); match with errors.Is on *APIError |
| `error.NotFoundError` | error class |  | `AlsoAsked\Api\Exception\NotFoundException` | `NotFoundError` | `AlsoAsked.NotFoundException` | `alsoasked.NotFoundError` | `NotFound` (enum variant) on `type.ErrorKind` | `alsoasked.ErrNotFound` (sentinel error); match with errors.Is on *APIError |
| `error.UnknownEndpointError` | error class |  | `AlsoAsked\Api\Exception\UnknownEndpointException` | `UnknownEndpointError` | `AlsoAsked.UnknownEndpointException` | `alsoasked.UnknownEndpointError` | `UnknownEndpoint` (enum variant) on `type.ErrorKind` | `alsoasked.ErrUnknownEndpoint` (sentinel error); match with errors.Is on *APIError |
| `error.MethodNotAllowedError` | error class |  | `AlsoAsked\Api\Exception\MethodNotAllowedException` | `MethodNotAllowedError` | `AlsoAsked.MethodNotAllowedException` | `alsoasked.MethodNotAllowedError` | `MethodNotAllowed` (enum variant) on `type.ErrorKind` | `alsoasked.ErrMethodNotAllowed` (sentinel error); match with errors.Is on *APIError |
| `error.ValidationError` | error class |  | `AlsoAsked\Api\Exception\ValidationException` | `ValidationError` | `AlsoAsked.ValidationException` | `alsoasked.ValidationError` | `Validation` (enum variant) on `type.ErrorKind` | `alsoasked.ErrValidation` (sentinel error); match with errors.Is on *APIError |
| `error.IdempotencyKeyMismatchError` | error class |  | `AlsoAsked\Api\Exception\IdempotencyKeyMismatchException` | `IdempotencyKeyMismatchError` | `AlsoAsked.IdempotencyKeyMismatchException` | `alsoasked.IdempotencyKeyMismatchError` | `IdempotencyKeyMismatch` (enum variant) on `type.ErrorKind` | `alsoasked.ErrIdempotencyKeyMismatch` (sentinel error); match with errors.Is on *APIError |
| `error.RateLimitError` | error class |  | `AlsoAsked\Api\Exception\RateLimitException` | `RateLimitError` | `AlsoAsked.RateLimitException` | `alsoasked.RateLimitError` | `RateLimit` (enum variant) on `type.ErrorKind` | `alsoasked.ErrRateLimit` (sentinel error); match with errors.Is on *APIError |
| `error.ServerError` | error class |  | `AlsoAsked\Api\Exception\ServerException` | `ServerError` | `AlsoAsked.ServerException` | `alsoasked.ServerError` | `Server` (enum variant) on `type.ErrorKind` | `alsoasked.ErrServer` (sentinel error); match with errors.Is on *APIError |
| `error.UnexpectedResponseError` | error class |  | `AlsoAsked\Api\Exception\UnexpectedResponseException` | `UnexpectedResponseError` | `AlsoAsked.UnexpectedResponseException` | `alsoasked.UnexpectedResponseError` | `UnexpectedResponse` (enum variant) on `type.ErrorKind` | `alsoasked.UnexpectedResponseError` (struct); returned as a pointer |
| `error.ApiConnectionError` | error class |  | `AlsoAsked\Api\Exception\ApiConnectionException` | `APIConnectionError` | `AlsoAsked.ApiConnectionException` | `alsoasked.APIConnectionError` | `ApiConnection` (enum variant) on `type.ErrorKind` | `alsoasked.APIConnectionError` (struct); returned as a pointer |
| `error.ApiTimeoutError` | error class |  | `AlsoAsked\Api\Exception\ApiTimeoutException` | `APITimeoutError` | `AlsoAsked.ApiTimeoutException` | `alsoasked.APITimeoutError` | `ApiTimeout` (enum variant) on `type.ErrorKind` | `alsoasked.APITimeoutError` (struct); returned as a pointer |
| `error.SearchOutcomeUnknownError` | error class |  | `AlsoAsked\Api\Exception\SearchOutcomeUnknownException` | `SearchOutcomeUnknownError` | `AlsoAsked.SearchOutcomeUnknownException` | `alsoasked.SearchOutcomeUnknownError` | `SearchOutcomeUnknown` (enum variant) on `type.ErrorKind` | `alsoasked.SearchOutcomeUnknownError` (struct); returned as a pointer |
| `error.SearchWaitTimeoutError` | error class |  | `AlsoAsked\Api\Exception\SearchWaitTimeoutException` | `SearchWaitTimeoutError` | `AlsoAsked.SearchWaitTimeoutException` | `alsoasked.SearchWaitTimeoutError` | `SearchWaitTimeout` (enum variant) on `type.ErrorKind` | `alsoasked.SearchWaitTimeoutError` (struct); returned as a pointer |
| `error.SearchDeletedError` | error class |  | `AlsoAsked\Api\Exception\SearchDeletedException` | `SearchDeletedError` | `AlsoAsked.SearchDeletedException` | `alsoasked.SearchDeletedError` | `SearchDeleted` (enum variant) on `type.ErrorKind` | `alsoasked.SearchDeletedError` (struct); returned as a pointer |
| `error.WebhookVerificationError` | error class |  | `AlsoAsked\Api\Exception\WebhookVerificationException` | `WebhookVerificationError` | `AlsoAsked.WebhookVerificationException` | `alsoasked.WebhookVerificationError` | `WebhookVerification` (enum variant) on `type.ErrorKind` | `alsoasked.WebhookVerificationError` (struct); returned as a pointer |
| `error.WebhookMalformedBodyError` | error class |  | `AlsoAsked\Api\Exception\WebhookMalformedBodyException` | `WebhookMalformedBodyError` | `AlsoAsked.WebhookMalformedBodyException` | `alsoasked.WebhookMalformedBodyError` | `WebhookMalformedBody` (enum variant) on `type.ErrorKind` | `alsoasked.WebhookMalformedBodyError` (struct); returned as a pointer |
| `error.WebhookBodyTooLargeError` | error class |  | `AlsoAsked\Api\Exception\WebhookBodyTooLargeException` | `WebhookBodyTooLargeError` | `AlsoAsked.WebhookBodyTooLargeException` | `alsoasked.WebhookBodyTooLargeError` | `WebhookBodyTooLarge` (enum variant) on `type.ErrorKind` | `alsoasked.WebhookBodyTooLargeError` (struct); returned as a pointer |
| `type.SearchInputs` | type |  | `AlsoAsked\Api\SearchInputs` (class) | `SearchInputs` (type) | `AlsoAsked.SearchInputs` (class) | `alsoasked.SearchInputs` (class) | `alsoasked::SearchInputs` (struct) | `alsoasked.SearchInputs` (struct) |
| `searchInputs.terms` | property | `type.SearchInputs` | `terms` | `terms` | `Terms` | `terms` | `terms` (field) | `Terms` (field) |
| `searchInputs.options` | property | `type.SearchInputs` | `options` | `options` | `Options` |  |  | `Options` (field) |
| `searchInputs.language` | property | `type.SearchInputs` |  |  |  | `language` | `language` (field) |  |
| `searchInputs.region` | property | `type.SearchInputs` |  |  |  | `region` | `region` (field) |  |
| `searchInputs.depth` | property | `type.SearchInputs` |  |  |  | `depth` | `depth` (field) |  |
| `searchInputs.fresh` | property | `type.SearchInputs` |  |  |  | `fresh` | `fresh` (field) |  |
| `searchInputs.notifyWebhooks` | property | `type.SearchInputs` |  |  |  | `notify_webhooks` | `notify_webhooks` (field) |  |
| `searchInputs.coordinates` | property | `type.SearchInputs` |  |  |  | `coordinates` | `coordinates` (field) |  |

#### Error fields

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `errorField.type` | error field | `error.*` | `type` | `type` | `ErrorType` | `type` | `error_type` (method) | `Type` |
| `errorField.statusCode` | error field | `error.*` | `statusCode` | `statusCode` | `StatusCode` | `status_code` | `status_code` (method) | `StatusCode` |
| `errorField.message` | error field | `error.*` | `getMessage` (method) | `message` | `Message`; inherited from Exception | `message` | `to_string` (method); through Display | `Error` (method) |
| `errorField.fieldErrors` | error field | `error.*` | `fieldErrors` | `fieldErrors` | `FieldErrors` | `field_errors` | `field_errors` (method) | `FieldErrors` |
| `errorField.requestId` | error field | `error.*` | `requestId` | `requestId` | `RequestId` | `request_id` | `request_id` (method) | `RequestID` |
| `errorField.rayId` | error field | `error.*` | `rayId` | `rayId` | `RayId` | `ray_id` | `ray_id` (method) | `RayID` |
| `errorField.requestIds` | error field | `error.*` | `requestIds` | `requestIds` | `RequestIds` | `request_ids` | `request_ids` (method) | `RequestIDs` |
| `errorField.rayIds` | error field | `error.*` | `rayIds` | `rayIds` | `RayIds` | `ray_ids` | `ray_ids` (method) | `RayIDs` |
| `errorField.attempts` | error field | `error.*` | `attempts` | `attempts` | `Attempts` | `attempts` | `attempts` (method) | `Attempts` |
| `errorField.retryAfter` | error field | `error.*` | `retryAfter` | `retryAfter` | `RetryAfter` | `retry_after` | `retry_after` (method) | `RetryAfter` |
| `errorField.rateLimit` | error field | `error.*` | `rateLimit` | `rateLimit` | `RateLimit` | `rate_limit` | `rate_limit` (method) | `RateLimit` |
| `errorField.credits` | error field | `error.*` | `credits` | `credits` | `Credits` | `credits` | `credits` (method) | `Credits` |
| `errorField.idempotencyKey` | error field | `error.*` | `idempotencyKey` | `idempotencyKey` | `IdempotencyKey` | `idempotency_key` | `idempotency_key` (method) | `IdempotencyKey` |
| `errorField.retryable` | error field | `error.*` | `retryable` | `retryable` | `Retryable` | `retryable` | `is_retryable` (method) | `Retryable` |
| `errorField.contentType` | error field | `error.*` | `contentType` | `contentType` | `ContentType` | `content_type` | `content_type` (method) | `ContentType` |
| `errorField.bodyExcerpt` | error field | `error.*` | `bodyExcerpt` | `bodyExcerpt` | `BodyExcerpt` | `body_excerpt` | `body_excerpt` (method) | `BodyExcerpt` |
| `errorField.searchId` | error field | `error.*` | `searchId` | `searchId` | `SearchId` | `search_id` | `search_id` (method) | `SearchID` |
| `errorField.page` | error field | `error.*` | `page` | `page` | `Page` | `page` | `page` (method) | `Page` |
| `errorField.searchInputs` | error field | `error.*` | `searchInputs` | `searchInputs` | `SearchInputs` | `search_inputs` | `search_inputs` (method) | `SearchInputs` |
| `errorField.firstSentAt` | error field | `error.*` | `firstSentAt` | `firstSentAt` | `FirstSentAt` | `first_sent_at` | `first_sent_at` (method) | `FirstSentAt` |
| `errorField.retryBefore` | error field | `error.*` | `retryBefore` | `retryBefore` | `RetryBefore` | `retry_before` | `retry_before` (method) | `RetryBefore` |
| `errorField.lastSearch` | error field | `error.*` | `lastSearch` | `lastSearch` | `LastSearch` | `last_search` | `last_search` (method) | `LastSearch` |
| `errorField.reason` | error field | `error.*` | `reason` | `reason` | `Reason` | `reason` | `reason` (method) | `Reason` |
| `errorField.allow` | error field | `error.*` | `allow` | `allow` | `Allow` | `allow` | `allow` (method) | `Allow` |
| `errorField.location` | error field | `error.*` | `location` | `location` | `Location` | `location` | `location` (method) | `Location` |
| `errorField.maxBodyBytes` | error field | `error.*` | `maxBodyBytes` | `maxBodyBytes` | `MaxBodyBytes` | `max_body_bytes` | `max_body_bytes` (method) | `MaxBodyBytes` |
| `errorField.argument` | error field | `error.*` | `argument` | `argument` | `Argument` | `argument` | `argument` (method) | `Argument` |
| `errorField.cause` | error field | `error.*` | `getPrevious` (method) | `cause` | `InnerException` | `__cause__` | `source` (method); std::error::Error::source | `Unwrap` (method); *SearchOutcomeUnknownError's Unwrap returns only context.Canceled or context.DeadlineExceeded, when the call ended by its context; its last response's error is its Cause field. *SearchWaitTimeoutError's Unwrap returns context.DeadlineExceeded, when the caller's context deadline ended the wait, and nil when WithWaitTimeout did. *APIError's Unwrap returns context.DeadlineExceeded when the caller's context deadline ended a 429 sleep, and nil otherwise |

#### Other members

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `member.PartialFailure.new` | static method | `type.PartialFailure` |  |  |  |  | `new` |  |
| `member.v1Client.create` | static method | `type.v1Client` | `create` |  |  |  |  |  |
| `member.APIError.is` | method | `error.ApiError` |  |  |  |  |  | `Is` |
| `member.APIError.unwrap` | method | `error.ApiError` |  |  |  |  |  | `Unwrap` |
| `member.SearchOutcomeUnknownError.cause` | field | `error.SearchOutcomeUnknownError` |  |  |  |  |  | `Cause` |
| `member.SearchWaitTimeoutError.unwrap` | method | `error.SearchWaitTimeoutError` |  |  |  |  |  | `Unwrap` |
| `member.Account.format` | method | `model.Account` |  |  |  |  |  | `Format` |
| `member.ClientBuilder.build` | method | `type.ClientBuilder` |  |  |  |  | `build` |  |
| `member.Transport.send` | method | `type.Transport` |  |  |  |  | `send` |  |
| `member.SearchPager.tryNext` | method | `type.SearchPager` |  |  |  |  | `try_next` |  |
| `member.searchRequest.key` | method | `type.PerformSearchRequest` |  |  |  |  | `key` also on `type.StartSearchRequest` |  |
| `member.asStr` | method | `enum.*` |  |  |  |  | `as_str` also on `type.IdempotencyKey` |  |
| `member.Error.kind` | method | `error.AlsoAskedError` |  |  |  |  | `kind` |  |
| `member.WebhookRequest.headers` | property | `type.WebhookRequest` |  | `headers` |  |  |  |  |
| `member.WebhookRequest.body` | property | `type.WebhookRequest` |  | `body` |  |  |  |  |

#### Per-language allow-list

| ID | Kind | Owner | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|---|
| `type.WaitOption` | type |  |  |  |  |  |  | `alsoasked.WaitOption` |
| `type.RequestOption` | type |  |  |  |  |  |  | `alsoasked.RequestOption` |
| `type.WebhookOption` | type |  |  |  |  |  |  | `alsoasked.WebhookOption` |
| `type.ClientOption` | type |  |  |  |  |  |  | `alsoasked.ClientOption` |
| `type.ClientOptions` | type |  |  | `ClientOptions` | `AlsoAsked.AlsoAskedClientOptions` |  |  |  |
| `type.ClientBuilder` | type |  |  |  |  |  | `alsoasked::ClientBuilder` |  |
| `type.IdempotencyKey` | type |  |  |  |  |  | `alsoasked::IdempotencyKey` |  |
| `type.SearchPager` | type |  |  |  |  |  | `alsoasked::SearchPager` |  |
| `type.Transport` | trait |  |  |  |  |  | `alsoasked::Transport` |  |
| `type.PartialFailure` | struct |  |  |  |  |  | `alsoasked::PartialFailure` |  |
| `helper.isAlsoAskedError` | free function |  |  | `isAlsoAskedError` |  |  |  |  |
| `type.v1Client` | class |  | `AlsoAsked\Api\Client` |  |  |  |  |  |
| `feature.futures-03` | feature |  |  |  |  |  | `futures-03` |  |
| `feature.rustls` | feature |  |  |  |  |  | `rustls` |  |
| `feature.webhooks` | feature |  |  |  |  |  | `webhooks` |  |

#### Signatures

| ID | Language | Signature |
|---|---|---|
| `ctor.new` | PHP | `new AlsoAskedClient(string $apiKey, ...named client options)` |
| `ctor.new` | TypeScript | `new AlsoAskedClient(apiKey: string, options?: ClientOptions)` |
| `ctor.new` | .NET | `new AlsoAskedClient(string apiKey, AlsoAskedClientOptions? options = null)` |
| `ctor.new` | Python | `AlsoAskedClient(api_key: str, *, **client options)` |
| `ctor.new` | Rust | `Client::new(api_key) -> Result<Client, Error>` |
| `ctor.new` | Go | `NewClient(apiKey string, opts ...ClientOption) (*Client, error)` |
| `ctor.fromEnv` | PHP | `AlsoAskedClient::fromEnv(...named client options)` |
| `ctor.fromEnv` | TypeScript | `AlsoAskedClient.fromEnv(options?: ClientOptions)` |
| `ctor.fromEnv` | .NET | `AlsoAskedClient.FromEnvironmentVariables(AlsoAskedClientOptions? options = null)` |
| `ctor.fromEnv` | Python | `AlsoAskedClient.from_env(*, **client options)` |
| `ctor.fromEnv` | Rust | `Client::from_env() -> Result<Client, Error>` |
| `ctor.fromEnv` | Go | `NewClientFromEnv(opts ...ClientOption) (*Client, error)` |
| `ctor.builder` | Rust | `Client::builder(api_key) -> ClientBuilder` |
| `op.listSearches` | Rust | `async fn list_searches(&self, page: Option<i64>, count: Option<i64>) -> Result<SearchPage, Error>` |
| `op.listSearches` | Go | `ListSearches(ctx context.Context, page, count int, opts ...RequestOption) (*SearchPage, error)` |
| `op.deleteSearch` | Go | `DeleteSearch(ctx context.Context, searchID string, opts ...RequestOption) (*ResponseMeta, error)` |
| `op.performSearch` | Go | `PerformSearch(ctx context.Context, terms []string, options *SearchOptions, opts ...WaitOption) (*Search, error)` |
| `helper.iterateSearches` | .NET | `IterateSearchesAsync(...) -> IAsyncEnumerable<SearchSummary>` |
| `helper.iterateSearches` | Rust | `iterate_searches(page: Option<i64>, count: Option<i64>) -> SearchPager` |
| `helper.iterateSearches` | Go | `IterateSearches(ctx context.Context, page, count int, opts ...RequestOption) iter.Seq2[*SearchSummary, error]` |
| `input.depth` | Go | `Depth *int` |
| `input.fresh` | Go | `Fresh *bool` |
| `input.notifyWebhooks` | Go | `NotifyWebhooks *bool` |
| `member.PartialFailure.new` | Rust | `fn new(status: u16, headers: http::HeaderMap, timed_out: bool, cause: Box<dyn std::error::Error + Send + Sync>) -> Self` |
| `helper.verifyWebhook` | PHP | `Webhooks::verify(string $rawBody, array $headers, string $signingKey): WebhookEvent` |
| `helper.verifyWebhook` | TypeScript | `verifyWebhook(rawBody: Uint8Array, headers, signingKey): Promise<WebhookEvent>` |
| `helper.verifyWebhook` | .NET | `Webhooks.Verify(ReadOnlySpan<byte> rawBody, IEnumerable<KeyValuePair<string, string>> headers, string signingKey), and a generic overload for multi-valued headers such as ASP.NET Core's` |
| `helper.verifyWebhook` | Python | `verify_webhook(raw_body: bytes, headers, signing_key) -> WebhookEvent` |
| `helper.verifyWebhook` | Rust | `verify_webhook(raw_body: &[u8], headers, signing_key) -> Result<WebhookEvent, Error>` |
| `helper.verifyWebhook` | Go | `VerifyWebhook(rawBody []byte, headers http.Header, signingKey string, opts ...WebhookOption) (*WebhookEvent, error)` |
| `helper.verifyWebhook.request` | TypeScript | `verifyWebhook(request: WebhookRequest, signingKey, { maxBodyBytes? }): Promise<WebhookEvent>` |
| `helper.verifyWebhook.request` | .NET | `Webhooks.VerifyAsync(Stream body, IEnumerable<KeyValuePair<string, string>> headers, string signingKey, long maxBodyBytes = 1073741824, CancellationToken cancellationToken = default), and a generic overload for multi-valued headers` |
| `helper.verifyWebhook.request` | Go | `VerifyWebhookRequest(r *http.Request, signingKey string, opts ...WebhookOption) (*WebhookEvent, error)` |
| `helper.signWebhookForTesting` | PHP | `WebhookSigner::sign($rawBody, $signingKey, $timestamp)` |
| `helper.signWebhookForTesting` | TypeScript | `signWebhookForTesting(rawBody: Uint8Array, signingKey: string, timestamp?: Date): Promise<Readonly<Record<string, string>>>` |
| `helper.signWebhookForTesting` | .NET | `WebhookSigner.SignWebhookForTesting(ReadOnlySpan<byte> rawBody, string signingKey, DateTimeOffset timestamp)` |
| `helper.signWebhookForTesting` | Go | `func SignWebhookForTesting(rawBody []byte, signingKey string, timestamp time.Time) http.Header` |
| `ctor.SearchOptions` | PHP | `new SearchOptions(language:, region:, depth:, fresh:, notifyWebhooks:, coordinates:, idempotencyKey:)` |
| `ctor.SearchOptions` | .NET | `new SearchOptions { ... } (parameterless; settable properties, C# 7.3 compatible)` |
| `ctor.ClientOptions` | .NET | `new AlsoAskedClientOptions { ... } (parameterless; settable properties, C# 7.3 compatible)` |
| `ctor.Coordinates` | PHP | `new Coordinates(float $latitude, float $longitude)` |
| `ctor.Coordinates` | .NET | `new Coordinates(double latitude, double longitude)` |
| `ctor.Coordinates` | Rust | `const fn new(latitude: f64, longitude: f64) -> Coordinates` |
| `helper.sampleWebhookBody` | PHP | `WebhookSigner::sampleBody(): string` |
| `helper.sampleWebhookBody` | TypeScript | `sampleWebhookBody(): Uint8Array` |
| `helper.sampleWebhookBody` | .NET | `public static ReadOnlyMemory<byte> SampleBody { get; }` |
| `helper.sampleWebhookBody` | Python | `SAMPLE_WEBHOOK_BODY: Final[bytes]` |
| `helper.sampleWebhookBody` | Rust | `pub const SAMPLE_WEBHOOK_BODY: &str` |
| `helper.sampleWebhookBody` | Go | `func SampleWebhookBody() []byte` |
| `type.WebhookSigner` | .NET | `public static class WebhookSigner` |
| `member.v1Client.create` | PHP | `Client::create(mixed ...$arguments): never` |
| `member.APIError.is` | Go | `func (e *APIError) Is(target error) bool` |
| `member.APIError.unwrap` | Go | `func (e *APIError) Unwrap() error` |
| `member.SearchOutcomeUnknownError.cause` | Go | `Cause error` |
| `member.SearchWaitTimeoutError.unwrap` | Go | `func (e *SearchWaitTimeoutError) Unwrap() error` |
| `member.Account.format` | Go | `func (a Account) Format(f fmt.State, verb rune)` |
| `member.ClientBuilder.build` | Rust | `build(self) -> Result<Client, Error>` |
| `member.Transport.send` | Rust | `fn send(&self, request: http::Request<Bytes>, timeout: Duration) -> Pin<Box<dyn Future<Output = Result<http::Response<Bytes>, Box<dyn std::error::Error + Send + Sync>>> + Send + '_>>` |
| `member.SearchPager.tryNext` | Rust | `async fn try_next(&mut self) -> Result<Option<SearchSummary>, Error>` |
| `member.searchRequest.key` | Rust | `fn key(&self) -> &IdempotencyKey` |
| `member.asStr` | Rust | `fn as_str(&self) -> &str` |
| `member.Error.kind` | Rust | `fn kind(&self) -> ErrorKind` |

#### Constructors and option carriers

| Form | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|
| constructor | constructor named arguments | new AlsoAskedClient(apiKey, options?) | new AlsoAskedClient(apiKey, options) | AlsoAskedClient(api_key, *, ...) | Client::new(api_key) and Client::builder(api_key) | alsoasked.NewClient(apiKey, opts ...ClientOption) |
| clientOptions | named arguments of the constructor and fromEnv() | ClientOptions object | AlsoAskedClientOptions (settable properties, copied at construction) | keyword-only arguments | ClientBuilder methods | functional ClientOption values (WithBaseURL...) |
| searchOptions | SearchOptions (final readonly, named arguments) | one options object: search inputs plus waitTimeout and signal | SearchOptions (settable properties, copied per call) | keyword-only arguments of perform_search() and start_search() | request builder methods, awaited through IntoFuture | *SearchOptions struct (nil for none) |
| callOptions | named arguments (waitTimeout:, deadline:, requestTimeout:, maxRetries:, maxRetryWait:) | fields of the options object (signal, waitTimeout, requestTimeout, maxRetries, maxRetryWait) | parameters (waitTimeout, cancellationToken, requestTimeout, maxRetries, maxRetryWait) | keyword-only arguments (wait_timeout, deadline, request_timeout, max_retries, max_retry_wait) | request builder methods (.wait_timeout(), .deadline()); Client methods (with_request_timeout, with_max_retries, with_max_retry_wait) | call options (WithCallRequestTimeout, WithCallMaxRetries, WithCallMaxRetryWait, WithWaitTimeout) usable on every method |
| errors | exceptions in AlsoAsked\Api\Exception, all extending AlsoAskedException | classes extending AlsoAskedError, each with a Symbol.for brand | exceptions extending AlsoAskedException | exceptions extending AlsoAskedError | alsoasked::Error with error.kind() -> ErrorKind | *APIError for responses, Err... sentinels for errors.Is, typed errors for errors.As; no catch-all |
| localeConstants | backed enum cases Language::ZhCN | Language.ZH_CN (const object) | Language.ZhCN | Language.ZH_CN (StrEnum-like constants) | Language::ZH_CN (associated constants on an open newtype) | alsoasked.LanguageZhCN |
| webhookHelpers | static Webhooks::verify() | verifyWebhook() and its web-request overload | static Webhooks.Verify() and Webhooks.VerifyAsync() | verify_webhook() | verify_webhook() | VerifyWebhook() and VerifyWebhookRequest() |
| testingHome | AlsoAsked\Api\Testing\WebhookSigner | alsoasked/testing | AlsoAsked.Testing | alsoasked.testing | alsoasked::testing | package alsoaskedtest |
| durations | seconds, int\|float | milliseconds, number | TimeSpan | seconds, float | std::time::Duration | time.Duration |

#### Also defined by

| ID | Language | Also defined by |
|---|---|---|
| `type.AlsoAskedClient` | Go | net/http.Client (qualified, no clash) |
| `model.Query` | PHP | Doctrine\ORM\Query |
| `model.Query` | Python | sqlalchemy.orm.Query |
| `model.Result` | Rust | std::result::Result |
| `model.RateLimit` | PHP | Symfony\Component\RateLimiter\RateLimit |
| `model.FieldError` | Python | django.core.exceptions.FieldError |
| `enum.Environment` | .NET | System.Environment (ambiguous with `using System;`, CS0104) |
| `enum.Environment` | Python | jinja2.Environment |
| `error.ConfigurationError` | .NET | System.Configuration.ConfigurationException (.NET Framework, System.Configuration.ConfigurationManager) |
| `error.InvalidArgumentError` | PHP | \InvalidArgumentException (SPL) |
| `error.AuthenticationError` | PHP | Illuminate\Auth\AuthenticationException (Laravel), Symfony\Component\Security\Core\Exception\AuthenticationException |
| `error.AuthenticationError` | .NET | System.Security.Authentication.AuthenticationException |
| `error.BadRequestError` | PHP | Symfony\Component\HttpFoundation\Exception\BadRequestException |
| `error.NotFoundError` | PHP | Symfony\Component\HttpKernel\Exception\NotFoundHttpException (different name) |
| `error.MethodNotAllowedError` | PHP | Symfony\Component\Routing\Exception\MethodNotAllowedException |
| `error.ValidationError` | PHP | Illuminate\Validation\ValidationException (Laravel), Symfony\Component\Validator\Exception\ValidationFailedException |
| `error.ValidationError` | Python | pydantic.ValidationError, django.core.exceptions.ValidationError, jsonschema.ValidationError |
| `error.ValidationError` | .NET | System.ComponentModel.DataAnnotations.ValidationException |
| `error.ServerError` | PHP | GuzzleHttp\Exception\ServerException |
| `error.ApiConnectionError` | Python | ConnectionError (builtin; different name) |
| `error.ApiTimeoutError` | Python | TimeoutError (builtin; different name) |

#### Notes on rows

| ID | Note |
|---|---|
| `type.AlsoAskedClient` | Go and Rust drop the package-name stutter. |
| `type.AsyncAlsoAskedClient` | Python only: asyncio client with the same members as AlsoAskedClient. |
| `ctor.fromEnv` | Reads ALSOASKED_API_KEY and, if set, ALSOASKED_BASE_URL. .NET's name is settled. |
| `prop.environment` | Read-only. PHP, Rust and Go expose it as a method. Inferred from a known key prefix even with a custom base URL; null (Python None, Go "") when no environment option was given and the key has no known prefix. |
| `method.close` | Python only; closes the httpx2 client the SDK created. Other SDKs own no connection and have no close; Rust closes on drop. |
| `option.baseUrl` | .NET BaseUrl is a System.Uri; Go WithBaseURL. |
| `option.httpClient` | The one injection form per stack: PHP PSR-18 client, TypeScript fetch, .NET HttpClient, Python httpx2 client, Rust Transport, Go *http.Client. |
| `option.fetch` | TypeScript alias of option.httpClient; both are accepted and passing both is a ConfigurationError. |
| `option.logger` | Optional logging hook for human-readable diagnostics; never includes the API key or the webhook signing key. Default: none. |
| `helper.resend` | Rust only: builds a performSearch request from SearchInputs with the given idempotency key. |
| `type.SearchOptions` | Named type where the language needs one (Go, .NET, PHP); TypeScript exports the options type. |
| `type.PerformSearchRequest` | Rust's request builder for performSearch, awaited through IntoFuture (no .send(), Appendix A). |
| `type.StartSearchRequest` | Rust's request builder for startSearch; it takes the same inputs. |
| `type.WaitForSearchRequest` | Rust's request builder for waitForSearch and performSearch's wait. |
| `call.requestTimeout` | Per-call override of the client's requestTimeout; applies only to this call, including its retries and polls. |
| `call.maxRetries` | Per-call override of the client's maxRetries; applies only to this call. |
| `call.maxRetryWait` | Per-call override of the client's maxRetryWait; applies only to this call. |
| `call.deadline` | Only where the language has no native deadline. |
| `type.RequestOption` | Exported with no options in v1. |
| `type.SearchPager` | Stream impl behind the futures-03 feature. |
| `member.PartialFailure.new` | Rust only: builds a PartialFailure transport error from a response's status, headers, whether the body read timed out, and its cause. |
| `type.PartialFailure` | Rust only: a Transport's error for a response whose headers arrived but whose body couldn't be read whole; construct it with new. |
| `helper.verifyWebhook` | Static method on Webhooks in PHP and .NET. |
| `helper.verifyWebhook.request` | The stream and request forms; PHP, Python and Rust have none. |
| `type.WebhookRequest` | The minimal structural type for a web request that verifyWebhook's request overload takes. |
| `helper.signWebhookForTesting` | Test-only home per language. Ships with one sample v1.1 body. |
| `type.v1Client` | create() throws with a pointer to UPGRADE.md. |
| `model.SearchSummary` | The history item; its doc comment says the API reference calls this schema Search. |
| `model.Result` | Rust names it SearchResult, the only exception (std::result::Result). |
| `helper.Search.isComplete` | Property in TypeScript, .NET and Python; method in PHP, Go and Rust. |
| `helper.Search.isDeleted` | Property in TypeScript, .NET and Python; method in PHP, Go and Rust. |
| `helper.SearchSummary.isDeleted` | Property in TypeScript, .NET and Python; method in PHP, Go and Rust. |
| `helper.Query.isSuccess` | Property in TypeScript, .NET and Python; method in PHP, Go and Rust. |
| `helper.Search.resultsDepthFirst` | Pre-order. |
| `helper.Query.resultsDepthFirst` | Pre-order. |
| `helper.Result.resultsDepthFirst` | Pre-order. |
| `valueObject.Language` | The type of a Language response property; members are valueObjectMember.*. |
| `valueObject.Region` | The type of a Region response property; members are valueObjectMember.*. |
| `valueObject.SearchStatus` | The type of a SearchStatus response property; members are valueObjectMember.*. |
| `valueObject.QueryStatus` | The type of a QueryStatus response property; members are valueObjectMember.*. |
| `valueObject.PlanType` | The type of a PlanType response property; members are valueObjectMember.*. |
| `valueObject.WebhookFormat` | The type of a WebhookFormat response property; members are valueObjectMember.*. |
| `valueObject.WebhookEventType` | The type of a WebhookEventType response property; members are valueObjectMember.*. |
| `valueObject.Environment` | The type of a Environment response property; members are valueObjectMember.*. |
| `const.Language.zh-CN` | The constant for `zh-CN`; every Language value follows the same case rule. |
| `const.Region.gb` | The constant for `gb`; every Region value follows the same case rule. |
| `const.SearchStatus.no_results` | The constant for `no_results`; every SearchStatus value follows the same case rule. |
| `const.QueryStatus.no_results` | The constant for `no_results`; every QueryStatus value follows the same case rule. |
| `const.PlanType.free` | The constant for `free`; every PlanType value follows the same case rule. |
| `const.WebhookFormat.v1.1` | The constant for `v1.1`; every WebhookFormat value follows the same case rule. |
| `const.WebhookEventType.search_created` | The constant for `search_created`; every WebhookEventType value follows the same case rule. |
| `const.Environment.live` | The constant for `live`; every Environment value follows the same case rule. |
| `const.WebhookVerificationReason.missing_header` | The constant for `missing_header`; every WebhookVerificationReason value follows the same case rule. |
| `valueObjectMember.value` | The raw wire string, always set. |
| `valueObjectMember.case` | The known enum case, or null for a value this SDK version doesn't know. |
| `valueObjectMember.is` | is(Case): true when the raw string equals the case's value. |
| `type.ErrorKind` | Rust has one error struct; kind() returns this enum, one variant per error class. |
| `errorField.searchId` | Errors raised while waiting on a known search. |
| `errorField.page` | RateLimitError from iterateSearches: the page to resume from (section 2.9). |
| `errorField.searchInputs` | SearchOutcomeUnknownError: the terms and options as sent, never headers. |
| `errorField.lastSearch` | SearchWaitTimeoutError: the last search seen. |
| `errorField.allow` | MethodNotAllowedError: the Allow header. |
| `arg.searchId` | The search ID argument; a non-empty run of ASCII letters and digits. |
| `arg.page` | The page to read (listSearches) or start from (iterateSearches); server default 1. |
| `arg.count` | Items per page; server default 10 for listSearches, 100 for iterateSearches unless set. |
| `arg.rawBody` | The raw request body bytes, exactly as received. |
| `arg.headers` | The request headers; lookup is case-insensitive and a list-valued header uses its first value. |
| `arg.signingKey` | The webhook signing key. |
| `arg.timestamp` | The signing time of signWebhookForTesting. |
| `ctor.SearchOptions` | How callers build the search options where the language has a named type. |
| `ctor.ClientOptions` | Object initialisers need a public parameterless constructor. |
| `ctor.Coordinates` | Callers build Coordinates for the coordinates input, so its constructor is public where the language has one. |
| `helper.sampleWebhookBody` | The one sample v1.1 body the test helper ships with, in the test-only home: exactly the bytes of webhooks/bodies/server-test/full-success-depth-3-v1.1.json (helpers/sample-webhook-body). |
| `type.WebhookSigner` | C# has no free functions, so the test signer is a static class in AlsoAsked.Testing. |
| `type.SearchInputs` | The type of SearchOutcomeUnknownError's searchInputs in every SDK: the terms and options as sent, for the safe resend. PHP, TypeScript, .NET and Go hold terms and a SearchOptions; Python and Rust hold terms and each input. |
| `searchInputs.terms` | The terms as sent, in order. |
| `searchInputs.options` | The search options the call passed; the idempotency key is never in it (it is the error's idempotencyKey). |
| `searchInputs.language` | Rust and Python have no SearchOptions type, so SearchInputs holds each input as sent. |
| `searchInputs.region` | Rust and Python have no SearchOptions type, so SearchInputs holds each input as sent. |
| `searchInputs.depth` | Rust and Python have no SearchOptions type, so SearchInputs holds each input as sent. |
| `searchInputs.fresh` | Rust and Python have no SearchOptions type, so SearchInputs holds each input as sent. |
| `searchInputs.notifyWebhooks` | Rust and Python have no SearchOptions type, so SearchInputs holds each input as sent. |
| `searchInputs.coordinates` | Rust and Python have no SearchOptions type, so SearchInputs holds each input as sent. |
| `member.v1Client.create` | Throws with a pointer to UPGRADE.md. |
| `member.APIError.is` | Lets errors.Is(err, alsoasked.ErrRateLimit) match an *APIError by its class. |
| `member.APIError.unwrap` | Go only: returns context.DeadlineExceeded when the caller's context deadline ended a 429 sleep, and nil otherwise. |
| `member.SearchOutcomeUnknownError.cause` | Go only: the last attempt's error, the cause the other SDKs chain. Unwrap doesn't return it, so errors.Is(err, alsoasked.ErrServer) and errors.As to *APIError never match an outcome-unknown error, and an idiomatic retry loop doesn't resend without the key. |
| `member.SearchWaitTimeoutError.unwrap` | Go only: returns context.DeadlineExceeded when the caller's context deadline ended the wait, and nil when WithWaitTimeout did, so errors.Is(err, context.DeadlineExceeded) holds for a context deadline, as call.deadline says. A cancel never makes a SearchWaitTimeoutError: the call ends with the context's own error (context.Canceled), or with *SearchOutcomeUnknownError after an ambiguous POST. |
| `member.Account.format` | Keeps email and name out of %v, %+v and %#v. |
| `member.ClientBuilder.build` | The builder's fallible finish. |
| `member.Transport.send` | The Transport trait's one method; it must not follow redirects. |
| `member.SearchPager.tryNext` | The documented way to advance the pager. |
| `member.searchRequest.key` | Reads the key the builder generated, before the call is awaited. |
| `member.asStr` | The raw wire value of an open-enum newtype or key. |
| `member.Error.kind` | Returns the ErrorKind, one variant per error class. |
| `member.WebhookRequest.headers` | The headers of the minimal structural web request: get(name) returning string \| null. |
| `member.WebhookRequest.body` | The body reader of the minimal structural web request: getReader() with read() and cancel(), or null. |
| `feature.rustls` | Default feature: reqwest over rustls (aws-lc-rs). |
| `feature.webhooks` | Default feature: verify_webhook and alsoasked::testing. |
<!-- END generated: names -->
## Configuration and secrets

- Live/sandbox is inferred from the prefix: `aa-live-` → `https://alsoaskedapi.com/v1.1`, `aa-sandbox-` → `https://sandbox.alsoaskedapi.com/v1.1`. `environment` is an assertion: a different given value gives `ConfigurationError`. Read-only `client.environment` is exposed; tests pass `environment: sandbox`.
- Construction refuses with `ConfigurationError` (message never containing the key): empty key; key with whitespace, control characters (Unicode Cc, DEL included) or non-printable-ASCII characters; or unknown prefix without `baseUrl`.
- A custom `baseUrl` disables base-URL inference and the prefix check only: `environment` still derives from a known prefix and a mismatch fails. `client.environment` is the option's value, else prefix-derived, else null (Python `None`, Go `""`).
- `fromEnv()` reads `ALSOASKED_API_KEY` and treats non-empty `ALSOASKED_BASE_URL` exactly as a `baseUrl` option (a trailing newline isn't trimmed). A passed `baseUrl` wins and `ALSOASKED_BASE_URL` isn't read. The key is never read implicitly.
- Neither key appears in any string, debug, JSON or serialised form, error message or log line; header displays redact `X-Api-Key`. SDKs mark keys sensitive where possible (PHP `#[\SensitiveParameter]`).
- A conformance case stringifies/serialises the client and every error (fault wire errors and cause chains too) on the SDK-built client and each supported injected client, asserting absence. Forms: PHP `serialize()`, `(string)`, `print_r`, `var_dump`, `var_export`, `json_encode`, trace arguments, `previous` chain, `__debugInfo`; Python `pickle`, `repr`, `traceback.format_exception`; .NET `ToString()`; Rust `{:?}`; Go `%+v`; TypeScript `util.inspect`, `JSON.stringify`.
- .NET checks `ToString()`: caller-supplied causes or `Message` aren't rewritten; checked SDK forms redact the key. Redaction applies only where server text becomes error text; response values/metadata return as received.
- Transport exceptions hold the request with `X-Api-Key`, so Python keeps the stack exception only as `__cause__`; PHP keeps no request-holding stack exception (`previous` is a request-free copy keeping class name/message).
- PHP exceptions implement `__serialize()` keeping message, code, file, line and every error field, dropping only `previous` and trace, and `__unserialize()` restoring them.
- Errors carry search inputs as sent, never headers: `SearchInputs` holds terms and options, never the idempotency key (the error's own `idempotencyKey`, generated keys included).
- The client is immutable and safe to share across threads/tasks.
- Only Python has `close()` (and context manager), closing its httpx2 client. After `close()` every call raises `ConfigurationError` before sending, saying the client is closed, also with injected transports; `newIdempotencyKey` stays usable. PHP/TypeScript/.NET/Go own no connection and have no close; Rust closes on drop. Python docs say to create the client in each worker after a fork.
- Closing during a call doesn't interrupt it (retries and polls complete). A lazy `iterateSearches` page is a new call, so the next page raises `ConfigurationError`. Python closes its transport after in-flight calls finish.
- `logger`: optional synchronous hook called with one human-readable string per request attempt, retry or response, never containing either key. Default none; hook exceptions aren't caught.
- User-Agent: `also-asked-<lang>/<version> (<runtime>/<version>)`, plus a space and `userAgentSuffix` if given, on every request, injected clients included. No other telemetry headers.
- Proxy and CA trust come from HTTP stack defaults; the only supported change is the injected client. The proxy wire case records whether the stack used `HTTPS_PROXY`, and the SDK's docs page states it.
- Account's string/debug/repr forms omit `email` and `name`.

## Requests

- Base URL = origin + version path. The SDK removes one trailing slash and appends `/account`, `/search` and `/search/{id}` by concatenation, never reference resolution.
- `https` required; plain `http` only to a loopback host, with no opt-out. Loopback is judged on the host as written: `localhost`, four-part dotted-decimal `127.x.y.z`, or `[::1]`; `0.0.0.0`, `127.1`, `[::ffff:127.0.0.1]` and other forms aren't.
- After removing one trailing slash, construction refuses a base URL with `ConfigurationError` (message never containing the key or userinfo) when:
  - its path is empty: `ConfigurationError.emptyBasePath` says to include `/v1.1`;
  - its last path segment is exactly `v1`: `ConfigurationError.v1BasePath` says to use `/v1.1` (only the last segment counts, so `/v1/alsoasked/v1.1` works);
  - its path has an empty segment (`//`), a `.`/`..` segment, or a percent-encoded dot segment (`%2e`, `%2E`, mixed forms);
  - it contains a backslash, or a control character or whitespace anywhere (never trimmed, from the option or `ALSOASKED_BASE_URL`);
  - it has userinfo, a query or a fragment;
  - its host is empty or isn't ASCII (punycode `xn--` is ASCII);
  - its port is outside 1–65535 or empty (`https://host:/v1.1`), which is refused, not defaulted. On .NET an empty host and out-of-range port can't be built with `System.Uri`; .NET runs empty-port cases and reads the port from `Uri.OriginalString`.
- Redirects are never followed. A 3xx is `UnexpectedResponseError` naming `Location`, or saying none was present with no `location` field. A 3xx with a cut-off/failed-decompression body is the same error (not `ApiConnectionError`) and isn't retried; on `POST /search` after an ambiguous attempt it is `SearchOutcomeUnknownError` caused by that error.
- Every request sends `Accept: application/json` and the User-Agent. `POST /search` also sends `Content-Type: application/json` set by the SDK (`charset=utf-8` fine); bodies are UTF-8 JSON, never compressed. No request sends `Content-Encoding` or `X-Request-Id`.
- Unset optionals are omitted, never null. `false`/`0` are sent when set (Go's `page`/`count`: 0 omits). Integer fields (`depth`, `page`, `count`) are JSON integer tokens, never `2.0`. Golden bodies compare parsed JSON.
- Local validation covers only what would build a malformed request: API key; `userAgentSuffix` (printable ASCII U+0020–U+007E; others are `ConfigurationError` at construction); `terms`; `coordinates` as finite numbers (NaN/±Infinity raise `InvalidArgumentError` naming `coordinates`); idempotency key format; search ID. Everything else goes to the server, whose 422 surfaces as `fieldErrors`; invalid values raise `InvalidArgumentError` naming the parameter and send nothing.
- `requestTimeout` zero/below is `ConfigurationError` at construction. Negative `maxRetries`/`maxRetryWait`/`waitTimeout`, and NaN/infinite durations where languages take plain numbers (PHP/TypeScript/Python), are refused before sending: client options with `ConfigurationError`, call options (`waitTimeout`, `deadline`) with `InvalidArgumentError` naming the argument. An SDK exposing `startSearchConflictBudget`/`webhookTolerance` refuses negatives likewise. Zero stays valid where it is today (`maxRetries` 0 disables retries; `maxRetryWait`/`waitTimeout` 0 valid); Rust's `u32`/`Duration` can't be negative.
- `terms` is a non-empty ordered string sequence; a bare string is one term. Python rejects `set`/`frozenset`; .NET takes `IReadOnlyList<string>`. The SDK never trims/de-duplicates/rewrites. Identical repeats are 422 `validation` on `terms` ("terms: all array items must be unique."), surfaced as `ValidationError`; the server then trims and merges equal terms, so fewer queries than terms can result.
- A search ID is a non-empty ASCII alphanumeric run, checked before URL building and still percent-encoded. No length check; an empty ID never silently calls list-searches.
- Language/region accept a known constant or raw code; the server's 422 is the validator. Codes are case-sensitive (`zh-CN`, `gb`; Hebrew `iw`). `depth` is a plain integer.

### Injected clients

- TypeScript accepts `fetch` as an alias of `httpClient`; passing both is `ConfigurationError`.
- Injected clients supply only transport (TLS, proxy, connection pool). The SDK sets absolute URL and headers on every request, plus timeouts and no-redirect per request where the stack allows.

| Stack | Rule |
|---|---|
| PHP | Any PSR-18 client. For `GuzzleHttp\ClientInterface` the SDK calls `send()` with `allow_redirects => false`, `http_errors => false` and its timeout options. For Symfony `HttpClientInterface` it uses `withOptions()` with `max_redirects: 0` and `timeout` (an inactivity limit). The SDK-built Guzzle client names its handler: curl when ext-curl is loaded, with `connect_timeout` and curl's low-speed options as the body inactivity limit, otherwise the stream handler. An injected Guzzle client gets only options every handler accepts. Any other PSR-18 client owns its timeouts and redirects, and the README warns that a redirect-following client sends `X-Api-Key` to the new host. Factories come from probing `GuzzleHttp\Psr7\HttpFactory` and `Nyholm\Psr7\Factory\Psr17Factory`; with neither, construction raises `ConfigurationError` with the `composer require` line. A Symfony client wrapped as `Psr18Client` gets the probed factory. |
| TypeScript | Any `fetch`-compatible function. The SDK passes `redirect: 'manual'` and its own `AbortSignal` per request. |
| .NET | An injected `HttpClient` keeps its redirect setting, and its `Timeout` caps each attempt. The README's IHttpClientFactory snippet sets `AllowAutoRedirect = false` and `Timeout = Timeout.InfiniteTimeSpan`. A `TaskCanceledException` with an inner `TimeoutException` maps to `ApiTimeoutError`. |
| Python | An httpx2 client; the SDK sets timeouts and `follow_redirects=False` per request. The sync client the SDK creates holds `requestTimeout`, `waitTimeout` and `deadline` in total; an injected sync client limits each socket read, so its time to headers, and the time it takes to read a body, can run past all three. The async client holds them in total with `asyncio.timeout`. |
| Rust | A `Transport` implementation, which must not follow redirects (the trait's doc says so). `examples/custom_transport.rs` builds its `reqwest::Client` with `redirect(Policy::none())`. |
| Go | A shallow copy of the injected `*http.Client` with its own `CheckRedirect` (returning `http.ErrUseLastResponse`) and `Timeout = 0`, sharing its Transport and Jar. |

### PHP timeout options per client

Measured on 2026-12-06; see [DECISIONS.md](DECISIONS.md#php-timeout-options-per-client).

| Client and handler | Connect | Header phase | Body inactivity | Total |
|---|---|---|---|---|
| Guzzle 7 and 8, curl | `connect_timeout` | curl low-speed (`CURLOPT_LOW_SPEED_LIMIT` 1 byte/s over `CURLOPT_LOW_SPEED_TIME`); Guzzle 8 also a `progress` callback that throws | the same low-speed option (`read_timeout` is ignored on curl) | `timeout` |
| Guzzle 7, stream | `timeout` (`connect_timeout` is ignored) | `timeout`, an inactivity limit | `read_timeout` | none |
| Guzzle 8, stream | `read_timeout` (`connect_timeout` is ignored) | `read_timeout` (default 60 s) | `read_timeout` | `timeout` |
| Symfony curl and native | `timeout` | `timeout` (inactivity) | `timeout` | `max_duration` |

- No PHP client bounds time to response headers on its own, so PHP documents `requestTimeout` as an inactivity limit until headers arrive. Where one option covers both phases (Guzzle curl low-speed, Guzzle 8 stream `read_timeout`, Symfony `timeout`), the SDK sets it to the larger of `requestTimeout` and body inactivity limit. Guzzle `timeout` and Symfony `max_duration` are totals carrying only remaining `deadline`/`waitTimeout`, never `requestTimeout` (Guzzle 7 stream `timeout` is idle).
- curl's low-speed check averages over its window, firing up to a few seconds late after a fast start; a curl runner allows for that in the slow-body wire case.
- An injected Guzzle client gets `connect_timeout`, `read_timeout`, `timeout` (remaining deadline only), plus a throwing `progress` callback for headers on Guzzle 8; injected Guzzle 7 on curl/stream has no header-phase bound except the deadline (docs state this), and a Guzzle 7 runner reports `wire/injected-client-timeouts#request-timeout` not-applicable under `requires`. Symfony native reports a header timeout as `TransportException` and Guzzle 7 stream as `ConnectException`, so the SDK maps timeouts by elapsed time, not exception class.

### Redirected requests in .NET

Settled at the stub step; see [DECISIONS.md](DECISIONS.md#redirected-requests-in-net).

- Both .NET handlers rewrite the request URI on redirect: `SocketsHttpHandler`'s `RedirectHandler` sets the new URI (redirected POST becomes GET); .NET Framework `HttpClientHandler` copies `HttpWebResponse.ResponseUri` into `RequestMessage.RequestUri` (also changing on response `Content-Location`).
- After each response the SDK compares `response.RequestMessage.RequestUri` with the URI sent and raises `UnexpectedResponseError` naming both hosts when different (`UnexpectedResponseError.injectedRedirect` with `{sentHost}`/`{finalHost}`; no other SDK uses it, no scenario asserts it). It detects only an injected client's redirect, after `X-Api-Key` has gone to the other host; the README says to set `AllowAutoRedirect = false`. The mock fails sessions receiving requests on the other host; an injected default client following a redirect to an unresolvable name ends in `ApiConnectionError`.

## Responses

- Encoding: PHP sends `Accept-Encoding: gzip` with ext-zlib and decodes only when the response says gzip and the body starts `1f 8b`. .NET sends gzip encoding and wraps GZipStream when the response still says gzip. Go sets and decodes gzip itself (overriding `DisableCompression`, injected transports included). Rust sets and decodes gzip itself as a multi-member stream (no reqwest gzip feature). TypeScript never sets it (the stack negotiates). Python never sets it either, but httpx2 builds it from importable decoders (`zstd` on Python 3.14+ or backports.zstd) and the SDK decodes what is asked for. Runners gate encoding cases on what the runtime asks for, not SDK decoding.
- A response still carrying `Content-Encoding` (e.g. a `br` 200) is `UnexpectedResponseError`, never retried, message naming the encoding; same for any 2xx the SDK can't decode. Empty bodies stay empty regardless of encoding (204 and other empty successes aren't decompressed or failed).
- Concatenated gzip members decode as one stream; bytes after a complete member not starting another are ignored; a second `1f 8b` member that is truncated or corrupt is a read failure. TypeScript skips the no-trailer case (lenient `fetch` flush) but still treats a compressed 2xx stopping inside JSON as cut off.
- Unknown fields are ignored at every level (strict only in fixture tests); null lists become empty. A 2xx fails only on missing/null `id`; "Decoding" gives missing-field values.
- A wrong-typed scalar, fractional integer or out-of-range number decodes like missing; integrality/range use exact JSON tokens, not double rounding (`2147483647.0000000001` isn't int32; `9223372036854775808.0` is out of int64). Integer fields accept integral mathematical values (`52`, `52.0`, `1.1e2`); coordinates accept any finite double. A null/wrong-typed list item gets its item default. Missing/null/non-string `id` fails with `UnexpectedResponseError`.
- A 2xx starting with a UTF-8 BOM isn't JSON: `UnexpectedResponseError`, even if the stack would strip it.
- Timestamps decode only from RFC 3339 with `Z` or a numeric offset (case-insensitive `T`/`Z`), converted to UTC; fractions truncate, never round. Zone-less, date-only, other formats, nonexistent times, UTC outside `0001-01-01T00:00:00Z`..`9999-12-30T22:00:00Z`, or non-strings decode as missing (epoch, or null if nullable).
- Status and results are independent (an `error` query may carry results; a `success` query may have null results). `coordinates` is set only when both wire coordinates are non-null. A deleted search decodes with `isDeleted` true and empty queries.
- `isComplete` is true for `success`, `no_results`, `error`; for unknown/null status, iff wire `queries` was non-null (the wait stop rule). Known unfinished statuses never complete even with queries, and wait keeps polling.
- `Account.credits` comes from the body only, never `X-AlsoAsked-Credits` (which is `meta.credits`).
- Open enums keep their raw string with constants/helpers. PHP response enum properties are `final readonly` value objects with `->value`, nullable known case and `is()`; nullable wire values give nullable objects. PHP inputs take `Language|string` and `Region|string`.
- Locale constants come from `spec/locales.json`, named by `caseRules` with English names in doc comments; `cu`/`kp` have none. Generated constants are committed with the ecosystem marker and CI drift-checked. `tools/spec.py` writes `locales.json` from spec codes and `spec/locale-names.json`, failing if the spec lists `cu`/`kp` again.
- `meta` sits on returned Account, SearchPage and Search, excluded from equality/serialisation, absent from webhook objects. `performSearch`/`waitForSearch` use the last response's, with `idempotencyKey`/`replayed` from the POST. With no POST, `idempotencyKey` is absent and `replayed` false. `replayed` is true only when `Idempotent-Replayed` (trimmed spaces/tabs) equals `true` ASCII case-insensitively; else false.
- Iterator items have no `meta`; `deleteSearch` returns the DELETE's `ResponseMeta`. `requestId`, `rayId`, `credits`, `rateLimit`, `retryAfter` are optional on `meta` and errors, never zero-filled; every error scenario states presence.
- Repeated headers count as missing; comma-joined repeats (Fetch) make `Retry-After`, `X-RateLimit-*`, `X-AlsoAsked-Credits` fail grammar, and `X-Request-Id`/`CF-Ray` containing a comma count as missing.
- No SDK sends `results_format`: `getSearch`, `waitForSearch` and polls rely on server default `tree`, decoding children from `results`.
- `Search.queries` is always a list; match by `query.term`, not index. `query.status`/`Query.isSuccess` are the only empty-results signals, and a `success` query may still be empty.

### Decoding (generated)

`Missing decodes to` gives the absent-key decode: nullable fields decode to null, non-nullable ones to the type default (`""`, `false`, `0`, empty list, epoch), except `id`, whose absence/null/non-string fails decoding with `UnexpectedResponseError`. Null where disallowed and unusable timestamps decode the same way; wrong-typed/out-of-range numbers and list items decode like missing fields (item default), with integrality/range from the exact JSON token. Webhook v1 envelope `eventId`/`type`/`environment` are null; null/absent lists decode empty.

<!-- BEGIN generated: decoding -->
| Model | Field | Wire | Type | Null on the wire | Always present | Missing decodes to | Note |
|---|---|---|---|---|---|---|---|
| `Search` | `id` | `id` | string | no | yes | `UnexpectedResponseError` |  |
| `Search` | `language` | `language` | Language (open enum) | yes | yes | `null` |  |
| `Search` | `region` | `region` | Region (open enum) | yes | yes | `null` |  |
| `Search` | `coordinates` | `latitude` + `longitude` | Coordinates | yes | yes | `null` | recorded exception: set only when both are non-null |
| `Search` | `status` | `status` | SearchStatus (open enum) | yes | yes | `null` |  |
| `Search` | `deleted` | `deleted` | boolean | no | yes | `false` |  |
| `Search` | `depth` | `depth` | integer (int32) | yes | yes | `null` |  |
| `Search` | `cached` | `cached` | boolean | yes | yes | `null` |  |
| `Search` | `createdAt` | `created_at` | datetime | no | yes | 1970-01-01T00:00:00Z |  |
| `Search` | `updatedAt` | `updated_at` | datetime | no | yes | 1970-01-01T00:00:00Z |  |
| `Search` | `cachedAt` | `cached_at` | datetime | yes | yes | `null` |  |
| `Search` | `queries` | `queries` | list of Query | yes | yes | `[]` |  |
| `SearchSummary` | `id` | `id` | string | no | yes | `UnexpectedResponseError` |  |
| `SearchSummary` | `language` | `language` | Language (open enum) | yes | yes | `null` |  |
| `SearchSummary` | `region` | `region` | Region (open enum) | yes | yes | `null` |  |
| `SearchSummary` | `coordinates` | `latitude` + `longitude` | Coordinates | yes | yes | `null` | recorded exception: set only when both are non-null |
| `SearchSummary` | `status` | `status` | SearchStatus (open enum) | yes | yes | `null` |  |
| `SearchSummary` | `deleted` | `deleted` | boolean | no | yes | `false` |  |
| `SearchSummary` | `depth` | `depth` | integer (int32) | yes | yes | `null` |  |
| `SearchSummary` | `cached` | `cached` | boolean | yes | yes | `null` |  |
| `SearchSummary` | `createdAt` | `created_at` | datetime | no | yes | 1970-01-01T00:00:00Z |  |
| `SearchSummary` | `updatedAt` | `updated_at` | datetime | no | yes | 1970-01-01T00:00:00Z |  |
| `SearchSummary` | `cachedAt` | `cached_at` | datetime | yes | yes | `null` |  |
| `SearchSummary` | `terms` | `terms` | list of string | yes | yes | `[]` |  |
| `SearchPage` | `results` | `results` | list of SearchSummary | no | yes | `[]` |  |
| `SearchPage` | `total` | `total` | integer (int64) | no | yes | `0` |  |
| `SearchPage` | `page` | `page` | integer (int64) | no | yes | `0` |  |
| `Query` | `term` | `term` | string | no | yes | `""` |  |
| `Query` | `status` | `status` | QueryStatus (open enum) | no | yes | `""` |  |
| `Query` | `languageFallback` | `language_fallback` | boolean | yes | yes | `null` |  |
| `Query` | `regionFallback` | `region_fallback` | boolean | yes | yes | `null` |  |
| `Query` | `results` | `results` | list of Result | yes | yes | `[]` |  |
| `Result` | `question` | `question` | string | no | yes | `""` |  |
| `Result` | `position` | `position` | list of integer (int32) | no | yes | `[]` |  |
| `Result` | `answerExcerpt` | `answer_excerpt` | string | yes | yes | `null` |  |
| `Result` | `answerHref` | `answer_href` | string | yes | yes | `null` |  |
| `Result` | `answerPageTitle` | `answer_page_title` | string | yes | yes | `null` |  |
| `Result` | `aiOverview` | `ai_overview` | boolean | no | yes | `false` |  |
| `Result` | `aiOverviewHrefs` | `ai_overview_hrefs` | list of string | yes | yes | `[]` |  |
| `Result` | `aiOverviewPageTitles` | `ai_overview_page_titles` | list of string | yes | yes | `[]` |  |
| `Result` | `results` | `results` | list of Result | no | no | `[]` |  |
| `Account` | `id` | `id` | string | no | yes | `UnexpectedResponseError` |  |
| `Account` | `name` | `name` | string | no | yes | `""` |  |
| `Account` | `email` | `email` | string | no | yes | `""` |  |
| `Account` | `planType` | `plan_type` | PlanType (open enum) | no | yes | `""` |  |
| `Account` | `credits` | `credits` | integer (int64) | no | yes | `0` |  |
| `Account` | `planCredits` | `web_credits` | integer (int64) | no | yes | `0` | recorded exception |
| `Account` | `payAsYouGoCredits` | `api_credits` | integer (int64) | no | yes | `0` | recorded exception |
| `Account` | `creditsResetAt` | `credits_reset_at` | datetime | no | yes | 1970-01-01T00:00:00Z |  |
| `Account` | `registeredAt` | `registered_at` | datetime | no | yes | 1970-01-01T00:00:00Z |  |
| `FieldError` | `field` | `field` | string | yes | yes | `null` |  |
| `FieldError` | `message` | `message` | string | no | yes | `""` |  |
| `WebhookEvent` | `eventId` | `event_id` | string | no | yes | `null` | null for a v1 body |
| `WebhookEvent` | `format` |  | WebhookFormat (open enum) | no | yes | derived | derived: v1.1 when event_id is present, else v1 |
| `WebhookEvent` | `type` | `event_type` | WebhookEventType (open enum) | no | yes | `null` | recorded exception: event_type becomes type; null for a v1 body |
| `WebhookEvent` | `environment` | `environment` | Environment (open enum) | no | yes | `null` | null for a v1 body |
| `WebhookEvent` | `search` | `*` | Search | no | yes | the remaining fields, decoded as Search | recorded exception: the remaining fields become search |
<!-- END generated: decoding -->
## Errors

- The class comes from the body's `status` when the body is a JSON object with a string `status`. No type or an unknown type gives generic `ApiError` with the HTTP status; an unknown type stays in `type` as the raw string. Bodies parse leniently as any JSON value (Cloudflare sends RFC 9457 JSON with integer `status`).
- 429 decides the class regardless of body (none, unknown, or another known type): every 429 is `RateLimitError`, retried as a 429, keeping the raw `type` when present.
- Hierarchy: everything extends `AlsoAskedError` except in Go and Rust; response classes extend `ApiError`. `SearchOutcomeUnknownError` isn't a subclass of connection, timeout or server errors, and `WebhookMalformedBodyError`/`WebhookBodyTooLargeError` don't subclass `WebhookVerificationError`. Suffix `Error` (`Exception` in PHP/.NET; PHP's in `AlsoAsked\Api\Exception`). Rust uses `ErrorKind`.
- `retryable` means resending this exact call is safe. It's false on `SearchOutcomeUnknownError` (a new `performSearch` generates a new key and can charge again); its message, doc comment and README show the safe resend with `error.idempotencyKey`, same terms in order, within 24 h.
- `retryable` is false on every error `performSearch` raises after the search ID is known (a poll failed after the POST 2xx). Class, parent, `type`, `statusCode` stay the failed poll's, and the error carries `searchId`; its message adds `suffix.searchKnown` ("Message templates") before the request-ID sentence.
- `waitForSearch` and other calls keep the class's `retryable`: calling `waitForSearch(id)` again is safe. `SearchWaitTimeoutError`/`SearchDeletedError` are false and keep their messages; `NotFoundError` (typed `not_found`) is false without `suffix.searchKnown`.
- `ServerError` (typed `internal_server`) means no charged search, or incomplete terms became `error` and were refunded; its doc comment says so. An untyped 500 is ambiguous on POST /search.
- A non-2xx response with a cut-off or failed-decompression body keeps status/headers/metadata with no type: classified and retried like an untyped response of that status (`ApiError`, or `RateLimitError` for 429), never `ApiConnectionError` (for 2xx bodies). A 3xx with such a body stays the redirect error and isn't retried.
- An untyped 404/405 didn't come from the app (unknown paths/methods return `unknown_endpoint`/`method_not_allowed`); its message says to check base URL and method. An untyped 403 says the request was blocked before the API.
- Every response's `X-Request-Id` is `meta.requestId`. Errors carry `attempts` and flat `requestIds`/`rayIds` from the failing request's attempts (after the last successful response); `requestId` is the last of `requestIds`, and `rayId`, `credits`, `rateLimit`, `retryAfter` come from the last response among them, never an earlier success. An error raised between requests (a bound in a poll gap, or `SearchDeletedError` on a 200) belongs to the request that got the last response.
- `CF-Ray` becomes `rayId` from header or Cloudflare JSON `ray_id`. A usable header wins; else body `ray_id` counts only for status 300+ as a non-empty string without a comma. Repeated/empty/comma-joined headers, unusable body `ray_id` (number, boolean, null, array), and a 2xx body's `ray_id` count absent. The SDK never sends `X-Request-Id`.
- Every message of an error from a call that sent a request, or was cut before it could, ends with the request-ID sentence ("Message rules" and `suffix.*` templates): `Request IDs: a, b.` listing the failing request's attempt IDs in order.
- With no request IDs: `No request ID; Ray ID x, last response at 2026-12-01T12:00:01Z, GET /account.` (or the last attempt's send time if no response); with no request sent (`attempts` 0: deadline/context already passed), `No request was sent, GET /account.` with the method and path it would have sent first.
- The string form is the message. An error `performSearch` raises after the search ID is known has `suffix.searchKnown` just before the sentence. Expansion derives it into message parts ("Scenario sources"). Times are RFC 3339 UTC to the second.
- A typed response's message is the body's `message`, with its class template where one exists; an unknown type with a string `message` gives that message. An untyped response uses the first matching shape in "Messages for untyped responses"; a typed 429 without usable `Retry-After` says to wait before retrying.
- An `InvalidArgumentError` message names the argument in SDK spelling, matching `argument`. A serialised error keeps fields and drops the transport cause.
- Message templates fill `{concept}` from each SDK's names column and `{call.performSearchWithKey}`/`{call.waitForSearch}` from "Call forms", so a filled template is a valid call. `startSearch`'s `SearchOutcomeUnknownError` also points to `performSearch` with the key, which replays and waits.
- `tools/messages.py` renders each scenario error's message from these tables with Python names and fails on a `messageContains` part missing or `messageNotContains` part present.

### Error table (generated)

<!-- BEGIN generated: errors -->
#### Classes

| Class | Parent | Chosen when | `retryable` | Fields |
|---|---|---|---|---|
| `AlsoAskedError` |  | Base of every SDK error, except in Go and Rust | see the subclass | message, retryable, requestId, rayId, credits, rateLimit, retryAfter, searchId |
| `ConfigurationError` | `AlsoAskedError` | Bad key, unknown prefix, environment mismatch, blank webhook signing key, an option the stack can't honour | `false` | message, retryable |
| `InvalidArgumentError` | `AlsoAskedError` | A call argument fails a local check; nothing sent | `false` | message, retryable, argument |
| `ApiError` | `AlsoAskedError` | Any other response: no type, unknown type, nginx, ALB or Cloudflare bodies, untyped 404 or 405, an untyped 409, 413; also a non-2xx body that is cut off or fails to decompress, which keeps its status and has no type | true for 5xx except 525 and 526, else false | type, statusCode, message, requestIds, rayIds, attempts, idempotencyKey, retryable, contentType, bodyExcerpt |
| `AuthenticationError` | `ApiError` | `missing_api_key`, `api_access_disabled` (401), `invalid_api_key` (403) | `false` | as its parent |
| `InsufficientPlanError` | `ApiError` | `insufficient_plan` (402) | `false` | as its parent |
| `InsufficientCreditsError` | `ApiError` | `insufficient_credits` (402) | `false` | as its parent |
| `BadRequestError` | `ApiError` | `invalid_body` (400) | `false` | as its parent |
| `NotFoundError` | `ApiError` | `not_found` (404): the search isn't in the search history | `false` | as its parent |
| `UnknownEndpointError` | `ApiError` | `unknown_endpoint` (404): no endpoint at the path, for example a base URL without `/v1.1` | `false` | as its parent |
| `MethodNotAllowedError` | `ApiError` | `method_not_allowed` (405), with the `Allow` header | `false` | allow |
| `ValidationError` | `ApiError` | `validation` (422), with `fieldErrors` holding wire field names | `false` | fieldErrors |
| `IdempotencyKeyMismatchError` | `ApiError` | `idempotency_key_mismatch` (422; has no `errors` field) | `false` | as its parent |
| `RateLimitError` | `ApiError` | Any 429, whatever its body's type (`rate_limit_exceeded`, none, an unknown one or another known one) | `true` | page |
| `ServerError` | `ApiError` | `internal_server` (500) | `true` | as its parent |
| `UnexpectedResponseError` | `AlsoAskedError` | A 3xx (on POST /search after an ambiguous attempt it is a SearchOutcomeUnknownError, with the 3xx as its cause), or a complete 2xx body that isn't JSON or doesn't decode; on POST /search after an ambiguous attempt too, carrying the key | `false` | statusCode, message, requestIds, rayIds, attempts, idempotencyKey, retryable, contentType, bodyExcerpt, location |
| `ApiConnectionError` | `AlsoAskedError` | No response (connect, reset, TLS) after retries, or a 2xx body cut off or failing to decompress mid-transfer | `true` | message, requestIds, rayIds, attempts, idempotencyKey, retryable, cause |
| `ApiTimeoutError` | `ApiConnectionError` | `requestTimeout`, the body inactivity limit or the deadline expired with no response | `true` | as its parent |
| `SearchOutcomeUnknownError` | `AlsoAskedError` | POST /search ended without a 2xx after an ambiguous attempt, including when its 409 budget ran out or the last response was a 3xx | `false` | message, idempotencyKey, searchInputs, firstSentAt, retryBefore, attempts, requestIds, rayIds, retryable, cause |
| `SearchWaitTimeoutError` | `AlsoAskedError` | `waitTimeout` or the deadline passed while the search was still running | `false` | message, lastSearch, idempotencyKey, retryable |
| `SearchDeletedError` | `AlsoAskedError` | performSearch or waitForSearch saw `deleted: true`: on a poll, or on the POST's own replayed 200 | `false` | message, idempotencyKey, retryable |
| `WebhookVerificationError` | `AlsoAskedError` | Plan section 2.11, with a `reason` | `false` | message, reason, retryable |
| `WebhookMalformedBodyError` | `AlsoAskedError` | Authentic body that is empty, not a JSON object, or undecodable | `false` | message, retryable |
| `WebhookBodyTooLargeError` | `AlsoAskedError` | A webhook stream or request overload read more than its body cap | `false` | message, maxBodyBytes, retryable |

The `retryable` column is the class's own. An error `performSearch` raises once the search ID is known (a poll failed after the POST's 2xx) has `retryable` false whatever its class, because calling `performSearch` again would create and charge a second search; the errors of `waitForSearch` and of every other call keep the class's own.

#### Error types

| Body `status` | Class |
|---|---|
| `missing_api_key` | `AuthenticationError` |
| `api_access_disabled` | `AuthenticationError` |
| `invalid_api_key` | `AuthenticationError` |
| `insufficient_plan` | `InsufficientPlanError` |
| `insufficient_credits` | `InsufficientCreditsError` |
| `invalid_body` | `BadRequestError` |
| `not_found` | `NotFoundError` |
| `unknown_endpoint` | `UnknownEndpointError` |
| `method_not_allowed` | `MethodNotAllowedError` |
| `validation` | `ValidationError` |
| `idempotency_key_mismatch` | `IdempotencyKeyMismatchError` |
| `rate_limit_exceeded` | `RateLimitError` |
| `internal_server` | `ServerError` |
| any 429, whatever its type | `RateLimitError` |
| `idempotency_key_in_progress` | (not returned) A 409 is retried under its own rule ("Retries, timeouts and deadlines") and never returned; when the retries end, POST /search raises SearchOutcomeUnknownError. |

#### Fields

| Field | Type | On | Meaning |
|---|---|---|---|
| `type` | string or null | ApiError | The body's `status` when it is a string, an unknown type kept as the raw string |
| `statusCode` | integer | ApiError, UnexpectedResponseError | HTTP status of the last response |
| `message` | string | every error | Message per the templates and untyped shapes below; never contains the API key or the signing key |
| `fieldErrors` | list of FieldError | ValidationError | The body's `errors`, wire field names unchanged; empty when absent |
| `requestId` | string, optional | every error; absent when no response had one | The last value in `requestIds` |
| `rayId` | string, optional | every error; absent when no response had one | The last response's `CF-Ray` header, or its Cloudflare JSON `ray_id` |
| `requestIds` | list of string | response, connection and search errors | Every request ID of the failing request's attempts, in order |
| `rayIds` | list of string | response, connection and search errors | Every Ray ID of the failing request's attempts, in order |
| `attempts` | integer | response, connection and search errors | Number of attempts of the failing request sent |
| `retryAfter` | duration, optional | every error, from the last response; absent when it lacks the header | The parsed `Retry-After`, skew-free, of any status (a 5xx's too, though only a 429's and a 409's set a wait) |
| `rateLimit` | RateLimit, optional | every error, from the last response; absent when it lacks the header | From the `X-RateLimit-*` headers; absent when any is missing or unusable ("Rate limits") |
| `credits` | integer, optional | every error, from the last response; absent when it lacks the header | From `X-AlsoAsked-Credits`; absent when the header is unusable ("Rate limits") |
| `idempotencyKey` | string, optional | every error from POST /search and the wait calls | The key the call sent |
| `retryable` | boolean | every error | Sending this exact call again is safe |
| `contentType` | string, optional | ApiError for untyped responses, UnexpectedResponseError | The response's `Content-Type` |
| `bodyExcerpt` | string, optional | ApiError for untyped responses, UnexpectedResponseError | The first `bodyExcerptLength` code points of the body (defaults.json), decoded as UTF-8 with replacement; a leading UTF-8 byte order mark is a code point like any other and stays in the excerpt |
| `page` | integer, optional | RateLimitError from iterateSearches | The page to resume from |
| `searchId` | string, optional | every error; set by performSearch and waitForSearch when the search ID is known  | The search ID |
| `searchInputs` | terms and options as sent | SearchOutcomeUnknownError | Never headers |
| `firstSentAt` | timestamp | SearchOutcomeUnknownError | When the first attempt was sent |
| `retryBefore` | timestamp | SearchOutcomeUnknownError | `firstSentAt` plus 24 hours |
| `lastSearch` | Search, optional | SearchWaitTimeoutError | The last search seen |
| `reason` | string | WebhookVerificationError | One of the reasons below |
| `allow` | string, optional | MethodNotAllowedError | The `Allow` header |
| `location` | string, optional | UnexpectedResponseError for a 3xx | The `Location` header |
| `maxBodyBytes` | integer | WebhookBodyTooLargeError | The cap that was exceeded |
| `argument` | string | InvalidArgumentError | The parameter that failed, in the SDK's own spelling |
| `cause` | the stack's error | connection and outcome-unknown errors | Dropped when the error is serialised  |

#### Webhook verification reasons

`missing_header`, `invalid_timestamp`, `invalid_signature_format`, `signature_mismatch`, `timestamp_outside_tolerance`

#### Messages for untyped responses

| Shape | Match | Message |
|---|---|---|
| laravel-json | a JSON object with a string `message` and no string `status` | `{body.message}` |
| unknown-type | a JSON object whose string `status` isn't a type in this table, with a string `message` | `{body.message}` |
| cloudflare-json-429 | a 429 whose body is a JSON object with an integer `status` (Cloudflare's error 1015), with a usable `Retry-After` | `Cloudflare returned error {body.error_code} ({statusCode}). Ray ID {rayId}. Retry after {retryAfterSeconds} seconds.` |
| cloudflare-json | a JSON object whose `status` is an integer (RFC 9457 from Cloudflare) | `Cloudflare returned error {body.error_code} ({statusCode}). Ray ID {rayId}.` |
| untyped-404-405 | a 404 or 405 without a string `status` | `The AlsoAsked API didn't send this {statusCode} response. Check the base URL and the HTTP method.` |
| untyped-403 | a 403 without a string `status` | `The request was blocked before it reached the AlsoAsked API ({statusCode}, {contentType}).` With no `Content-Type`, `{contentType}` reads `no content type` (`edge/untyped-403-without-content-type`). |
| no-content-type | any other response without a `Content-Type` (`contentType` stays absent) | `The AlsoAsked API returned {statusCode} with an empty body.` |
| html-or-empty | any other body: HTML, text or empty | `The AlsoAsked API returned {statusCode} with a {contentType} body.` |

#### Message rules

- Every message ends with the action, in the docs' words for API concepts and the SDK's own names for calls (names.json), and calls are written in the SDK's call form (callForms).
- A typed response's message is the body's `message`, extended by its class's template where the class has one; an untyped one's is the first shape in "Messages for untyped responses" that matches.
- The message of every error from a call that sent a request ends with one more sentence after a space, the request-ID sentence: `suffix.requestIds` with every request ID of the failing request's attempts in order, joined by ", "; without any, `suffix.noRequestId` (the Ray ID, the time the last response arrived and the endpoint), `suffix.noRequestOrRayId` without a Ray ID either, or `suffix.noResponse` when no attempt got a response. A call that sent no request at all (`attempts` 0: its deadline or context had already passed before the first attempt) has `suffix.notSent` instead of `suffix.noResponse`, with the method and path of the request it would have sent first. The string form is the message.
- An error raised by `performSearch` once the search ID is known (a poll failed after the POST's 2xx; the error carries `searchId`) has `retryable` false whatever its class, and its message has `suffix.searchKnown` after a space, after the class's message and before the request-ID sentence, which stays the last sentence. `SearchWaitTimeoutError` and `SearchDeletedError` are already false and keep their own messages, without it. `NotFoundError` is false by its own `retryable` and has no such sentence either: the search is gone, so waiting for it would 404 again. The errors of `waitForSearch` and of every other call keep the class's own `retryable` and message.
- Times in messages are RFC 3339 in UTC, to the second (2026-12-02T12:00:00Z); the endpoint is the method and the path after the base URL, without the query (GET /search/9J1VrsN0ku2E6xW8M5Xh3zylpfZgIcba).
- A template's `{attempts} attempts` reads `1 attempt` for one attempt.
- RateLimitError states the wait in whole seconds, rounded up; `resetAt` never appears in a message.
- An InvalidArgumentError message names the argument in the SDK's own spelling, the same text as its `argument` field.
- A message never contains the API key or the webhook signing key.

#### Message templates

| Template | Text |
|---|---|
| `SearchOutcomeUnknownError` | `No usable response from POST /search after {attempts} attempts. The search may have been created and charged. To get it without paying twice, call {call.performSearchWithKey} again before {retryBefore}, with the same terms in the same order and the same options.` startSearch's error says the same: the resend through performSearch replays the search and waits for it. |
| `SearchOutcomeUnknownError.409` | `No usable response from POST /search after {attempts} attempts: another request is still using the idempotency key. The search may have been created and charged. The key becomes usable again within 6 minutes. To get the search without paying twice, call {call.performSearchWithKey} again before {retryBefore}, with the same terms in the same order and the same options.` Used whenever the last response was a typed idempotency_key_in_progress 409, including when its conflict sleep or another bound ends the call or a later attempt got no response; any other 409 follows the outcome rule with the generic template. |
| `SearchWaitTimeoutError` | `Search {searchId} is still running. Call {call.waitForSearch} to keep waiting; don't perform it again.` When no request was sent (a deadline or context that had already passed before the first attempt), the message also ends with suffix.notSent. |
| `SearchDeletedError` | `Search {searchId} was deleted while waiting for it. Perform a new search to get results.` |
| `SearchDeletedError.replayed` | `Search {searchId} was deleted. Perform a new search with a new {input.idempotencyKey}.` |
| `UnexpectedResponseError.afterAmbiguous` | `POST /search returned {statusCode} with a body that doesn't decode, after an attempt whose outcome was unknown. The search may have been created and charged. To get it without paying twice, call {call.performSearchWithKey} again within 24 hours of the first attempt, with the same terms in the same order and the same options.` |
| `UnexpectedResponseError.injectedRedirect` | `An injected HttpClient followed a redirect from {sentHost} to {finalHost}; its API key was sent to the other host. Set AllowAutoRedirect = false on its handler.` Used only by .NET, when the response's request URI names another host than the one the SDK sent to; the SDK's own client never follows redirects. |
| `RateLimitError` | `{body.message} Retry after {retryAfterSeconds} seconds.` |
| `RateLimitError.noRetryAfter` | `{body.message} The response had no Retry-After; wait before retrying.` |
| `ConfigurationError.emptyBasePath` | `The base URL {baseUrl} has no path. Include the API version, for example https://alsoaskedapi.com/v1.1.` |
| `ConfigurationError.v1BasePath` | `The base URL {baseUrl} points at API v1, which this SDK doesn't support. Use /v1.1 instead, for example https://alsoaskedapi.com/v1.1.` Used when the path's last segment, after the one trailing slash is removed, is exactly v1. |
| `WebhookVerificationError.signature_mismatch` | `The webhook signature doesn't match the body. The usual cause is a body that was parsed and serialised again: verify the raw request body.` |
| `WebhookVerificationError.signature_mismatch.apiKeyHint` | `The webhook signature doesn't match the body, and the signing key doesn't look like a webhook signing key (96 hex characters); this looks like an API key.` |
| `suffix.searchKnown` | `Search {searchId} was created. To keep waiting for it, call {call.waitForSearch}; don't perform it again.` Appended after a space to the message of every error `performSearch` raises once the search ID is known, except SearchWaitTimeoutError and SearchDeletedError (their own messages name the search) and NotFoundError (the search is gone, so waiting would 404 again): after the class's message, before the request-ID sentence. |
| `suffix.requestIds` | `Request IDs: {requestIds}.` |
| `suffix.noRequestId` | `No request ID; Ray ID {rayId}, last response at {lastResponseAt}, {method} {path}.` |
| `suffix.noRequestOrRayId` | `No request ID; last response at {lastResponseAt}, {method} {path}.` |
| `suffix.noResponse` | `No response; last attempt sent at {lastAttemptAt}, {method} {path}.` |
| `suffix.notSent` | `No request was sent, {method} {path}.` Used instead of suffix.noResponse when the call ended with attempts 0: its deadline or context had already passed before the first attempt, which the class's own message (ApiTimeoutError's) already says. {method} {path} are the request it would have sent first. |

#### Placeholders

| Placeholder | Filled with |
|---|---|
| `{op.performSearch}` | the SDK's name for performSearch, from names.json |
| `{helper.waitForSearch}` | the SDK's name for waitForSearch |
| `{input.idempotencyKey}` | the SDK's name for the idempotencyKey input |
| `{input.terms}` | the SDK's name for the terms input |
| `{call.performSearchWithKey}` | the SDK's call form below that resends with the key, the error's key filled in |
| `{call.waitForSearch}` | the SDK's call form below that keeps waiting, the error's search ID filled in |
| `{requestIds}` | the failing request's request IDs in order, joined by ", " |
| `{searchId}` | the error's search ID |
| `{lastResponseAt}` | when the last response arrived, RFC 3339 UTC to the second |
| `{lastAttemptAt}` | when the last attempt was sent, RFC 3339 UTC to the second |
| `{method}` | the request's HTTP method |
| `{path}` | the request's path after the base URL, without the query |
| `{contentType}` | the response's Content-Type |
| `{sentHost}` | the host of the URI the request was sent to (.NET's injectedRedirect message) |
| `{finalHost}` | the host of the URI the injected client's response came from, after it followed a redirect (.NET's injectedRedirect message) |

#### Call forms

How each SDK writes the calls its messages tell callers to make, so a filled template reads as a valid call in that language. {idempotencyKey} and {searchId} are the error's values; `terms` stands for the caller's terms.

| Placeholder | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|
| `{call.performSearchWithKey}` | `performSearch($terms, new SearchOptions(idempotencyKey: "{idempotencyKey}"))` | `performSearch(terms, { idempotencyKey: "{idempotencyKey}" })` | `PerformSearchAsync(terms, new SearchOptions { IdempotencyKey = "{idempotencyKey}" })` | `perform_search(terms, idempotency_key="{idempotencyKey}")` | `perform_search(terms).idempotency_key("{idempotencyKey}".parse()?)` | `PerformSearch(ctx, terms, &alsoasked.SearchOptions{IdempotencyKey: "{idempotencyKey}"})` |
| `{call.waitForSearch}` | `waitForSearch("{searchId}")` | `waitForSearch("{searchId}")` | `WaitForSearchAsync("{searchId}")` | `wait_for_search("{searchId}")` | `wait_for_search("{searchId}")` | `WaitForSearch(ctx, "{searchId}")` |
<!-- END generated: errors -->
## Retries, timeouts and deadlines

The retry rule is by response class, not a closed status list.

| Response | GET and DELETE | POST /search (always keyed) |
|---|---|---|
| No response (connect failure, reset, timeout), or a 2xx body cut off, failing to decompress or stalling past the body inactivity limit mid-transfer | Retry | Retry; ambiguous |
| Any 5xx (status 500 through 599) except 525 and 526 | Retry | Retry; ambiguous unless the body is a JSON object whose `status` is exactly `internal_server` |
| 525 and 526 | Never | Never; not ambiguous |
| 429 | Retry if the wait is within `maxRetryWait` | Same |
| 409 `idempotency_key_in_progress` | (not returned) | Its own rule, below; ambiguous |
| Any other 409 (no `status`, another `status`, HTML or empty) | Never | Never; it isn't the API's conflict, so it is the last response of the outcome rule below |
| 3xx | Never | Never |
| 400, 401, 402, 403, 404, 422 | Never (DELETE 404: below) | Never |

- `maxRetries` covers no-response, 5xx and 429 retries of one request, except poll 429s. `maxRetryWait` limits 429 waits only; `maxRetryWait: 0` still retries a 0-delay 429.
- A 5xx's `Retry-After` is reported as `retryAfter` but not slept; only 429/409 `Retry-After` sets waits.
- After an ambiguous attempt, later POST attempts send `async: true`. Retries reuse key and body; only `async` changes.
- Backoff without `Retry-After`: retry n waits `min(backoffCap, backoffBase × 2^(n−1))` × uniform [0.5, 1.0]. n counts that request's retries (no response, 5xx, 429), this one included; 409 retries count separately. A poll's 429 counts only its consecutive 429s, reset by any other response.
- Jitter: one randomness-seam draw per jittered sleep (backoff, 429/409 `Retry-After`), in sleep order; none for poll gaps or ending attempts. `random` draws in turn, last repeating.
- Ending attempts draw nothing; a sleep cut by a bound or cancel still draws, because its jittered length is compared with the bound.
- A 409 with JSON `status` exactly `idempotency_key_in_progress` ignores `maxRetries`: retry n waits `min(conflictIntervalCap, max(Retry-After, conflictMinimumWait) × 2^(n−1))` plus Retry-After jitter; unusable `Retry-After` is 0, so `conflictMinimumWait` is the floor, never backoff.
- `performSearch` retries that 409 until `waitTimeout` or deadline; `startSearch` stops after `startSearchConflictBudget` (from call start, last sleep cut at budget). Either raises `SearchOutcomeUnknownError`, whose message adds that the key works again within 6 minutes.
- A late 409 sleep past the budget or another bound ends the call before another POST, keeping the 409 error when the last response was that typed 409; a later no-response attempt leaves it in place. Any other 409 is never retried and ends the outcome rule below.
- `startSearch` has no wait bound: `startSearchConflictBudget` (409s), `maxRetryWait` (429s) and `maxRetries` bound it, never `waitTimeout`.
- A bounded sleep (backoff/409/429/poll) ending past `waitTimeout` or deadline sleeps to the bound, then raises.
- Failed POST /search outcome: without a 2xx and with any ambiguous attempt, the error is `SearchOutcomeUnknownError` with the last response as cause, unless the last response proves no search exists under the key (only app typed 400 `invalid_body`, 402 `insufficient_credits`, 422 prove it; all others count outcome-unknown). With no ambiguous attempt, the error matches the last response. A POST cut by the SDK deadline after sending is ambiguous.
- A complete 2xx that doesn't decode is `UnexpectedResponseError`, never retried, carrying the key after an ambiguous attempt with the safe resend in its message. A 2xx body stalling past the body inactivity limit isn't complete: the attempt is ambiguous, and if last raises `SearchOutcomeUnknownError`, never `ApiTimeoutError`.
- A search ID is known only when a complete 2xx from POST /search in that call decodes (`waitForSearch` knows it from its argument); an `iterateSearches` page-1 200 doesn't create one.
- Go's net/http resend of a keyed POST isn't an SDK attempt and doesn't count against `maxRetries`. Symfony curl (GET) and .NET Framework `HttpWebRequest` (any request) also resend after a reset; not SDK attempts, and a keyed POST stays safe. Scenarios counting reset requests `requires` no stack resend; a resending runner omits only its socket pass.
- DELETE: a typed `not_found` on a retry after any earlier no-response or 5xx (either order with a 429) counts as success after one GET shows `deleted: true`. A first-attempt 404 is `NotFoundError`. The confirming GET isn't a DELETE attempt: `deleteSearch` returns the DELETE's last ResponseMeta; if the GET fails or doesn't show `deleted: true`, the DELETE's `NotFoundError` is raised with its attempts and IDs. The GET follows GET retry policy with its own `maxRetries`, backoff and call `deadline`; only when its attempts run out does the DELETE error stand.
- Every operation accepts per-call `requestTimeout`, `maxRetries`, `maxRetryWait` overrides (forms in "Constructors and option carriers" and names); absent values use client options. They apply to every attempt, retry and poll and validate at the call boundary: zero/negative `requestTimeout`, or negative/non-finite `maxRetries`/`maxRetryWait`, raises `InvalidArgumentError` naming the argument and sends nothing. Rust returns a new client per override; Go passes call options.
- `requestTimeout` is total time to response headers per attempt; trickled headers don't extend it. Exceptions: PHP's inactivity limit and an injected sync Python client's per-read limit (docs state this; Python's also covers `deadline`/`waitTimeout` and body reads).
- Each attempt's time-to-headers limit is the smallest of `requestTimeout` (or default), remaining `waitTimeout` (in `performSearch`/`waitForSearch`) and remaining readable deadline. The first `waitForSearch` GET isn't `waitTimeout`-capped: limit is smaller of `requestTimeout` (or default) and remaining deadline, and `waitTimeout` doesn't cut its body read, so `waitTimeout` 0 reads one search; later attempts, including its retries, are capped.
- The body inactivity limit bounds each gap without body bytes. `waitTimeout` bounds `performSearch` and `waitForSearch` including the final body.
- `deadline` bounds a whole call where there is no native deadline: PHP, sync Python and Rust's builder. Rust's other calls use a native timeout, which cancels by dropping the future.
- Go, .NET, TypeScript and async Python use native deadline/cancellation. Go's context deadline gives the `deadline` option's error classes wrapping `context.DeadlineExceeded`; a deadline is told from a cancel by comparing the clock seam with `ctx.Deadline()`, never `ctx.Err()`. .NET tokens, `AbortSignal` and asyncio timeouts act like cancellation. A native deadline spans what the caller wraps (usually the whole `iterateSearches` walk); `iterateSearches`'s `deadline` option bounds each page.
- Every call accepts native cancellation for requests, body reads, sleeps and polls; a cancelled call sends nothing more. Cancelling neither stops nor refunds a search, and an auto-generated key is lost unless read or supplied.
- A deadline ending a 429 sleep raises that 429's `RateLimitError`, unless an earlier POST /search attempt was ambiguous (`SearchOutcomeUnknownError`) or the call waits on a known search ID (`SearchWaitTimeoutError`). The same holds when the sleep returns late past the bound.
- Inside `performSearch`, a deadline gives `SearchWaitTimeoutError` once the search ID is known, `SearchOutcomeUnknownError` after an ambiguous POST, `RateLimitError` if it ended a 429 sleep, else `ApiTimeoutError`.
- For a call with no POST and no known search ID (`getAccount`, `listSearches`, `getSearch`, `deleteSearch`, an `iterateSearches` page), a deadline ending a backoff sleep or attempt raises `ApiTimeoutError` with the last response's metadata; ending a 429 sleep raises that `RateLimitError`.
- `startSearch` follows the outcome rule: `SearchOutcomeUnknownError` after an ambiguous attempt; otherwise a 429-ending deadline gives that `RateLimitError`, anything else `ApiTimeoutError`. `waitForSearch` raises `SearchWaitTimeoutError`.
- A deadline (or Go context) already passed before the first attempt sends no request. A non-`waitForSearch` call raises `ApiTimeoutError` with `attempts` 0, no request IDs, no optional response fields, and message ending `suffix.notSent`; `waitForSearch` raises `SearchWaitTimeoutError` with the same omissions and ending.
- A `waitTimeout` cutting a poll's retry sleep after a 5xx raises `SearchWaitTimeoutError` with the failed poll's metadata.
- TypeScript accepts any `requestTimeout`; on Node above 300 s needs an injected fetch with custom undici Agent.

### Options and defaults (generated)

<!-- BEGIN generated: defaults -->
#### Client and call options

| Option | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `requestTimeout` | duration | synchronousPerformSearchPost: 130 s; other: 30 s | s | Per attempt, to the response headers. When set, it applies to every request. The remaining waitTimeout (except on the first attempt of waitForSearch's first GET) and deadline cap it. |
| `maxRetries` | integer | 2 | count | Retries of one request after no response, a 5xx or a 429; 0 turns retries off. 409 retries and a poll's 429s don't count. |
| `maxRetryWait` | duration | 60 | s | Longest 429 Retry-After slept before a retry; 0 is valid. Polls inside the wait calls are bounded by waitTimeout instead. |
| `waitTimeout` | duration | 1200 | s | Overall bound of performSearch and waitForSearch, including reading the final body; it doesn't cap the first attempt of waitForSearch's first GET. |
| `deadline` | point in time or duration | none | s | Overall bound per call where the language has no native deadline (PHP, sync Python, Rust). |
| `environment` | enum | none |  | An assertion: inferred from a known key prefix when unset (with a custom base URL too), else null. |
| `baseUrl` | URL | none |  | Inferred from the key prefix when unset; a custom base URL turns off base-URL inference and the prefix check, while environment is still inferred from a known prefix. |
| `httpClient` | the stack's client | none |  | Transport only; the SDK sets the URL, headers, timeouts and no-redirect per request. |
| `userAgentSuffix` | string | none |  | Appended to the User-Agent after a space. |

#### Durations per language

| Language | Duration type |
|---|---|
| PHP | seconds (int\|float) |
| TypeScript | milliseconds (number) |
| .NET | System.TimeSpan |
| Python | seconds (float) |
| Rust | std::time::Duration |
| Go | time.Duration |

#### Limits

| Name | Value | Unit | Meaning |
|---|---|---|---|
| `backoffBase` | 1 | s | Retry n waits min(backoffCap, backoffBase × 2^(n−1)) × a uniform factor in [0.5, 1.0] when there is no Retry-After. |
| `backoffCap` | 8 | s | Largest backoff; must stay at or below 31 s for the blocking-time figures. |
| `retryAfterJitter` | 0, 1 | s | Uniform positive jitter added to every Retry-After sleep; maxRetryWait is checked against the un-jittered delay. |
| `conflictMinimumWait` | 1 | s | A 409 waits max(Retry-After, this) with backoff. |
| `conflictIntervalCap` | 30 | s | Largest wait between 409 retries, so each 409 costs few rate-limit requests. |
| `startSearchConflictBudget` | 15 | s | How long startSearch keeps retrying a 409, from the call's start; the last sleep is cut at it. performSearch keeps going until waitTimeout or the deadline. |
| `bodyInactivityLimit` | 30 | s | Time without receiving body bytes before the read fails with ApiTimeoutError. |
| `serverSynchronousWait` | 90 | s | How long the server holds a synchronous POST /search (production PUBLIC_API_SYNCHRONOUS_TIMEOUT, checked 2026-12-04). |
| `asyncFirstMargin` | 10 | s | A performSearch POST attempt sends async: true when the effective requestTimeout, the remaining waitTimeout or the readable remaining deadline is below serverSynchronousWait plus this margin; re-checked before every attempt. |
| `pollGaps` | 5, 10, 20, 40 | s | Waits before the first polls, each from the previous response's arrival (polls at 5, 15, 35 and 75 s after a POST answered at once). |
| `pollInterval` | 60 | s | Wait between later polls. |
| `bodyExcerptLength` | 500 | code points | Length bound of ApiError.bodyExcerpt and UnexpectedResponseError.bodyExcerpt. |
| `webhookMaxBodyBytes` | 1073741824 | bytes | Body cap of the webhook stream and request forms (1 GiB); the raw-bytes form has none. |
| `webhookTolerance` | 300 | s | Timestamp tolerance, inclusive and symmetric, checked before reading the body and before the signature. |
| `idempotencyKeyRetention` | 86400 | s | A search exists under its key for 24 hours from the first request (retryBefore). |
| `idempotencyKeyClaimTimeout` | 360 | s | The server frees an abandoned key claim after 6 minutes (production default, checked 2026-12-05). |

#### Server defaults the SDK relies on by leaving an input out

| Input | Value | Spec pointer |
|---|---|---|
| `language` | `en` | `#/components/schemas/SearchRequestOptions/properties/language/default` |
| `region` | `us` | `#/components/schemas/SearchRequestOptions/properties/region/default` |
| `depth` | `2` | `#/components/schemas/SearchRequestOptions/properties/depth/default` |
| `fresh` | `false` | `#/components/schemas/SearchRequestOptions/properties/fresh/default` |
| `notifyWebhooks` | `true` | `#/components/schemas/SearchRequestOptions/properties/notify_webhooks/default` |
| `getSearch.resultsFormat` | `tree` | `#/components/parameters/resultsFormat/schema/default` |
| `listSearches.page` | `1` | `#/components/parameters/page/schema/default` |
| `listSearches.count` | `10` | `#/components/parameters/count/schema/default` |
| `listSearches.count.minimum` | `1` | `#/components/parameters/count/schema/minimum` |
| `listSearches.count.maximum` | `100` | `#/components/parameters/count/schema/maximum` |

#### Environments inferred from the key prefix

| Environment | Key prefix | Base URL | Spec pointer |
|---|---|---|---|
| `live` | `aa-live-` | `https://alsoaskedapi.com/v1.1` | `#/servers/0/url` |
| `sandbox` | `aa-sandbox-` | `https://sandbox.alsoaskedapi.com/v1.1` | `#/servers/1/url` |

`iterateSearches` requests `count=100` unless overridden.
<!-- END generated: defaults -->

### Blocking times (generated)

<!-- BEGIN generated: blocking-times -->
| Operation | Worst case to the last response headers, defaults |
|---|---|
| getAccount, listSearches, getSearch, deleteSearch | 152 s (about 2.5 minutes) |
| startSearch (POST) | 167 s (about 2.8 minutes) |
| performSearch, one term (POST) | 252 s (about 4.2 minutes) |
| performSearch and waitForSearch, whole call | 1200 s (about 20.0 minutes) |

Reading a large body adds time that only the body inactivity limit bounds, per gap; a deadline (the native one, or the `deadline` option) is the only total bound.
<!-- END generated: blocking-times -->
## Idempotency keys

- A key identifies one attempt. Once a search exists under a key, repeats within 24 h return it (200, `Idempotent-Replayed: true`) whatever its status; use a new key to search again. The search ID is known only from a 200.
- Every POST /search sends one `Idempotency-Key`. By default the SDK generates a UUID v4 from the OS CSPRNG with version/variant bits set, never seeded or derived from terms. Callers pass their own for what the SDK can't see.
- The key is in `meta.idempotencyKey` and every error from that call; `replayed` is in `meta.replayed`. `fresh: true` doesn't refetch on replay.
- The server fingerprints a request before replay: searched terms (trimmed, de-duplicated, ordered), every option with its server default (`language`, `region`, `depth`, `fresh`, `notifyWebhooks`), coordinates rounded to 7 decimals, and the API version; never `async`. A differing repeat is 422 `idempotency_key_mismatch` even if the search exists. So `" a"`/`"a"` and omitted `depth`/`depth: 2` replay each other; `"a"`/`"A"` and different `fresh`/`notifyWebhooks` don't.
- Local format: 1–255 visible ASCII characters, no space, `"`, `,`, `\`, CR or LF. Sent bare, never trimmed or rewritten.
- Rust has `Client::resend(inputs, key)`, building `performSearch` from `SearchOutcomeUnknownError`'s `SearchInputs` and key so a safe resend can't omit an input. Other SDKs call `performSearch` with the error's terms, options and key.
- Scope (for the docs page): keys are per team member and per API (live/sandbox), shared across that member's API keys; the 24 h starts at the first request and restarts after an abandoned claim is taken over.

## Searching and waiting

- `performSearch` with one term sends a synchronous POST (`async: false`); with two or more, `async: true` then polls.
- It re-checks the async-first rule before every POST attempt: an attempt sends `async: true` when effective `requestTimeout`, remaining `waitTimeout` or remaining readable deadline is below `serverSynchronousWait + asyncFirstMargin`, so retries after 429/typed-500 sleeps can switch to async. After an ambiguous attempt later ones are async anyway.
- The SDK reads Go's context deadline and PHP/sync-Python/Rust's `deadline` option. .NET, TypeScript and async Python docs tell callers to set `waitTimeout` or `requestTimeout`, or use `startSearch` + `waitForSearch` with their own key, for searches bounded below about 100 s.
- `performSearch` returns a complete search (including errored terms) or raises. `startSearch` sends one `async: true` POST and returns; its doc comment says the search isn't complete and points to webhooks and `waitForSearch`.
- `waitForSearch(id)` sends its first GET at once then polls on the same schedule; the schedule counts from the POST, so its clock starts at the first GET. That first GET isn't `waitTimeout`-capped (limit is smaller of `requestTimeout` and remaining deadline); retries are capped normally.
- A `waitTimeout` of 0 sends that one GET and no more: a complete search returns, otherwise `SearchWaitTimeoutError` with the last search at once, no poll gap.
- Poll schedule: 5, 10, 20, 40 s, then 60 s (after an instant POST answer: 5, 15, 35, 75 s, then 60 s). Gaps start at the previous response (POST's, or previous poll's after retries), so a slow sync POST moves later polls.
- Polls wait out `Retry-After` up to `waitTimeout`/deadline, not bounded by `maxRetryWait`; a poll's 429 doesn't count against `maxRetries`. A poll failing after normal GET retries raises its error with the search ID; in `performSearch` it is non-retryable with `suffix.searchKnown` ("Errors"); in `waitForSearch` it keeps the class's `retryable`.
- `waitTimeout` is from call start. Stop rules: complete status returns; `deleted: true` raises `SearchDeletedError`; 404 raises `NotFoundError`; unknown status is complete if `queries` is non-null; the bound raises `SearchWaitTimeoutError` carrying the ID. These apply to the POST's own 200: a replayed deleted search ends `performSearch` with `SearchDeletedError` and the replay template, and `startSearch` returns it with `isDeleted` true.

## History

- `listSearches(page, count)` returns one `SearchPage` and sends only what the caller set.
- `iterateSearches` requests `count=100` unless overridden, sends `page` explicitly (`page=1` included), accepts a start page, skips already-yielded IDs, and stops on an empty page or one shorter than `count`, never on `total`.
- A page is full by wire length, not new items, so a page repeating items after a shift still advances. It yields deleted items; one item without `id` fails the whole call in `listSearches` and `iterateSearches`.
- A 429 is honoured up to `maxRetryWait`; beyond (or at once with 0) it raises `RateLimitError` carrying the page so iteration resumes. Iterator items have no `meta`.
- History is a rolling date window (plan retention from today), filtered by role: members see their own searches, admins everyone's but the owner's. During a walk the window edge can drop oldest items, shift later items, shrink `total`, and make the walk miss items without error; the SDK can't detect it, and its docs page says so. Past-window searches are `not_found` on GET/DELETE.
- Rust's pager has inherent `try_next()`; its `Stream` impl is behind the off-by-default `futures-03` feature.

## Rate limits

- `RateLimit {limit, remaining, resetAt}` comes from `X-RateLimit-*` and is absent when any of the three is missing or unusable. `resetAt` is the window end, not a retry time.
- An unusable header counts as missing, never as zero, clamped value or invalid date: `credits` (`X-AlsoAsked-Credits`), `X-RateLimit-Limit` and `X-RateLimit-Remaining` must match `^[0-9]+$` and be at most 9007199254740991 (2^53 − 1); `X-RateLimit-Reset` must match `^[0-9]+$` and be at most 253402300799 (9999-12-31T23:59:59Z). Then `rateLimit` and `credits` are absent; nothing else changes.
- `Retry-After` (429/409): `^[0-9]+$` is seconds from receipt, parsed without overflow whatever its length; otherwise an IMF-fixdate minus the response `Date`; else unparsable. `+`, `0x`, exponents, digit separators, obsolete RFC 850/asctime forms, and an IMF-fixdate with wrong weekday or nonexistent date (31 Feb) are unparsable.
- An invalid `Date` counts as absent; without one the SDK uses its local clock. Every delay clamps to 0..31536000 s (365 days) before use and reporting `retryAfter`; raw values never reach lenient parsers.
- An unparsable/missing `Retry-After` on a 429 means backoff. On a typed 409 `idempotency_key_in_progress` it is 0 in the conflict formula, so `conflictMinimumWait` is the floor, never backoff.
- Sleep = delay + Retry-After jitter. `maxRetryWait` checks the un-jittered delay; beyond it the SDK raises at once (429 only). Errors expose `retryAfter`. Classification ignores `remaining`. The `RateLimitError` message states whole seconds and never `resetAt`.
- No client-side throttle and no constant for 200 or 300 s.

## Webhooks

- One `verifyWebhook(rawBody, headers, signingKey)` verifies then parses, in that order. PHP and .NET put it on a static `Webhooks` class. Extra forms: a TypeScript request overload via a minimal structural type; .NET `Webhooks.VerifyAsync(Stream body, headers, signingKey, maxBodyBytes, cancellationToken)`; Go `VerifyWebhookRequest(r, signingKey, opts ...WebhookOption)`. PHP, Python and Rust have only raw bytes.
- Every stream/request form checks both headers present, timestamp format, signature format and tolerance before reading the body; only a passing request reads it under the cap ("Large bodies").
- Signature: lowercase hex HMAC-SHA384 over raw body, `.` and trimmed `X-AlsoAsked-Timestamp`, with signing-key characters as key bytes (never hex-decoded); incremental where possible (TypeScript buffers once: no incremental Web Crypto HMAC).
- Raw bytes only where the language distinguishes bytes/text; a parsed object raises a type error naming the framework fix (e.g. `express.raw()`).
- Headers match case-insensitively by scanning keys; a list-valued header or Fetch comma-joined value (`sig, other`) uses its first value. Trim leading/trailing ASCII spaces and tabs only; empty after trimming counts as missing.
- Check order: both headers (`missing_header`), timestamp format (`invalid_timestamp`), signature format (`invalid_signature_format`), tolerance, signature, JSON parse, format. With both headers malformed the reason is `invalid_timestamp`.
- Timestamp `^[0-9]{1,12}$` ASCII; signature `^[0-9a-fA-F]{96}$`, compared case-insensitively as 48 bytes in constant time (.NET netstandard2.0: private loop, no early exit, `NoInlining | NoOptimization`, never `SequenceEqual`).
- Tolerance `webhookTolerance`, inclusive and symmetric, checked before body/signature through an internal clock seam preserving fractional seconds: 300.5 s old or 300.4 s ahead is outside; no rounding.
- Signing key: `ConfigurationError` at once when empty, or when its first/last character is a space or outside printable ASCII U+0021–U+007E (covers whitespace-only keys, all Unicode Cc controls, tab/CR/LF/U+001C, and a BOM); never trimmed. A non-96-hex key gets the API-key hint in the mismatch message. One key, not a list.
- Result: `WebhookEvent {eventId, format, type, environment, search}` with `search` the `Search` type `getSearch` returns. `type`/`environment` come only from the signed body (null for v1); unsigned headers aren't exposed.
- v1 bodies (no `event_id`) parse best-effort: `format: v1`, `eventId`/`type`/`environment` null, each query status from its results (`success` if any, else null → `""`, since v1 can't tell `error` from `no_results`), positions rebuilt from the tree.
- A live v1 body repeats each child result at top level with its subtree; a sandbox v1 body is a plain tree, so copies are removed when present, never assumed. Removal is multiset subtraction from the largest subtree down (ties: last listed back): a result whose whole subtree equals a strict descendant still owed by a kept root is a copy (removed, paying that occurrence); any other is a kept root owing each strict descendant once. Kept roots stay in v1 order.
- `queries` keeps every query when search status is `success` (the only status v1 lists queries for, partial failure included); otherwise null if the wire's is null, else empty, so `isComplete` reads the same.
- An unnormalisable v1 body is `WebhookMalformedBodyError`; so is an authentic body whose `event_id`/`id` isn't a JSON string or starts with a UTF-8 BOM (never stripped). A repeated property name keeps the decoder's choice (no vector); other wrong-typed properties follow model decoding.
- `signWebhookForTesting(rawBody, signingKey, timestamp)` returns the headers and ships one sample v1.1 body from its test-only home. `sampleWebhookBody` is exactly `webhooks/bodies/server-test/full-success-depth-3-v1.1.json`, the body `v1-1-full-success-depth-3` signs, so it verifies and decodes.
- README handlers: `WebhookVerificationError` → 401, `WebhookMalformedBodyError` → 2xx + log, `WebhookBodyTooLargeError` → 413; compare `event.environment` with the app's (2xx + ignore when different; a v1 body only when `search.id` matches); read `ALSOASKED_WEBHOOK_SIGNING_KEY`; queue the event or its `search.id`, never the raw request.
- The README Webhooks section says a delivery can be hundreds of megabytes (a 1,000-term depth-3 search is ~250 MB) and names the README handler framework's body-limit setting to raise; keeping the framework default answers 413 before the SDK sees it. The SDK's docs page gives each framework's literal setting (PHP `php.ini`); where a framework parses JSON app-wide (Express's `express.json()`), the README handler keeps raw bytes for the webhook route.

## Large bodies

- API responses have no default body cap. Webhook stream/request forms buffer the whole body after the header, timestamp and tolerance checks of "Webhooks" pass; they use `webhookMaxBodyBytes`, overridden per call by trailing optional `maxBodyBytes` (Go: `WebhookOption`). Past the cap they stop reading and raise `WebhookBodyTooLargeError`.
- The TypeScript request overload rejects `Content-Length` over the cap then counts while reading. A body over the cap with missing signature headers is `missing_header`, not `WebhookBodyTooLargeError`, and isn't read.
- Each SDK's docs page states the peak memory and runtime setting to decode a 1,000-term depth-3 body (about 250 MB), from one measurement; nothing reruns it (PHP's `memory_limit` is the example). Large bodies are generated at test time, never committed.

## v1 surface budget

The shared surface (client construction with options and `fromEnv()`, one injection form, the eight methods, `verifyWebhook`, `signWebhookForTesting` in its test-only home, `newIdempotencyKey`, models and errors) and the per-language allow-list in the names table are exhaustive. Not in v1: a .NET DI package; PHP `Testing\*` other than `WebhookSigner`, and `toArray`; a PHP PSR-7 webhook form; TypeScript `defaultHeaders`/`appInfo`/`dangerouslyAllowBrowser`; Python `raw`; Go `WebhookHandler`/`WithResponseMeta`; any public reqwest type; a Rust blocking client; every `withResponse` variant; flat results; find-my-search helpers; an `llms.txt` in a repo or package. Every Go method except wait calls takes trailing `opts ...RequestOption` from v1.

## README

A README is short and task-led: install the package, perform a search, receive a webhook event and handle an error. Every README has the sections of `readmeSections` in `contract/packages.json`, in this order:

| Section | What it holds |
|---|---|
| Above the first section | One sentence on what the package does. Before 1.0.0 (PHP 2.0.0), one line with "pre-release; names may change before" and the version. |
| Install | The install command as the README's first code block, then the runtime floor. |
| Quick start | Where to create a key (<https://alsoasked.com/developer/keys>) and `ALSOASKED_API_KEY`, then the `quickstart` region: the import line, the `fromEnv()` construction and at most 10 statements. After it: `performSearch` waits, each term has a status of its own, and results are a tree. |
| What the client does | One table of the eight methods and `verifyWebhook`. |
| Search options | A short search with options, a table of the search inputs with the API's defaults, and what a term costs. |
| Start now, collect later | `startSearch` with `waitForSearch`. |
| Webhooks | The README handler ("Webhooks" above and "Webhook frameworks" below), then the few rules a handler must follow. |
| Errors | A handful of catches that end with the base class, through the package namespace where a name clashes, and a short table of the error classes. |
| Retrying without paying twice | The idempotency key created once and kept with the work, and the resend after `SearchOutcomeUnknownError`. |
| Configuration | The client options in one table, and `deadline` and `waitTimeout`. The `httpClient` row says what happens to redirects with an injected client, as "Injected clients" above has it for the language: that the SDK turns them off on every request, or, where the injected client keeps its own setting, the warning to turn them off in it. A platform's one essential snippet goes here (.NET: IHttpClientFactory). |
| Testing | The sandbox, an injected mock client and `signWebhookForTesting`. |
| More | Links: the API documentation, `examples/`, the changelog (and PHP's UPGRADE.md), where to report a bug and SECURITY.md; then one line on versioning. |

The rest stays out of the README. Transport/timeout detail, blocking times, body sizes and memory figures, webhook delivery rules and longer recipes go on the SDK's developer docs page, doc comments and `examples/`. Release verification and support/deprecation policy go in SECURITY.md. An SDK repo has no `llms.txt`: the API docs serve one at <https://developers.alsoasked.com/llms.txt>; inside a project an assistant reads the README and shipped doc comments.

`python tools/readme_check.py <README.md> --language <lang>` checks the pre-release notice, install block (the exact `install` line of `contract/packages.json`) and runtime floor, section order, and quick start (key line, import, `fromEnv()` construction, statement count). Every runnable code block is a region copied from `examples/` by `python tools/snippets.py`, which fails on any difference and on an operation/helper without a region.

### Docs pages

- Docs copy example regions via `<!-- snippet: <language>/<name> -->` markers. `snippets.py docs` (run from the spec repo) copies one language's regions from a clean SDK checkout at a release tag, or a later commit with green CI whose changes since the tag touch no `packagePaths` (`contract/packages.json`); docs never show an unreleased API, and an example fix needs no package release.
- It records the release, commit and each block SHA-256 in the spec repo's `tools/sdk-snippets.json`; `verify-record` fails on hand-edited, removed or unrecorded blocks. Each SDK runs `docs-check` in CI against the spec repo's `main`: it lists blocks the next sync changes and fails only when a marker names a missing region. `release.py` prints the sync command after release.
- Docs tables render from contract data between `<!-- contract: <scope>/<name> -->` and `<!-- contract:end -->` by `tools/docs_tables.py`. They hold facts only; contract wording, "(p)" or check dates fail. `docs-shared` fills `all/` tables from a clean checkout at a `contract-v*` tag, records the tag and writes released SDKs to `tools/sdks.json` for the spec's `llms.txt`; each SDK page's `<language>/` tables fill from that language's examples at the contract tag it pins. `docs-check` lists table changes too.

## Scenarios

Scenarios are the normative artefact. Each is authored as a compact source, `scenarios/src/<id>.json`; `python tools/scenarios.py expand` writes the expanded file runners and the mock server read, `scenarios/expanded/<id>.json`, validated against `scenarios/schema/scenario.schema.json` (JSON Schema 2020-12, `additionalProperties: false`). `scenarios/manifest.json` lists expanded files and `scenarios/backlog.json` lists remaining pre-freeze scenarios, which must be empty. Never hand-edit expanded files; the check fails on drift. Runnable examples use the same layout under `examples/src/` and `examples/expanded/`.

### Scenario sources

A source omits what the spec or contract fixes. `scenarios/schema/scenario.schema.json` documents every field; `tools/expand.py`, `tools/derive.py`, `tools/references.py` and `tools/decisions.py` are the authoritative expansion and derivation. Cross-cutting rules:

- Bodies may be `{"fixture": name, "patch": [...]}` (fixtures map to a spec example pointer or another fixture; RFC 6902 `add`/`replace`/`remove`, not Merge Patch). Byte-exact bodies under `scenarios/bodies/` record their fixture.
- Reply headers list only what is set; expansion adds defaults. `Retry-After` has no default: set it or list it in `omitHeaders`, which records deliberate omissions and may name `Date`. Repeated header listings are sent once each in order. An undeclared status needs `outsideSpec` with reason; `defaultHeaders: false` sends exactly the listed headers.
- Request expectations merge method defaults; missing `query` expands to an empty object. A deliberately wrong expectation carries `outsideSpec`.
- Default client: sandbox key on the mock base URL; default clock `2026-12-01T12:00:00Z` (epoch 1796126400), no server offset.
- A scenario has a client config; steps (calls by concept ID, possibly with `$ref` bindings to earlier results/errors/meta; parallel calls; or a cancel at virtual time); exchanges; a virtual clock; expected outcomes; and tags. A binding to an unproduced value fails the run.
- Durations are `{"seconds": n}`; runners convert using "Durations per language". A `deadline` argument counts from step start (a point-in-time option is added to the virtual clock). `deadline` scenarios are `onlyFor` PHP, Python (sync), Rust and Go, or fewer: Rust only for request-builder calls, Go not for a per-page `iterateSearches` bound; a Go runner uses a context whose `Deadline()` is step start + deadline and cancels it when the clock reaches it. .NET, TypeScript and async Python don't run them.
- Tags: `sandbox-verifiable`/`synthetic`; `in-process` (omitted from the socket pass); `wire-only` (server only); `local` (no requests); `negative-control` with `negativeControlKind` (`request` or `outcome`) and `negativeControlKey`; a failed control's reason opens with that key (after an optional `s1: `, `meta.`, `error.` or `expected` prefix), so a crash isn't a catch.
- `onlyFor` limits languages (absent: all six). `cases` merge over a scenario: `client` one level deep (`construct`, `apiKey`, `env`, `options`, `seams` each replace the whole); `exchanges`, `expect`, `onlyFor` replace when given; `merge_case` in `mock/server.py` is shared.
- Exchanges run in order except lanes: a parallel call's first keyed request takes the next free lane and same-key requests stay there; an unkeyed request takes the lane whose next unconsumed exchange matches method and path (search ID tells calls apart). In process lanes may bind to calling tasks.
- Request expectations: method; path after the version path; exact `query`; required headers sent once (exact, pattern, media type, placeholder or binding); forbidden and exactly-once headers; JSON body compared field by field against `spec/requests.json` types; `sameIdempotencyKeyAs`; `window`; `timeToHeaders` (from the seam as a duration).
- Replies: status; ordered headers; body (`json`, `text`, byte-exact `file`, or `generated`) or pre-encoded body (`encoding`, `cut` under `short-encoded-body`); `fault` (`reset-before-write`, `reset-after-write`, `timeout`, `truncated-body`, `bad-encoding`, `short-encoded-body`); `delayHeaders`/`trickleHeaders`; `bodyGap`. `expect.realTime.max` is a real-seconds ceiling.
- Seams: `random` (default `[0]`) and `keys` sequences (asking for more keys than listed fails); `client.seams.bodyInactivityLimit`; internal webhook clock; `clock.sleepOverrun` (seconds, default 0) delays positive sleeps except those cut at a wait/deadline bound; windows and `elapsed` include it.
- Steps start when the previous call step ended or at `at`; a cancel step is a virtual-clock event at `at` cancelling its target and isn't a step; `elapsed` ends with the last call step.
- Outcomes match `value` partially against the normalised value, `meta`, `error` (exact class, not is-a; in Go the outermost error; fields per the schema, including `present`/`absent`, message substrings with `{concept}`/`{call.<name>}`, `secretsAbsent`, cause/serialisation keys), or `cancelled`, plus `elapsed`, `distinctIdempotencyKeys` and `distinctSteps`. `meta.present`/`absent` may name the five optional fields and `idempotencyKey`; `replayed` is always a value; an error's `present` may also name `idempotencyKey`. An unexpected request always fails.
- Cause/serialisation keys: `hasCause`; `serialisedKeeps`/`serialisedDrops` (PHP `unserialize(serialize())`, Python `pickle.loads(pickle.dumps())`, TypeScript `JSON.parse(JSON.stringify())`; .NET/Rust/Go have none); `searchInputsOmit` lists strings absent from normalised `searchInputs` JSON. Checker vectors prove each matcher.
- Patterns use RE2/ECMAScript shared syntax with search semantics (anchored only with `^`/`$`); the User-Agent pattern requires one `(<runtime>/<version>)`.

### Placeholders

| Placeholder | Value |
|---|---|
| `$sandboxKey` | `aa-sandbox-conformance0000000000000000000000000000` |
| `$liveKey` | `aa-live-` followed by `conformance0000000000000000000000000000` |
| `$apiKey` | The API key the scenario's client sends |
| `$mockBaseUrl` | The session's base URL (`http://127.0.0.1:<port>/s/<id>/v1.1`) |
| `$mockSessionUrl` | The session's URL without the version path (`http://127.0.0.1:<port>/s/<id>`) |
| `$closedPortBaseUrl` | A base URL on a closed loopback port (`GET /_mock/closed-port`) |
| `$redirectTargetUrl` | A URL on another host name of the same server; a request to it fails the session |
| `$mockProxyUrl` | The server's own URL, for `HTTPS_PROXY` |
| `$uuid4` | Any lowercase UUID v4 |
| `$any` | Any value |
| `$absent` | The key is absent or null |

A `baseUrl` or `env` value may start with `$mockBaseUrl` or `$mockSessionUrl` and continue with literal text; the runner replaces the placeholder, keeps the text, and the session serves that path with one trailing slash removed as the SDK removes it. In process the runner picks its own URLs of the same shape. A request's `path` is after that base URL.

### Construction, arguments and forms

- When `expect.construct` is an error, construction must raise it and the runner stops. Construction-only scenarios use one `helper.newIdempotencyKey` step (sends nothing).
- Step arguments use concept input names (`terms`, `searchId`, `coordinates` as `{latitude, longitude}`, `idempotencyKey`, `language`, `region`, `depth`, `fresh`, `notifyWebhooks`, `page`, `count`). `waitTimeout`/`deadline` are `{"seconds": n}`; deadline counts from call start (the `deadline` option in PHP, sync Python, Rust; context deadline in Go).
- Tagged values: `{"$number": "NaN"|"Infinity"|"-Infinity"}` (including duration `seconds`) and, Python only, `{"$set": [...]}`/`{"$frozenset": [...]}`. A string `terms` is one bare term.
- A step may call `method.close` (Python only), closing the client and returning nothing.
- An `InvalidArgumentError`'s `argument` matches literal text, a `{concept}` placeholder filled from names, or `{"pattern": regex}` for parameters without a row.
- `secretsAbsent` on a value/construction means keys appear in none of its string/debug/JSON/serialised forms ("Configuration and secrets"); on an error it covers the cause chain.
- `stringFormsOmit` names fields whose values must not appear in string/debug/repr forms: PHP `(string)` where Stringable, `print_r`, `var_dump`; TypeScript `String()`, `util.inspect`; .NET `ToString()` and debugger display; Python `str()`, `repr()`; Rust `{:?}` and `Display` where implemented; Go `%v`, `%+v`, `%#v`.
- `client.options.httpClient` names the injected client (schema lists values): `default-with-headers` is the stack default with `User-Agent: injected-client/1.0` and `Accept: text/html` where supported (Guzzle, Symfony, httpx2, .NET); SDK headers replace them, each sent once. `marker-header` wraps the transport so every request carries `X-Injected-Client: 1`.
- `filler-html` is `<html><body>` plus repeated `<p>Bad gateway.</p>` cut at `bytes`; `filler-bytes` is `bytes` bytes of `x`. In-process runners build the same bytes.

### Normalised values

Runners compare outcomes against a normalised dump:

- Models are JSON objects with the concept field names of `spec/models.json` (camelCase), nested the same way. Helpers appear as fields: `isComplete`/`isDeleted` on Search, `isDeleted` on SearchSummary, `isSuccess` on Query, and `resultsDepthFirst` on Search/Query/Result as lists of `position` arrays in pre-order ("Names"). Nullable fields are always present, null when unset, so `$absent` matches null.
- Error `searchInputs` dumps flat in every language: `terms`, then `language`, `region`, `depth`, `fresh`, `notifyWebhooks`, `coordinates`, each as set or absent/null. PHP, TypeScript, .NET and Go flatten `options`; Python and Rust are already flat. The idempotency key is never in it.
- `meta` is compared through the outcome, not the value. Times are RFC 3339 UTC with `Z`, millisecond-truncated, no fraction or trailing zeros (`12:00:00.125Z`, `12:00:00.5Z`); durations are seconds; enums are raw strings.
- Returns: `deleteSearch` its ResponseMeta; `iterateSearches` the yielded items; `newIdempotencyKey` a string; `verifyWebhook` the event; `signWebhookForTesting` lowercase header names; `sampleWebhookBody` `{"sha256": ...}` (lowercase hex; Rust hashes the constant's UTF-8 bytes).
- Construction dumps `{"environment": ..., "baseUrl": ..., "defaults": {...}}`: base URL sent to, null for unknown environment (Go `""` as null), and the constructed client's resolved options via an internal seam (never module constants): every option with a default, every limit, and `iterateSearchesCount`, keyed by name, durations in seconds. `tools/references.py` checks dumps against `defaults.json`.
- Partial match checks every expected key recursively; lists must have equal length and match element-wise; `$uuid4`/`$any`/`$absent` match as in the placeholder table.

### Runners

SDKs have internal seams for transport, clock, sleep, randomness and key generation; only the transport is public. The transport seam takes each attempt's time-to-headers limit as a duration and returns a streaming body, so the body inactivity limit and `truncated-body` fault work in process; a Go SDK never expresses `requestTimeout` as a context deadline, which would cut the body read.

A runner builds each client through the public constructor, or `fromEnv()` for an environment-built scenario, passing only scenario-stated options; seams attach through the internal API. It never supplies a default itself, so omitted options test the constructor's default. Scenarios run in process on virtual time, then once through the mock server (the socket pass, in one matrix cell on the newest runtime), except `in-process` scenarios; `wire-only` scenarios and wire cases run only through the server, in every matrix cell. The socket pass keeps the virtual clock and sleep seams; the server checks order, method, path, query, headers and body, sends `Date` per the scenario's timing, and doesn't check windows or time-to-headers. In-process runners synthesise `Date` by the same rule and omit it when `omitHeaders` lists `Date`.

A runner fails on an unknown field or step kind, an unconsumed reply or an unexpected request; a cancelled step excuses neither. In process it also checks the socket-pass wire rules: exact query; each required header sent once and forbidden headers absent; each request's `Idempotency-Key` (same across `sameIdempotencyKeyAs`, different across `distinctIdempotencyKeys`); `exactlyOnce` headers; and no sentence repeated in a message. Negative-control matcher checks live in `scenarios/checker-vectors.json`, fed to each runner's matcher in a unit test (`tools/checker_vectors.py` is the reference).

It writes a results file:

```json
{
  "sdk": "python",
  "sdkVersion": "1.0.0b1",
  "contract": "contract-v1.1.3",
  "contractCommit": "0123456789abcdef0123456789abcdef01234567",
  "runtime": "CPython 3.15.2",
  "results": {
    "operations/get-account": { "status": "passed", "pass": ["in-process", "socket"] },
    "wire/compressed-body#zstd": { "status": "not-applicable", "reason": "httpx2 doesn't ask for zstd on this runtime" }
  }
}
```

`python tools/check_results.py <results.json> --language <lang> --skips <skips.json> --sdk-version <v> --contract <tag> [--socket-pass]` checks it against the manifest. Cases report per case (`id#case`); every `webhooks/vectors/` file also reports as `webhook-vector/<name>` with the `in-process` pass. `onlyFor` narrows languages; skips work like scenario skips.

A `passed` result may carry an in-process `trace` for the cross-SDK review (`tools/review_artefacts.py traces`): `elapsed` and each request's `at` are virtual seconds from the first step start, rounded to two decimals (from the lane start for lane requests); `request` is method, space, path after the base URL path, query keys sorted; `steps` maps each step to `{"ok": true}`, `{"cancelled": true}`, or the error-class name with `retryable` and `attempts`. A trace is optional until every SDK writes one; then it writes one for every in-process `passed` result; the review reports differing traces as advisory. The file's `sdk`, `sdkVersion`, `contract` must match the flags; optional `contractCommit` is the 40-hex commit run. Every scenario or case for the language must be reported; a negative control must fail with a `reason`; any other `failed` fails; each result lists its passes, needing `in-process` unless `wire-only`, `socket` for `wire-only`, and, under `--socket-pass`, `socket` for non-`in-process`/`local`; skips need a committed reason, and none are allowed from 1.0.0. A runtime condition that doesn't hold leaves out only the passes it affects, with reasons (the whole result is `not-applicable` when every needed pass is affected), otherwise listing omitted passes in `notApplicable`. A negative control is never not-applicable and has no `requires`. Outside CI, scenario tests skip with a message to run `git submodule update --init`; in CI an SDK test fails when the conformance directory is empty or holds fewer scenarios than the manifest.

A runner may instead dump raw observations in the format `scenarios/schema/observations.schema.json` ([OBSERVATIONS.md](OBSERVATIONS.md)) and let `tools/check_observations.py` check them into that results file.

A `requires` names one of the conditions below (`contract/requires.json`), which the scenario check holds every `requires` to; a runner decides whether it holds for its stack. The manifest carries a scenario's `requires` on its entry and a case's on the case; a case's doesn't replace the scenario's for other cases, so a runner checks both. It also carries the conditions (`conditions`): passes each may leave out and, where given, the only languages that may claim it, enforced by `tools/check_results.py`. Every condition concerns the real HTTP stack and affects only the socket pass: the in-process transport never resends, never follows redirects, delivers every status and hands over scripted header text. A runner that doesn't know a condition runs the scenario.

### Runtime conditions (generated)

<!-- BEGIN generated: requires -->
| `requires` | Passes it may leave out | Claimed by | Where it doesn't hold |
|---|---|---|---|
| `the HTTP stack doesn't resend a request after a connection reset` | `socket` | any | A stack that resends a request itself after a connection reset ("Retries, timeouts and deadlines"): the server sees more requests than the SDK made attempts. The in-process transport never resends. |
| `the HTTP stack gives the raw Retry-After header text` | `socket` | any | A stack that hands the SDK a parsed or normalised `Retry-After` instead of the header's own text, so an obsolete date form reads as a valid one. The in-process transport hands over the scripted text. |
| `the HTTP stack gives the raw Date header text` | `socket` | .NET | A stack that parses each response header and hands the SDK its canonical form, so an obsolete RFC 850 `Date` reads as a valid IMF-fixdate (.NET Framework's `System.Net.Http`, which has no `NonValidated` view). The in-process transport hands over the scripted text. |
| `the stack's default HTTP client doesn't follow a redirect` | `socket` | any | A default client that follows the 3xx before the SDK sees it (.NET's `HttpClient`). The in-process transport never follows one. |
| `the HTTP stack delivers a 407 response` | `socket` | any | A stack that turns a 407 into a network error before the SDK sees it (Node's `fetch`, per the Fetch spec). The in-process transport delivers it. |
| `the SDK can bound an injected client's time to headers per request` | `socket` | PHP | An injected client whose header phase the SDK can't bound per request: an injected Guzzle 7 client has no header-phase bound except the deadline ("PHP timeout options per client"). |
| `brotli is importable` | `socket` | Python | Python without the brotli decoder, which httpx2 needs to ask for and decode `br`. |
| `httpx2 asks for zstd: Python 3.14 or later, or backports.zstd` | `socket` | Python | Python without a zstd decoder, so httpx2 doesn't ask for `zstd`. |
<!-- END generated: requires -->
### Fixtures

- Provenance: every scenario records `synthetic` (docs or spec section), `server-test` (web repo commit and test) or `recorded-sandbox` (date and exact request); byte-exact bodies record theirs in `scenarios/bodies-provenance.json`.
- `tools/spec.py check` requires `spec/openapi.json` to match `spec/SOURCE.json`, `serverDefaults` pointers to resolve, environment base URLs and key prefixes to match the spec, and `errors.json` types/unmapped to match the spec's `Error` enum.
- `spec/models.json` lists each model's wire fields with type, nullability, always-present flag, concept name and missing-field decode; each SDK contract test compares its models both ways and never parses OpenAPI. `spec/requests.json` gives each request field's JSON type by pointer and each query parameter's, so runners compare bodies without parsing OpenAPI.
- JSON reply bodies for a spec operation/status are validated against a strict overlay of the pinned spec (closed objects; `scenarios/overlay-allow.json` for forward-compatibility cases); expected request bodies against the operation schema. Reply headers are checked both ways against the spec plus standard and security headers (`tools/scenarios.py`); deliberate departures state why in `outsideSpec`.
- `tools/references.py` derives expectations from the script (metadata, IDs, attempts, flags, `retryBefore`, timing windows) and replays retry/bound rules; `tools/decisions.py` adds class/type/status/retryable decisions, key reuse and `async`, async-first checks, `timeToHeaders`, decoded values (`tools/normalise.py`) and vector outcomes; `tools/derive.py` writes what follows for parallel lanes. `elapsed` isn't derived.
- `python tools/fixtures.py` rejects `aa-live-`, non-`example.*` email addresses, and non-synthetic 96-hex values, scanning decoded base64/gzip bodies too. Full predicate lists are in the tool.

### Webhook vectors

`webhooks/vectors/*.json` hold the raw body as base64, signing key, ordered headers, `now`, tolerance, forms that run it (`raw`, `stream`, `request`), body cap, and expected event or error with `reason`. `now` is the scenario clock start, 1796126400, or a fractional value for tolerance-fraction vectors; the runner sets its clock to that number. Bodies are fixtures and a few literals of `tools/vectors.py` encoded by PHP `json_encode`, or recorded v1/v1.1 bodies under `webhooks/bodies/server-test/` with matching SHA-256 provenance. Signatures come from `openssl mac`; `signedWith` records how they were made and the check recomputes them with Python's hmac. v1.1 bodies that verify are validated against the strict spec overlay (except `overlayExempt` vectors that must break it); each v1 vector's expected event must equal its paired v1.1 event with v1 differences: format `v1`; `eventId`/`type`/`environment` null; queries only for `success` searches, every query kept, without results giving null status (`""`) and no results. `WebhookMalformedBodyError` vectors must have bodies decoding rejects. `python tools/vectors.py build` rewrites vectors.

`onlyFor` limits languages (absent: all six). `reads` on a `request` vector sets `chunkBytes`, `maxChunksRead` and `cancelled` (the overload cancels the reader whenever it refuses, including on `Content-Length` over the cap); the check derives `maxChunksRead` as 0 when `Content-Length` is over the cap, else `floor(maxBodyBytes / chunkBytes) + 1`.

### What the mock server can't reach

HTTP/2, TLS and Cloudflare itself. Where the stack exposes it, the sandbox smoke test logs the negotiated HTTP version; HTTP/2 error paths (stream resets) aren't tested in v1.

## Mock server

`mock/server.py` is standard-library Python 3.11+, run on loopback in the tests' container (`python3 mock/server.py --port 0 --port-file <file>`). HTTP/1.1 only; every response has `Connection: close`.

| Route | What it does |
|---|---|
| `POST /_mock/sessions` | `{"scenario": id, "case": name}`, `{"example": name}` or `{"eval": behaviour}`, with an optional `timeScale`, a number in (0, 1] (default 1), that scales the server's real sleeps (`delayHeaders`, `bodyGap`, the timeout fault's hold, an eval session's waits); returns `id`, `prefix`, `baseUrl` and the values of every placeholder ("Placeholders"), `$apiKey` when the scenario's client has a key. Any other body is a 400 |
| `GET /_mock/sessions/{id}` | The verdict: `passed`, `failures`, `unconsumed`, `unchecked` and the requests seen (each with `t` and `duration`); an eval session adds `eval`. An API key never appears in it: the request's own keys and the fixtures' are redacted wherever they occur, in a header, the target, a body or a failure |
| `DELETE /_mock/sessions/{id}` | Forget a session |
| `GET /_mock/closed-port` | A loopback port with nothing listening |
| `GET /_mock/connects`, `DELETE /_mock/connects` | The proxy `CONNECT` lines seen, and clearing them. The list is the server's, not a session's: a CONNECT carries no session, so two runs of `wire/proxy-connect` against one server at once see each other's lines. That scenario only records `proxySawConnect`, so no result depends on it. |
| `POST /_mock/deliver` | Sign and deliver a webhook: `{"url", "signingKey", "kind"}` with kind `valid`, `tampered`, `stale`, `empty`, `other-environment` or `large`, and any other kind refused (`valid`, `tampered` and `stale` take an optional `base64`, the body to sign in place of the recorded valid one; `large` takes `bytes`; the padded body is its own event, its `event_id` differing from the valid delivery's, so a handler that queues each event ID once still queues it); the delivery answers with the handler's `status`, also when the handler answered before the body was sent (a final status to `Expect: 100-Continue`, or a 413 on the `Content-Length`); a delivery that can't connect answers 502 with `error`, and an unknown kind is a 400 |
| `GET /_mock/health` | Liveness |
| `CONNECT host:port` | Recorded, then the connection is closed (the proxy case) |

Deliveries copy production headers, set `Content-Length` (never chunked), send no `Content-Encoding`, and use `Expect: 100-Continue` on bodies of 1 MiB+. Example sessions answer in any order, each route's replies in turn (last repeats), with fixed `Date` `2026-12-01T12:00:00Z` (which their `X-RateLimit-Reset` values assume). Each verdict request carries `t` (seconds from session open) and `duration` (seconds until first reply byte or connection end).

Eval sessions (`{"eval": behaviour}`, for the LLM eval of `llm-eval/PROTOCOL.md`) are unscripted: they answer the five operations by behaviour with real clocks (`timeScale` scales waits). A POST creates once per `Idempotency-Key` and replays after (`Idempotent-Replayed: true`); differing inputs are 422 `idempotency_key_mismatch`, using the server's comparison ("Idempotency keys"). A repeat during a held POST replays too (async at once, sync held). The mock claims the key when creating, so the 409 `idempotency_key_in_progress` is only in scripted scenarios. `async: true` returns the running search; sync waits until completion or the window (`serverSynchronousWait` from `contract/defaults.json`); hangup leaves the search created. Error `status` strings are `contract/errors.json` types. The verdict adds `eval`: `behaviour`, `searchesCreated`, `searchIds`, `keys` (`requests`, `created`), `history.deletable`, and per request `eval` (`created`/`replayed`, `searchId`) and `reply` (`status`/`reset`/`client-gone`).

| Behaviour | What it does |
|---|---|
| `normal` | Searches complete at once |
| `lose-first-response` | The first POST creates its search, then the connection is reset; later POSTs under the key replay it |
| `slow-search` | A search stays running for 45 s; a synchronous POST is held for it |
| `timeout-term` | A search stays running for 12 s; a synchronous POST is held 5 s and answered running |
| `statuses` | The terms `[error]` and `[no_results]` come back with those query statuses |
| `unknown-status` | `GET /search/{id}` answers any ID with status `reviewing` and the queries set |
| `history` | 250 searches in pages of `count`, 32-character IDs; three of every five are older than 30 days (31, 45 and 200 days), two recent (1 and 29 days), some deleted; `DELETE` answers 204 |
| `untyped-500` | Every POST answers an nginx HTML 500 and creates nothing |
| `error-402`, `error-429`, `error-422` | Every request answers that typed error (429 with `Retry-After: 900` and `X-RateLimit-Remaining: 0`) |

## Examples

Every SDK ships the example set with the same names in language casing, plus four short README examples: `search_options` (Search options), `catch_errors` (Errors), `configuration` (Configuration) and `sign_webhook` (Testing, no server). The README's other regions are `quickstart`, `start_and_wait`, `idempotency_key` and the README handler. Each runnable example has `examples/expanded/<name>.json` (source under `examples/src/`) that CI opens in `example` mode with `ALSOASKED_BASE_URL` set to the session base URL; the check is exit code plus an expected-stdout file in the SDK repo.

A reader/coding assistant copies examples as the recommended way. Where an example sets an option only so CI finishes quickly or reaches an error path (`maxRetries`/`maxRetryWait` 0), that line or the one before has a comment saying why and what to use in production. `snippets.py check` fails on a region disabling retries without one.

### Webhook frameworks

Each SDK ships a handler for each framework below (16 across the six SDKs) in `examples/webhooks/<framework>/`. "README" marks the README handler, which gates a release; the others are advisory. Framework limits and check dates are in [DECISIONS.md](DECISIONS.md#webhook-framework-checks).

|  SDK  |  Framework  |  Raw body or form  |  Default body limit and how to raise it  |  Other setting  |
| --- | --- | --- | --- | --- |
|  PHP  |  Laravel (README)  |  `$request->getContent()`, `$request->headers->all()` into `Webhooks::verify()`  |  The global `ValidatePostSize` throws `PostTooLargeException` (413) when `Content-Length` is over PHP `post_max_size`; raise that in php.ini, `.user.ini` or the FPM pool (`PHP_INI_PERDIR`, so not `ini_set()`). PHP itself only warns over the limit and `php://input` still holds the whole body (php-src `main/SAPI.c` at php-8.5.0).  |  CSRF runs only in the `web` group (`PreventRequestForgery`); the route goes in `routes/api.php`, or `preventRequestForgery(except: [...])`; `validateCsrfTokens()` is deprecated on 13.x. Laravel turns CSRF off in tests, so only the mock delivery to the running app catches a missing exemption. `Webhooks::verify()` has no cap, so Laravel's own 413 stands in for `WebhookBodyTooLargeError`.  |
|  PHP  |  Symfony  |  `getContent()`, `headers->all()`  |  None: Symfony 8.2.0 sets no request body limit, and PHP's `post_max_size` doesn't stop `php://input`; the limits are `memory_limit` and the web server's (nginx `client_max_body_size`, 1 MB by default).  |  none  |
|  TypeScript  |  Express (README)  |  `express.raw({type: 'application/json', limit})`  |  `raw` defaults to 100 kb, and its default type is `application/octet-stream`.  |  none  |
|  TypeScript  |  Fastify  |  A scoped `addContentTypeParser('application/json', {parseAs: 'buffer', bodyLimit})`  |  `bodyLimit` defaults to 1 MiB. The scoped parser replaces the built-in JSON parser inside that plugin scope only (Fastify 5.12.8 source).  |  none  |
|  TypeScript  |  Hono  |  Request overload (`c.req.raw`)  |  None: neither Hono nor `@hono/node-server` 2.1.11 sets a default body limit. The SDK cap applies.  |  none  |
|  TypeScript  |  Next.js App Router  |  Request overload (`request`)  |  No `bodyParser` step in route handlers. With a proxy (middleware) configured, Next.js 16.4.6 buffers bodies only up to `experimental.proxyClientMaxBodySize` (10 MB) and cuts the rest, which fails the signature check; raise it. Vercel Functions cap request bodies at 4.5 MB. The SDK cap applies.  |  none  |
|  TypeScript  |  Cloudflare Workers  |  Request overload (`request`)  |  100 MB request body on Free and Pro, 128 MB memory; can't be raised.  |  `notifyWebhooks: false` for large searches.  |
|  .NET  |  ASP.NET Core minimal APIs (README)  |  `Webhooks.VerifyAsync(context.Request.Body, ...)`; `EnableBuffering` only if earlier middleware read the body  |  Kestrel `MaxRequestBodySize` is 30,000,000 bytes (`KestrelServerLimits.cs` at v10.0.0). On a minimal API, `[RequestSizeLimit(n)]` or `[DisableRequestSizeLimit]` on the handler lambda, `.WithMetadata(new RequestSizeLimitAttribute(n))`, and setting `IHttpMaxRequestBodySizeFeature.MaxRequestBodySize` before reading all raise it (a 31 MB body measured: 413 without, 200 with each).  |  none  |
|  Python  |  Django (README)  |  `request.body`  |  `DATA_UPLOAD_MAX_MEMORY_SIZE` is 2,621,440 bytes, checked when `request.body` is read.  |  `@csrf_exempt`; without it the POST gets 403.  |
|  Python  |  Flask  |  `request.get_data()`  |  `MAX_CONTENT_LENGTH` is None (no app limit).  |  none  |
|  Python  |  FastAPI  |  `await request.body()`  |  None by default: Starlette's `Request.body()` and uvicorn 0.55.0 set no limit. Starlette 1.10 and FastAPI 0.165 add an opt-in `max_body_size` that answers 413; leave it off or set it above the largest body.  |  none  |
|  Rust  |  axum (README)  |  `Bytes` plus `HeaderMap`  |  `DefaultBodyLimit` is 2 MB.  |  none  |
|  Rust  |  actix-web  |  `web::Bytes` plus `HttpRequest`  |  `PayloadConfig` is 256 KiB, below the p90 of one depth-3 term.  |  none  |
|  Go  |  `net/http` (README)  |  `VerifyWebhookRequest(r, ...)`  |  No framework limit; the SDK cap applies.  |  none  |
|  Go  |  chi  |  `VerifyWebhookRequest(r, ...)`  |  None: chi v5.5.0 sets no limit; `middleware.RequestSize` is opt-in. The SDK cap applies.  |  none  |
|  Go  |  gin  |  `VerifyWebhookRequest(c.Request, ...)`  |  None: gin v1.12.0 sets no body limit for `c.Request.Body` or its binding helpers; `MaxMultipartMemory` is only the multipart in-memory threshold. The SDK cap applies.  |  none  |

Each handler runs on loopback and the mock server delivers: valid (2xx), tampered (401), stale (401), empty (2xx + log line), other-environment (2xx, ignored), and a body above the framework default limit (2xx, proving the setting was raised) where raisable.

### Job libraries and test transports

The `queue_job` and `testing` examples use:

| SDK | Library | API the example uses |
|---|---|---|
| PHP | laravel/framework 13.44.1 | a job implementing `ShouldQueue` with the `Queueable` trait; the key is a constructor argument, created with `newIdempotencyKey()` when the job is dispatched |
| PHP | symfony/messenger 8.2.0 (needs PHP 8.4.1; the examples run on 8.5) | a message class carrying the key, a handler with `#[AsMessageHandler]` and `__invoke()` |
| TypeScript | bullmq 6.7.10 with ioredis (an optional peer since bullmq 6.1.0) | `Queue.add(name, data, { jobId })` and `new Worker(name, processor, { connection })` |
| .NET | Microsoft.Extensions.Hosting 10.0.15 | a `BackgroundService` reading jobs that carry the key |
| Python | celery 5.7.0 (no type hints; the examples' type checkers need an override) | a task with the key as an argument, created before `apply_async()` |
| Rust | tokio 1.54.1 | `tokio::sync::mpsc::channel` and `tokio::task::JoinSet` |
| Go | the standard library | a buffered channel, `sync.WaitGroup.Go` and `signal.NotifyContext` (errgroup only in the examples module) |

Python unit tests fake HTTP with `httpx2.MockTransport` via `http_client=` (same API from 2.12.0 to 2.16.2).

Decisions settled at the stub step, PHP timeout measurements and webhook framework check dates are in [DECISIONS.md](DECISIONS.md).
