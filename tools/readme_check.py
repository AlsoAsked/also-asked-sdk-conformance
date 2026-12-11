"""Check an SDK README against the template in CONTRACT.md, "README".

Usage, from an SDK repo with this repo at `conformance/`:
    python3 conformance/tools/readme_check.py README.md --language python [--pre-release]

Checks: the pre-release notice above the first section before 1.0.0; the first code block is the
install command, in the Install section, followed by a line naming the runtime floor; the H2
sections are exactly the template's, in order; the Quick start section names the page to create a
key on and `ALSOASKED_API_KEY` before its code block, which has the import line and the fromEnv()
construction; and the quick start has at most 10 statements, not counting the package clause,
imports, `main` and its braces, Go's `if err != nil` blocks and Rust's `#[tokio::main]`. Standard
library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
FENCE = re.compile(r"^(```+|~~~+)\s*([A-Za-z0-9_+-]*)")
FROM_ENV = {
    "php": "fromEnv(",
    "typescript": "fromEnv(",
    "dotnet": "FromEnvironmentVariables(",
    "python": "from_env(",
    "rust": "from_env(",
    "go": "NewClientFromEnv(",
}
IMPORT_LINE = {
    "php": "use AlsoAsked\\Api\\AlsoAskedClient;",
    "typescript": "import { AlsoAskedClient } from 'alsoasked';",
    "dotnet": "using AlsoAsked;",
    "python": "from alsoasked import AlsoAskedClient",
    "rust": "use alsoasked::Client;",
    "go": 'alsoasked "github.com/AlsoAsked/also-asked-go"',
}


@dataclass
class Block:
    """A fenced code block and the prose before it, back to the last block or section heading."""

    language: str
    lines: list[str]
    line_number: int
    before: list[str]
    section: str | None


def parse(text: str) -> tuple[str | None, list[str], list[Block], list[tuple[str, int]]]:
    """Return the title, the lines before the first section, the code blocks and the H2s."""
    lines = text.splitlines()
    title = None
    intro: list[str] = []
    blocks: list[Block] = []
    headings: list[tuple[str, int]] = []
    section: str | None = None
    prose: list[str] = []
    fence: str | None = None
    current: list[str] = []
    language = ""
    start = 0
    for number, line in enumerate(lines, 1):
        if fence is not None:
            if line.startswith(fence):
                blocks.append(Block(language, current, start, prose, section))
                fence, current, prose = None, [], []
            else:
                current.append(line)
            continue
        match = FENCE.match(line)
        if match:
            fence, language, start = match.group(1), match.group(2), number
            continue
        if line.startswith("# ") and title is None:
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            section = line[3:].strip()
            headings.append((section, number))
            prose = []
            continue
        if title is not None and section is None and line.strip():
            intro.append(line.strip())
        if line.strip():
            prose.append(line.strip())
    return title, intro, blocks, headings


def count_statements(lines: list[str], language: str) -> int:
    """Count the quick start's statements, leaving out what plan section 2.14 doesn't count."""
    comment = "#" if language == "python" else "//"
    kept: list[str] = []
    skip_depth = 0
    for raw in lines:
        line = raw.strip()
        if (
            not line
            or line == "{"
            or line.startswith((comment, "/*", "*", "<?php", "#[tokio::main]", "declare("))
        ):
            continue
        if skip_depth:
            skip_depth += line.count("{") - line.count("}")
            continue
        if language == "go" and line.startswith("if err != nil"):
            skip_depth = line.count("{") - line.count("}")
            continue
        if re.match(
            r"^(package |import |use |using (?!var\b)|from \S+ import |require |namespace )", line
        ):
            continue
        if language == "go" and (
            line in {"import (", ")"} or re.fullmatch(r'(\w+ )?"[^"]+"', line)
        ):
            continue
        if re.match(
            r"^((async )?fn main\(|func main\(|static (async )?\S+ Main\(|def main\("
            r"|if __name__ ==|asyncio\.run\(main\(\)\)|main\(\))",
            line,
        ):
            continue
        kept.append(line)
    statements = 0
    depth = 0
    for line in kept:
        delta = line.count("(") + line.count("[") - line.count(")") - line.count("]")
        closer = re.fullmatch(r"[)}\]]+[;,)]*", line) or line.startswith(
            ("} else", "else", "})", ".")
        )
        if depth == 0 and not closer:
            statements += 1
        depth = max(0, depth + delta)
    return statements


def check(text: str, language: str, *, pre_release: bool) -> list[str]:  # noqa: C901 - one branch per contract rule
    """Return every problem with a README."""
    config = json.loads((HERE / "contract" / "packages.json").read_text(encoding="utf-8"))
    package = config["packages"][language]
    problems: list[str] = []
    title, intro, blocks, headings = parse(text)
    if title is None:
        return ["the README has no `# ` title"]
    if pre_release and not any(config["preReleaseNotice"] in line.lower() for line in intro):
        problems.append(
            f"before 1.0.0 the README says, above its first section: {config['preReleaseNotice']}"
        )
    if not blocks:
        problems.append("the README needs the install block first")
        return problems
    install = blocks[0]
    if install.section != "Install" or [line.strip() for line in install.lines if line.strip()] != [
        package["install"]
    ]:
        problems.append(
            f"the first code block must be the install command `{package['install']}`, "
            "in the Install section"
        )
    after_install = text.splitlines()[
        install.line_number + len(install.lines) + 1 : install.line_number + len(install.lines) + 4
    ]
    floor = package["floor"].split(",")[0]
    if not any(floor.split()[0] in line for line in after_install):
        problems.append(
            f"the line after the install block must name the runtime floor ({package['floor']})"
        )
    names = [name for name, _ in headings]
    if names != config["readmeSections"]:
        problems.append(
            f"the H2 sections must be, in order: {', '.join(config['readmeSections'])}; "
            f"found {', '.join(names)}"
        )
    quick = next((b for b in blocks if b.section == "Quick start"), None)
    if quick is None:
        problems.append("the Quick start section has no code block")
    else:
        code = "\n".join(quick.lines)
        if IMPORT_LINE[language] not in code or FROM_ENV[language] not in code:
            problems.append(
                f"the quick start must have the import ({IMPORT_LINE[language]}) "
                f"and {FROM_ENV[language]}"
            )
        before = " ".join(quick.before)
        if config["sandboxKeyLine"] not in before or "ALSOASKED_API_KEY" not in before:
            problems.append(
                "the Quick start section must say, before its code, where to create a key "
                f"({config['sandboxKeyLine']}) and to set ALSOASKED_API_KEY"
            )
        count = count_statements(quick.lines, language)
        limit = int(config["quickStartMaxStatements"])
        if count > limit:
            problems.append(f"the quick start has {count} statements; at most {limit}")
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("readme", type=Path)
    parser.add_argument("--language", required=True, choices=sorted(FROM_ENV))
    parser.add_argument(
        "--pre-release", action="store_true", help="the SDK is before 1.0.0 (PHP 2.0.0)"
    )
    args = parser.parse_args(argv)
    problems = check(
        args.readme.read_text(encoding="utf-8"), args.language, pre_release=args.pre_release
    )
    for problem in problems:
        print(f"{args.readme}: {problem}", file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
