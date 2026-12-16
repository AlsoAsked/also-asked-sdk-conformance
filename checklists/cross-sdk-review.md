# Cross-SDK review checklist

Worked before each wave's 1.0: wave 1 reviews Python, PHP and TypeScript; wave 2 reviews all
six on the same contract version. It compares generated artefacts side by side, not source.

Wave: ______ Contract tag: ______ SDK commits: ______

- [ ] Symbol matrix: each SDK's exported names against `contract/names.json`, side by side; no unlisted public member;
  the `(p)` cells all decided.
- [ ] Defaults: each SDK's defaults dump against `contract/defaults.json`, with units.
- [ ] Error table: each SDK's error classes, parents, `retryable` and fields against `contract/errors.json`.
- [ ] Normalised scenario traces side by side for every scenario: the same requests, the same outcomes, the same
  elapsed virtual time.
- [ ] READMEs: the template check passes for each; the same section order; the snippets match their example regions.
- [ ] User-Agents: `also-asked-<lang>/<version> (<runtime>/<version>)` from each, with the suffix rule.
- [ ] Package contents: each package's allow-list holds; no conformance data, fixtures or `llms.txt` ships.
- [ ] Messages: the outcome-unknown and wait-timeout messages use each SDK's own names.
- [ ] Every SDK's packaging and post-publish tests pass, and its latest advisory eval feedback is recorded for the
  owner to read.
