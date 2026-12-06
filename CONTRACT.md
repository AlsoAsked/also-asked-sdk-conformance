# AlsoAsked SDK contract

Contract version: unreleased (v0, before the `contract-v1.0.0` freeze). Spec pin: `spec/SOURCE.json`.

This file is the shared contract of the six AlsoAsked SDKs (PHP, TypeScript, .NET, Python, Rust and Go). Every SDK
is written by hand against it and pins this repository as a git submodule at a tag. The tables marked "generated" come
from `contract/names.json`, `contract/errors.json`, `contract/defaults.json` and `spec/models.json`, which are the
source of truth and the files SDK checks read; `python tools/contract.py check` fails when this file differs from them.
Edit the JSON, then run `python tools/contract.py write`.

Each language keeps its idioms (casing, async style, error mechanism, cancellation). Names and behaviour are otherwise
the same. A cell marked `(p)` is a recommendation that awaits the owner's review before the freeze.

## Versions

A contract change is one commit that updates this file, the JSON sources and the scenarios together, plus a
`CHANGELOG.md` entry. Contract versions are tags in full SemVer, `contract-vX.Y.Z`, from `contract-v1.0.0` at the
freeze.

- Patch: test-only, wording, shared-config or release-script changes. No SDK release is needed; each SDK's next
  release pins it.
- Minor: an addition, such as a new optional behaviour, option, field, error subtype or response enum value. Each SDK
  ships it in at least a minor release.
- Major: an existing call returns or throws something different for the same input, a default changes, or an option
  or field is removed. It is a major release for every SDK.
- Changes are additive where possible, and once any SDK is at 1.0 they must be.

## Names

Methods and fields take the language's casing: snake_case in Python and Rust, PascalCase in .NET and exported Go, an
`Async` suffix on .NET methods that do I/O. Nothing else differs, except the per-language forms the tables record.
A names check in each SDK diffs its exported names against `contract/names.json` in both directions and fails on an
unlisted public member.

- Field names are the mechanical case conversion of the wire names, except the recorded exceptions in "Decoding":
  Account's `web_credits` and `api_credits` become `planCredits` and `payAsYouGoCredits`; `WebhookEvent` is an
  envelope (`event_id` becomes `eventId`, `event_type` becomes `type`, the rest becomes `search`, and `format` is
  derived); `latitude` and `longitude` become one nullable `coordinates`. The child field is `results` everywhere.
- Initialisms: Python, TypeScript and Go type names use all-caps `API` (`APIError`, `APIConnectionError`,
  `APITimeoutError`). Go uses all-caps `URL` and `ID` in every exported name (`WithBaseURL`, `RequestID`, `RequestIDs`,
  `RayID`, `SearchID`, `EventID`). .NET, Rust and PHP use `Api`, `Url` and `Id`. camelCase and snake_case members are
  unchanged (`baseUrl`, `requestId`, `base_url`).
- Where a shared name collides with the language, the table gives the native form: Rust `error_type()` and
  `WebhookEvent.event_type`; .NET `ErrorType` (CA1721); PHP and .NET read the message through `getMessage()` and
  `Exception.Message`.
- Go has no catch-all error type and no `AlsoAskedError`. Responses are `*alsoasked.APIError`, `Err...` sentinels
  serve `errors.Is`, and typed errors that carry data serve `errors.As`.
- `isComplete`, `isDeleted` and `isSuccess` are read-only properties in TypeScript, .NET and Python and methods in
  PHP, Go and Rust. `resultsDepthFirst` is a method everywhere and returns results in pre-order. A Python test asserts
  that each helper is a property, because a bound method is always truthy.
- Durations (`requestTimeout`, `maxRetryWait`, `waitTimeout`) use `time.Duration`, `TimeSpan` and
  `std::time::Duration` in Go, .NET and Rust; PHP and Python take seconds as a number, TypeScript milliseconds. Each
  doc comment names the unit.
- Messages, doc comments and READMEs name calls and inputs in the SDK's own spelling, never the concept name.
- Doc comments of `performSearch` and `startSearch` open with the credit cost: one credit per unique term without
  stored results at depth 1 or 2, four at depth 3, and `fresh` charges every term. On the sandbox every term costs
  sandbox credits whatever `fresh` is, and terms that are equal after the server's trimming count once. The `depth`
  and `fresh` doc comments repeat their part. There is no local cost estimator.
- Each optional input's doc comment states the server default the SDK relies on by leaving it out ("Server
  defaults" below).
- The `idempotencyKey` input sits beside the search inputs, never in a generic options bag. Its doc comment says to
  pass a stored key for the caller's own retries, a queue redelivery or a cron re-run, that a resend must keep the
  same terms in the same order, and that a key reused for a different search gets `IdempotencyKeyMismatchError`.
- Clash check: the "Also defined by" table lists names the standard library and the frameworks each README covers
  also define. The error names stay; README, `llms.txt` and examples catch a clashing class through the package
  namespace (PHP `use AlsoAsked\Api\Exception as AlsoAsked;` then `catch (AlsoAsked\ValidationException $e)`; Python
  `import alsoasked` then `except alsoasked.ValidationError`).

### Names table (generated)

<!-- BEGIN generated: names -->
`(p)` marks a cell that is a recommendation awaiting the owner's review. An empty cell means the member doesn't exist in that language.

#### Client and construction

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `type.AlsoAskedClient` | class | `AlsoAsked\Api\AlsoAskedClient` | `AlsoAskedClient` | `AlsoAsked.AlsoAskedClient` | `alsoasked.AlsoAskedClient` | `alsoasked::Client` | `alsoasked.Client` |
| `type.AsyncAlsoAskedClient` | class |  |  |  | `alsoasked.AsyncAlsoAskedClient` |  |  |
| `ctor.new` | constructor | `new AlsoAskedClient(string $apiKey, ...named client options)` (p) | `new AlsoAskedClient(apiKey: string, options?: ClientOptions)` (p) | `new AlsoAskedClient(string apiKey, AlsoAskedClientOptions? options = null)` (p) | `AlsoAskedClient(api_key: str, *, **client options)` (p) | `Client::new(api_key) -> Result<Client, Error>; Client::builder(api_key) -> ClientBuilder` (p) | `alsoasked.NewClient(apiKey string, opts ...ClientOption)` (*Client, error) (p) |
| `ctor.fromEnv` | static method | `AlsoAskedClient::fromEnv(...named client options)` (p) | `AlsoAskedClient.fromEnv(options?: ClientOptions)` (p) | `AlsoAskedClient.FromEnvironmentVariables(AlsoAskedClientOptions? options = null)` | `AlsoAskedClient.from_env(*, **client options)` (p) | `Client::from_env()` (p) | `alsoasked.NewClientFromEnv(opts ...ClientOption)` (*Client, error) (p) |
| `prop.environment` | property | `environment()` (p) | `environment` | `Environment` | `environment` | `environment()` (p) | `Environment()` (p) |
| `method.close` | method | `close()` (p) | `close()` (p) | `Dispose()` (IDisposable) (p) | `close() and context manager` (p) | (drop) (p) | `Close() error` (p) |

#### Client options

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `option.environment` | client option | `environment` | `environment` | `Environment` | `environment` | `ClientBuilder::environment()` (p) | `WithEnvironment()` (p) |
| `option.baseUrl` | client option | `baseUrl` | `baseUrl` | `BaseUrl` | `base_url` | `ClientBuilder::base_url()` (p) | `WithBaseURL()` |
| `option.requestTimeout` | client option | `requestTimeout` | `requestTimeout` | `RequestTimeout` | `request_timeout` | `ClientBuilder::request_timeout()` (p) | `WithRequestTimeout()` (p) |
| `option.maxRetries` | client option | `maxRetries` | `maxRetries` | `MaxRetries` | `max_retries` | `ClientBuilder::max_retries()` (p) | `WithMaxRetries()` (p) |
| `option.maxRetryWait` | client option | `maxRetryWait` | `maxRetryWait` | `MaxRetryWait` | `max_retry_wait` | `ClientBuilder::max_retry_wait()` (p) | `WithMaxRetryWait()` (p) |
| `option.httpClient` | client option | `httpClient` | `httpClient` | `HttpClient` | `http_client` | `ClientBuilder::http_client()` (p) | `WithHTTPClient()` (p) |
| `option.userAgentSuffix` | client option | `userAgentSuffix` | `userAgentSuffix` | `UserAgentSuffix` | `user_agent_suffix` | `ClientBuilder::user_agent_suffix()` (p) | `WithUserAgentSuffix()` (p) |
| `option.maxBodyBytes` | call option |  | `maxBodyBytes` | `maxBodyBytes` |  |  | `WithMaxBodyBytes()` (WebhookOption) (p) |

#### Operations and helpers

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `op.getAccount` | method | `getAccount()` | `getAccount()` | `GetAccountAsync()` | `get_account()` | `get_account()` | `GetAccount()` |
| `op.listSearches` | method | `listSearches()` | `listSearches()` | `ListSearchesAsync()` | `list_searches()` | `list_searches()` | `ListSearches()` |
| `op.getSearch` | method | `getSearch()` | `getSearch()` | `GetSearchAsync()` | `get_search()` | `get_search()` | `GetSearch()` |
| `op.deleteSearch` | method | `deleteSearch()` | `deleteSearch()` | `DeleteSearchAsync()` | `delete_search()` | `delete_search()` | `DeleteSearch()` |
| `op.performSearch` | method | `performSearch()` | `performSearch()` | `PerformSearchAsync()` | `perform_search()` | `perform_search()` | `PerformSearch()` |
| `op.startSearch` | method | `startSearch()` | `startSearch()` | `StartSearchAsync()` | `start_search()` | `start_search()` | `StartSearch()` |
| `helper.waitForSearch` | method | `waitForSearch()` | `waitForSearch()` | `WaitForSearchAsync()` | `wait_for_search()` | `wait_for_search()` | `WaitForSearch()` |
| `helper.iterateSearches` | method | `iterateSearches()` | `iterateSearches()` | `IterateSearchesAsync()` (IAsyncEnumerable) (p) | `iterate_searches()` | `iterate_searches() -> SearchPager` (try_next()) | `IterateSearches()` (iter.Seq2[*SearchSummary, error]) (p) |
| `helper.newIdempotencyKey` | method | `newIdempotencyKey()` | `newIdempotencyKey()` | `NewIdempotencyKey()` | `new_idempotency_key()` | `new_idempotency_key()` | `NewIdempotencyKey()` |

#### Search inputs and call options

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `input.terms` | search input | `$terms` | `terms` | `terms` | `terms` | `terms` | `terms` |
| `input.language` | search input | `SearchOptions::$language` (p) | `language` | `SearchOptions.Language` (p) | `language` | `.language()` (p) | `SearchOptions.Language` (p) |
| `input.region` | search input | `SearchOptions::$region` (p) | `region` | `SearchOptions.Region` (p) | `region` | `.region()` (p) | `SearchOptions.Region` (p) |
| `input.depth` | search input | `SearchOptions::$depth` (p) | `depth` | `SearchOptions.Depth` (p) | `depth` | `.depth()` (p) | `SearchOptions.Depth` (p) |
| `input.fresh` | search input | `SearchOptions::$fresh` (p) | `fresh` | `SearchOptions.Fresh` (p) | `fresh` | `.fresh()` (p) | `SearchOptions.Fresh` (p) |
| `input.notifyWebhooks` | search input | `SearchOptions::$notifyWebhooks` (p) | `notifyWebhooks` | `SearchOptions.NotifyWebhooks` (p) | `notify_webhooks` | `.notify_webhooks()` (p) | `SearchOptions.NotifyWebhooks` (p) |
| `input.coordinates` | search input | `SearchOptions::$coordinates` (p) | `coordinates` | `SearchOptions.Coordinates` (p) | `coordinates` | `.coordinates()` (p) | `SearchOptions.Coordinates` (p) |
| `input.idempotencyKey` | search input | `SearchOptions::$idempotencyKey` (p) | `idempotencyKey` | `SearchOptions.IdempotencyKey` (p) | `idempotency_key` | `.idempotency_key()` (p) | `SearchOptions.IdempotencyKey` (p) |
| `type.SearchOptions` | class | `AlsoAsked\Api\SearchOptions` | `SearchOptions` (type) (p) | `AlsoAsked.SearchOptions` | (keyword arguments) | (request builder) | `alsoasked.SearchOptions` |
| `call.waitTimeout` | call option | `waitTimeout:` (p) | `waitTimeout` | `waitTimeout` (p) | `wait_timeout` | `.wait_timeout()` (p) | `WithWaitTimeout()` (WaitOption) (p) |
| `call.deadline` | call option | `deadline:` (p) | (AbortSignal) | (CancellationToken) | `deadline` (sync client only) (p) | `.deadline()` (p) | (context.Context) |
| `call.cancellation` | call option | (none) | `signal` (p) | `cancellationToken` | (asyncio cancellation) | (drop the future) | `ctx` |

