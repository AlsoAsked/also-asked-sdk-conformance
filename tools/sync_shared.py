"""Copy the shared blocks into a repo, or fail when they drift from the pinned submodule.

Usage, from an SDK repo with this repo mounted at `conformance/`:
    python3 conformance/tools/sync_shared.py --write .     # what `mise run sync-shared` runs
    python3 conformance/tools/sync_shared.py --check .     # what each repo's lint job runs

The marked blocks sit between `# BEGIN shared` and `# END shared` in mise.toml, .editorconfig and
.gitattributes. Whole files: .github/actions/install-tools/action.yml is copied from
shared/gh-actions/install-tools/action.yml into every repo (this one included), .vale.ini must equal
shared/vale/sdk.vale.ini, and outside the TypeScript repo biome.json must extend the shared
JSON-only config. Standard library only.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SHARED = HERE / "shared"
BEGIN = "# BEGIN shared"
END = "# END shared"
BLOCKS = {
    "mise.toml": "blocks/mise-tools.block",
    ".editorconfig": "blocks/editorconfig.block",
    ".gitattributes": "blocks/gitattributes.block",
}
BIOME_TEMPLATE = (
    "{{\n"
    '  "$schema": "https://biomejs.dev/schemas/2.6.9/schema.json",\n'
    '  "extends": ["./{path}/shared/biome.json"]\n'
    "}}\n"
)


def replace_block(text: str, block: str, where: str) -> str:
    """Return `text` with its shared block replaced by `block`."""
    lines = text.splitlines(keepends=True)
    try:
        start = next(i for i, line in enumerate(lines) if line.rstrip("\n") == BEGIN)
        end = next(i for i, line in enumerate(lines) if line.rstrip("\n") == END and i > start)
    except StopIteration:
        msg = f"{where} has no `{BEGIN}` ... `{END}` block"
        raise ValueError(msg) from None
    return "".join(
        [*lines[: start + 1], block if block.endswith("\n") else block + "\n", *lines[end:]]
    )


def expected_files(repo: Path, submodule: str) -> dict[Path, str]:
    """Return each shared file's expected content in `repo`."""
    out: dict[Path, str] = {}
    for name, block_name in BLOCKS.items():
        path = repo / name
        current = path.read_text(encoding="utf-8") if path.exists() else f"{BEGIN}\n{END}\n"
        block = (SHARED / block_name).read_text(encoding="utf-8")
        out[path] = replace_block(current, block, name)
    vale = (
        (SHARED / "vale" / "sdk.vale.ini")
        .read_text(encoding="utf-8")
        .replace("{submodule}", submodule)
    )
    if submodule != ".":
        out[repo / ".vale.ini"] = vale
        if not (repo / "package.json").exists():
            out[repo / "biome.json"] = BIOME_TEMPLATE.format(path=submodule)
    out[repo / ".github" / "actions" / "install-tools" / "action.yml"] = (
        SHARED / "gh-actions" / "install-tools" / "action.yml"
    ).read_text(encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="copy the shared blocks into the repo")
    mode.add_argument("--check", action="store_true", help="fail when the repo's copies differ")
    parser.add_argument("repo", type=Path, help="the repo root")
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    submodule = Path(os.path.relpath(HERE, repo)).as_posix()
    try:
        files = expected_files(repo, submodule)
    except ValueError as exc:
        print(exc, file=sys.stderr)  # noqa: T201
        return 1
    drift = []
    for path, content in files.items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == content:
            continue
        if args.write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
        else:
            drift.append(path.relative_to(repo).as_posix())
    if drift:
        print(  # noqa: T201
            f"Shared files differ from the pinned conformance submodule: {', '.join(drift)}. "
            "Run `mise run sync-shared` and commit the result.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
