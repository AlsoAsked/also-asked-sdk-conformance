# SDK releases

The SDK versions for the current contract batch.
Contract changes collect under `[Unreleased]` in [CHANGELOG.md](CHANGELOG.md) and are tagged
once per batch (CONTRACT.md, "Versions"). SDK versions are independent, and each SDK release
pins the latest `contract-v*` tag: `ci/release/release.py` refuses to tag unless the
conformance submodule is on that tag, unless `--urgent-patch` is passed and the release's
CHANGELOG entry names the pinned tag and why.

| SDK | Released | Tag | Notes |
|---|---|---|---|
| PHP | 3.0.2 | `v3.0.2` | Packagist; repins contract-v7.0.7 for the docs options tables. |
| TypeScript | 2.0.3 | `v2.0.3` | npm; repins contract-v7.0.7 for the docs options tables. |
| Python | 2.0.2 | `v2.0.2` | PyPI; repins contract-v7.0.7 for the docs options tables. |
| .NET | 2.0.2 | `v2.0.2` | NuGet; repins contract-v7.0.7 for the docs options tables; `AssemblyVersion` stays 2.0.0.0. |
| Rust | 1.0.2 | `v1.0.2` | crates.io; repins contract-v7.0.7 for the docs options tables. |
| Go | 1.0.2 (no `/vN`) | `v1.0.2` | Go module proxy; repins contract-v7.0.7, and go.mod stays without a `/vN` suffix. |

This batch is the latest `contract-v*` tag. Do not retag or rewrite released contract history.
