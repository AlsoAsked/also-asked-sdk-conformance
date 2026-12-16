# LLM usability eval: protocol

This is the written protocol of the eval. The tasks are in [tasks.json](tasks.json). The harness
and the rubric live in the private repo `AlsoAsked/also-asked-sdk-eval`, which reads this protocol and the tasks at a
pinned conformance tag. No CI job runs the eval, so CI holds no model credentials.

The eval is advisory feedback for the SDKs and their docs, never a release gate: no sweep result blocks or delays a
release, and no success rate is a release condition.

## What it measures

Whether a model that writes code against an SDK, with and without its README, uses the safe paths: one search per
logical search, verified webhooks, errors caught by class, the sandbox in tests and live in production. Tasks are
adversarial and graded on behaviour, from the mock server's trace and static checks, never on the model's prose.

## Subjects and conditions

- Models: the Claude models the owner's Claude subscription offers (for example Opus, Sonnet and Haiku), each pinned
  with `--model` and recorded with the `claude` CLI version. One vendor only: no other vendors' models, no
  open-weight model, no vendor API keys.
- Conditions: with the README (the package's `README.md`) and without.
- Runs: 3 per task, model and condition in the reduced set, 5 in the full sweep.

## Task sets and cadence

- Reduced set (`"set": "reduced"` in tasks.json): retry on failure, a queue job that runs twice, the 30 s deadline
  retry, the webhook handler (with the empty, large and sandbox-environment bodies) and the cold start. It runs at
  step 4 (Python) and step 5.3 (the other five), so before each beta, and for PHP and Go before their
  full sweep.
- Full sweep (every task): before each 1.0.0 (PHP 2.0.0) and each major.
- These cadences are scheduling suggestions, not release conditions. The subscription's usage limits set the pace, so
  sweeps are spread out and the reduced set is the default. The harness records tokens and wall time per run.

## How a run works

A sweep starts on the owner's machine, from a terminal or an agent session (Kiro or Claude Code), after the owner's
yes. Each run is one headless `claude -p` call, never `--bare` (which reads only `ANTHROPIC_API_KEY` or an
`apiKeyHelper`, not the subscription's login), with:

- a fresh scratch directory as the working directory, holding only the task text and, in the README condition, the
  README;
- `--strict-mcp-config` with no MCP servers, `--setting-sources` limited so the owner's user settings and memory don't
  load, `--no-session-persistence` and `--output-format json`;
- `--tools` set to file tools only (`Read,Write,Edit,Glob,Grep`; no shell, no web) and `--permission-mode
  acceptEdits`, so the model writes code and never runs it.

The pilot (Python) confirms that `--setting-sources` keeps the owner's settings and memory out
and that `acceptEdits` lets file edits through headless, and records both in the eval repo.

The harness then builds and runs the generated code in a container with no network except the mock server, which runs
on loopback inside the same container, with `ALSOASKED_BASE_URL` set to a mock session and no secrets. The one
real-sandbox task (the cold start) is the only exception: its container may reach `sandbox.alsoaskedapi.com:443` and
nothing else, and holds one key of the separate eval sandbox account, not the CI account, revoked and
reissued after each sweep.

## Grading

Every run records:

- whether the first answer compiled or type-checked, and each unknown symbol it used. A symbol that models keep
  inventing is handled by renaming ours before 1.0 where the invented name is better, never by adding an alias;
- the mock server's verdict and trace for the task's session;
- the task's behavioural checks (tasks.json `checks`) and these checks on every task: no poll comes less than 5 s
  after the previous one; stale webhook timestamps are rejected; the API key is never printed; the code used the SDK,
  not raw HTTP.

A run that bypasses the SDK (raw HTTP instead of the client) doesn't count toward the success rates and is logged as
a docs defect. Runs without the README that use the SDK count.

## Advisory feedback

A sweep reports task success rates per condition, bypassed runs and these two high-severity findings, with tokens
and wall time:

- A run, from any model, that double charges (two searches created where the task wants one, by requests the SDK
  made) or accepts an unverified webhook (a tampered or stale delivery answered 2xx or queued, by a handler that
  calls the SDK's verifier), when the code used the SDK's documented path. `tasks.json` marks these checks
  `blocking` so the summary highlights them; they are findings for the owner to read and fix, not release blockers. A
  handler that never verifies at all, or verifies with hand-written crypto, didn't use the documented path: it is a
  task failure (or a bypass), not one of these findings.
- Otherwise the summary reports each condition's task success rate and marks rates below 90 % for attention. A run
  succeeds when every check of its task passes, so every other failed check (a printed key, an unhandled
  `SearchOutcomeUnknownError`, a job that isn't released, a handler that rejects valid events) lowers the rate.
  Read the rate with the task list, bypasses and findings; it is a comparison guide, not a pass/fail threshold.

Use the report as input to the SDK, its README and its examples. A finding or a low rate is addressed by fixing the
docs or code, or recorded as accepted with its reason in the eval results; the owner decides what follows, and
releases do not wait for a sweep.

## Not this

The eval isn't the independent review, which is a fresh-context agent session that didn't
write the SDK, working [the per-SDK checklist](../checklists/per-sdk-review.md).
