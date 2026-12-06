"""Check duties.yaml and report the duties that are due (plan section 4.2).

Usage:
    uv run --locked python tools/duties.py check                 # structure only
    uv run --locked python tools/duties.py report [--today DATE]  # weekly; fails when overdue
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.common import ROOT

DUTIES = ROOT / "duties.yaml"
FIELDS = {"id", "repo", "action", "section", "due", "trigger", "remind_from", "done"}
SOON = dt.timedelta(days=30)


def load() -> list[dict[str, Any]]:
    """Read duties.yaml."""
    import yaml  # noqa: PLC0415 - a locked dev dependency

    data = yaml.safe_load(DUTIES.read_text(encoding="utf-8"))
    return list(data["duties"])


def check() -> list[str]:
    """Return the structural problems of duties.yaml."""
    problems = []
    seen = set()
    for duty in load():
        where = f"duties.yaml {duty.get('id', '?')}"
        extra = set(duty) - FIELDS
        if extra:
            problems.append(f"{where}: unknown fields {sorted(extra)}")
        for name in ("id", "repo", "action", "section"):
            if not duty.get(name):
                problems.append(f"{where}: needs {name}")  # noqa: PERF401 - a loop reads clearer here
        if ("due" in duty) == ("trigger" in duty):
            problems.append(f"{where}: needs exactly one of due and trigger")
        for name in ("due", "remind_from", "done"):
            value = duty.get(name)
            if value is not None and not isinstance(value, dt.date):
                problems.append(f"{where}: {name} must be a date (YYYY-MM-DD) or null")
        if duty.get("id") in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(duty.get("id"))
    return problems


def report(today: dt.date) -> tuple[str, bool]:
    """Return a Markdown summary and whether any duty is overdue."""
    overdue, soon, reminders = [], [], []
    for duty in load():
        if duty.get("done"):
            continue
        due = duty.get("due")
        if due is not None and due < today:
            overdue.append(duty)
        elif due is not None and due - today <= SOON:
            soon.append(duty)
        elif duty.get("remind_from") is not None and duty["remind_from"] <= today:
            reminders.append(duty)
    lines = ["## Duties", ""]
    for title, items in (
        ("Overdue", overdue),
        ("Due within 30 days", soon),
        ("Triggered reminders", reminders),
    ):
        lines.append(f"### {title}")
        lines.append("")
        if not items:
            lines.append("None.")
        for duty in items:
            when = duty.get("due") or duty.get("trigger")
            lines.append(f"- `{duty['id']}` ({duty['repo']}, {when}): {duty['action']}")
        lines.append("")
    return "\n".join(lines), bool(overdue)


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["check", "report"])
    parser.add_argument(
        "--today", type=dt.date.fromisoformat, default=dt.datetime.now(dt.UTC).date()
    )
    args = parser.parse_args(argv)
    problems = check()
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    if problems or args.command == "check":
        return 1 if problems else 0
    text, overdue = report(args.today)
    print(text)  # noqa: T201
    return 1 if overdue else 0


if __name__ == "__main__":
    sys.exit(main())
