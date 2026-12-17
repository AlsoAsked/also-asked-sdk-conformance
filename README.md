# AlsoAsked SDK conformance

The shared contract, scenarios, mock server and tooling that every AlsoAsked SDK is built and tested against. Each SDK
pins this repository as a git submodule at `conformance/`, at a `contract-vX.Y.Z` tag.

Status: frozen since `contract-v1.0.0` (2026-12-07). Every change since follows CONTRACT.md, "Versions", and has a
CHANGELOG.md entry.

## What is here

- [CONTRACT.md](CONTRACT.md): every rule, with the names, errors and defaults tables generated from
  [contract/](contract/) (`names.json`, `errors.json`, `defaults.json`, `packages.json`), which SDK checks read.
- [spec/](spec/): the pinned bundled OpenAPI spec as JSON with its source commit, the model manifest, the reviewed
  English names of every language and region code, `locales.json` (the codes with those names, which SDKs generate
  their constants from), and the spec repo's termbase and Vale styles from the same commit.
- [scenarios/](scenarios/): the scenario schema, the authored scenario sources (`src/`), the expanded files runners
  read (`expanded/`), the fixture library of spec examples, the manifest, the byte-exact reply bodies and the checker
  vectors. `backlog.json`, the scenarios still to write before the freeze, has been empty since the freeze.
- [webhooks/](webhooks/): the webhook vectors, with bodies from PHP `json_encode` and signatures from openssl.
- [mock/server.py](mock/server.py): the mock server, one standard-library Python file.
- [examples/](examples/): one example scenario per runnable SDK example, as a source (`src/`) and expanded
  (`expanded/`).
- [shared/](shared/): the shared lint configs, the Vale SDK variant, the shared blocks of `mise.toml`,
  `.editorconfig` and `.gitattributes`, and the `install-tools` composite action under `shared/gh-actions/`
  (it installs the pinned mise when missing, then the requested tools).
- [ci/](ci/): the CI and release templates, the release scripts and the weekly health checks.
- [tools/](tools/): the repository checks, the README check, the snippet script and the fixture check.
- [OBSERVATIONS.md](OBSERVATIONS.md): the raw observation format an SDK runner dumps, and the
  standard-library checker that turns it into a results document.
- [RELEASES.md](RELEASES.md): the planned SDK releases and the contract's latest-pin rule.
- [llm-eval/](llm-eval/): the advisory eval protocol and tasks. [checklists/](checklists/): the review checklists.

## Using it from an SDK repo

```sh
git submodule add https://github.com/AlsoAsked/also-asked-sdk-conformance.git conformance
git -C conformance checkout contract-vX.Y.Z  # the newest release in CHANGELOG.md
python3 conformance/tools/sync_shared.py --write .
```

Then the SDK's lint job runs `python3 conformance/tools/sync_shared.py --check .`,
`python3 conformance/ci/release/check_template.py .`, the README check and the snippet check; its tests start the
mock server with `python3 conformance/mock/server.py --port 0 --port-file <file>` and check their results file with
`python3 conformance/tools/check_results.py`. CONTRACT.md has the details.

## Working on this repo

```sh
mise install
mise generate git-pre-commit --hook pre-push --task lint --write
mise run check
```

`mise run fmt` regenerates the derived files (the model manifest, the CONTRACT.md tables, the scenario manifest and the
yamllint requirements) and formats Python, JSON and TOML. To pin a new spec commit, run
`uv run --locked python tools/spec.py pin --git <spec checkout> --commit <sha>`. To rebuild the webhook vectors,
run `uv run --locked python tools/vectors.py build` (needs php and openssl).

## SDK contract pins

Written by `python3 ci/health/health.py sdk-table --write README.md`; the weekly SDK health run shows the current
table in its summary, so a lagging SDK is visible. Private repos are skipped. The copy below was last written on
2026-12-06, before any SDK pinned a contract tag or released, so it is out of date: read the latest weekly run.

<!-- BEGIN generated: sdk-table -->
| SDK | Repo | Pinned contract | Latest release |
|---|---|---|---|
| php | `AlsoAsked/also-asked-php` | contract-v1.3.3 | v2.0.1 |
| typescript | `AlsoAsked/also-asked-typescript` | contract-v1.3.3 | v1.0.1 |
| dotnet | `AlsoAsked/also-asked-dotnet` | contract-v1.3.3 | none |
| python | `AlsoAsked/also-asked-python` | contract-v1.3.3 | v1.0.1 |
| rust | `AlsoAsked/also-asked-rust` | private, skipped | not published |
| go | `AlsoAsked/also-asked-go` | private, skipped | not published |
<!-- END generated: sdk-table -->

## Daily sandbox credit budgets

The six SDK repos and this repo share the CI sandbox account (user 128703): 1,000 sandbox credits
per 24 hours and one search history.

| Repo | Daily budget (credits) | What spends it |
|---|---|---|
| `also-asked-php` | 120 | Smoke tests on push, release checks |
| `also-asked-typescript` | 120 | Smoke tests on push, release verify |
| `also-asked-dotnet` | 120 | Smoke tests on push, release verify |
| `also-asked-python` | 120 | Smoke tests on push, release verify |
| `also-asked-rust` | 120 | Smoke tests on push, release verify |
| `also-asked-go` | 120 | Smoke tests on push, release checks |
| `also-asked-sdk-conformance` | 200 | The replay and mismatch tests, and the six weekly smoke suites |
| Total | 920 of 1,000 | |

A smoke run spends about 5 credits and sends about 30 requests; the error terms and the free 402 cost nothing. The
replay and mismatch tests spend about 2 credits and 10 requests a run. Tests touch only searches their own run created.

## Inventory

