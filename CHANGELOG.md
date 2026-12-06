# Changelog

Contract versions of the AlsoAsked SDKs, in [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format. Each
release entry names its tag, `contract-vX.Y.Z` (CONTRACT.md, "Versions"), and breaking entries start with
**Breaking:**.

## [Unreleased]

### Added

- The shared lint configs, Vale config and shared blocks of `mise.toml`, `.editorconfig` and `.gitattributes` in `shared/`, with `tools/sync_shared.py` to copy and check them.
- The pinned spec (also-asked-api-specification 6e806b8) as JSON with its source commit, termbase and Vale styles, the model manifest derived from it, the SDK variant of the Vale style, and the reviewed English names of the language and region codes. `locales.json` follows once the spec drops `cu` and `kp`.
- CONTRACT.md, with its names, errors, defaults, decoding and blocking-time tables generated from `contract/names.json`, `errors.json`, `defaults.json`, `packages.json` and the model manifest.
- `tools/names.py`, which generates the field, enum-constant and PHP value-object rows of `contract/names.json` from the model manifest and the table's casing and case rules, and checks every cell: an exact symbol or a note, an owner the language has, the symbol's form, no two alike symbols under one owner, and rows for every model, enum, error class and error field.
- CONTRACT.md states the expansion rules, the reference checks, the `Date` rule, that `iterateSearches` sends `page=1`, that `waitForSearch`'s immediate first GET is this contract's decision, when `locales.json` appears, `timeScale` and the delivery error; value columns show `true` and `false`; the blocking-time table takes the worst case over every attempt ordering; `httpClient` is an enum.
- The scenario schema (version 0.1), the first scenarios and wire cases with their manifest, byte-exact and pre-encoded bodies with provenance, the strict spec overlay and header-set checks, and the backlog of scenarios to write before the freeze.
- Authored scenario and example sources under `scenarios/src/` and `examples/src/`, with reply bodies taken from the spec's examples through the fixture library `scenarios/fixtures.json` and RFC 6902 patches. `tools/expand.py` fills the spec's response headers for each operation and status and each method's request headers, and writes the files runners read to `scenarios/expanded/` and `examples/expanded/`; the check fails when they drift. The virtual clock starts at 2026-12-01T12:00:00Z (epoch 1796126400) and `X-RateLimit-Reset` follows the server's time at each exchange.
- Reference checks (`tools/references.py`) that derive what each scenario's expectations must say from its own script: meta and error IDs, credits, rate limits and `resetAt`, attempts, `retryAfter`, `retryBefore`, `present` and `absent` (now required on every error expectation), and every window from the timing model. Reply headers are checked against the spec both ways with their values, with `outsideSpec` for deliberate departures; request bodies and example replies against the strict overlay; and `spec.py check` covers the bundle's canonical hash, the server defaults and the error types (`errors.json` `unmapped`).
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
- Cleanups: the overlay allow-list check is a set difference, `wire/request-headers` requires the literal User-Agent suffix, `faults/bad-encoding` drops a no-op `onlyFor`, the mock records a reset-before-write request as unchecked, and the release and health scripts drop the `__all__` lines that kept unused imports.
- CI runs `mise run lint` and `mise run test`, and CodeQL also analyses the Python.