#### Webhooks and testing

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `helper.verifyWebhook` | free function | `Webhooks::verify(string $rawBody, array $headers, string $signingKey): WebhookEvent` | `verifyWebhook(rawBody: Uint8Array, headers, signingKey): Promise<WebhookEvent>` (p) | `Webhooks.Verify(ReadOnlySpan<byte> rawBody, headers, string signingKey)` (p) | `alsoasked.verify_webhook(raw_body: bytes, headers, signing_key)` (p) | `alsoasked::verify_webhook(raw_body: &[u8], headers, signing_key)` (p) | `alsoasked.VerifyWebhook(rawBody []byte, headers http.Header, signingKey string, opts ...WebhookOption)` (p) |
| `helper.verifyWebhook.request` | free function |  | `verifyWebhook(request: WebhookRequest, signingKey, { maxBodyBytes? })` (p) | `Webhooks.VerifyAsync(Stream body, headers, string signingKey, long maxBodyBytes = ..., CancellationToken cancellationToken = default)` (p) |  |  | `alsoasked.VerifyWebhookRequest(r *http.Request, signingKey string, opts ...WebhookOption)` |
| `type.Webhooks` | class | `AlsoAsked\Api\Webhooks` |  | `AlsoAsked.Webhooks` |  |  |  |
| `helper.signWebhookForTesting` | free function | `AlsoAsked\Api\Testing\WebhookSigner::sign($rawBody, $signingKey, $timestamp)` (p) | `signWebhookForTesting() from 'alsoasked/testing'` | `AlsoAsked.Testing.WebhookSigner.SignWebhookForTesting()` (p) | `alsoasked.testing.sign_webhook_for_testing()` | `alsoasked::testing::sign_webhook_for_testing()` | `alsoaskedtest.SignWebhookForTesting()` |
| `module.testing` | module | `AlsoAsked\Api\Testing\WebhookSigner` | `alsoasked/testing` | `AlsoAsked.Testing` | `alsoasked.testing` | `alsoasked::testing` | `github.com/AlsoAsked/also-asked-go/alsoaskedtest` |

#### Models

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `model.Search` | model | `AlsoAsked\Api\Model\Search` (p) | `Search` | `AlsoAsked.Search` | `alsoasked.Search` | `alsoasked::Search` | `alsoasked.Search` |
| `model.SearchSummary` | model | `AlsoAsked\Api\Model\SearchSummary` (p) | `SearchSummary` | `AlsoAsked.SearchSummary` | `alsoasked.SearchSummary` | `alsoasked::SearchSummary` | `alsoasked.SearchSummary` |
| `model.SearchPage` | model | `AlsoAsked\Api\Model\SearchPage` (p) | `SearchPage` | `AlsoAsked.SearchPage` | `alsoasked.SearchPage` | `alsoasked::SearchPage` | `alsoasked.SearchPage` |
| `model.Query` | model | `AlsoAsked\Api\Model\Query` (p) | `Query` | `AlsoAsked.Query` | `alsoasked.Query` | `alsoasked::Query` | `alsoasked.Query` |
| `model.Result` | model | `AlsoAsked\Api\Model\Result` (p) | `Result` | `AlsoAsked.Result` | `alsoasked.Result` | `alsoasked::SearchResult` | `alsoasked.Result` |
| `model.Account` | model | `AlsoAsked\Api\Model\Account` (p) | `Account` | `AlsoAsked.Account` | `alsoasked.Account` | `alsoasked::Account` | `alsoasked.Account` |
| `model.WebhookEvent` | model | `AlsoAsked\Api\Model\WebhookEvent` (p) | `WebhookEvent` | `AlsoAsked.WebhookEvent` | `alsoasked.WebhookEvent` | `alsoasked::WebhookEvent` | `alsoasked.WebhookEvent` |
| `model.Coordinates` | model | `AlsoAsked\Api\Model\Coordinates` (p) | `Coordinates` | `AlsoAsked.Coordinates` | `alsoasked.Coordinates` | `alsoasked::Coordinates` | `alsoasked.Coordinates` |
| `model.RateLimit` | model | `AlsoAsked\Api\Model\RateLimit` (p) | `RateLimit` | `AlsoAsked.RateLimit` | `alsoasked.RateLimit` | `alsoasked::RateLimit` | `alsoasked.RateLimit` |
| `model.FieldError` | model | `AlsoAsked\Api\Model\FieldError` (p) | `FieldError` | `AlsoAsked.FieldError` | `alsoasked.FieldError` | `alsoasked::FieldError` | `alsoasked.FieldError` |
| `model.ResponseMeta` | model | `AlsoAsked\Api\Model\ResponseMeta` (p) | `ResponseMeta` | `AlsoAsked.ResponseMeta` | `alsoasked.ResponseMeta` | `alsoasked::ResponseMeta` | `alsoasked.ResponseMeta` |

#### Model fields

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `field.Search.id` | property | `id` | `id` | `Id` | `id` | `id` | `ID` |
| `field.Search.language` | property | `language` | `language` | `Language` | `language` | `language` | `Language` |
| `field.Search.region` | property | `region` | `region` | `Region` | `region` | `region` | `Region` |
| `field.Search.coordinates` | property | `coordinates` | `coordinates` | `Coordinates` | `coordinates` | `coordinates` | `Coordinates` |
| `field.Search.status` | property | `status` | `status` | `Status` | `status` | `status` | `Status` |
| `field.Search.deleted` | property | `deleted` | `deleted` | `Deleted` | `deleted` | `deleted` | `Deleted` |
| `field.Search.depth` | property | `depth` | `depth` | `Depth` | `depth` | `depth` | `Depth` |
| `field.Search.cached` | property | `cached` | `cached` | `Cached` | `cached` | `cached` | `Cached` |
| `field.Search.createdAt` | property | `createdAt` | `createdAt` | `CreatedAt` | `created_at` | `created_at` | `CreatedAt` |
| `field.Search.updatedAt` | property | `updatedAt` | `updatedAt` | `UpdatedAt` | `updated_at` | `updated_at` | `UpdatedAt` |
| `field.Search.cachedAt` | property | `cachedAt` | `cachedAt` | `CachedAt` | `cached_at` | `cached_at` | `CachedAt` |
| `field.Search.queries` | property | `queries` | `queries` | `Queries` | `queries` | `queries` | `Queries` |
| `field.Search.meta` | property | `meta` | `meta` | `Meta` | `meta` | `meta` | `Meta` |
| `field.SearchSummary.id` | property | `id` | `id` | `Id` | `id` | `id` | `ID` |
| `field.SearchSummary.language` | property | `language` | `language` | `Language` | `language` | `language` | `Language` |
| `field.SearchSummary.region` | property | `region` | `region` | `Region` | `region` | `region` | `Region` |
| `field.SearchSummary.coordinates` | property | `coordinates` | `coordinates` | `Coordinates` | `coordinates` | `coordinates` | `Coordinates` |
| `field.SearchSummary.status` | property | `status` | `status` | `Status` | `status` | `status` | `Status` |
| `field.SearchSummary.deleted` | property | `deleted` | `deleted` | `Deleted` | `deleted` | `deleted` | `Deleted` |
| `field.SearchSummary.depth` | property | `depth` | `depth` | `Depth` | `depth` | `depth` | `Depth` |
| `field.SearchSummary.cached` | property | `cached` | `cached` | `Cached` | `cached` | `cached` | `Cached` |
| `field.SearchSummary.createdAt` | property | `createdAt` | `createdAt` | `CreatedAt` | `created_at` | `created_at` | `CreatedAt` |
| `field.SearchSummary.updatedAt` | property | `updatedAt` | `updatedAt` | `UpdatedAt` | `updated_at` | `updated_at` | `UpdatedAt` |
| `field.SearchSummary.cachedAt` | property | `cachedAt` | `cachedAt` | `CachedAt` | `cached_at` | `cached_at` | `CachedAt` |
| `field.SearchSummary.terms` | property | `terms` | `terms` | `Terms` | `terms` | `terms` | `Terms` |
| `field.SearchPage.results` | property | `results` | `results` | `Results` | `results` | `results` | `Results` |
| `field.SearchPage.total` | property | `total` | `total` | `Total` | `total` | `total` | `Total` |
| `field.SearchPage.page` | property | `page` | `page` | `Page` | `page` | `page` | `Page` |
| `field.SearchPage.meta` | property | `meta` | `meta` | `Meta` | `meta` | `meta` | `Meta` |
| `field.Query.term` | property | `term` | `term` | `Term` | `term` | `term` | `Term` |
| `field.Query.status` | property | `status` | `status` | `Status` | `status` | `status` | `Status` |
| `field.Query.languageFallback` | property | `languageFallback` | `languageFallback` | `LanguageFallback` | `language_fallback` | `language_fallback` | `LanguageFallback` |
| `field.Query.regionFallback` | property | `regionFallback` | `regionFallback` | `RegionFallback` | `region_fallback` | `region_fallback` | `RegionFallback` |
| `field.Query.results` | property | `results` | `results` | `Results` | `results` | `results` | `Results` |
| `field.Result.question` | property | `question` | `question` | `Question` | `question` | `question` | `Question` |
| `field.Result.position` | property | `position` | `position` | `Position` | `position` | `position` | `Position` |
| `field.Result.answerExcerpt` | property | `answerExcerpt` | `answerExcerpt` | `AnswerExcerpt` | `answer_excerpt` | `answer_excerpt` | `AnswerExcerpt` |
| `field.Result.answerHref` | property | `answerHref` | `answerHref` | `AnswerHref` | `answer_href` | `answer_href` | `AnswerHref` |
| `field.Result.answerPageTitle` | property | `answerPageTitle` | `answerPageTitle` | `AnswerPageTitle` | `answer_page_title` | `answer_page_title` | `AnswerPageTitle` |
| `field.Result.aiOverview` | property | `aiOverview` | `aiOverview` | `AiOverview` | `ai_overview` | `ai_overview` | `AiOverview` |
| `field.Result.aiOverviewHrefs` | property | `aiOverviewHrefs` | `aiOverviewHrefs` | `AiOverviewHrefs` | `ai_overview_hrefs` | `ai_overview_hrefs` | `AiOverviewHrefs` |
| `field.Result.aiOverviewPageTitles` | property | `aiOverviewPageTitles` | `aiOverviewPageTitles` | `AiOverviewPageTitles` | `ai_overview_page_titles` | `ai_overview_page_titles` | `AiOverviewPageTitles` |
| `field.Result.results` | property | `results` | `results` | `Results` | `results` | `results` | `Results` |
| `field.Account.id` | property | `id` | `id` | `Id` | `id` | `id` | `ID` |
| `field.Account.name` | property | `name` | `name` | `Name` | `name` | `name` | `Name` |
| `field.Account.email` | property | `email` | `email` | `Email` | `email` | `email` | `Email` |
| `field.Account.planType` | property | `planType` | `planType` | `PlanType` | `plan_type` | `plan_type` | `PlanType` |
| `field.Account.credits` | property | `credits` | `credits` | `Credits` | `credits` | `credits` | `Credits` |
| `field.Account.planCredits` | property | `planCredits` | `planCredits` | `PlanCredits` | `plan_credits` | `plan_credits` | `PlanCredits` |
| `field.Account.payAsYouGoCredits` | property | `payAsYouGoCredits` | `payAsYouGoCredits` | `PayAsYouGoCredits` | `pay_as_you_go_credits` | `pay_as_you_go_credits` | `PayAsYouGoCredits` |
| `field.Account.creditsResetAt` | property | `creditsResetAt` | `creditsResetAt` | `CreditsResetAt` | `credits_reset_at` | `credits_reset_at` | `CreditsResetAt` |
| `field.Account.registeredAt` | property | `registeredAt` | `registeredAt` | `RegisteredAt` | `registered_at` | `registered_at` | `RegisteredAt` |
| `field.Account.meta` | property | `meta` | `meta` | `Meta` | `meta` | `meta` | `Meta` |
| `field.WebhookEvent.eventId` | property | `eventId` | `eventId` | `EventId` | `event_id` | `event_id` | `EventID` |
| `field.WebhookEvent.format` | property | `format` | `format` | `Format` | `format` | `format` | `Format` |
| `field.WebhookEvent.type` | property | `type` | `type` | `Type` | `type` | `event_type` | `Type` |
| `field.WebhookEvent.environment` | property | `environment` | `environment` | `Environment` | `environment` | `environment` | `Environment` |
| `field.WebhookEvent.search` | property | `search` | `search` | `Search` | `search` | `search` | `Search` |
| `field.Coordinates.latitude` | property | `latitude` | `latitude` | `Latitude` | `latitude` | `latitude` | `Latitude` |
| `field.Coordinates.longitude` | property | `longitude` | `longitude` | `Longitude` | `longitude` | `longitude` | `Longitude` |
| `field.RateLimit.limit` | property | `limit` | `limit` | `Limit` | `limit` | `limit` | `Limit` |
| `field.RateLimit.remaining` | property | `remaining` | `remaining` | `Remaining` | `remaining` | `remaining` | `Remaining` |
| `field.RateLimit.resetAt` | property | `resetAt` | `resetAt` | `ResetAt` | `reset_at` | `reset_at` | `ResetAt` |
| `field.FieldError.field` | property | `field` | `field` | `Field` | `field` | `field` | `Field` |
| `field.FieldError.message` | property | `message` | `message` | `Message` | `message` | `message` | `Message` |
| `field.ResponseMeta.requestId` | property | `requestId` | `requestId` | `RequestId` | `request_id` | `request_id` | `RequestID` |
| `field.ResponseMeta.rayId` | property | `rayId` | `rayId` | `RayId` | `ray_id` | `ray_id` | `RayID` |
| `field.ResponseMeta.credits` | property | `credits` | `credits` | `Credits` | `credits` | `credits` | `Credits` |
| `field.ResponseMeta.rateLimit` | property | `rateLimit` | `rateLimit` | `RateLimit` | `rate_limit` | `rate_limit` | `RateLimit` |
| `field.ResponseMeta.idempotencyKey` | property | `idempotencyKey` | `idempotencyKey` | `IdempotencyKey` | `idempotency_key` | `idempotency_key` | `IdempotencyKey` |
| `field.ResponseMeta.replayed` | property | `replayed` | `replayed` | `Replayed` | `replayed` | `replayed` | `Replayed` |

