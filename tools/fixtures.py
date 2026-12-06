"""Fail on real-looking secrets and personal data in fixtures (plan section 2.14).

Usage:
    python tools/fixtures.py [PATH ...]

With no paths it scans this repo's fixtures: scenarios/, webhooks/, examples/ and llm-eval/. SDK
repos pass their own fixture directories. It fails on:

- `aa-live-` anywhere, including inside base64 bodies;
- an email address outside example.com, example.org, example.net and the .test, .example and
  .invalid names;
- a 96-hex-character string that isn't one of the synthetic signing keys or a value of a signature
  header.

Standard library only, so SDK repos run it from the submodule.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATHS = ("scenarios", "webhooks", "examples", "llm-eval")
LIVE_PREFIX = "aa-" + "live-"
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
HEX96 = re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{96}(?![0-9A-Fa-f])")
ALLOWED_DOMAINS = {"example.com", "example.org", "example.net"}
ALLOWED_SUFFIXES = (".test", ".example", ".invalid", ".example.com", ".example.org", ".example.net")
SIGNATURE_HEADER = "x-alsoasked-signature"
TEXT_SUFFIXES = {".json", ".md", ".txt", ".php", ".py", ".yml", ".yaml", ".toml", ".b64", ""}


def synthetic_keys() -> set[str]:
    """Return the synthetic signing keys fixtures may contain (the ones tools/vectors.py makes)."""
    return {
        hashlib.sha384(
            f"also-asked-sdk-conformance synthetic webhook signing key {n}".encode()
        ).hexdigest()
        for n in (1, 2)
    }


def _signature_values(value: object) -> Iterator[str]:
    """Yield every value of a signature header in a parsed JSON document."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower() == SIGNATURE_HEADER and isinstance(item, str):
                yield item
            yield from _signature_values(item)
    elif isinstance(value, list):
        if len(value) == 2 and isinstance(value[0], str) and value[0].lower() == SIGNATURE_HEADER:  # noqa: PLR2004, SIM102
            if isinstance(value[1], str):
                yield value[1]
        for item in value:
            yield from _signature_values(item)


def _base64_payloads(value: object) -> Iterator[bytes]:
    """Yield decoded `base64` fields of a parsed JSON document."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "base64" and isinstance(item, str):
                try:
                    yield base64.b64decode(item, validate=True)
                except binascii.Error:
                    continue
            else:
                yield from _base64_payloads(item)
    elif isinstance(value, list):
        for item in value:
            yield from _base64_payloads(item)


def scan_text(where: str, text: str, allowed_hex: set[str]) -> list[str]:
    """Return the problems in one piece of text."""
    problems = []
    if LIVE_PREFIX in text:
        problems.append(
            f"{where}: contains a live API key prefix; fixtures use $liveKey or sandbox keys"
        )
    for match in EMAIL.finditer(text):
        domain = match.group(1).lower()
        if domain not in ALLOWED_DOMAINS and not domain.endswith(ALLOWED_SUFFIXES):
            problems.append(f"{where}: email address at {domain}; use example.com")
    for match in HEX96.finditer(text):
        if match.group(0).lower() not in allowed_hex:
            problems.append(  # noqa: PERF401 - a loop reads clearer here
                f"{where}: a 96-hex string that isn't a synthetic signing key or a signature"
            )
    return problems


def scan_file(path: Path) -> list[str]:
    """Return the problems in one file."""
    where = path.as_posix()
    raw = path.read_bytes()
    if path.suffix not in TEXT_SUFFIXES:
        return [f"{where}: contains a live API key prefix"] if LIVE_PREFIX.encode() in raw else []
    text = raw.decode("utf-8", "replace")
    allowed = {key.lower() for key in synthetic_keys()}
    payloads: list[bytes] = []
    if path.suffix == ".json":
        try:
            document = json.loads(text)
        except json.JSONDecodeError:
            document = None
        allowed |= {value.lower() for value in _signature_values(document)}
        payloads = list(_base64_payloads(document))
    if path.suffix == ".b64":
        payloads = [base64.b64decode(raw)]
    problems = scan_text(where, text, allowed)
    for payload in payloads:
        if LIVE_PREFIX.encode() in payload:
            problems.append(f"{where}: a base64 body contains a live API key prefix")
        if b"@" in payload:
            problems.extend(
                scan_text(where + " (base64 body)", payload.decode("utf-8", "replace"), allowed)
            )
    return problems


def scan(paths: list[Path]) -> list[str]:
    """Return the problems in every file under `paths`."""
    problems: list[str] = []
    for base in paths:
        files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        for path in files:
            problems.extend(scan_file(path))
    return problems


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*", type=Path)
    args = parser.parse_args(argv)
    paths = args.paths or [ROOT / name for name in DEFAULT_PATHS if (ROOT / name).exists()]
    problems = scan(paths)
    for problem in problems:
        print(problem, file=sys.stderr)  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
