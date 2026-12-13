"""Run every repository check: drift, scenarios, vectors, fixtures, shared blocks, templates.

Usage:
    uv run --locked python tools/check_all.py

Each check prints its problems; the run fails when any check found one.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import (
    checker_vectors,
    contract,
    duties,
    examples,
    fixtures,
    messages,
    names,
    scenarios,
    spec,
    vectors,
)
from tools.common import ROOT

sys.path.insert(0, str(ROOT / "ci" / "release"))
from typing import TYPE_CHECKING

import check_template

if TYPE_CHECKING:
    from collections.abc import Callable

YAMLLINT_REQUIREMENTS = ROOT / "shared" / "yamllint-requirements.txt"


def yamllint_requirements() -> list[str]:
    """The shared yamllint requirements file equals `uv export` of the yamllint group."""
    exported = subprocess.run(
        [  # noqa: S607 - git, uv and gh come from PATH (mise)
            "uv",
            "export",
            "--locked",
            "--only-group",
            "yamllint",
            "--format",
            "requirements.txt",
            "--no-header",
        ],
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
        timeout=60,
    ).stdout
    current = (
        YAMLLINT_REQUIREMENTS.read_text(encoding="utf-8") if YAMLLINT_REQUIREMENTS.exists() else ""
    )
    if current != exported:
        return ["shared/yamllint-requirements.txt differs from uv.lock; run `mise run fmt`"]
    return []


def shared_blocks() -> list[str]:
    """This repo's own shared blocks equal shared/."""
    result = subprocess.run(  # noqa: S603 - fixed arguments
        [sys.executable, str(ROOT / "tools" / "sync_shared.py"), "--check", str(ROOT)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return [result.stderr.strip()] if result.returncode else []


CHECKS: dict[str, Callable[[], list[str]]] = {
    "spec pin and derived files": spec.check,
    "names.json rows and rules": names.check,
    "CONTRACT.md generated tables": contract.check,
    "message call forms": messages.check,
    "scenarios, manifest and backlog": scenarios.check,
    "example scenarios": examples.check,
    "webhook vectors": vectors.check,
    "checker vectors": checker_vectors.check,
    "fixtures": lambda: fixtures.scan(
        [ROOT / name for name in fixtures.DEFAULT_PATHS if (ROOT / name).exists()]
    ),
    "duties.yaml": duties.check,
    "shared blocks": shared_blocks,
    "workflow templates": lambda: check_template.check_repo(ROOT),
    "yamllint requirements": yamllint_requirements,
}


def main() -> int:
    """Run every check."""
    failed = 0
    for name, check in CHECKS.items():
        problems = check()
        status = "ok" if not problems else f"{len(problems)} problems"
        print(f"{name}: {status}")  # noqa: T201
        for problem in problems:
            print(f"  {problem}")  # noqa: T201
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