#### Model helpers

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `helper.Search.isComplete` | read-only property | `isComplete()` | `isComplete` | `IsComplete` | `is_complete` | `is_complete()` | `IsComplete()` |
| `helper.Search.isDeleted` | read-only property | `isDeleted()` | `isDeleted` | `IsDeleted` | `is_deleted` | `is_deleted()` | `IsDeleted()` |
| `helper.SearchSummary.isDeleted` | read-only property | `isDeleted()` | `isDeleted` | `IsDeleted` | `is_deleted` | `is_deleted()` | `IsDeleted()` |
| `helper.Query.isSuccess` | read-only property | `isSuccess()` | `isSuccess` | `IsSuccess` | `is_success` | `is_success()` | `IsSuccess()` |
| `helper.Search.resultsDepthFirst` | method | `resultsDepthFirst()` | `resultsDepthFirst()` | `ResultsDepthFirst()` | `results_depth_first()` | `results_depth_first()` | `ResultsDepthFirst()` |
| `helper.Query.resultsDepthFirst` | method | `resultsDepthFirst()` | `resultsDepthFirst()` | `ResultsDepthFirst()` | `results_depth_first()` | `results_depth_first()` | `ResultsDepthFirst()` |
| `helper.Result.resultsDepthFirst` | method | `resultsDepthFirst()` | `resultsDepthFirst()` | `ResultsDepthFirst()` | `results_depth_first()` | `results_depth_first()` | `ResultsDepthFirst()` |

#### Enums and constants

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `enum.SearchStatus` | enum | `AlsoAsked\Api\Enum\SearchStatus` (p) | `SearchStatus` | `AlsoAsked.SearchStatus` | `alsoasked.SearchStatus` | `alsoasked::SearchStatus` | `alsoasked.SearchStatus` |
| `enum.QueryStatus` | enum | `AlsoAsked\Api\Enum\QueryStatus` (p) | `QueryStatus` | `AlsoAsked.QueryStatus` | `alsoasked.QueryStatus` | `alsoasked::QueryStatus` | `alsoasked.QueryStatus` |
| `enum.WebhookEventType` | enum | `AlsoAsked\Api\Enum\WebhookEventType` (p) | `WebhookEventType` | `AlsoAsked.WebhookEventType` | `alsoasked.WebhookEventType` | `alsoasked::WebhookEventType` | `alsoasked.WebhookEventType` |
| `enum.Environment` | enum | `AlsoAsked\Api\Enum\Environment` (p) | `Environment` | `AlsoAsked.ApiEnvironment` (p) | `alsoasked.Environment` | `alsoasked::Environment` | `alsoasked.Environment` |
| `enum.PlanType` | enum | `AlsoAsked\Api\Enum\PlanType` (p) | `PlanType` | `AlsoAsked.PlanType` | `alsoasked.PlanType` | `alsoasked::PlanType` | `alsoasked.PlanType` |
| `enum.WebhookFormat` | enum | `AlsoAsked\Api\Enum\WebhookFormat` (p) | `WebhookFormat` | `AlsoAsked.WebhookFormat` | `alsoasked.WebhookFormat` | `alsoasked::WebhookFormat` | `alsoasked.WebhookFormat` |
| `enum.WebhookVerificationReason` | enum | `AlsoAsked\Api\Enum\WebhookVerificationReason` (p) | `WebhookVerificationReason` | `AlsoAsked.WebhookVerificationReason` | `alsoasked.WebhookVerificationReason` | `alsoasked::WebhookVerificationReason` | `alsoasked.WebhookVerificationReason` |
| `enum.Language` | enum | `AlsoAsked\Api\Enum\Language` (p) | `Language` | `AlsoAsked.Language` | `alsoasked.Language` | `alsoasked::Language` | `alsoasked.Language` |
| `enum.Region` | enum | `AlsoAsked\Api\Enum\Region` (p) | `Region` | `AlsoAsked.Region` | `alsoasked.Region` | `alsoasked::Region` | `alsoasked.Region` |
| `const.locale` | constant form | `Language::ZhCN, Region::Gb` (enum cases) (p) | `Language.ZH_CN, Region.GB` | `Language.ZhCN, Region.Gb` (p) | `Language.ZH_CN, Region.GB` | `Language::ZH_CN or Language::ZhCn` (picked at the stub step) (p) | `alsoasked.LanguageZhCN, alsoasked.RegionGB` |
| `const.enumValue` | constant form | `SearchStatus::Success / $search->status->is(SearchStatus::Success)` (p) | `SearchStatus.SUCCESS` (p) | `SearchStatus.Success` (p) | `SearchStatus.SUCCESS` (p) | `SearchStatus::Success` (p) | `alsoasked.SearchStatusSuccess` (p) |

#### Errors

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `error.AlsoAskedError` | error class | `AlsoAsked\Api\Exception\AlsoAskedException` | `AlsoAskedError` | `AlsoAsked.AlsoAskedException` | `alsoasked.AlsoAskedError` | `alsoasked::Error` (p) | (none: no catch-all type) (p) |
| `error.ConfigurationError` | error class | `AlsoAsked\Api\Exception\ConfigurationException` | `ConfigurationError` | `AlsoAsked.ConfigurationException` | `alsoasked.ConfigurationError` | `ErrorKind::Configuration` (p) | `*alsoasked.ConfigurationError` (p) |
| `error.InvalidArgumentError` | error class | `AlsoAsked\Api\Exception\InvalidArgumentException` | `InvalidArgumentError` | `AlsoAsked.InvalidArgumentException` | `alsoasked.InvalidArgumentError` | `ErrorKind::InvalidArgument` (p) | `*alsoasked.InvalidArgumentError` (p) |
| `error.ApiError` | error class | `AlsoAsked\Api\Exception\ApiException` | `APIError` | `AlsoAsked.ApiException` | `alsoasked.APIError` | `ErrorKind::Api` (p) | `*alsoasked.APIError` (p) |
| `error.AuthenticationError` | error class | `AlsoAsked\Api\Exception\AuthenticationException` | `AuthenticationError` | `AlsoAsked.AuthenticationException` | `alsoasked.AuthenticationError` | `ErrorKind::Authentication` (p) | `alsoasked.ErrAuthentication` (errors.Is on *APIError) (p) |
| `error.InsufficientPlanError` | error class | `AlsoAsked\Api\Exception\InsufficientPlanException` | `InsufficientPlanError` | `AlsoAsked.InsufficientPlanException` | `alsoasked.InsufficientPlanError` | `ErrorKind::InsufficientPlan` (p) | `alsoasked.ErrInsufficientPlan` (errors.Is on *APIError) (p) |
| `error.InsufficientCreditsError` | error class | `AlsoAsked\Api\Exception\InsufficientCreditsException` | `InsufficientCreditsError` | `AlsoAsked.InsufficientCreditsException` | `alsoasked.InsufficientCreditsError` | `ErrorKind::InsufficientCredits` (p) | `alsoasked.ErrInsufficientCredits` (errors.Is on *APIError) (p) |
| `error.BadRequestError` | error class | `AlsoAsked\Api\Exception\BadRequestException` | `BadRequestError` | `AlsoAsked.BadRequestException` | `alsoasked.BadRequestError` | `ErrorKind::BadRequest` (p) | `alsoasked.ErrBadRequest` (errors.Is on *APIError) (p) |
| `error.NotFoundError` | error class | `AlsoAsked\Api\Exception\NotFoundException` | `NotFoundError` | `AlsoAsked.NotFoundException` | `alsoasked.NotFoundError` | `ErrorKind::NotFound` (p) | `alsoasked.ErrNotFound` (errors.Is on *APIError) (p) |
| `error.UnknownEndpointError` | error class | `AlsoAsked\Api\Exception\UnknownEndpointException` | `UnknownEndpointError` | `AlsoAsked.UnknownEndpointException` | `alsoasked.UnknownEndpointError` | `ErrorKind::UnknownEndpoint` (p) | `alsoasked.ErrUnknownEndpoint` (errors.Is on *APIError) (p) |
| `error.MethodNotAllowedError` | error class | `AlsoAsked\Api\Exception\MethodNotAllowedException` | `MethodNotAllowedError` | `AlsoAsked.MethodNotAllowedException` | `alsoasked.MethodNotAllowedError` | `ErrorKind::MethodNotAllowed` (p) | `alsoasked.ErrMethodNotAllowed` (errors.Is on *APIError) (p) |
| `error.ValidationError` | error class | `AlsoAsked\Api\Exception\ValidationException` | `ValidationError` | `AlsoAsked.ValidationException` | `alsoasked.ValidationError` | `ErrorKind::Validation` (p) | `alsoasked.ErrValidation` (errors.Is on *APIError) (p) |
| `error.IdempotencyKeyMismatchError` | error class | `AlsoAsked\Api\Exception\IdempotencyKeyMismatchException` | `IdempotencyKeyMismatchError` | `AlsoAsked.IdempotencyKeyMismatchException` | `alsoasked.IdempotencyKeyMismatchError` | `ErrorKind::IdempotencyKeyMismatch` (p) | `alsoasked.ErrIdempotencyKeyMismatch` (errors.Is on *APIError) (p) |
| `error.RateLimitError` | error class | `AlsoAsked\Api\Exception\RateLimitException` | `RateLimitError` | `AlsoAsked.RateLimitException` | `alsoasked.RateLimitError` | `ErrorKind::RateLimit` (p) | `alsoasked.ErrRateLimit` (errors.Is on *APIError) (p) |
| `error.ServerError` | error class | `AlsoAsked\Api\Exception\ServerException` | `ServerError` | `AlsoAsked.ServerException` | `alsoasked.ServerError` | `ErrorKind::Server` (p) | `alsoasked.ErrServer` (errors.Is on *APIError) (p) |
| `error.UnexpectedResponseError` | error class | `AlsoAsked\Api\Exception\UnexpectedResponseException` | `UnexpectedResponseError` | `AlsoAsked.UnexpectedResponseException` | `alsoasked.UnexpectedResponseError` | `ErrorKind::UnexpectedResponse` (p) | `*alsoasked.UnexpectedResponseError` (p) |
| `error.ApiConnectionError` | error class | `AlsoAsked\Api\Exception\ApiConnectionException` | `APIConnectionError` | `AlsoAsked.ApiConnectionException` | `alsoasked.APIConnectionError` | `ErrorKind::ApiConnection` (p) | `*alsoasked.APIConnectionError` (p) |
| `error.ApiTimeoutError` | error class | `AlsoAsked\Api\Exception\ApiTimeoutException` | `APITimeoutError` | `AlsoAsked.ApiTimeoutException` | `alsoasked.APITimeoutError` | `ErrorKind::ApiTimeout` (p) | `*alsoasked.APITimeoutError` (p) |
| `error.SearchOutcomeUnknownError` | error class | `AlsoAsked\Api\Exception\SearchOutcomeUnknownException` | `SearchOutcomeUnknownError` | `AlsoAsked.SearchOutcomeUnknownException` | `alsoasked.SearchOutcomeUnknownError` | `ErrorKind::SearchOutcomeUnknown` (p) | `*alsoasked.SearchOutcomeUnknownError` (p) |
| `error.SearchWaitTimeoutError` | error class | `AlsoAsked\Api\Exception\SearchWaitTimeoutException` | `SearchWaitTimeoutError` | `AlsoAsked.SearchWaitTimeoutException` | `alsoasked.SearchWaitTimeoutError` | `ErrorKind::SearchWaitTimeout` (p) | `*alsoasked.SearchWaitTimeoutError` (p) |
| `error.SearchDeletedError` | error class | `AlsoAsked\Api\Exception\SearchDeletedException` | `SearchDeletedError` | `AlsoAsked.SearchDeletedException` | `alsoasked.SearchDeletedError` | `ErrorKind::SearchDeleted` (p) | `*alsoasked.SearchDeletedError` (p) |
| `error.WebhookVerificationError` | error class | `AlsoAsked\Api\Exception\WebhookVerificationException` | `WebhookVerificationError` | `AlsoAsked.WebhookVerificationException` | `alsoasked.WebhookVerificationError` | `ErrorKind::WebhookVerification` (p) | `*alsoasked.WebhookVerificationError` (p) |
| `error.WebhookMalformedBodyError` | error class | `AlsoAsked\Api\Exception\WebhookMalformedBodyException` | `WebhookMalformedBodyError` | `AlsoAsked.WebhookMalformedBodyException` | `alsoasked.WebhookMalformedBodyError` | `ErrorKind::WebhookMalformedBody` (p) | `*alsoasked.WebhookMalformedBodyError` (p) |
| `error.WebhookBodyTooLargeError` | error class | `AlsoAsked\Api\Exception\WebhookBodyTooLargeException` | `WebhookBodyTooLargeError` | `AlsoAsked.WebhookBodyTooLargeException` | `alsoasked.WebhookBodyTooLargeError` | `ErrorKind::WebhookBodyTooLarge` (p) | `*alsoasked.WebhookBodyTooLargeError` (p) |

