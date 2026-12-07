# Agent instructions

- Run `mise run check` before pushing; CI runs the same tasks. `mise run fmt` regenerates the derived files.
- [CONTRACT.md](CONTRACT.md) is the contract. Its tables are generated from `contract/*.json` and `spec/models.json`:
  edit the JSON, never the tables between `<!-- BEGIN generated -->` markers.
- Don't edit generated or copied files by hand: `spec/openapi.json`, `spec/models.json`, `spec/requests.json`, `spec/vale/`, `spec/style/`,
  `scenarios/manifest.json`, `scenarios/expanded/`, `examples/expanded/`, the generated rows of
  `contract/names.json`, `webhooks/vectors/`, `shared/vale/AlsoAskedSDK/` and `shared/yamllint-requirements.txt`.
  Edit scenario and example sources under `src/`, then run `mise run fmt`. `scenarios/bodies/` holds byte-exact
  bodies: never reformat them.
- `mock/server.py` and everything under `ci/` and the SDK-facing tools stay standard-library Python, runnable on
  Python 3.11 from an SDK's submodule.
- Fixtures use synthetic values only (`tools/fixtures.py`): no live key prefix, `example.com` addresses, and the
  synthetic signing keys of `tools/vectors.py`.
- Commit messages are one plain imperative sentence, with the CHANGELOG entry in the same commit.
