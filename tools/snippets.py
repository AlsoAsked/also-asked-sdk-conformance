"""Copy example regions into README.md and docs pages, or fail on a difference (2.17).

Usage, from an SDK repo with this repo at `conformance/`:
    python3 conformance/tools/snippets.py check --language python   # README.md
    python3 conformance/tools/snippets.py write --language python   # copy the regions in
    python3 conformance/tools/snippets.py docs-check --language python \
        --pages ../also-asked-api-specification/docs   # blocks the next docs sync changes
From the spec repo, with an SDK checkout at a release tag or a later commit:
    python3 <conformance>/tools/snippets.py docs --language python \
        --sdk ../also-asked-python --ref main \
        --pages docs --record tools/sdk-snippets.json
    python3 <conformance>/tools/snippets.py docs-shared \
        --pages docs --record tools/sdk-snippets.json --sdks-json tools/sdks.json
    python3 <conformance>/tools/snippets.py verify-record \
        --record tools/sdk-snippets.json --pages docs

An example file holds one region between `snippet:start <name> [concept ...]` and `snippet:end`, in
the language's comment syntax; the concept IDs (names.json, for example op.performSearch) say what
the region shows. A target names a region with `<!-- snippet: <name> -->` on the line before a
fenced code block (in docs pages, `<!-- snippet: <language>/<name> -->`), both at the start of the
line. `check` also fails when an operation or helper the language has in the names table appears in
no region, and when a region turns retries off without a comment saying why. `docs` copies only
the language's own blocks and leaves the others as they are.

A docs table sits between `<!-- contract: <scope>/<name> -->` and `<!-- contract:end -->`, rendered
from the contract data by `docs_tables.py`. `docs-shared` fills the `all/` tables from a clean
checkout of this repo at a `contract-v*` tag, and writes the released SDKs to `--sdks-json` for the
site's llms.txt. Standard library only.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

HERE = Path(__file__).resolve().parent.parent
START = re.compile(
    r"^\s*(?://|#|--|<!--|/\*)\s*snippet:start\s+(?P<name>[a-z0-9_/-]+)(?P<concepts>(?:\s+[A-Za-z.]+)*)\s*(?:-->|\*/)?\s*$"
)
END = re.compile(r"^\s*(?://|#|--|<!--|/\*)\s*snippet:end\s*(?:-->|\*/)?\s*$")
MARKER = re.compile(r"^<!-- snippet: (?P<name>[a-z0-9_/-]+) -->$")
TABLE_START = re.compile(r"^<!-- contract: (?P<name>[a-z0-9_-]+/[a-z0-9_-]+) -->$")
TABLE_END = "<!-- contract:end -->"
INDENTED_MARKER = re.compile(r"^\s+<!-- snippet: (?P<name>[a-z0-9_/-]+) -->\s*$")
# A comment on a line of example code, or a whole comment line.
COMMENT = re.compile(r"(?:^|\s)(?:#|//|/\*)")
# The client options whose value 0 turns retries off (names.json).
RETRY_OPTIONS = ("option.maxRetries", "option.maxRetryWait")
ZERO = r"(?:0(?:\.0+)?\b|TimeSpan\.Zero\b|Duration::ZERO\b|Duration::from_secs\(0\))"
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


@dataclass
class Applied:
    """The result of copying regions into one target."""

    text: str
    used: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    # The marker names whose block differs from its region (before the copy).
    changed: list[str] = field(default_factory=list)


def apply(text: str, regions: dict[str, Region], prefix: str = "") -> Applied:
    """Return the text with each of the prefix's blocks replaced by its region.

    A marker without the prefix belongs to another language: its block is kept as it is. A marker
    whose region is missing keeps its block too, and is reported, so a failed copy never empties a
    block.
    """
    lines = text.splitlines()
    result = Applied(text="")
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        out.append(line)
        index += 1
        indented = INDENTED_MARKER.match(line)
        if indented is not None and indented.group("name").startswith(prefix):
            result.problems.append(
                f"the marker {indented.group('name')} is indented; put the marker and its code "
                "block at the start of the line"
            )
            continue
        marker = MARKER.match(line)
        if marker is None or not marker.group("name").startswith(prefix):
            continue
        full = marker.group("name")
        name = full.removeprefix(prefix)
        fence = FENCE.match(lines[index]) if index < len(lines) else None
        if fence is None:
            result.problems.append(f"the marker {full} has no code block on the next line")
            continue
        out.append(lines[index])
        index += 1
        body_start = index
        while index < len(lines) and not lines[index].startswith(fence.group(1)):
            index += 1
        if index >= len(lines):
            result.problems.append(f"the code block after the marker {full} isn't closed")
            out.extend(lines[body_start:])
            break
        old = lines[body_start:index]
        if name in regions:
            new = regions[name].text.splitlines()
            out.extend(new)
            result.used.append(name)
            if old != new:
                result.changed.append(full)
        else:
            out.extend(old)
            result.problems.append(f"no region for the marker {full}")
        out.append(lines[index])
        index += 1
    result.text = "\n".join(out) + ("\n" if text.endswith("\n") else "")
    return result


def apply_tables(text: str, rendered: dict[str, str], prefix: str) -> Applied:
    """Return the text with each of the prefix's tables replaced by its rendering.

    The table goes between the start marker and `<!-- contract:end -->`, with a blank line on each
    side. A marker of another scope keeps its table; a marker without an end, or whose table isn't
    rendered, keeps its text and is reported.
    """
    lines = text.splitlines()
    result = Applied(text="")
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        out.append(line)
        index += 1
        start = TABLE_START.match(line)
        if start is None or not start.group("name").startswith(prefix):
            continue
        full = start.group("name")
        end = next(
            (
                i
                for i in range(index, len(lines))
                if lines[i] == TABLE_END or TABLE_START.match(lines[i])
            ),
            None,
        )
        if end is None or lines[end] != TABLE_END:
            result.problems.append(f"the marker {full} has no {TABLE_END} after it")
            continue
        old = lines[index:end]
        name = full.removeprefix(prefix)
        if name in rendered:
            new = ["", *rendered[name].splitlines(), ""]
            out.extend(new)
            result.used.append(name)
            if old != new:
                result.changed.append(full)
        else:
            out.extend(old)
            result.problems.append(f"no table for the marker {full}")
        index = end
    result.text = "\n".join(out) + ("\n" if text.endswith("\n") else "")
    return result


def table_blocks(text: str) -> list[tuple[str, str]]:
    """Return each table marker name in a page with the text up to its end marker."""
    lines = text.splitlines()
    found = []
    for index, line in enumerate(lines):
        start = TABLE_START.match(line)
        if start is None:
            continue
        end = next((i for i in range(index + 1, len(lines)) if lines[i] == TABLE_END), None)
        if end is not None:
            found.append((start.group("name"), "\n".join(lines[index + 1 : end])))
    return found


def names_table() -> dict[str, Any]:
    """Return the names table rows by ID."""
    names = json.loads((HERE / "contract" / "names.json").read_text(encoding="utf-8"))
    return {row["id"]: row for row in names["rows"]}


def required_concepts(language: str) -> list[str]:
    """Return the operations and helpers the language has in the names table."""
    return [
        row_id
        for row_id, row in names_table().items()
        if row_id.startswith(("op.", "helper.")) and "symbol" in row["cells"].get(language, {})
    ]


def retry_off_problems(regions: dict[str, Region], language: str) -> list[str]:
    """Return the regions that turn retries off without a comment saying why.

    Examples set maxRetries or maxRetryWait to 0 so that CI reaches an error path quickly. A reader
    who copies the region needs to know that, so the line, or the line before it, has a comment.
    """
    rows = names_table()
    patterns = []
    for option in RETRY_OPTIONS:
        cell = rows[option]["cells"].get(language, {})
        symbol = cell.get("symbol") if isinstance(cell, dict) else None
        if isinstance(symbol, str):
            last = re.escape(symbol.rsplit(".", 1)[-1])
            patterns.append(re.compile(rf"\b{last}\s*(?:=|:|\()\s*{ZERO}"))
    problems = []
    for region in sorted(regions.values(), key=lambda r: r.name):
        lines = region.text.splitlines()
        for number, line in enumerate(lines):
            if not any(pattern.search(line) for pattern in patterns):
                continue
            before = next((lines[i] for i in range(number - 1, -1, -1) if lines[i].strip()), "")
            if not (COMMENT.search(line) or COMMENT.match(before.strip())):
                problems.append(
                    f"{region.path}: region {region.name} turns retries off without a comment; "
                    "say on that line, or the line before, why, and what to use in production"
                )
                break
    return problems


def check_or_write(
    repo: Path,
    language: str,
    *,
    write: bool,
    targets: tuple[str, ...] = ("README.md",),
    coverage: bool = True,
) -> list[str]:
    """Check (or rewrite) README.md, the concept coverage and the retry comments."""
    regions = find_regions(repo / "examples")
    problems: list[str] = []
    for target in targets:
        path = repo / target
        if not path.exists():
            problems.append(f"{target} doesn't exist")
            continue
        text = path.read_text(encoding="utf-8")
        applied = apply(text, regions)
        problems.extend(f"{target}: {problem}" for problem in applied.problems)
        if applied.text != text:
            if write:
                path.write_text(applied.text, encoding="utf-8", newline="\n")
            else:
                problems.append(
                    f"{target}: a snippet differs from its example region; run `snippets.py write`"
                )
    # The retry comments are checked with or without coverage: every SDK runs the check with
    # --no-coverage until its examples cover every concept.
    problems.extend(retry_off_problems(regions, language))
    if not coverage:
        return problems
    covered = {concept for region in regions.values() for concept in region.concepts}
    problems.extend(
        f"no example region covers {concept}; list it after the region name in a snippet:start line"
        for concept in required_concepts(language)
        if concept not in covered
    )
    return problems


def git(repo: Path, *args: str) -> str:
    """Run a git command in `repo` and return its output, stripped."""
    done = subprocess.run(  # noqa: S603 - fixed git arguments
        ["git", "-C", str(repo), *args],  # noqa: S607 - git from PATH, as every tool here
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if done.returncode != 0:
        msg = f"git {' '.join(args)} failed in {repo}: {done.stderr.strip()}"
        raise ValueError(msg)
    return done.stdout.strip()


@dataclass
class Source:
    """The SDK commit a docs sync copies from."""

    commit: str
    release: str


def check_source(sdk: Path, ref: str, language: str) -> tuple[Source | None, list[str]]:
    """Check that the SDK checkout is clean, at `ref`, and changes nothing shipped since a release.

    The docs copy from a release tag, or from a later commit whose changes since that tag touch only
    files the package doesn't ship (examples, README, repo files), so the docs never show an API
    that isn't released.
    """
    commit = git(sdk, "rev-parse", "--verify", f"{ref}^{{commit}}")
    problems = []
    if git(sdk, "rev-parse", "HEAD") != commit:
        problems.append(f"{sdk} isn't checked out at {ref} ({commit[:12]}); check it out first")
    if git(sdk, "status", "--porcelain"):
        problems.append(f"{sdk} has uncommitted changes; copy from a clean checkout")
    try:
        release = git(
            sdk,
            "describe",
            "--tags",
            "--abbrev=0",
            "--match",
            "v[0-9]*",
            "--exclude",
            "*-*",
            commit,
        )
    except ValueError:
        return None, [*problems, f"{ref} has no release tag before it in {sdk}"]
    packages = json.loads((HERE / "contract" / "packages.json").read_text(encoding="utf-8"))
    shipped = packages["packages"][language]["packagePaths"]
    changed = git(sdk, "diff", "--name-only", release, commit).splitlines()
    unreleased = [path for path in changed if any(ships(path, pattern) for pattern in shipped)]
    if unreleased:
        problems.append(
            f"{ref} changes files the package ships since {release} ({', '.join(unreleased[:5])}); "
            "copy from a release tag, or from a commit that changes only examples and docs"
        )
    return Source(commit, release), problems


def ships(path: str, pattern: str) -> bool:
    """Return whether a repo path is in one of the package's `packagePaths`.

    `dir/` covers everything under the directory, `*.go` the matching files at the repo root, and
    any other pattern one file.
    """
    if pattern.endswith("/"):
        return path.startswith(pattern)
    if "/" not in pattern:
        return "/" not in path and fnmatch.fnmatchcase(path, pattern)
    return fnmatch.fnmatchcase(path, pattern)


def ci_conclusion(repo_name: str, commit: str) -> str | None:
    """Return the conclusion of the CI push run on `commit`, from the GitHub API."""
    sys.path.insert(0, str(HERE / "ci" / "release"))
    from ci_green import push_run_conclusion  # noqa: PLC0415 - only `docs` needs the network

    return push_run_conclusion(repo_name, commit)


def docs(
    language: str,
    sdk: Path,
    ref: str,
    pages: Path,
    record: Path,
    repo_name: str,
    ci_status: Callable[[str, str], str | None] = ci_conclusion,
    conformance: Path = HERE,
) -> list[str]:
    """Copy one language's regions and tables into the docs pages and record each one."""
    source, problems = check_source(sdk, ref, language)
    if source is not None:
        state = ci_status(repo_name, source.commit)
        if state != "success":
            problems.append(
                f"CI on {source.commit[:12]} in {repo_name} is {state or 'missing'}, not success"
            )
    if problems or source is None:
        return problems
    tables, contract, problems = language_tables(language, sdk, source.commit, pages, conformance)
    if problems:
        return problems
    regions = find_regions(sdk / "examples")
    entries = (
        json.loads(record.read_text(encoding="utf-8")) if record.exists() else {"snippets": []}
    )
    kept = [e for e in entries["snippets"] if e["language"] != language]
    for page in sorted(pages.rglob("*.md")):
        text = page.read_text(encoding="utf-8")
        applied = apply(text, regions, prefix=f"{language}/")
        problems.extend(f"{page}: {problem}" for problem in applied.problems)
        filled = apply_tables(applied.text, tables, prefix=f"{language}/") if tables else None
        if filled is not None:
            problems.extend(f"{page}: {problem}" for problem in filled.problems)
            bodies = dict(table_blocks(filled.text))
            kept.extend(
                {
                    "kind": "table",
                    "language": language,
                    "page": page.as_posix(),
                    "region": name,
                    **contract,
                    "sha256": hashlib.sha256(bodies[f"{language}/{name}"].encode()).hexdigest(),
                }
                for name in dict.fromkeys(filled.used)
            )
        new_text = filled.text if filled is not None else applied.text
        if new_text != text:
            page.write_text(new_text, encoding="utf-8", newline="\n")
        kept.extend(
            {
                "language": language,
                "page": page.as_posix(),
                "region": name,
                "repo": repo_name,
                "release": source.release,
                "commit": source.commit,
                "path": regions[name].path.relative_to(sdk).as_posix(),
                "sha256": hashlib.sha256(regions[name].text.encode()).hexdigest(),
            }
            for name in dict.fromkeys(applied.used)
        )
    kept.sort(key=lambda e: (e["page"], e.get("kind", "snippet"), e["language"], e["region"]))
    record.write_text(json.dumps({"snippets": kept}, indent=2) + "\n", encoding="utf-8")
    return problems