#### Error fields

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `errorField.type` | error field | `type` | `type` | `ErrorType` | `type` | `error_type()` | `Type` |
| `errorField.statusCode` | error field | `statusCode` | `statusCode` | `StatusCode` | `status_code` | `status_code()` (p) | `StatusCode` (p) |
| `errorField.message` | error field | `getMessage()` | `message` | `Message` (inherited) | `message` | `to_string()` (Display) | `Error()` |
| `errorField.fieldErrors` | error field | `fieldErrors` | `fieldErrors` | `FieldErrors` | `field_errors` | `field_errors()` (p) | `FieldErrors` (p) |
| `errorField.requestId` | error field | `requestId` | `requestId` | `RequestId` | `request_id` | `request_id()` (p) | `RequestID` (p) |
| `errorField.rayId` | error field | `rayId` | `rayId` | `RayId` | `ray_id` | `ray_id()` (p) | `RayID` (p) |
| `errorField.requestIds` | error field | `requestIds` | `requestIds` | `RequestIds` | `request_ids` | `request_ids()` (p) | `RequestIDs` (p) |
| `errorField.rayIds` | error field | `rayIds` | `rayIds` | `RayIds` | `ray_ids` | `ray_ids()` (p) | `RayIDs` (p) |
| `errorField.attempts` | error field | `attempts` | `attempts` | `Attempts` | `attempts` | `attempts()` (p) | `Attempts` (p) |
| `errorField.retryAfter` | error field | `retryAfter` | `retryAfter` | `RetryAfter` | `retry_after` | `retry_after()` (p) | `RetryAfter` (p) |
| `errorField.rateLimit` | error field | `rateLimit` | `rateLimit` | `RateLimit` | `rate_limit` | `rate_limit()` (p) | `RateLimit` (p) |
| `errorField.credits` | error field | `credits` | `credits` | `Credits` | `credits` | `credits()` (p) | `Credits` (p) |
| `errorField.idempotencyKey` | error field | `idempotencyKey` | `idempotencyKey` | `IdempotencyKey` | `idempotency_key` | `idempotency_key()` (p) | `IdempotencyKey` (p) |
| `errorField.retryable` | error field | `retryable` | `retryable` | `Retryable` | `retryable` | `is_retryable()` (p) | `Retryable` (p) |
| `errorField.contentType` | error field | `contentType` | `contentType` | `ContentType` | `content_type` | `content_type()` (p) | `ContentType` (p) |
| `errorField.bodyExcerpt` | error field | `bodyExcerpt` | `bodyExcerpt` | `BodyExcerpt` | `body_excerpt` | `body_excerpt()` (p) | `BodyExcerpt` (p) |
| `errorField.searchId` | error field | `searchId` | `searchId` | `SearchId` | `search_id` | `search_id()` (p) | `SearchID` (p) |
| `errorField.page` | error field | `page` | `page` | `Page` | `page` | `page()` (p) | `Page` (p) |
| `errorField.searchInputs` | error field | `searchInputs` (p) | `searchInputs` (p) | `SearchInputs` (p) | `search_inputs` (p) | `search_inputs()` (p) | `SearchInputs` (p) |
| `errorField.firstSentAt` | error field | `firstSentAt` | `firstSentAt` | `FirstSentAt` | `first_sent_at` | `first_sent_at()` (p) | `FirstSentAt` (p) |
| `errorField.retryBefore` | error field | `retryBefore` | `retryBefore` | `RetryBefore` | `retry_before` | `retry_before()` (p) | `RetryBefore` (p) |
| `errorField.lastSearch` | error field | `lastSearch` (p) | `lastSearch` (p) | `LastSearch` (p) | `last_search` (p) | `last_search()` (p) | `LastSearch` (p) |
| `errorField.reason` | error field | `reason` | `reason` | `Reason` | `reason` | `reason()` (p) | `Reason` (p) |
| `errorField.allow` | error field | `allow` (p) | `allow` (p) | `Allow` (p) | `allow` (p) | `allow()` (p) | `Allow` (p) |
| `errorField.cause` | error field | `getPrevious()` | `cause` | `InnerException` | `__cause__` | `source()` | `Unwrap()` |

#### Per-language allow-list (plan section 2.13)

| ID | Kind | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|---|
| `type.WaitOption` | type |  |  |  |  |  | `alsoasked.WaitOption` |
| `type.RequestOption` | type |  |  |  |  |  | `alsoasked.RequestOption` |
| `type.WebhookOption` | type |  |  |  |  |  | `alsoasked.WebhookOption` |
| `type.ClientOption` | type |  |  |  |  |  | `alsoasked.ClientOption` (p) |
| `type.ClientOptions` | type |  | `ClientOptions` (p) | `AlsoAsked.AlsoAskedClientOptions` (p) |  |  |  |
| `type.ClientBuilder` | type |  |  |  |  | `alsoasked::ClientBuilder` (p) |  |
| `type.IdempotencyKey` | type |  |  |  |  | `alsoasked::IdempotencyKey` |  |
| `type.SearchPager` | type |  |  |  |  | `alsoasked::SearchPager` (p) |  |
| `type.Transport` | trait |  |  |  |  | `alsoasked::Transport` |  |
| `helper.isAlsoAskedError` | free function |  | `isAlsoAskedError()` |  |  |  |  |
| `type.v1Client` | class | `AlsoAsked\Api\Client` |  |  |  |  |  |
| `feature.futures-03` | feature |  |  |  |  | `futures-03` |  |

#### Constructors and option carriers

| Form | PHP | TypeScript | .NET | Python | Rust | Go |
|---|---|---|---|---|---|---|
| constructor | constructor named arguments | new AlsoAskedClient(apiKey, options?) | new AlsoAskedClient(apiKey, options) | AlsoAskedClient(api_key, *, ...) | Client::new(api_key) and Client::builder(api_key) | alsoasked.NewClient(apiKey, opts ...ClientOption) |
| clientOptions | named arguments of the constructor and fromEnv() | ClientOptions object | AlsoAskedClientOptions (init-only properties) | keyword-only arguments | ClientBuilder methods | functional ClientOption values (WithBaseURL...) |
| searchOptions | SearchOptions (final readonly, named arguments) | one options object: search inputs plus waitTimeout and signal | SearchOptions (init-only properties) | keyword-only arguments of perform_search() and start_search() | request builder methods, awaited through IntoFuture | *SearchOptions struct (nil for none) |
| callOptions | named arguments (waitTimeout:, deadline:) | fields of the options object | parameters (TimeSpan? waitTimeout, CancellationToken cancellationToken) | keyword-only arguments (wait_timeout, deadline) | request builder methods (.wait_timeout(), .deadline()) | WaitOption for the wait calls, RequestOption elsewhere |
| errors | exceptions in AlsoAsked\Api\Exception, all extending AlsoAskedException | classes extending AlsoAskedError, each with a Symbol.for brand | exceptions extending AlsoAskedException | exceptions extending AlsoAskedError | alsoasked::Error with error.kind() -> ErrorKind | *APIError for responses, Err... sentinels for errors.Is, typed errors for errors.As; no catch-all |
| localeConstants | backed enum cases Language::ZhCN | Language.ZH_CN (const object) | Language.ZhCN | Language.ZH_CN (StrEnum-like constants) | picked at the stub step | alsoasked.LanguageZhCN |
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
| `type.AlsoAskedClient` | Go and Rust drop the package-name stutter (plan section 2.1). |
| `type.AsyncAlsoAskedClient` | Python only: asyncio client with the same members as AlsoAskedClient. |
| `ctor.fromEnv` | Reads ALSOASKED_API_KEY and, if set, ALSOASKED_BASE_URL. .NET's name is settled (R3 Q45). |
| `prop.environment` | Read-only. PHP, Rust and Go expose it as a method. |
| `method.close` | Optional; closes only what the SDK created. |
| `option.baseUrl` | .NET BaseUrl is a System.Uri (R3 Q50); Go WithBaseURL (plan section 2.1). |
| `option.httpClient` | The one injection form per stack: PHP PSR-18 client, TypeScript fetch, .NET HttpClient, Python httpx2 client, Rust Transport, Go *http.Client. |
| `type.SearchOptions` | Named type where the language needs one (Go, .NET, PHP) [R2-40]; TypeScript exports the options type. |
| `call.deadline` | Only where the language has no native deadline. |
| `type.RequestOption` | Exported with no options in v1. |
| `type.SearchPager` | Stream impl behind the futures-03 feature. |
| `helper.verifyWebhook` | Static method on Webhooks in PHP and .NET (R3 Q44). |
| `helper.verifyWebhook.request` | The stream and request forms; PHP, Python and Rust have none. |
| `helper.signWebhookForTesting` | Test-only home per language (R3 Q43). Ships with one sample v1.1 body. |
| `type.v1Client` | create() throws with a pointer to UPGRADE.md [R2-53]. |
| `model.SearchSummary` | The history item; its doc comment says the API reference calls this schema Search. |
| `model.Result` | Rust names it SearchResult, the only exception (std::result::Result). |
| `helper.Search.isComplete` | Property in TypeScript, .NET and Python; method in PHP, Go and Rust (R3-126). |
| `helper.Search.isDeleted` | Property in TypeScript, .NET and Python; method in PHP, Go and Rust (R3-126). |
| `helper.SearchSummary.isDeleted` | Property in TypeScript, .NET and Python; method in PHP, Go and Rust (R3-126). |
| `helper.Query.isSuccess` | Property in TypeScript, .NET and Python; method in PHP, Go and Rust (R3-126). |
| `helper.Search.resultsDepthFirst` | Pre-order. |
| `helper.Query.resultsDepthFirst` | Pre-order. |
| `helper.Result.resultsDepthFirst` | Pre-order. |
| `const.locale` | Named from the code (R3 Q39). Region cases for PHP and .NET follow the same PascalCase rule. |
| `const.enumValue` | Response properties keep the raw string (PHP: a value object with ->value, a nullable known case and is()). |
| `errorField.searchId` | Errors raised while waiting on a known search. |
| `errorField.page` | RateLimitError from iterateSearches: the page to resume from (section 2.9). |
| `errorField.searchInputs` | SearchOutcomeUnknownError: the terms and options as sent, never headers (R3-141). |
| `errorField.lastSearch` | SearchWaitTimeoutError: the last search seen. |
| `errorField.allow` | MethodNotAllowedError: the Allow header. |
<!-- END generated: names -->

## Configuration and secrets

- Live or sandbox is inferred from the key prefix: `aa-live-` gives `https://alsoaskedapi.com/v1.1` and
  `aa-sandbox-` gives `https://sandbox.alsoaskedapi.com/v1.1`. `environment` is an assertion: given and different
  from the key's, it is a `ConfigurationError`. A read-only `client.environment` is exposed. Tests pass
  `environment: sandbox`, so a live key in the environment fails locally.
- An empty key, a key with whitespace or control characters, or an unknown prefix without `baseUrl` is a
  `ConfigurationError` at construction, whose message never contains the key. A custom `baseUrl` turns off inference
  and the prefix check.
- `fromEnv()` reads `ALSOASKED_API_KEY` and treats a non-empty `ALSOASKED_BASE_URL` exactly as a `baseUrl` option,
  with the same https and loopback rules; a `baseUrl` passed to `fromEnv()` wins. The key is never read implicitly.
- The API key and the webhook signing key never appear in any string, debug, JSON or serialised form, error message
  or log line; anything that shows request headers redacts `X-Api-Key`. Each SDK marks them sensitive where it can
  (PHP `#[\SensitiveParameter]`). A conformance case stringifies and serialises the client and every error and asserts
  the key is absent, including the errors from the fault wire cases, cause chain included, on the SDK-built client and
  each injected client the SDK supports. Forms checked: PHP `serialize()` and `(string)`; Python `pickle`, `repr` and
  `traceback.format_exception`; .NET `ToString()`; Rust `{:?}`; Go `%+v`; TypeScript `util.inspect` and
  `JSON.stringify`.
- Transport exceptions hold the request with its `X-Api-Key`, so Python keeps the stack's exception only as
  `__cause__`, never in an attribute. PHP SDK exceptions implement `__serialize()` keeping only message, code, file
  and line, and `__unserialize()` restoring those four. Errors carry the search inputs as sent, never headers.
- A client is immutable after construction and safe to share across threads and tasks. Closing it is optional and
  closes only what the SDK created. Python docs say to create the client in each worker after a fork.
- User-Agent: `also-asked-<lang>/<version> (<runtime>/<version>)`, then a space and `userAgentSuffix` if given, on
  every request, including through an injected client. No other telemetry headers.
- Proxy and CA trust come from the HTTP stack's defaults; the one supported way to change them is the injected client.
  The proxy wire case records whether the stack used `HTTPS_PROXY`, and the README states the result.
- Account's string, debug and repr forms leave out `email` and `name`.

## Requests

- Base URL = origin plus version path. The SDK removes one trailing slash and appends `/account`, `/search` and
  `/search/{id}` by concatenation, never by reference resolution. `https` is required; plain `http` only to a loopback
  host (`localhost`, `127.0.0.0/8`, `::1`), with no opt-out. A base URL with an empty path is a `ConfigurationError`
  whose message says to include `/v1.1`.
- Redirects are never followed. A 3xx is an `UnexpectedResponseError` that names the `Location`.
- Every request sends `Accept: application/json` and the User-Agent. POST /search also sends
  `Content-Type: application/json`, set by the SDK (a `charset=utf-8` parameter is fine). Bodies are UTF-8 JSON and
  never compressed. No request sends `Content-Encoding` or `X-Request-Id`.
- Unset optional fields are omitted, never sent as null. `false` and `0` are sent when the caller set them. Integer
  fields (`depth`, `page`, `count`) are JSON integer tokens, never `2.0`. Golden request bodies compare parsed JSON.