Hand-kept: update it in the commit that adds or removes a repo, workflow, environment, pinned tool or script.

### Repos

| Repo | Visibility | Role |
|---|---|---|
| `AlsoAsked/also-asked-sdk-conformance` | public | This repo |
| `AlsoAsked/also-asked-php` | public | PHP SDK (2.x replaces 1.x on `main`; `1.x` branch unmaintained) |
| `AlsoAsked/also-asked-typescript` | private | TypeScript SDK |
| `AlsoAsked/also-asked-dotnet` | private | .NET SDK |
| `AlsoAsked/also-asked-python` | private | Python SDK |
| `AlsoAsked/also-asked-rust` | private | Rust SDK |
| `AlsoAsked/also-asked-go` | private | Go SDK |
| `AlsoAsked/also-asked-sdk-eval` | private | LLM eval harness and rubric |
| `AlsoAsked/.github` | public | Org SECURITY.md and issue-template config |

### Workflows of this repo

| Workflow | Runs on | What it does |
|---|---|---|
| `ci.yml` | push to `main`, pull requests, dispatch | `lint` (`mise run lint`), `test` (`mise run test`), `ci-passed`; fork pull requests run no fork code and fail the required `ci-passed` check on a hosted runner |
| `codeql.yml` | push to `main`, weekly, dispatch | CodeQL for `actions` and `python` (advisory) |
| `contract-tag.yml` | push of a `contract-v*` tag | `check-tag`: the tagged commit's newest CHANGELOG section and `Contract version:` line name the tag |
| `sandbox.yml` | push touching `sandbox/`, weekly (Monday 06:47 UTC), dispatch | The replay and mismatch tests in the `sandbox` environment |
| `sdk-health.yml` | weekly (Monday 06:17 UTC), dispatch | The central weekly schedule of: the repo checks, each public SDK's `health:*` tasks |

### Environments of this repo

| Environment | Branches and tags | Secrets |
|---|---|---|
| `sandbox` | `main`, `v*` | `ALSOASKED_API_KEY` (key `sdk-ci also-asked-sdk-conformance` on the CI sandbox account) |

### Pinned tools

| Tool | Version | Where |
|---|---|---|
| mise | v2026.11.14 | CI binary by SHA-256 (`shared/gh-actions/install-tools/action.yml` and `ci/release/template.yml`) |
| actionlint, gh, rumdl, shellcheck, typos, Vale, zizmor | see `shared/blocks/mise-tools.block` | `mise.toml` shared block, `mise.lock` |
| Biome, tombi, uv | see `mise.toml` | `mise.toml`, `mise.lock` |
| Python | 3.11.18 and 3.15.2 | `actions/setup-python` in the workflows |
| jsonschema, mypy, PyYAML, ruff, yamllint | see `pyproject.toml` | `uv.lock` |
| Actions | checkout v7.0.1, setup-dotnet v6.1.0, setup-go v7.1.0, setup-node v7.1.0, setup-python v7.1.0, upload-artifact v7.0.2, download-artifact v8.0.2, attest v4.2.2, codeql-action v4.39.5 | the `# PIN` lines of `ci/ci-template.yml`; full commit SHAs in the workflows and templates |

### Scripts

| Script | Runs where | Purpose |
|---|---|---|
| `mock/server.py` | every SDK's tests, this repo's self-test | The mock server |
| `tools/spec.py` | here | Pin the spec; derive the manifest, locales and Vale SDK variant |
| `tools/contract.py` | here, `contract-tag.yml` | Generate CONTRACT.md's tables; `check-tag` checks a pushed contract tag |
| `tools/scenarios.py`, `tools/examples.py`, `tools/vectors.py` | here | Validate scenarios, examples and webhook vectors |
| `tools/checker_vectors.py` | here | The reference matcher that proves `scenarios/checker-vectors.json`; each runner feeds the vectors to its own matcher |
| `tools/fixtures.py` | here and SDK repos | Fail on live keys, real emails and real signing keys |
| `tools/check_results.py` | SDK repos | Compare a runner's results with the manifest |
| `tools/check_observations.py`, `tools/observations_schema.py` | SDK repos, here | Validate raw observations against the schema and turn them into a results document; `--serve` mode answers JSON-line requests |
| `tools/surface.py` | SDK repos, here | Compare an SDK's exported names with `contract/names.json` |
| `tools/names.py` | here | Write and check `contract/names.json`'s generated rows |
| `tools/expand.py`, `tools/matching.py` | here | Expand scenarios and examples, and the partial-value matcher the observations and checker-vector checks share |
| `tools/review_artefacts.py` | here, cross-SDK review | Render defaults, error tables, scenario verdicts, User-Agents and package contents side by side |
| `tools/sync_shared.py` | SDK repos and here | Copy and check the shared blocks and the `install-tools` action (biome.json is not copied) |
| `tools/readme_check.py`, `tools/snippets.py` | SDK repos, spec repo | The README template and snippet sync |
| `tools/docs_tables.py` | spec repo, through `snippets.py` | Render the developer docs' contract tables |
| `tools/check_all.py` | here | Run every repository check |
| `ci/release/*.py` | SDK release tasks and jobs | `release.py`, `ci_green.py`, `notes.py`, `same_bytes.py`, `publish_draft.py`, `retire_betas.py`, `check_template.py` |
| `ci/health/health.py` | here, weekly | Visibility, spec drift, registry names, Packagist, the reminder, the pin table and the pin report |
| `sandbox/test_sandbox.py` | here, `sandbox.yml` | The replay and mismatch tests |

## Licence

MIT, copyright Arasaka Corporation Limited. See [LICENSE](LICENSE). Security reports: [SECURITY.md](SECURITY.md).