def language_tables(
    language: str, sdk: Path, commit: str, pages: Path, conformance: Path = HERE
) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """Render one SDK's page tables from the contract data that the SDK pins at `commit`.

    The data is the pinned contract release's, so the tables match the contract the SDK is tested
    against. The renderer is this checkout's, which must be a clean contract release at or after
    the pinned one, so a fix to the wording of a table reaches every SDK page without a new SDK
    release. Returns the tables by name, the record fields (`contract`, `commit`, `renderer`) and
    the problems. Without a `<language>/` table marker in the pages there is nothing to render and
    nothing to check.
    """
    marked = any(
        name.startswith(f"{language}/")
        for page in pages.rglob("*.md")
        for name, _ in table_blocks(page.read_text(encoding="utf-8"))
    )
    if not marked:
        return {}, {}, []
    pinned = git(sdk, "rev-parse", f"{commit}:conformance")
    if git(conformance, "status", "--porcelain"):
        return (
            {},
            {},
            [f"{conformance} has uncommitted changes; render the tables from a clean checkout"],
        )
    try:
        renderer = git(
            conformance, "describe", "--tags", "--exact-match", "--match", "contract-v*", "HEAD"
        )
    except ValueError:
        return (
            {},
            {},
            [f"{conformance} isn't at a contract-v* tag; render the tables from a release"],
        )
    try:
        contract = git(
            conformance, "describe", "--tags", "--exact-match", "--match", "contract-v*", pinned
        )
        git(conformance, "merge-base", "--is-ancestor", pinned, "HEAD")
    except ValueError:
        return (
            {},
            {},
            [
                (
                    f"{sdk} pins conformance {pinned[:12]} at {commit[:12]}, which isn't a "
                    f"contract-v* tag at or before {renderer} in {conformance}; fetch the "
                    "conformance tags, or pin the SDK to a contract release"
                )
            ],
        )
    sys.path.insert(0, str(HERE))
    from tools import docs_tables  # noqa: PLC0415 - also when this file runs as a script

    rendered = docs_tables.render_language(docs_tables.load_at(conformance, pinned), language)
    return rendered, {"contract": contract, "commit": pinned, "renderer": renderer}, []


