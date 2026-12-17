# Raw observations and the central checker

An SDK runner drives its SDK and records what it observed. The conformance repository checks that
record against the expanded scenario's expectations and its exchanges, and writes the results
document `tools/check_results.py` validates.

This keeps the request matcher, outcome matcher, normaliser, checker-vector rules, failure-reason
prefixes and trace in one standard-library Python checker instead of once per SDK. An SDK runner
still builds its own client, drives its clock, sleep, random and key seams, and serialises its own
values and errors into the contract's normalised dumps.

## Document

`scenarios/schema/observations.schema.json` is the format. A document is one run of one pass and
one client lane:

```json
{
  "format": "also-asked-observations/1",
  "sdk": "python",
  "sdkVersion": "1.0.1",
  "contract": "contract-v2.0.2",
  "contractCommit": "0123456789abcdef0123456789abcdef01234567",
  "runtime": "CPython 3.15.2",
  "mode": "in-process",
  "client": "sync",
  "observations": {
    "operations/get-account": {
      "kind": "scenario",
      "pass": "in-process",
      "construct": {"kind": "value", "type": "AlsoAskedClient", "value": {}},
      "steps": {
        "s1": {
          "kind": "value",
          "type": "Account",
          "value": {"id": "6G8QgoK9ar0E1pB7Rl0LN5mxljdAvBWb"},
          "hasMeta": true,
          "meta": {"requestId": "req_00000000000000000000000000000001", "replayed": false}
        }
      },
      "requests": [
        {
          "exchange": "x1",
          "method": "GET",
          "path": "/account",
          "urlPath": "/s/inprocess/v1.1/account",
          "query": [],
          "headers": [["X-Api-Key", "aa-sandbox-conformance0000000000000000000000000000"]],
          "body": null,
          "bodyPresent": false,
          "timeToHeaders": 30,
          "at": 0,
          "laneStartedAt": null
        }
      ],
      "startedAt": 0,
      "elapsed": 0,
      "realTime": 0.0003,
      "keysAsked": 0
    }
  }
}
```

The keys under `observations` are the keys of the results document: a scenario id, `id#case` for a
case, or `webhook-vector/<name>` for a webhook vector. `kind` is `scenario` or `vector`; a vector
observation carries its one outcome under `outcome`.

Each outcome is one of:

- `value`: the normalised dump in `value`, its runtime `type`, and its `meta` with `hasMeta`
  saying whether the value carries a `ResponseMeta`.
- `error`: the normalised error dump in `error`, the runtime `type`, and whether it has a
  `cause`.
- `cancelled` or `binding-error`.

The runner adds forms only when the scenario's expectation asks for them: `strings` (every string,
debug, JSON, pickle and cause-chain form) for `secretsAbsent`, `displayStrings` for
`stringFormsOmit`, and `serialised` (the concept fields left non-null after a serialisation round
trip) for `serialisedKeeps` and `serialisedDrops`. Serialisation expectations apply only to PHP,
Python and TypeScript; .NET, Rust and Go have no serialisation round trip and the checker skips
those keys for them. A request-form webhook vector observation may also carry `reads`
(`maxChunksRead` and `cancelled`) when the vector's expectation asks for them.

`requests` is the in-process transport's raw trace, with each request's parsed JSON `body`,
`bodyPresent`, query and header pairs, `timeToHeaders`, virtual `at` and `laneStartedAt`. An
exchange of `null` marks an unexpected request. `server` is the socket session's raw verdict
(`failures`, `unconsumed`, `unchecked`), `proxySawConnect` records the proxy case, and
`loggerCalled` records whether the scenario's throwing logger was invoked.

## Checking it

From an SDK repo with this repository at `conformance/`:

```sh
python3 conformance/tools/check_observations.py observations.json \
  --language python --output results.json
```

The checker validates the document's envelope and every observation against
`scenarios/schema/observations.schema.json` (standard-library validation, so an SDK can run it from
the submodule). An in-process scenario observation must carry its `requests` trace, even when the
scenario expects no requests; a trace naming an exchange the scenario doesn't declare fails. Error
expectation `present`/`absent` names and `fields` keys are checked against `contract/errors.json`,
and meta expectation names against `spec/models.json`'s `ResponseMeta`, so a mistyped name fails
instead of passing silently.

The checker copies `sdk`, `sdkVersion`, `contract`, `contractCommit` and `runtime` into the
results document and writes `results` entries for every observation: `passed` with an in-process
`trace` when it passed in process, or `failed` with the concatenated failure reasons. It uses
`tools/matching.py`'s `mismatches`, `tools/checker_vectors.py`'s reference matcher, and
`names.json` concept names for message placeholders. A request trace is checked against the scenario's
exchanges with the same rules as the mock server, and a media type compares case-insensitively.
The process exits non-zero when any observation failed; the results document is written either way.

The checker compares PHP, Python, .NET, Rust and Go numbers exactly and TypeScript numbers as IEEE
doubles, matching the language's JSON number semantics. Required headers that hold a `$ref` are
resolved from the observed step outcomes. Request bodies follow `spec/requests.json`'s JSON types,
so a `depth` sent as `3.0` fails the integer rule.

The `--manifest` option reads another manifest, and `--output` omitted writes the results document
to standard output. The merged results are then validated with `tools/check_results.py` as usual.

## Serving a runner

A runner that needs many single observations can start the checker once in `--serve` mode and
exchange one JSON object per line over standard input and output, instead of importing private
checker functions:

```sh
python3 conformance/tools/check_observations.py --serve --language python
```

Each request line names an `op` and the checker answers every line with one JSON object, flushed:

- `{"op": "document", "document": {...}}` — an observations document; answers with the results
  document. The request may carry top-level `language` and `manifest` (a path) overrides; every
  request may carry `language`.
- `{"op": "scenario", "scenario": {...}, "observation": {...}}` — one result entry.
- `{"op": "vector", "name": "...", "observation": {...}}` — one result entry.
- `{"op": "vectors"}` — the checker-vector problems list.
- `{"op": "quit"}` — answers `{"ok": true}` and stops.

A malformed request or an operation that raises answers `{"error": "..."}` and the process keeps
serving. The checker's `--language` and `--manifest` options are the defaults for every request.
