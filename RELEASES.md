# Planned releases

The SDK versions planned for the current contract batch. Contract changes collect under
`[Unreleased]` in [CHANGELOG.md](CHANGELOG.md) and are tagged once per batch (CONTRACT.md,
"Versions"). SDK versions are independent, and each SDK release pins the latest `contract-v*`
tag: `ci/release/release.py` refuses to tag unless the conformance submodule is on that tag,
unless `--urgent-patch` is passed and the release's CHANGELOG entry names the pinned tag and why.

| SDK | Planned release | Notes |
|---|---|---|
| PHP | 3.0.0 | Breaking: native logger types, rewritten timeouts, and the other contract changes in this batch. |
| TypeScript | 2.0.0 | Breaking: native timeouts, `dangerouslyAllowBrowser`, and the other contract changes in this batch. |
| Python | 2.0.0 | Breaking: native logger types, rewritten timeouts, and the other contract changes in this batch. |
| .NET | 2.0.0 | Breaking: `RequestOptions` per-call overrides, updated `AssemblyVersion` 2.0.0.0, and the other contract changes in this batch. |
| Rust | first release | No earlier release; carries the contract changes in this batch. |
| Go | first release (v1.0.0, no `/vN`) | No earlier release; go.mod stays without a `/vN` suffix. |

The contract batch is planned as `contract-v7.0.0`. It is tagged only when the lead asks; do not
retag or rewrite released contract history.