def docs_shared(pages: Path, record: Path, sdks_json: Path, conformance: Path = HERE) -> list[str]:
    """Fill the shared (`all/`) docs tables and write the released SDKs, from a contract release."""
    sys.path.insert(0, str(HERE))
    from tools import docs_tables  # noqa: PLC0415 - also when this file runs as a script

    if git(conformance, "status", "--porcelain"):
        return [f"{conformance} has uncommitted changes; render the tables from a clean checkout"]
    try:
        tag = git(
            conformance, "describe", "--tags", "--exact-match", "--match", "contract-v*", "HEAD"
        )
    except ValueError:
        return [
            f"{conformance} isn't at a contract-v* tag; render the tables from a contract release"
        ]
    commit = git(conformance, "rev-parse", "HEAD")
    data = docs_tables.load(conformance)
    rendered = docs_tables.render_shared(data)
    entries = (
        json.loads(record.read_text(encoding="utf-8")) if record.exists() else {"snippets": []}
    )
    kept = [
        e
        for e in entries["snippets"]
        if not (e.get("kind") in {"table", "file"} and e["language"] == "all")
    ]
    problems: list[str] = []
    for page in sorted(pages.rglob("*.md")):
        text = page.read_text(encoding="utf-8")
        applied = apply_tables(text, rendered, prefix="all/")
        problems.extend(f"{page}: {problem}" for problem in applied.problems)
        if applied.text != text:
            page.write_text(applied.text, encoding="utf-8", newline="\n")
        bodies = dict(table_blocks(applied.text))
        kept.extend(
            {
                "kind": "table",
                "language": "all",
                "page": page.as_posix(),
                "region": name,
                "contract": tag,
                "commit": commit,
                "sha256": hashlib.sha256(bodies[f"all/{name}"].encode()).hexdigest(),
            }
            for name in dict.fromkeys(applied.used)
        )
    text = json.dumps(docs_tables.sdks_json(data), indent=2) + "\n"
    sdks_json.write_text(text, encoding="utf-8", newline="\n")
    kept.append(
        {
            "kind": "file",
            "language": "all",
            "page": sdks_json.as_posix(),
            "region": "sdks",
            "contract": tag,
            "commit": commit,
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
        }
    )
    kept.sort(key=lambda e: (e["page"], e.get("kind", "snippet"), e["language"], e["region"]))
    record.write_text(json.dumps({"snippets": kept}, indent=2) + "\n", encoding="utf-8")
    return problems


