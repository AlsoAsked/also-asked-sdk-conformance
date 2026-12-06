"""Copy example regions into README.md, llms.txt and docs pages, or fail on a difference (2.17).

Usage, from an SDK repo with this repo at `conformance/`:
    python3 conformance/tools/snippets.py check --language python   # README.md and llms.txt
    python3 conformance/tools/snippets.py write --language python   # copy the regions in
    python3 conformance/tools/snippets.py docs --language python \
        --sdk ../also-asked-python --tag v1.0.0 \
        --pages docs --record tools/sdk-snippets.json                       # from the spec repo
    python3 conformance/tools/snippets.py verify-record --record tools/sdk-snippets.json

An example file holds one region between `snippet:start <name> [concept ...]` and `snippet:end`, in
the language's comment syntax; the concept IDs (names.json, for example op.performSearch) say what
the region shows. A target names a region with `<!-- snippet: <name> -->` on the line before a
fenced code block (in docs pages, `<!-- snippet: <language>/<name> -->`). `check` also fails when an
operation or helper the language has in the names table appears in no region. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
START = re.compile(
    r"^\s*(?://|#|--|<!--|/\*)\s*snippet:start\s+(?P<name>[a-z0-9_/-]+)(?P<concepts>(?:\s+[A-Za-z.]+)*)\s*(?:-->|\*/)?\s*$"
)
END = re.compile(r"^\s*(?://|#|--|<!--|/\*)\s*snippet:end\s*(?:-->|\*/)?\s*$")
MARKER = re.compile(r"^<!-- snippet: (?P<name>[a-z0-9_/-]+) -->$")
FENCE = re.compile(r"^(```+|~~~+)")
SKIP_DIRS = {"node_modules", "vendor", "target", "bin", "obj", ".venv", "conformance"}


@dataclass
class Region:
    """One example region."""

    name: str
    path: Path
    text: str
    concepts: list[str]


def find_regions(examples: Path) -> dict[str, Region]:  # noqa: C901 - one branch per contract rule
    """Return every region under an SDK's examples/ directory."""
    regions: dict[str, Region] = {}
    for path in sorted(
        p for p in examples.rglob("*") if p.is_file() and not (SKIP_DIRS & set(p.parts))
    ):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        current: tuple[str, list[str], list[str]] | None = None
        for line in lines:
            start = START.match(line)
            if start:
                if current is not None:
                    msg = f"{path}: region {current[0]} isn't closed before the next one"
                    raise ValueError(msg)
                current = (start.group("name"), start.group("concepts").split(), [])
                continue
            if END.match(line):
                if current is None:
                    msg = f"{path}: snippet:end without a start"
                    raise ValueError(msg)
                name, concepts, body = current
                if name in regions:
                    msg = f"{path}: region {name} is also in {regions[name].path}"
                    raise ValueError(msg)
                regions[name] = Region(
                    name, path, textwrap.dedent("\n".join(body)).strip("\n"), concepts
                )
                current = None
                continue
            if current is not None:
                current[2].append(line)
        if current is not None:
            msg = f"{path}: region {current[0]} isn't closed"
            raise ValueError(msg)
    return regions


def apply(
    text: str, regions: dict[str, Region], prefix: str = ""
) -> tuple[str, list[str], list[str]]:
    """Return the text with each block replaced, the regions used and unknown markers."""
    lines = text.splitlines()
    out: list[str] = []
    used: list[str] = []
    unknown: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        out.append(line)
        marker = MARKER.match(line)
        index += 1
        if marker is None:
            continue
        name = marker.group("name").removeprefix(prefix)
        if index >= len(lines) or not FENCE.match(lines[index]):
            unknown.append(f"{marker.group('name')} (no code block after the marker)")
            continue
        fence = FENCE.match(lines[index])
        assert fence is not None  # noqa: S101
        out.append(lines[index])
        index += 1
        while index < len(lines) and not lines[index].startswith(fence.group(1)):
            index += 1
        if name in regions:
            out.extend(regions[name].text.splitlines())
            used.append(name)
        else:
            unknown.append(marker.group("name"))
        if index < len(lines):
            out.append(lines[index])
            index += 1
    return "\n".join(out) + ("\n" if text.endswith("\n") else ""), used, unknown


def required_concepts(language: str) -> list[str]:
    """Return the operations and helpers the language has in the names table."""
    names = json.loads((HERE / "contract" / "names.json").read_text(encoding="utf-8"))
    return [
        row["id"]
        for row in names["rows"]
        if row["id"].startswith(("op.", "helper.")) and "symbol" in row["cells"].get(language, {})
    ]