- Local validation covers only what would build a malformed request: the API key; `terms`; `coordinates` as a pair of
  finite numbers (NaN and ±Infinity raise `InvalidArgumentError` naming `coordinates`); the idempotency key format; the
  search ID. Everything else goes to the server, and its 422 is surfaced with `fieldErrors`. Failures raise
  `InvalidArgumentError` naming the parameter, and nothing is sent.
- `terms` is a non-empty ordered sequence of strings. A bare string is one term. Python rejects `set` and `frozenset`;
  .NET takes `IReadOnlyList<string>`. The SDK never trims, de-duplicates or rewrites terms; the server trims and merges
  terms that are equal after trimming, so there can be fewer queries than terms.
- Search ID: a non-empty run of ASCII letters and digits, checked before the URL is built, and still percent-encoded.
  No length check. An empty ID never silently calls list-searches.
- Language and region accept a known constant or a raw code; the server's 422 is the validator. Codes are
  case-sensitive (`zh-CN`, `gb`; Hebrew is `iw`). `depth` is a plain integer.

### Injected clients

Injected clients supply only the transport (TLS, proxy, connection pool). The SDK sets the absolute URL and headers on
every request, and timeouts and no-redirect per request where the stack allows it.

| Stack | Rule |
|---|---|
| PHP | Any PSR-18 client. For `GuzzleHttp\ClientInterface` the SDK calls `send()` with `allow_redirects => false`, `http_errors => false` and its timeout options. For Symfony `HttpClientInterface` it uses `withOptions()` with `max_redirects: 0` and `timeout` (an inactivity limit). The SDK-built Guzzle client names its handler: curl when ext-curl is loaded, with `connect_timeout` and curl's low-speed options as the body inactivity limit, otherwise the stream handler. An injected Guzzle client gets only options every handler accepts. Any other PSR-18 client owns its timeouts and redirects, and the README warns that a redirect-following client sends `X-Api-Key` to the new host. Factories come from probing `GuzzleHttp\Psr7\HttpFactory` and `Nyholm\Psr7\Factory\Psr17Factory`; with neither, construction raises `ConfigurationError` with the `composer require` line. A Symfony client wrapped as `Psr18Client` gets the probed factory. |
| TypeScript | Any `fetch`-compatible function. The SDK passes `redirect: 'manual'` and its own `AbortSignal` per request. |
| .NET | An injected `HttpClient` keeps its redirect setting, and its `Timeout` caps each attempt. The README's IHttpClientFactory snippet sets `AllowAutoRedirect = false` and `Timeout = Timeout.InfiniteTimeSpan`. A `TaskCanceledException` with an inner `TimeoutException` maps to `ApiTimeoutError`. |
| Python | An httpx2 client; the SDK sets timeouts and `follow_redirects=False` per request. |
| Rust | A `Transport` implementation, which must not follow redirects (the trait's doc says so). `examples/custom_transport.rs` builds its `reqwest::Client` with `redirect(Policy::none())`. |
| Go | A shallow copy of the injected `*http.Client` with its own `CheckRedirect` (returning `http.ErrUseLastResponse`) and `Timeout = 0`, sharing its Transport and Jar. |

## Responses

- Compression: PHP sends `Accept-Encoding: gzip` when ext-zlib is loaded and decodes only when the response says
  `Content-Encoding: gzip` and the body starts with `1f 8b`. .NET sends `Accept-Encoding: gzip` on every request and
  wraps the stream in GZipStream when the response still carries `Content-Encoding: gzip`. Go, TypeScript and Python
  never set the header; the stack negotiates and decodes. Rust enables reqwest's `gzip` feature only, and its core
  errors if a response still has `Content-Encoding`.
- Unknown fields are ignored at every level; strict decoding happens only in tests of these fixtures. Any JSON number
  is accepted (`52`, not only `52.0`). Null lists become empty lists. A 2xx never fails on a missing or null field
  other than `id`; "Decoding" states what each missing field decodes to.
- Status and results are independent on the wire and are decoded as sent, never cross-checked: an `error` query can
  carry results, and an older `success` query can have `results: null`.
- `Search` and `SearchSummary` expose one nullable `coordinates`, set only when the wire `latitude` and `longitude`
  are both non-null.
- A deleted search (`deleted: true`, with `id`, `createdAt` and `updatedAt` set and the rest null) decodes to a
  `Search` with `isDeleted` true and empty `queries`.
- `isComplete` is true for `success`, `no_results` and `error`. For an unknown status it is true exactly when the
  wire `queries` was non-null, the same rule the wait helper stops on.
- Open enums: properties keep the raw string, with constants and helpers for comparison. PHP enum-valued response
  properties are `final readonly` value objects with `->value`, a nullable known case and `is()`; a property whose
  wire value can be null is a nullable value object. PHP inputs take `Language|string` and `Region|string`.
- Locale constants come from `spec/locales.json`, named from the code in each language's form (names table,
  `const.locale`), each with the English name in its doc comment. `cu` and `kp` have no constants. Each SDK commits
  its generated constants with the ecosystem's generated-file marker, and CI fails on drift.
- `meta: ResponseMeta` sits on every top-level object a call returns (Account, SearchPage, Search) and is excluded
  from equality and serialisation, and absent on objects parsed from webhooks. For `performSearch` and
  `waitForSearch` it is the last response's, with `idempotencyKey` and `replayed` carried over from the POST.
  Iterator items carry no `meta`. `deleteSearch` returns the DELETE's `ResponseMeta`.
- `requestId`, `rayId`, `credits`, `rateLimit` and `retryAfter` are each optional on `meta` and every error, never
  zero-filled. Every error scenario states which are present.
- `Search.queries` is a list on every `Search`. Match queries by `query.term`, not by index. `query.status` and
  `Query.isSuccess` are the only signals for why `Query.results` is empty, and a `success` query can still have an
  empty list.

### Decoding (generated)

`Missing decodes to` is what a field decodes to when the key is absent. A field whose missing value is null is
nullable in the model even when the spec marks it required. Lists decode null and absent to an empty list.

<!-- BEGIN generated: decoding -->
| Model | Field | Wire | Type | Null on the wire | Always present | Missing decodes to | Note |
|---|---|---|---|---|---|---|---|
| `Search` | `id` | `id` | string | no | yes | `UnexpectedResponseError` |  |
| `Search` | `language` | `language` | Language (open enum) | yes | yes | `null` |  |
| `Search` | `region` | `region` | Region (open enum) | yes | yes | `null` |  |
| `Search` | `coordinates` | `latitude` + `longitude` | Coordinates | yes | yes | `null` | recorded exception, plan section 2.4: set only when both are non-null |
| `Search` | `status` | `status` | SearchStatus (open enum) | yes | yes | `null` |  |
| `Search` | `deleted` | `deleted` | boolean | no | yes | `false` |  |
| `Search` | `depth` | `depth` | integer (int32) | yes | yes | `null` |  |
| `Search` | `cached` | `cached` | boolean | yes | yes | `null` |  |
| `Search` | `createdAt` | `created_at` | datetime | no | yes | `null` |  |
| `Search` | `updatedAt` | `updated_at` | datetime | no | yes | `null` |  |
| `Search` | `cachedAt` | `cached_at` | datetime | yes | yes | `null` |  |
| `Search` | `queries` | `queries` | list of Query | yes | yes | `[]` |  |
| `SearchSummary` | `id` | `id` | string | no | yes | `UnexpectedResponseError` |  |
| `SearchSummary` | `language` | `language` | Language (open enum) | yes | yes | `null` |  |
| `SearchSummary` | `region` | `region` | Region (open enum) | yes | yes | `null` |  |
| `SearchSummary` | `coordinates` | `latitude` + `longitude` | Coordinates | yes | yes | `null` | recorded exception, plan section 2.4: set only when both are non-null |
| `SearchSummary` | `status` | `status` | SearchStatus (open enum) | yes | yes | `null` |  |
| `SearchSummary` | `deleted` | `deleted` | boolean | no | yes | `false` |  |
| `SearchSummary` | `depth` | `depth` | integer (int32) | yes | yes | `null` |  |
| `SearchSummary` | `cached` | `cached` | boolean | yes | yes | `null` |  |
| `SearchSummary` | `createdAt` | `created_at` | datetime | no | yes | `null` |  |
| `SearchSummary` | `updatedAt` | `updated_at` | datetime | no | yes | `null` |  |
| `SearchSummary` | `cachedAt` | `cached_at` | datetime | yes | yes | `null` |  |
| `SearchSummary` | `terms` | `terms` | list of string | yes | yes | `[]` |  |
| `SearchPage` | `results` | `results` | list of SearchSummary | no | yes | `[]` |  |
| `SearchPage` | `total` | `total` | integer (int64) | no | yes | `null` |  |
| `SearchPage` | `page` | `page` | integer (int64) | no | yes | `null` |  |
| `Query` | `term` | `term` | string | no | yes | `""` |  |
| `Query` | `status` | `status` | QueryStatus (open enum) | no | yes | `null` |  |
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
| `Account` | `planType` | `plan_type` | PlanType (open enum) | no | yes | `null` |  |
| `Account` | `credits` | `credits` | integer (int64) | no | yes | `null` |  |
| `Account` | `planCredits` | `web_credits` | integer (int64) | no | yes | `null` | recorded exception, plan section 2.1 |
| `Account` | `payAsYouGoCredits` | `api_credits` | integer (int64) | no | yes | `null` | recorded exception, plan section 2.1 |
| `Account` | `creditsResetAt` | `credits_reset_at` | datetime | no | yes | `null` |  |
| `Account` | `registeredAt` | `registered_at` | datetime | no | yes | `null` |  |
| `FieldError` | `field` | `field` | string | yes | yes | `null` |  |
| `FieldError` | `message` | `message` | string | no | yes | `""` |  |
| `WebhookEvent` | `eventId` | `event_id` | string | no | yes | `null` | null for a v1 body |
| `WebhookEvent` | `format` |  | WebhookFormat (open enum) | no | yes | derived | derived: v1.1 when event_id is present, else v1 |
| `WebhookEvent` | `type` | `event_type` | WebhookEventType (open enum) | no | yes | `null` | recorded exception: event_type becomes type; null for a v1 body |
| `WebhookEvent` | `environment` | `environment` | Environment (open enum) | no | yes | `null` | null for a v1 body |
| `WebhookEvent` | `search` | `*` | Search | no | yes | the remaining fields, decoded as Search | recorded exception: the remaining fields become search |
<!-- END generated: decoding -->

## Errors

Specific classes are chosen only by the error type: the body's `status` field when the body is a JSON object and
`status` is a string. A response with no type or an unknown type is a generic `ApiError` carrying the HTTP status; the
one status fallback is an untyped 429, which is still a `RateLimitError`. Bodies are parsed leniently as any JSON
value (Cloudflare sends RFC 9457 JSON whose `status` is an integer).

- Hierarchy: everything extends `AlsoAskedError`, except in Go and Rust. Classes for responses extend `ApiError`.
  `SearchOutcomeUnknownError` is not a subclass of the connection, timeout or server errors, and neither
  `WebhookMalformedBodyError` nor `WebhookBodyTooLargeError` is a subclass of `WebhookVerificationError`. Suffix
  `Error` (`Exception` in PHP and .NET); PHP's live in `AlsoAsked\Api\Exception`. Rust uses `ErrorKind` variants.
- `retryable` means "sending this exact call again is safe". It is false on `SearchOutcomeUnknownError`, because a
  second `performSearch` generates a new key and can create and charge a second search; its message, doc comment and
  the README show the safe resend with `error.idempotencyKey`, the terms in the same order, within 24 hours.
- `ServerError` (a typed `internal_server`) means the request created no charged search, or had its incomplete terms
  set to `error` and refunded; its doc comment says so. An untyped 500 is ambiguous on POST /search.
- An untyped 404 or 405 didn't come from the app (the API hosts answer unknown paths and methods with
  `unknown_endpoint` and `method_not_allowed`); its message says so and to check the base URL and method. An untyped
  403 says the request was blocked before it reached the API.
- Request IDs: every response's `X-Request-Id` is in `meta.requestId`, an opaque string. Errors carry `attempts` and
  the flat lists `requestIds` and `rayIds` of the IDs seen in order; `requestId` is the last one that had a value.
  `CF-Ray` is captured as `rayId` from the header or the Cloudflare JSON `ray_id`. The message and string form include
  the request IDs; with none at all, the message gives the Ray ID, the time and the endpoint. The SDK doesn't send
  `X-Request-Id`.
- Times in messages are RFC 3339 in UTC (`2026-12-02T12:00:00Z`).
- A serialised error keeps the fields and drops the transport cause.
- Message templates use `{op.performSearch}`, `{op.waitForSearch}` and `{input.idempotencyKey}` placeholders, which
  each SDK fills from its column of the names table, so a Python message says `perform_search(...,
  idempotency_key="…")`.

### Error table (generated)

<!-- BEGIN generated: errors -->
#### Classes

