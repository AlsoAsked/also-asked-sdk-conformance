"""Check an SDK README against the template in plan section 2.14.

Usage, from an SDK repo with this repo at `conformance/`:
    python3 conformance/tools/readme_check.py README.md --language python [--pre-release]

Checks: the "Package `X`, import `Y`" line under the title; the pre-release notice before 1.0.0; the
first code block is the install command followed by a line naming the runtime floor; the second is
the import plus fromEnv() construction, preceded by the sandbox-key line; the H2 sections are
exactly the template's, in order; and the quick start has at most 10 statements, not counting the
package clause, imports, `main` and its braces, Go's `if err != nil` blocks and Rust's
`#[tokio::main]`. Standard library only.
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
    """A fenced code block and the text before it."""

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
                blocks.append(Block(language, current, start, prose[-3:], section))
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
    expected_line = f"Package `{package['package']}`, import `{package['import']}`"
    if not intro or not intro[0].startswith(expected_line):
        problems.append(f"the first line under the title must be: {expected_line}")
    if pre_release and not any(config["preReleaseNotice"] in line.lower() for line in intro[:3]):
        problems.append(f"before 1.0.0 the README opens with: {config['preReleaseNotice']}")
    if len(blocks) < 2:  # noqa: PLR2004 - the install and construction blocks
        problems.append("the README needs the install block and the construction block first")
        return problems
    install, construct = blocks[0], blocks[1]
    if package["install"] not in "\n".join(install.lines):
        problems.append(f"the first code block must be the install command `{package['install']}`")
    after_install = text.splitlines()[
        install.line_number + len(install.lines) + 1 : install.line_number + len(install.lines) + 4
    ]
    floor = package["floor"].split(",")[0]
    if not any(floor.split()[0] in line for line in after_install):
        problems.append(
            f"the line after the install block must name the runtime floor ({package['floor']})"
        )
    construction = "\n".join(construct.lines)
    if IMPORT_LINE[language] not in construction or FROM_ENV[language] not in construction:
        problems.append(
            f"the second code block must be the import ({IMPORT_LINE[language]}) "
            f"plus {FROM_ENV[language]}"
        )
    before = " ".join(construct.before)
    if config["sandboxKeyLine"] not in before or "ALSOASKED_API_KEY" not in before:
        problems.append(
            "the construction block must follow the line about creating a sandbox key "
            "and setting ALSOASKED_API_KEY"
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