def blocks(text: str) -> list[tuple[str, str]]:
    """Return each marker name in a page with the text of its code block."""
    lines = text.splitlines()
    found = []
    for index, line in enumerate(lines):
        marker = MARKER.match(line)
        if marker is None or index + 1 >= len(lines):
            continue
        fence = FENCE.match(lines[index + 1])
        if fence is None:
            continue
        end = next(
            (i for i in range(index + 2, len(lines)) if lines[i].startswith(fence.group(1))),
            len(lines),
        )
        found.append((marker.group("name"), "\n".join(lines[index + 2 : end])))
    return found


def record_key(entry: dict[str, Any]) -> tuple[str, str, str]:
    """Return a record entry's page, kind and marker name."""
    return entry["page"], entry.get("kind", "snippet"), f"{entry['language']}/{entry['region']}"


def verify_record(record: Path, pages: Path | None = None) -> list[str]:
    """Fail when a recorded docs block was edited by hand, removed or added without the script.

    Covers the snippets, the tables and the files (sdks.json) the record lists.
    """
    entries = json.loads(record.read_text(encoding="utf-8"))["snippets"]
    recorded = {record_key(e): e for e in entries}
    problems = []
    seen: set[tuple[str, str, str]] = set()
    page_paths = sorted({e["page"] for e in entries if e.get("kind") != "file"})
    if pages is not None:
        page_paths = sorted({*page_paths, *(p.as_posix() for p in pages.rglob("*.md"))})
    found: list[tuple[str, str, str, str]] = []
    for page in page_paths:
        path = Path(page)
        if not path.exists():
            problems.append(f"{page}: the page is gone; re-run the snippet script")
            continue
        text = path.read_text(encoding="utf-8")
        found.extend((page, "snippet", name, body) for name, body in blocks(text) if "/" in name)
        found.extend((page, "table", name, body) for name, body in table_blocks(text))
    for entry in entries:
        if entry.get("kind") == "file" and Path(entry["page"]).exists():
            body = Path(entry["page"]).read_text(encoding="utf-8")
            found.append((entry["page"], "file", f"all/{entry['region']}", body))
    for page, kind, name, text in found:
        entry = recorded.get((page, kind, name))
        if entry is None:
            problems.append(
                f"{page}: the {kind} marker {name} isn't in {record}; run the snippet script"
            )
            continue
        seen.add((page, kind, name))
        if hashlib.sha256(text.encode()).hexdigest() != entry["sha256"]:
            source = entry.get("contract") or f"{entry['repo']} {entry['commit'][:12]}"
            problems.append(f"{page}: {name} differs from {source}; re-run the snippet script")
    problems.extend(
        f"{page}: the {kind} marker {name} is gone; re-run the snippet script"
        for page, kind, name in sorted(set(recorded) - seen)
    )
    return problems


