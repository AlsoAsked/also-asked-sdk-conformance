# SDK releases

The SDK versions for the current contract batch.
Contract changes collect under `[Unreleased]` in [CHANGELOG.md](CHANGELOG.md) and are tagged
once per batch (CONTRACT.md, "Versions"). SDK versions are independent, and each SDK release
pins the latest `contract-v*` tag: `ci/release/release.py` refuses to tag unless the
conformance submodule is on that tag, unless `--urgent-patch` is passed and the release's
CHANGELOG entry names the pinned tag and why.

| SDK | Released | Tag | Notes |
|---|---|---|---|
| PHP | 3.0.1 | `v3.0.1` | Packagist; pins contract-v7.0.6. |
| TypeScript | 2.0.2 | `v2.0.2` | npm; pins contract-v7.0.4, published after the failed `v2.0.0` and `v2.0.1` verification tags. |
| Python | 2.0.1 | `v2.0.1` | PyPI; pins contract-v7.0.6. |
| .NET | 2.0.1 | `v2.0.1` | NuGet; pins contract-v7.0.6, and `AssemblyVersion` stays 2.0.0.0. |
| Rust | 1.0.1 | `v1.0.1` | crates.io; pins contract-v7.0.6. |
| Go | 1.0.1 (no `/vN`) | `v1.0.1` | Go module proxy; pins contract-v7.0.6, and go.mod stays without a `/vN` suffix. |

contract-v7.0.7 changes only the docs tables renderer, which renders each SDK's pinned contract data, so no SDK
release repins it. The next SDK release pins the latest `contract-v*` tag as usual.

This batch is the latest `contract-v*` tag. Do not retag or rewrite released contract history.