def check_or_write(
    repo: Path,
    language: str,
    *,
    write: bool,
    targets: tuple[str, ...] = ("README.md", "llms.txt"),
    coverage: bool = True,
) -> list[str]:
    """Check (or rewrite) README.md and llms.txt, and the concept coverage."""
    regions = find_regions(repo / "examples")
    problems: list[str] = []
    for target in targets:
        path = repo / target
        if not path.exists():
            problems.append(f"{target} doesn't exist")
            continue
        text = path.read_text(encoding="utf-8")
        new, _, unknown = apply(text, regions)
        problems.extend(f"{target}: no region for the marker {name}" for name in unknown)
        if new != text:
            if write:
                path.write_text(new, encoding="utf-8", newline="\n")
            else:
                problems.append(
                    f"{target}: a snippet differs from its example region; run `snippets.py write`"
                )
    covered = {concept for region in regions.values() for concept in region.concepts}
    if not coverage:
        return problems
    problems.extend(
        f"no example region covers {concept}; list it after the region name in a snippet:start line"
        for concept in required_concepts(language)
        if concept not in covered
    )
    return problems


def docs(
    language: str, sdk: Path, tag: str, pages: Path, record: Path, repo_name: str
) -> list[str]:
    """Copy regions from a released SDK checkout into the docs pages and record each one's hash."""
    regions = find_regions(sdk / "examples")
    entries = (
        json.loads(record.read_text(encoding="utf-8")) if record.exists() else {"snippets": []}
    )
    kept = [e for e in entries["snippets"] if e["language"] != language]
    problems: list[str] = []
    for page in sorted(pages.rglob("*.md")):
        text = page.read_text(encoding="utf-8")
        new, used, unknown = apply(text, regions, prefix=f"{language}/")
        problems.extend(
            f"{page}: no region {name}" for name in unknown if name.startswith(f"{language}/")
        )
        if new != text:
            page.write_text(new, encoding="utf-8", newline="\n")
        kept.extend(
            {
                "language": language,
                "page": page.as_posix(),
                "region": name,
                "repo": repo_name,
                "tag": tag,
                "path": regions[name].path.relative_to(sdk).as_posix(),
                "sha256": hashlib.sha256(regions[name].text.encode()).hexdigest(),
            }
            for name in used
        )
    record.write_text(json.dumps({"snippets": kept}, indent=2) + "\n", encoding="utf-8")
    return problems


def verify_record(record: Path) -> list[str]:
    """Fail when a recorded docs snippet was edited by hand (its hash no longer matches)."""
    problems = []
    for entry in json.loads(record.read_text(encoding="utf-8"))["snippets"]:
        text = Path(entry["page"]).read_text(encoding="utf-8")
        lines = text.splitlines()
        marker = f"<!-- snippet: {entry['language']}/{entry['region']} -->"
        if marker not in lines:
            problems.append(f"{entry['page']}: the marker {marker} is gone")
            continue
        index = lines.index(marker) + 2
        end = next(i for i in range(index, len(lines)) if FENCE.match(lines[i]))
        digest = hashlib.sha256("\n".join(lines[index:end]).encode()).hexdigest()
        if digest != entry["sha256"]:
            problems.append(
                f"{entry['page']}: {entry['region']} differs from {entry['repo']} "
                f"{entry['tag']}; re-run the snippet script"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["check", "write", "docs", "verify-record"])
    parser.add_argument(
        "--language", choices=["php", "typescript", "dotnet", "python", "rust", "go"]
    )
    parser.add_argument("--repo", type=Path, default=Path())
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--tag")
    parser.add_argument("--pages", type=Path)
    parser.add_argument("--record", type=Path)
    parser.add_argument(
        "--target",
        action="append",
        help="check or write only these files (default README.md and llms.txt)",
    )
    parser.add_argument(
        "--no-coverage",
        action="store_true",
        help="skip the concept coverage check (the stub step's README drafts have three regions)",
    )
    args = parser.parse_args(argv)
    try:
        if args.command in {"check", "write"}:
            problems = check_or_write(
                args.repo,
                args.language,
                write=args.command == "write",
                targets=tuple(args.target or ("README.md", "llms.txt")),
                coverage=not args.no_coverage,
            )
        elif args.command == "docs":
            repo_name = f"AlsoAsked/also-asked-{args.language}"
            problems = docs(args.language, args.sdk, args.tag, args.pages, args.record, repo_name)
        else:
            problems = verify_record(args.record)
    except (ValueError, OSError) as exc:
        problems = [str(exc)]
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
