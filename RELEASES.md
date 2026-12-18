# SDK releases

The SDK versions released for the current contract batch. All six SDKs have now shipped.
Contract changes collect under `[Unreleased]` in [CHANGELOG.md](CHANGELOG.md) and are tagged
once per batch (CONTRACT.md, "Versions"). SDK versions are independent, and each SDK release
pins the latest `contract-v*` tag: `ci/release/release.py` refuses to tag unless the
conformance submodule is on that tag, unless `--urgent-patch` is passed and the release's
CHANGELOG entry names the pinned tag and why.

| SDK | Released | Tag | Notes |
|---|---|---|---|
| PHP | 3.0.0 | `v3.0.0` | Packagist; breaking release with native logger types and rewritten timeouts. |
| TypeScript | 2.0.2 | `v2.0.2` | npm; published after the failed `v2.0.0` and `v2.0.1` verification tags. |
| Python | 2.0.0 | `v2.0.0` | PyPI; breaking release with native logger types and rewritten timeouts. |
| .NET | 2.0.0 | `v2.0.0` | NuGet; breaking release with `RequestOptions` and `AssemblyVersion` 2.0.0.0. |
| Rust | 1.0.0 | `v1.0.0` | crates.io; first release. |
| Go | 1.0.0 (no `/vN`) | `v1.0.0` | Go module proxy; first release, and go.mod stays without a `/vN` suffix. |

This batch is the latest `contract-v*` tag. Do not retag or rewrite released contract history.