def docs_check(language: str, repo: Path, pages: Path) -> tuple[list[str], list[str]]:
    """Compare the docs pages' blocks for `language` with this SDK's examples.

    Returns the problems (a marker naming a region the SDK no longer has, which the next docs sync
    can't fill) and the notices (blocks the next docs sync will change).
    """
    regions = find_regions(repo / "examples")
    sys.path.insert(0, str(HERE))
    from tools import docs_tables  # noqa: PLC0415 - also when this file runs as a script

    tables = docs_tables.render_language(docs_tables.load(), language)
    problems: list[str] = []
    notices: list[str] = []
    for page in sorted(pages.rglob("*.md")):
        applied = apply(page.read_text(encoding="utf-8"), regions, prefix=f"{language}/")
        problems.extend(f"{page.name}: {problem}" for problem in applied.problems)
        notices.extend(f"{page.name}: {name}" for name in applied.changed)
        filled = apply_tables(applied.text, tables, prefix=f"{language}/")
        problems.extend(f"{page.name}: {problem}" for problem in filled.problems)
        notices.extend(f"{page.name}: {name}" for name in filled.changed)
    return problems, notices


def report_notices(notices: list[str]) -> None:
    """Print the docs sync notices, and add them to the GitHub job summary when there is one."""
    if not notices:
        print("The docs pages match this SDK's examples.")  # noqa: T201
        return
    lines = ["The next docs sync changes these blocks on developers.alsoasked.com:", ""]
    lines += [f"- {notice}" for notice in notices]
    print("\n".join(lines))  # noqa: T201
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as handle:
            handle.write("\n".join(["### Docs sync", "", *lines[2:], ""]) + "\n")


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "command", choices=["check", "write", "docs", "docs-shared", "docs-check", "verify-record"]
    )
    parser.add_argument(
        "--language", choices=["php", "typescript", "dotnet", "python", "rust", "go"]
    )
    parser.add_argument("--repo", type=Path, default=Path())
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--ref", help="the SDK release tag or later commit to copy from")
    parser.add_argument("--pages", type=Path)
    parser.add_argument("--record", type=Path)
    parser.add_argument(
        "--sdks-json", type=Path, help="docs-shared: where to write the released SDKs"
    )
    parser.add_argument(
        "--target",
        action="append",
        help="check or write only these files (default README.md)",
    )
    parser.add_argument(
        "--no-coverage",
        action="store_true",
        help="skip the concept coverage and retry comment checks (the stub step's README drafts)",
    )
    args = parser.parse_args(argv)
    try:
        if args.command in {"check", "write"}:
            problems = check_or_write(
                args.repo,
                args.language,
                write=args.command == "write",
                targets=tuple(args.target or ("README.md",)),
                coverage=not args.no_coverage,
            )
        elif args.command == "docs":
            repo_name = f"AlsoAsked/also-asked-{args.language}"
            problems = docs(args.language, args.sdk, args.ref, args.pages, args.record, repo_name)
        elif args.command == "docs-shared":
            problems = docs_shared(args.pages, args.record, args.sdks_json)
        elif args.command == "docs-check":
            problems, notices = docs_check(args.language, args.repo, args.pages)
            report_notices(notices)
        else:
            problems = verify_record(args.record, args.pages)
    except (ValueError, OSError) as exc:
        problems = [str(exc)]
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