| Class | Parent | Chosen when | `retryable` | Fields |
|---|---|---|---|---|
| `AlsoAskedError` |  | Base of every SDK error, except in Go and Rust | see the subclass | message, retryable |
| `ConfigurationError` | `AlsoAskedError` | Bad key, unknown prefix, environment mismatch, blank webhook signing key, an option the stack can't honour | no | message, retryable |
| `InvalidArgumentError` | `AlsoAskedError` | A call argument fails a local check; nothing sent | no | message, retryable, argument |
| `ApiError` | `AlsoAskedError` | Any other response: no type, unknown type, nginx, ALB or Cloudflare bodies, untyped 404 or 405, 413; also a non-2xx body that fails to decompress | true for 5xx except 525 and 526, else false | type, statusCode, message, requestId, rayId, requestIds, rayIds, attempts, retryAfter, rateLimit, credits, idempotencyKey, retryable, contentType, bodyExcerpt |
| `AuthenticationError` | `ApiError` | `missing_api_key`, `api_access_disabled` (401), `invalid_api_key` (403) | no | as its parent |
| `InsufficientPlanError` | `ApiError` | `insufficient_plan` (402) | no | as its parent |
| `InsufficientCreditsError` | `ApiError` | `insufficient_credits` (402) | no | as its parent |
| `BadRequestError` | `ApiError` | `invalid_body` (400) | no | as its parent |
| `NotFoundError` | `ApiError` | `not_found` (404): the search isn't in the search history | no | as its parent |
| `UnknownEndpointError` | `ApiError` | `unknown_endpoint` (404): no endpoint at the path, for example a base URL without `/v1.1` | no | as its parent |
| `MethodNotAllowedError` | `ApiError` | `method_not_allowed` (405), with the `Allow` header | no | allow |
| `ValidationError` | `ApiError` | `validation` (422), with `fieldErrors` holding wire field names | no | fieldErrors |
| `IdempotencyKeyMismatchError` | `ApiError` | `idempotency_key_mismatch` (422; has no `errors` field) | no | as its parent |
| `RateLimitError` | `ApiError` | `rate_limit_exceeded` or any 429 | yes | page |
| `ServerError` | `ApiError` | `internal_server` (500) | yes | searchId |
| `UnexpectedResponseError` | `AlsoAskedError` | A 3xx, or a complete 2xx body that isn't JSON or doesn't decode | no | statusCode, message, requestId, rayId, requestIds, rayIds, attempts, idempotencyKey, retryable, contentType, bodyExcerpt, location |
| `ApiConnectionError` | `AlsoAskedError` | No response (connect, reset, TLS) after retries, or a 2xx body cut off or failing to decompress mid-transfer | yes | message, requestIds, rayIds, attempts, idempotencyKey, retryable, cause |
| `ApiTimeoutError` | `ApiConnectionError` | `requestTimeout`, the body inactivity limit or the deadline expired with no response | yes | as its parent |
| `SearchOutcomeUnknownError` | `AlsoAskedError` | POST /search ended without a 2xx after an ambiguous attempt, including when its 409 budget ran out | no | message, idempotencyKey, searchInputs, firstSentAt, retryBefore, attempts, requestId, rayId, requestIds, rayIds, retryable, cause |
| `SearchWaitTimeoutError` | `AlsoAskedError` | `waitTimeout` or the deadline passed while the search was still running | no | message, searchId, lastSearch, idempotencyKey, retryable |
| `SearchDeletedError` | `AlsoAskedError` | The wait helper saw `deleted: true` | no | message, searchId, idempotencyKey, retryable |
| `WebhookVerificationError` | `AlsoAskedError` | Plan section 2.11, with a `reason` | no | message, reason, retryable |
| `WebhookMalformedBodyError` | `AlsoAskedError` | Authentic body that is empty, not a JSON object, or undecodable | no | message, retryable |
| `WebhookBodyTooLargeError` | `AlsoAskedError` | A webhook stream or request overload read more than its body cap | no | message, maxBodyBytes, retryable |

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
| untyped 429 | `RateLimitError` |

#### Fields

| Field | Type | On | Meaning |
|---|---|---|---|
| `type` | string or null | ApiError | The body's `status` when it is a string |
| `statusCode` | integer | ApiError, UnexpectedResponseError | HTTP status of the last response |
| `message` | string | every error | Message per the templates and untyped shapes below; never contains the API key or the signing key |
| `fieldErrors` | list of FieldError | ValidationError | The body's `errors`, wire field names unchanged; empty when absent |
| `requestId` | string, optional | response and search errors | The last `X-Request-Id` that had a value |
| `rayId` | string, optional | response and search errors | The last `CF-Ray` header, or the Cloudflare JSON `ray_id` |
| `requestIds` | list of string | response, connection and search errors | Every request ID seen, in order |
| `rayIds` | list of string | response, connection and search errors | Every Ray ID seen, in order |
| `attempts` | integer | response, connection and search errors | Number of attempts sent |
| `retryAfter` | duration, optional | ApiError | The parsed `Retry-After`, skew-free |
| `rateLimit` | RateLimit, optional | ApiError | From the `X-RateLimit-*` headers; absent when any is missing |
| `credits` | integer, optional | ApiError | From `X-AlsoAsked-Credits` |
| `idempotencyKey` | string, optional | every error from POST /search and the wait calls | The key the call sent |
| `retryable` | boolean | every error | Sending this exact call again is safe |
| `contentType` | string, optional | ApiError for untyped responses, UnexpectedResponseError | The response's `Content-Type` |
| `bodyExcerpt` | string, optional | ApiError for untyped responses, UnexpectedResponseError | The first `bodyExcerptLength` code points of the body (defaults.json), decoded as UTF-8 with replacement |
| `page` | integer, optional | RateLimitError from iterateSearches | The page to resume from |
| `searchId` | string, optional | errors raised while waiting on a known search | The search ID |
| `searchInputs` | terms and options as sent | SearchOutcomeUnknownError | Never headers |
| `firstSentAt` | timestamp | SearchOutcomeUnknownError | When the first attempt was sent |
| `retryBefore` | timestamp | SearchOutcomeUnknownError | `firstSentAt` plus 24 hours |
| `lastSearch` | Search, optional | SearchWaitTimeoutError | The last search seen |
| `reason` | string | WebhookVerificationError | One of the reasons below |
| `allow` | string, optional | MethodNotAllowedError | The `Allow` header |
| `location` | string, optional | UnexpectedResponseError for a 3xx | The `Location` header |
| `maxBodyBytes` | integer | WebhookBodyTooLargeError | The cap that was exceeded |
| `argument` | string | InvalidArgumentError | The parameter that failed, in the SDK's own spelling |
| `cause` | the stack's error | connection and outcome-unknown errors | Dropped when the error is serialised (plan section 2.2) |

#### Webhook verification reasons

`missing_header`, `invalid_timestamp`, `invalid_signature_format`, `signature_mismatch`, `timestamp_outside_tolerance`

#### Messages for untyped responses

| Shape | Match | Message |
|---|---|---|
| laravel-json | a JSON object with a string `message` and no string `status` | `{body.message}` |
| cloudflare-json | a JSON object whose `status` is an integer (RFC 9457 from Cloudflare) | `Cloudflare returned error {body.error_code} ({statusCode}) before the request reached the AlsoAsked API. Ray ID {rayId}.` (p) |
| untyped-404-405 | a 404 or 405 without a string `status` | `The AlsoAsked API didn't send this {statusCode} response. Check the base URL and the HTTP method.` (p) |
| untyped-403 | a 403 without a string `status` | `The request was blocked before it reached the AlsoAsked API ({statusCode}, {contentType}).` (p) |
| html-or-empty | any other body: HTML, text or empty | `The AlsoAsked API returned {statusCode} with a {contentType} body.` (p) |

#### Message templates

| Template | Text |
|---|---|
| `SearchOutcomeUnknownError` | `No usable response from POST /search after {attempts} attempts. The search may have been created and charged. To get it without paying twice, call {op.performSearch} again with the same terms in the same order, the same options and {input.idempotencyKey} "{idempotencyKey}" before {retryBefore}.` |
| `SearchOutcomeUnknownError.409` | `No usable response from POST /search after {attempts} attempts: another request is still using the idempotency key. The search may have been created and charged. The key becomes usable again within 6 minutes. To get the search without paying twice, call {op.performSearch} again with the same terms in the same order, the same options and {input.idempotencyKey} "{idempotencyKey}" before {retryBefore}.` (p) |
| `SearchWaitTimeoutError` | `Search {searchId} is still running. Call {op.waitForSearch}("{searchId}") to keep waiting; don't perform it again.` (p) |
| `SearchDeletedError` | `Search {searchId} was deleted while waiting for it. Perform a new search to get results.` (p) |
| `UnknownEndpointError` | `{body.message} Check that the base URL includes the API version, for example https://alsoaskedapi.com/v1.1.` (p) |
| `RateLimitError` | `{body.message} Retry after {retryAfterSeconds} seconds.` (p) |
| `ConfigurationError.emptyBasePath` | `The base URL {baseUrl} has no path. Include the API version, for example https://alsoaskedapi.com/v1.1.` (p) |
| `WebhookVerificationError.signature_mismatch` | `The webhook signature doesn't match the body. The usual cause is a body that was parsed and serialised again: verify the raw request body.` (p) |
| `WebhookVerificationError.signature_mismatch.apiKeyHint` | `The webhook signature doesn't match the body, and the signing key doesn't look like a webhook signing key (96 hex characters); this looks like an API key.` (p) |

#### Placeholders

| Placeholder | Filled with |
|---|---|
| `{op.performSearch}` | the SDK's name for performSearch, from names.json |
| `{op.waitForSearch}` | the SDK's name for waitForSearch |
| `{input.idempotencyKey}` | the SDK's name for the idempotencyKey input |
| `{input.terms}` | the SDK's name for the terms input |
<!-- END generated: errors -->

## Retries, timeouts and deadlines

The retry rule is by response class, not a closed status list.

| Response | GET and DELETE | POST /search (always keyed) |
|---|---|---|
| No response (connect failure, reset, timeout), or a 2xx body cut off or failing to decompress mid-transfer | Retry | Retry; ambiguous |
| Any 5xx except 525 and 526 | Retry | Retry; ambiguous unless the body is a JSON object whose `status` is exactly `internal_server` |
| 525 and 526 | Never | Never; not ambiguous |
| 429 | Retry if the wait is within `maxRetryWait` | Same |
| 409 `idempotency_key_in_progress` | (not returned) | Its own rule, below; ambiguous |
| 3xx | Never | Never |
| 400, 401, 402, 403, 404, 422 | Never (DELETE 404: below) | Never |

- `maxRetries` covers no-response, 5xx and 429 retries. `maxRetryWait` applies to 429s only.
- After any ambiguous attempt, every later POST attempt of the call sends `async: true`, so no retry holds a second
  synchronous server wait. Retries reuse the key and the body; only `async` may change.
- Backoff without `Retry-After`: retry n waits `min(backoffCap, backoffBase × 2^(n−1))` times a factor drawn
  uniformly from [0.5, 1.0].
- 409 is counted separately from `maxRetries`: retry n waits `min(conflictIntervalCap, max(Retry-After,
  conflictMinimumWait) × 2^(n−1))` plus the Retry-After jitter. `performSearch` keeps retrying a 409 until
  `waitTimeout` or the deadline; `startSearch` stops after `startSearchConflictBudget`. When either runs out, the SDK
  raises `SearchOutcomeUnknownError`, whose message adds that the key becomes usable again within 6 minutes.
- A bounded sleep (backoff, 409, 429 or poll) that would end past `waitTimeout` or the deadline sleeps until the bound,
  then raises.
- Outcome of a failed POST /search: when it ends without a 2xx and any attempt was ambiguous, the error is
  `SearchOutcomeUnknownError` with the last response as its cause, unless the last response proves no search exists
  under the key. Only the app's typed 400 `invalid_body`, 402 `insufficient_credits` and 422 responses prove that.
  Every other last response counts as outcome-unknown (a 429, a typed `internal_server` 500, 525, 526, an edge 403, a
  401, 403 or 402 `insufficient_plan`). When no attempt was ambiguous, the error matches the last response.
- Go's own net/http resend of a keyed POST (HTTP/1.1 on a dead reused connection, or HTTP/2 when the server signalled
  the request wasn't processed) isn't an SDK attempt and doesn't count against `maxRetries`.
- DELETE: a typed `not_found` on a retry that followed no response or a 5xx (never a 429) counts as success, after one
  GET confirms `deleted: true`. A 404 on the first attempt is always `NotFoundError`.
- `requestTimeout` is measured to the response headers per attempt. The body inactivity limit bounds each gap without
  body bytes. `waitTimeout` bounds `performSearch` and `waitForSearch` including the final body. `deadline` bounds a
  whole call (attempts, body reads, retries and sleeps) where the language has no native deadline: PHP, sync Python
  and Rust's builder. Go, .NET, TypeScript and async Python use their native deadline and cancellation.
- Every call accepts the language's native cancellation; sleeps and polls honour it. Cancelling neither stops nor
  refunds a search, and an auto-generated key is lost on cancellation unless the caller read or supplied it.
- A deadline that ends a 429 sleep raises the last response's `RateLimitError`, unless an earlier POST /search attempt
  was ambiguous (`SearchOutcomeUnknownError`) or the call is waiting on a known search ID (`SearchWaitTimeoutError`).
  Inside `performSearch` a deadline gives `SearchWaitTimeoutError` once the search ID is known,
  `SearchOutcomeUnknownError` after an ambiguous POST attempt, `RateLimitError` if it ended a 429 sleep, and
  `ApiTimeoutError` otherwise.
- TypeScript accepts any `requestTimeout`; on Node a value above 300 s needs an injected fetch with a custom undici
  Agent.

### Options and defaults (generated)

<!-- BEGIN generated: defaults -->
#### Client and call options

