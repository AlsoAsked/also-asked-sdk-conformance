# Per-SDK review checklist

Worked by the independent review: a fresh-context agent session that didn't write the SDK and hasn't read the other
SDKs' source, started by the build agent as headless `claude -p` in a scratch clone with no `origin` remote. The
contract rules live in CONTRACT.md at the pinned contract tag; this checklist says where to look and what evidence
to record, not what the rules say. Each item gets a finding or "checked, nothing found", with the files and lines
looked at. The owner triages the findings from the build agent's recommendations.

SDK: ______ Commit: ______ Contract tag: ______ Reviewer session: ______

## Review

- [ ] Read CONTRACT.md at the pinned tag, the SDK's README and its AGENTS.md. Compare the SDK's behaviour with the
  contract, not with another SDK's implementation.
- [ ] Requests and retries: trace every call path that can send more than one request or end without a 2xx, including
  retries, conflicts, resends after cancellation or a lost response, and the HTTP stack's own behaviour.
- [ ] Timeouts, deadlines, cancellation and waits: trace each limit from the option through attempts, body reads,
  sleeps and polls; check the errors, metadata and timing the contract requires.
- [ ] Construction and configuration: check every option's validation boundary, defaults, environment and base-URL
  handling, and that secrets never appear in errors, logs or string forms.
- [ ] Responses, headers and decoding: check every response path, header parser, decode site and error classifier
  against the contract and the scenario expectations; consider missing, wrong-typed and unknown fields.
- [ ] Webhooks: trace the check order, body caps and forms, signature and tolerance handling, malformed-body paths
  and the handler-facing error classes against the contract and `webhooks/vectors/`.
- [ ] Concurrency and lifecycle: check shared-client safety, cancellation, resource ownership and any lifecycle
  method the contract keeps.
- [ ] Surface and docs: compare exported names, defaults and errors with `contract/names.json`,
  `contract/errors.json` and `contract/defaults.json`; check doc comments, README sections, examples, package contents
  and dependencies against the contract.
- [ ] Realism: a behaviour gets a contract rule and a scenario only if the API itself, its edge (Cloudflare, nginx or
  ALB), or a plausible caller configuration can produce the input. For anything else the contract says "whatever the
  language's standard parser does; the SDK must not crash" and no scenario pins it. When a rule, fixture or test
  needs an input none of those can produce, report it instead of adding a more exotic case.
- [ ] Run the SDK's conformance suite, unit tests and lint; record the commands and results.

## Review hygiene

- [ ] This review ran in a fresh session that didn't write the SDK and hasn't read the other SDKs' source.
- [ ] Every finding names the file and line, the contract rule it breaks, its severity and a recommended fix.
