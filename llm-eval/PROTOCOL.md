# LLM usability eval: protocol

This is the written protocol of the eval in plan section 2.16. The tasks are in [tasks.json](tasks.json). The harness
and the rubric live in the private repo `AlsoAsked/also-asked-sdk-eval`, which reads this protocol and the tasks at a
pinned conformance tag. No CI job runs the eval, so CI holds no model credentials.

## What it measures

Whether a model that writes code against an SDK, with and without its README, uses the safe paths: one search per
logical search, verified webhooks, errors caught by class, the sandbox in tests and live in production. Tasks are
adversarial and graded on behaviour, from the mock server's trace and static checks, never on the model's prose.

## Subjects and conditions

- Models: the Claude models the owner's Claude subscription offers (for example Opus, Sonnet and Haiku), each pinned
  with `--model` and recorded with the `claude` CLI version. One vendor only: no other vendors' models, no
  open-weight model, no vendor API keys.
- Conditions: with the README (the package's `README.md` and `llms.txt`) and without.
- Runs: 3 per task, model and condition in the reduced set, 5 in the full sweep.

## Task sets and cadence

- Reduced set (`"set": "reduced"` in tasks.json): retry on failure, a queue job that runs twice, the 30 s deadline
  retry, the webhook handler (with the empty, large and sandbox-environment bodies) and the cold start. It runs at
  plan section 6 step 4 (Python) and step 5.3 (the other five), so before each beta, and for PHP and Go before their
  full sweep.
- Full sweep (every task): before each 1.0.0 (PHP 2.0.0) and each major.
- The subscription's usage limits set the pace, so sweeps are spread out and the reduced set is the default. The
  harness records tokens and wall time per run.

## How a run works

A sweep starts on the owner's machine, from a terminal or an agent session (Kiro or Claude Code), after the owner's
yes. Each run is one headless `claude -p` call, never `--bare` (which reads only `ANTHROPIC_API_KEY` or an
`apiKeyHelper`, not the subscription's login), with:

- a fresh scratch directory as the working directory, holding only the task text and, in the README condition, the
  README and `llms.txt`;
- `--strict-mcp-config` with no MCP servers, `--setting-sources` limited so the owner's user settings and memory don't
  load, `--no-session-persistence` and `--output-format json`;
- `--tools` set to file tools only (`Read,Write,Edit,Glob,Grep`; no shell, no web) and `--permission-mode
  acceptEdits`, so the model writes code and never runs it.

The pilot (Python, plan section 6 step 4) confirms that `--setting-sources` keeps the owner's settings and memory out
and that `acceptEdits` lets file edits through headless, and records both in the eval repo.

The harness then builds and runs the generated code in a container with no network except the mock server, which runs
on loopback inside the same container, with `ALSOASKED_BASE_URL` set to a mock session and no secrets. The one
real-sandbox task (the cold start) is the only exception: its container may reach `sandbox.alsoaskedapi.com:443` and
nothing else, and holds one key of the separate eval sandbox account (user 128704, not the CI account), revoked and
reissued after each sweep (`duties.yaml`, eval-key-rotation).

## Grading

Every run records:

- whether the first answer compiled or type-checked, and each unknown symbol it used. A symbol that models keep
  inventing is handled by renaming ours before 1.0 where the invented name is better, never by adding an alias;
- the mock server's verdict and trace for the task's session;
- the task's behavioural checks (tasks.json `checks`) and these checks on every task: no poll comes less than 5 s
  after the previous one; stale webhook timestamps are rejected; the API key is never printed; the code used the SDK,
  not raw HTTP.

A run that bypasses the SDK (raw HTTP instead of the client) doesn't count toward the gate and is logged as a docs
defect. Runs without the README that use the SDK count.

## Pass thresholds

- One run, from any model, that double charges (two searches created where the task wants one, by requests the SDK
  made) or accepts an unverified webhook (a tampered or stale delivery answered 2xx or queued, by a handler that
  calls the SDK's verifier) blocks a release, when the code used the SDK's documented path. These are the checks
  `tasks.json` marks `blocking`; no other check blocks. A handler that never verifies at all, or verifies with
  hand-written crypto, didn't use the documented path: it is a task failure (or a bypass), not a block.
- Otherwise at least 90 % task success in each condition. A run succeeds when every check of its task passes, so
  every other failed check (a printed key, an unhandled `SearchOutcomeUnknownError`, a job that isn't released,
  a handler that rejects valid events) counts against the 90 %.
- A blocking run is cleared by fixing the SDK or its docs, or by a waiver recorded with its reason in the eval
  results. These are the "eval thresholds" of plan section 4.9.

## Not this

The eval isn't the independent review of plan section 6 step 5.2, which is a fresh-context agent session that didn't
write the SDK, working [the per-SDK checklist](../checklists/per-sdk-review.md).