| Option | Type | Default | Unit | Meaning |
|---|---|---|---|---|
| `requestTimeout` | duration | synchronousPerformSearchPost: 130 s; other: 30 s | s | Per attempt, to the response headers. When set, it applies to every request. |
| `maxRetries` | integer | 2 | count | Retries after no response, a 5xx or a 429; 0 turns retries off. 409 retries don't count. |
| `maxRetryWait` | duration | 60 | s | Longest 429 Retry-After slept before a retry; 0 is valid. Polls inside the wait calls are bounded by waitTimeout instead. |
| `waitTimeout` | duration | 1200 | s | Overall bound of performSearch and waitForSearch, including reading the final body. |
| `deadline` | point in time or duration | none | s | Overall bound per call where the language has no native deadline (PHP, sync Python, Rust). |
| `environment` | enum | none |  | An assertion: inferred from the key prefix when unset. |
| `baseUrl` | URL | none |  | Inferred from the key prefix when unset; a custom base URL turns off inference and the prefix check. |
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
| `backoffBase` | 1 (p) | s | Retry n waits min(backoffCap, backoffBase × 2^(n−1)) × a uniform factor in [0.5, 1.0] when there is no Retry-After. |
| `backoffCap` | 8 (p) | s | Largest backoff; must stay at or below 31 s for the blocking-time figures (plan section 2.6). |
| `retryAfterJitter` | 0, 1 | s | Uniform positive jitter added to every Retry-After sleep; maxRetryWait is checked against the un-jittered delay. |
| `conflictMinimumWait` | 1 | s | A 409 waits max(Retry-After, this) with backoff. |
| `conflictIntervalCap` | 30 (p) | s | Largest wait between 409 retries, so each 409 costs few rate-limit requests. |
| `startSearchConflictBudget` | 15 | s | How long startSearch keeps retrying a 409; performSearch keeps going until waitTimeout or the deadline. |
| `bodyInactivityLimit` | 30 (p) | s | Time without receiving body bytes before the read fails with ApiTimeoutError. |
| `serverSynchronousWait` | 90 | s | How long the server holds a synchronous POST /search (production PUBLIC_API_SYNCHRONOUS_TIMEOUT, checked 2026-12-04). |
| `asyncFirstMargin` | 10 (p) | s | performSearch starts with async: true when the effective requestTimeout, the waitTimeout or the readable remaining deadline is below serverSynchronousWait plus this margin. |
| `pollGaps` | 5, 10, 20, 40 | s | Waits between the first polls, from the POST (polls at 5, 15, 35 and 75 s). |
| `pollInterval` | 60 | s | Wait between later polls. |
| `bodyExcerptLength` | 500 (p) | code points | Length bound of ApiError.bodyExcerpt and UnexpectedResponseError.bodyExcerpt. |
| `webhookMaxBodyBytes` | 1073741824 | bytes | Body cap of the webhook stream and request forms (1 GiB); the raw-bytes form has none. |
| `webhookTolerance` | 300 | s | Timestamp tolerance, inclusive and symmetric, checked after the signature. |
| `idempotencyKeyRetention` | 86400 | s | A search exists under its key for 24 hours from the first request (retryBefore). |
| `idempotencyKeyClaimTimeout` | 360 | s | The server frees an abandoned key claim after 6 minutes (production default, checked 2026-12-05). |

#### Server defaults the SDK relies on by leaving an input out

| Input | Value | Spec pointer |
|---|---|---|
| `language` | `en` | `#/components/schemas/SearchRequestOptions/properties/language/default` |
| `region` | `us` | `#/components/schemas/SearchRequestOptions/properties/region/default` |
| `depth` | `2` | `#/components/schemas/SearchRequestOptions/properties/depth/default` |
| `fresh` | `no` | `#/components/schemas/SearchRequestOptions/properties/fresh/default` |
| `notifyWebhooks` | `yes` | `#/components/schemas/SearchRequestOptions/properties/notify_webhooks/default` |
| `listSearches.page` | `1` | `#/components/parameters/page/schema/default` |
| `listSearches.count` | `10` | `#/components/parameters/count/schema/default` |
| `listSearches.count.minimum` | `1` | `#/components/parameters/count/schema/minimum` |
| `listSearches.count.maximum` | `100` | `#/components/parameters/count/schema/maximum` |

`iterateSearches` requests `count=100` unless overridden.
<!-- END generated: defaults -->

### Blocking times (generated)

Before each retry the SDK either waited out a timeout and a backoff or slept after an immediate 429, never both, so the
worst case is the last attempt's `requestTimeout` plus, per earlier attempt, `max(requestTimeout + backoffCap,
maxRetryWait + 1 s)`. `maxRetryWait: 0` leaves these unchanged.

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

- A key identifies one attempt at a search. Once a search exists under a key, every repeat with that key within 24 h
  returns it (200, `Idempotent-Replayed: true`), whatever its status. To search again, use a new key. The search ID is
  known only from a 200.
- Every POST /search sends exactly one `Idempotency-Key`. By default the SDK generates a UUID v4 per call from the OS
  CSPRNG, with the version and variant bits set; never a seeded generator, never derived from the terms. Callers pass
  their own for anything the SDK can't see.
- The key is in `meta.idempotencyKey` and on every error from that call; `replayed` is in `meta.replayed`. `fresh:
  true` doesn't refetch on a replay. The server compares terms in order.
- Format, validated locally: 1 to 255 visible ASCII characters, no space, `"`, `,` or `\`, no CR or LF. The SDK sends
  it bare and never trims or rewrites it.
- Scope, for the README: keys are per team member and per API (live or sandbox), shared across that member's API
  keys. The 24 h run from the first request and restart after an abandoned claim is taken over.

## Searching and waiting

- `performSearch` with one term sends a synchronous POST (`async: false`); with two or more, `async: true` and then
  polls. It starts with `async: true` when the effective `requestTimeout`, the `waitTimeout` or the remaining deadline
  the SDK can read is below `serverSynchronousWait + asyncFirstMargin`. The SDK can read Go's `context.Context`
  deadline and the `deadline` option of PHP, sync Python and Rust; .NET, TypeScript and async Python doc comments tell
  callers to set `waitTimeout` or `requestTimeout`, or use `startSearch` plus `waitForSearch` with their own key, to
  bound a search below about 100 s. It returns a complete search, including one with errored terms, or raises.
- `startSearch` sends one POST with `async: true` and returns at once; its doc comment says the search isn't complete
  and points to webhooks and `waitForSearch`.
- `waitForSearch(id)` sends its first GET at once, then polls on the same schedule.
- Poll schedule, fixed: wait 5, 10, 20 and 40 s between the first polls (after the POST, polls at 5, 15, 35 and 75 s),
  then every 60 s. Polls wait out `Retry-After` up to `waitTimeout` or the deadline, not bounded by `maxRetryWait`. A
  poll that still fails after the normal GET retries raises its error, which carries the search ID.
- `waitTimeout` is measured from the start of the call. Stop rules: a complete status returns; `deleted: true` raises
  `SearchDeletedError`; a 404 raises `NotFoundError`; an unknown status counts as complete if `queries` is non-null;
  the bound raises `SearchWaitTimeoutError`, which carries the ID.

## History

- `listSearches(page, count)` returns one `SearchPage` and sends only what the caller set.
- `iterateSearches` requests `count=100` unless overridden, accepts a start page, skips IDs it already yielded, and
  stops on an empty page or one shorter than `count`, never on `total`. It yields deleted items.
- A 429 is honoured up to `maxRetryWait`; beyond it (or at once with `maxRetryWait: 0`) it raises `RateLimitError`
  carrying the page, so iteration can resume. Iterator items carry no `meta`.
- Rust's pager has an inherent `try_next()`; its `Stream` impl is behind the off-by-default `futures-03` feature.

## Rate limits

- `RateLimit {limit, remaining, resetAt}` comes from the `X-RateLimit-*` headers and is absent when any of the three
  is missing. `resetAt` is the window end, not a retry time.
- `Retry-After` for 429 and 409: `^[0-9]+$` is seconds from receipt; anything else is an HTTP date minus the
  response's `Date` (the local clock only when `Date` is absent); otherwise it is unparsable and backoff applies. The
  delay is clamped at zero, and the raw value never goes to a lenient date parser.
- Sleep = delay + the Retry-After jitter. `maxRetryWait` is checked against the un-jittered delay; beyond it the SDK
  raises at once (429 only). Errors expose `retryAfter`. Classification never looks at `remaining`. The
  `RateLimitError` message states the wait in whole seconds and never mentions `resetAt`.
- No client-side throttle and no constant for 200 or 300 s.

## Webhooks

- One `verifyWebhook(rawBody, headers, signingKey)` that verifies, then parses, in that argument order. PHP and .NET
  put it on a static `Webhooks` class. Besides the raw-bytes form: a TypeScript overload for a web request through a
  minimal structural type; .NET `Webhooks.VerifyAsync(Stream body, headers, signingKey, maxBodyBytes,
  cancellationToken)`; Go `VerifyWebhookRequest(r, signingKey, opts ...WebhookOption)`. PHP, Python and Rust have
  the raw-bytes form only. Every stream or request form reads under the body cap.
- Signature: lowercase hex of HMAC-SHA384 over the raw body, `.` and the `X-AlsoAsked-Timestamp` value, with the
  signing key's characters as the key bytes (never hex-decoded). The MAC is fed incrementally where the platform
  allows; TypeScript buffers once, because Web Crypto has no incremental HMAC.
- Raw bytes only, where the language tells bytes from text. A parsed object raises a type error naming the framework
  fix (for example `express.raw()`).
- Headers are looked up case-insensitively by scanning keys; a list-valued header uses its first value. Leading and
  trailing ASCII space and tab are trimmed from values, nothing else, and the trimmed timestamp is fed to the MAC.
- Check order, fixed: headers present and well-formed, signature, tolerance, JSON parse, format. Timestamp
  `^[0-9]{1,12}$`, ASCII only. Signature `^[0-9a-fA-F]{96}$`, compared case-insensitively as 48 bytes in constant time
  (.NET netstandard2.0: a private loop with no early exit, `NoInlining | NoOptimization`; never `SequenceEqual`).
  Tolerance `webhookTolerance`, inclusive and symmetric, checked after the signature, through an internal clock seam.
- Signing key: empty, whitespace-only, or with leading or trailing whitespace is a `ConfigurationError` at once. A key
  that isn't 96 hex characters gets the API-key hint in the mismatch message. One key, not a list.
- Result: `WebhookEvent {eventId, format, type, environment, search}`, `search` the same `Search` type `getSearch`
  returns. `type` and `environment` come only from the signed body (null for a v1 body); unsigned header values
  aren't exposed.
- v1 bodies (no `event_id`) are parsed best-effort: `format: v1`, `eventId` null, each query's status derived from its
  results, positions rebuilt from the tree, and the top-level copies of child results removed by comparing subtrees.
  `queries` is empty unless the whole search succeeded. A v1 body that can't be normalised is a
  `WebhookMalformedBodyError`.
- `signWebhookForTesting(rawBody, signingKey, timestamp)` returns the headers and ships one sample v1.1 body, from its
  test-only home.
- README handlers answer `WebhookVerificationError` with 401, `WebhookMalformedBodyError` with 2xx and a log line,
  `WebhookBodyTooLargeError` with 413, compare `event.environment` with the app's environment (2xx and ignore when
  they differ; a v1 body only when `search.id` is the app's), read the key from `ALSOASKED_WEBHOOK_SIGNING_KEY`, and
  queue the event or its `search.id`, never the raw request.

## Large bodies

- API responses have no default body cap. The webhook stream and request forms buffer the whole unsigned body before
  the signature check, so they have `webhookMaxBodyBytes`, changed per call with a trailing optional `maxBodyBytes`
  (Go: a `WebhookOption`). Past the cap the form stops reading and raises `WebhookBodyTooLargeError`. The TypeScript
  request overload rejects a `Content-Length` over the cap, then counts while reading.
- Memory budget: each SDK decodes a generated 1,000-term depth-3 body in its weekly run and upload-registry release
  verify job, records peak memory and time, and states the figure and the runtime setting needed in the README. It
  fails a release only if the decode doesn't complete. Large bodies are generated at test time, never committed.

## v1 surface budget

The shared surface (client construction with the options and `fromEnv()`, one injection form, the eight methods,
`verifyWebhook`, `signWebhookForTesting` in its test-only home, `newIdempotencyKey`, the models and the errors) and the
per-language allow-list in the names table are exhaustive. Not in v1: a .NET DI package; PHP `Testing\*` other than
`WebhookSigner`, and `toArray`; a PHP PSR-7 webhook form; TypeScript `logger`, `defaultHeaders`, `appInfo`,
`dangerouslyAllowBrowser`; Python `raw`; Go `WithLogger`, `WebhookHandler`, `WithResponseMeta`; any public reqwest
type; a Rust blocking client; every `withResponse` variant; flat results; find-my-search helpers; per-call retry
overrides; `llms.txt` inside packages. Every Go method except the wait calls takes a trailing `opts ...RequestOption`
from v1.

## README

READMEs follow plan section 2.14, checked by `python tools/readme_check.py <README.md> --language <lang>`: the
"Package `X`, import `Y`" line under the title; the install command and runtime floor as the first code block; the
import plus `fromEnv()` construction as the second, after the sandbox-key line; the section order; and a quick start of
at most 10 statements. Snippet regions are copied from `examples/` by `python tools/snippets.py`, which fails on any
difference and on an operation or helper without a region.

## Scenarios

Scenarios are the normative artefact: one JSON file each under `scenarios/`, validated against
`scenarios/schema/scenario.schema.json` (JSON Schema 2020-12, `additionalProperties: false` throughout).
`scenarios/manifest.json` lists them all, generated from the files. `scenarios/backlog.json` lists the scenarios still
to write before the freeze, which needs it empty.

