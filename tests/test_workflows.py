"""The weekly health workflow's .NET Framework job mirrors also-asked-dotnet's net481.yml."""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
HEALTH = ROOT / ".github" / "workflows" / "sdk-health.yml"
DOTNET = ROOT.parent / "also-asked-dotnet" / ".github" / "workflows" / "net481.yml"


def _steps(path: Path, job: str) -> list[tuple[str, str]]:
    document: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [(step.get("uses", ""), step.get("run", "")) for step in document["jobs"][job]["steps"]]


class Net481MirrorTest(unittest.TestCase):
    def test_the_job_has_the_same_actions_and_commands_as_the_dotnet_repos_workflow(self) -> None:
        if not DOTNET.exists():
            self.skipTest("the also-asked-dotnet checkout isn't beside this repo")
        self.assertEqual(_steps(HEALTH, "dotnet-net481"), _steps(DOTNET, "net481"))

    def test_the_job_runs_on_the_same_runner_and_has_the_same_timeout(self) -> None:
        if not DOTNET.exists():
            self.skipTest("the also-asked-dotnet checkout isn't beside this repo")
        ours = yaml.safe_load(HEALTH.read_text(encoding="utf-8"))["jobs"]["dotnet-net481"]
        theirs = yaml.safe_load(DOTNET.read_text(encoding="utf-8"))["jobs"]["net481"]
        self.assertEqual(ours["runs-on"], theirs["runs-on"])
        self.assertEqual(ours["timeout-minutes"], theirs["timeout-minutes"])


if __name__ == "__main__":
    unittest.main()