A scenario has: the client config; steps, each a call by concept ID with arguments that may be bound to an earlier
step's result or error (`{"$ref": "s1.error.idempotencyKey"}`), N parallel calls, or a cancel of a running step at
virtual time T; a script of exchanges (request expectations and a scripted reply or fault); a virtual clock; the
expected outcome of each step; and tags.

- Tags: `sandbox-verifiable` or `synthetic`; `in-process` (a timeout fault or a slow reply, left out of the socket
  pass); `wire-only` (behaviour below the transport seam, run only through the server); `local` (no requests);
  `negative-control` (wrong on purpose; it must be reported as failed).
- `onlyFor` limits a scenario to some languages; absent means all six.
- Exchanges are consumed in order, except those with a `lane`: a parallel call's first keyed request takes the next
  free lane, and later requests with the same `Idempotency-Key` stay in it.
- Request expectations: method; path after the version path; exact `query` (an empty object means no query string);
  required headers (exact value, `{"pattern": regex}`, `{"mediaType": type}`, a placeholder or a binding), forbidden
  headers and headers sent exactly once; the canonical JSON body (integers and floats differ); `sameIdempotencyKeyAs`
  an earlier exchange; `window`, the virtual seconds since the start within which the request must be sent; and
  `timeToHeaders`, the limit the SDK gave the attempt, read from its transport seam (the per-request timeout it
  passes, or the context deadline in Go).
- Replies: status, headers as ordered `[name, value]` pairs (casing and duplicates kept), and a body (`json`, `text`, a
  byte-exact `file` under `scenarios/bodies/`, or `generated`), or a pre-encoded body (`encoding`), plus `fault`
  (`reset-before-write`, `reset-after-write`, `timeout`, `truncated-body`, `bad-encoding`), `delayHeaders` and
  `bodyGap`.
- Seams: `random` is the sequence the randomness seam returns (default `[0]`); `keys` is the sequence the key seam
  returns (absent: the real generator); `client.seams.bodyInactivityLimit` sets the body inactivity limit (wire cases
  use 1 s); `client.seams.webhookNow` sets the webhook clock.
- Outcomes: `value` (partial match against the normalised value), `meta`, `error` (class, type, `retryable`, IDs,
  `attempts`, `fieldErrors`, `searchId`, `page`, key, rate-limit fields, which of `requestId`, `rayId`, `credits`,
  `rateLimit`, `retryAfter` are `present` and `absent`, message substrings with `{concept}` placeholders filled from
  the SDK's names, and `secretsAbsent`), or `cancelled`; plus `elapsed` (total virtual seconds), `noFurtherRequests`
  and `distinctIdempotencyKeys`.

### Placeholders

| Placeholder | Value |
|---|---|
| `$sandboxKey` | `aa-sandbox-conformance0000000000000000000000000000` |
| `$liveKey` | `aa-live-` followed by `conformance0000000000000000000000000000` |
| `$apiKey` | The API key the scenario's client sends |
| `$mockBaseUrl` | The session's base URL (`http://127.0.0.1:<port>/s/<id>/v1.1`) |
| `$closedPortBaseUrl` | A base URL on a closed loopback port (`GET /_mock/closed-port`) |
| `$redirectTargetUrl` | A URL on another host name of the same server; a request to it fails the session |
| `$mockProxyUrl` | The server's own URL, for `HTTPS_PROXY` |
| `$uuid4` | Any lowercase UUID v4 |
| `$any` | Any value |
| `$absent` | The key is absent or null |

### Normalised values

Runners compare outcomes against a normalised dump of what the call returned:

- Models are JSON objects with the concept field names of `spec/models.json` (camelCase), nested the same way.
  Helpers appear as fields: `isComplete` and `isDeleted` on Search, `isDeleted` on SearchSummary, `isSuccess` on
  Query, and `resultsDepthFirst` on Search, Query and Result as the list of `position` arrays in pre-order.
- `meta` is compared through the outcome's `meta`, not the value. Times are RFC 3339 in UTC with `Z` and no
  fractional part unless it is non-zero; durations are seconds; enums are their raw strings.
- `deleteSearch` returns its ResponseMeta as the value; `iterateSearches` returns the list of yielded items;
  `newIdempotencyKey` a string; `verifyWebhook` the event; `signWebhookForTesting` an object of lowercase header names;
  construction (`expect.construct`) the object `{"environment": ...}`.
- Partial match: every key in the expected object must match the actual value recursively; lists must have the same
  length and match element by element; `$uuid4`, `$any` and `$absent` match as in the placeholder table.

### Runners

SDKs have internal seams for transport, clock, sleep, randomness and key generation; only the transport is public.
Scenarios run in process on virtual time, then once through the mock server (the socket pass, in one matrix cell on
the newest runtime), except `in-process` scenarios; `wire-only` scenarios and the wire cases run only through the
server, in every matrix cell. In the socket pass the SDK keeps its virtual clock and sleep seams; the server checks
order, method, path, headers and body, sends `Date` from the scenario's start plus the server offset plus the
exchange's window start, and doesn't check windows or time-to-headers.

A runner fails on an unknown field or step kind, an unconsumed reply or an unexpected request. It writes a results
file:

```json
{
  "sdk": "python",
  "sdkVersion": "1.0.0b1",
  "contract": "contract-v1.0.0",
  "runtime": "CPython 3.15.2",
  "results": {
    "operations/get-account": { "status": "passed", "pass": ["in-process", "socket"] },
    "controls/wrong-outcome-expectation": { "status": "failed", "pass": ["in-process"], "reason": "expected AuthenticationError" }
  }
}
```

`python tools/check_results.py <results.json> --skips <skips.json> --sdk-version <v>` compares it with the manifest:
every scenario for that language must be reported; a negative control must be `failed`; any other `failed` fails; a
`skipped` scenario must be in the SDK's committed skips file with a reason; and no skip is allowed from 1.0.0. Outside
CI, scenario tests skip with a message saying to run `git submodule update --init`; in CI a test of each SDK's own
fails when the conformance directory is empty or holds fewer scenarios than the manifest.

### Fixtures

- Provenance: every scenario records `synthetic` (the docs or spec section), `server-test` (web repo commit and test)
  or `recorded-sandbox` (date and exact request). Byte-exact bodies have theirs in `scenarios/bodies-provenance.json`.
- JSON reply bodies for an operation and status in the spec are validated against a strict overlay of the pinned spec
  (every object closed to unknown properties), with `scenarios/overlay-allow.json` for the forward-compatibility cases.
  Each scripted reply's header set is checked against the spec's response headers for that operation and status, plus
  standard HTTP headers.
- `python tools/fixtures.py` fails on `aa-live-`, an email address outside `example.com`, `example.org`,
  `example.net` or `.test`, and a 96-hex string that isn't a synthetic signing key or a signature.
- The model manifest `spec/models.json`, derived from the pinned spec, lists per model each wire field with its type,
  nullability, an always-present flag, the concept name and what a missing field decodes to. Each SDK's contract test
  compares its models with it in both directions and never parses OpenAPI itself.

### Webhook vectors

`webhooks/vectors/*.json` hold the raw body as base64, the signing key, the headers as ordered pairs, `now`, the
tolerance, the forms that run it (`raw`, `stream`, `request`), the body cap, and the expected event or error with its
`reason`. Signatures come from `openssl mac` and are re-checked with Python's hmac; bodies come from PHP
`json_encode` (`webhooks/bodies.php`), so the bytes match production. `python tools/vectors.py build` rewrites them.
The v1 and v1.1 bodies recorded from a web server test arrive with the server batch.

### What the mock server can't reach

HTTP/2, TLS and Cloudflare itself. Where the stack exposes it, the sandbox smoke test logs the negotiated HTTP
version; HTTP/2 error paths (stream resets) aren't tested in v1.

## Mock server

`mock/server.py` is one standard-library Python file, run with a pinned Python 3.11 or newer on a loopback address in
the same container as the tests (`python3 mock/server.py --port 0 --port-file <file>`). HTTP/1.1 only, and every
response carries `Connection: close`, so request counts and bodies are exact in every SDK.

| Route | What it does |
|---|---|
| `POST /_mock/sessions` | `{"scenario": id, "case": name}` or `{"example": name}`; returns `id`, `prefix`, `baseUrl` and the placeholder values |
| `GET /_mock/sessions/{id}` | The verdict: `passed`, `failures`, `unconsumed`, `unchecked` and the requests seen (API keys redacted) |
| `DELETE /_mock/sessions/{id}` | Forget a session |
| `GET /_mock/closed-port` | A loopback port with nothing listening |
| `GET /_mock/connects`, `DELETE /_mock/connects` | The proxy `CONNECT` lines seen, and clearing them |
| `POST /_mock/deliver` | Sign and deliver a webhook: `{"url", "signingKey", "kind"}` with kind `valid`, `tampered`, `stale`, `empty`, `other-environment` or `large` (`bytes`) |
| `GET /_mock/health` | Liveness |
| `CONNECT host:port` | Recorded, then the connection is closed (the proxy case) |

Deliveries copy production: Go-canonical header names, `Content-Length` always set and never chunked, no
`Content-Encoding`, and `Expect: 100-Continue` on bodies of 1 MiB or more. Example sessions are permissive: routes
answer by method and path in any order, each route's replies in turn (the last repeats), with no clock.

## Examples

Every SDK ships the example set of plan section 2.17 with the same names in the language's casing. Each runnable one
has an example scenario `examples/<name>.json` that CI opens in `example` mode with `ALSOASKED_BASE_URL` set to the
session's base URL; the check is the exit code plus an expected-stdout file in the SDK repo.

### Webhook frameworks

Each SDK ships all 16 handlers in `examples/webhooks/<framework>/`. "README" marks the README handler, which gates a
release; the others are advisory. Limits were checked on 2026-12-05; "confirm" cells are checked at the stub step.

| SDK | Framework | Raw body or form | Default body limit and how to raise it | Other setting | Checked |
|---|---|---|---|---|---|
| PHP | Laravel (README) | `$request->getContent()`, `$request->headers->all()` into `Webhooks::verify()` | The global `ValidatePostSize` throws `PostTooLargeException` above PHP `post_max_size`; raise that. Confirm what PHP does with a JSON body over it. | CSRF: the route in `routes/api.php`, or `preventRequestForgery(except: [...])`; `validateCsrfTokens` is deprecated on 13.x. Laravel turns CSRF off in tests, so only the mock delivery to the running app catches a missing exemption. | 2026-12-05 |
| PHP | Symfony | `getContent()`, `headers->all()` | PHP `post_max_size`; confirm any Symfony limit. | none | 2026-12-05 |
| TypeScript | Express (README) | `express.raw({type: 'application/json', limit})` | `raw` defaults to 100 kb, and its default type is `application/octet-stream`. | none | 2026-12-05 |
| TypeScript | Fastify | A scoped `addContentTypeParser('application/json', {parseAs: 'buffer', bodyLimit})` | `bodyLimit` defaults to 1 MiB. Confirm the scoped parser replaces the built-in JSON parser. | none | 2026-12-05 |
| TypeScript | Hono | Request overload (`c.req.raw`) | None documented; confirm `@hono/node-server`. The SDK cap applies. | none | 2026-12-05 |
| TypeScript | Next.js App Router | Request overload (`request`) | No `bodyParser` step; confirm proxy-level limits. The SDK cap applies. | none | 2026-12-05 |
| TypeScript | Cloudflare Workers | Request overload (`request`) | 100 MB request body on Free and Pro, 128 MB memory; can't be raised. | `notifyWebhooks: false` for large searches. | 2026-12-05 |
| .NET | ASP.NET Core minimal APIs (README) | `Webhooks.VerifyAsync(context.Request.Body, ...)`; `EnableBuffering` only if earlier middleware read the body | Kestrel `MaxRequestBodySize` is 30,000,000 bytes; raise it per request with `IHttpMaxRequestBodySizeFeature` before reading. Confirm the `RequestSizeLimit` attributes on minimal APIs. | none | 2026-12-05 |
| Python | Django (README) | `request.body` | `DATA_UPLOAD_MAX_MEMORY_SIZE` is 2,621,440 bytes, checked when `request.body` is read. | `@csrf_exempt`; without it the POST gets 403. | 2026-12-05 |
| Python | Flask | `request.get_data()` | `MAX_CONTENT_LENGTH` is None (no app limit). | none | 2026-12-05 |
| Python | FastAPI | `await request.body()` | Starlette's `requests.py` sets none; confirm middleware limits. | none | 2026-12-05 |
| Rust | axum (README) | `Bytes` plus `HeaderMap` | `DefaultBodyLimit` is 2 MB. | none | 2026-12-05 |
| Rust | actix-web | `web::Bytes` plus `HttpRequest` | `PayloadConfig` is 256 KiB, below the p90 of one depth-3 term. | none | 2026-12-05 |
| Go | `net/http` (README) | `VerifyWebhookRequest(r, ...)` | No framework limit; the SDK cap applies. | none | 2026-12-05 |
| Go | chi | `VerifyWebhookRequest(r, ...)` | Same as `net/http`. | none | 2026-12-05 |
| Go | gin | `VerifyWebhookRequest(c.Request, ...)` | Confirm whether gin sets a default; the SDK cap applies. | none | 2026-12-05 |

Each handler runs on a loopback port and the mock server delivers: a valid body (2xx), a tampered body (401), a stale
body (401), an empty body (2xx and a log line), a valid body from the other environment (2xx, ignored), and a body
above the framework's default limit (2xx, proving the setting was raised) where such a limit exists and can be raised.
