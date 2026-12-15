"""Fail on real-looking secrets and personal data in fixtures (contract).

Usage:
    python tools/fixtures.py [PATH ...]

With no paths it scans this repo's fixtures: scenarios/, webhooks/, examples/ and llm-eval/. SDK
repos pass their own fixture directories. It fails on:

- `aa-live-` anywhere, including inside base64 bodies;
- an email address outside example.com, example.org, example.net and the .test, .example and
  .invalid names;
- a 96-hex-character string that isn't one of the synthetic signing keys, a single repeated
  character, or an HMAC-SHA384 under a synthetic key (its characters or its hex-decoded bytes) of a
  body and timestamp in the same document or in a conformance webhook vector, joined either way. A
  real signature can't pass.

Decoded `base64` fields and `.b64` files (gunzipped when they end in `.gz.b64`) are scanned like
text.

Standard library only, so SDK repos run it from the submodule.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import functools
import gzip
import hashlib
import hmac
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
TIMESTAMP_HEADER = "x-alsoasked-timestamp"
TEXT_SUFFIXES = {".json", ".md", ".txt", ".php", ".py", ".yml", ".yaml", ".toml", ".b64", ""}


def synthetic_keys() -> set[str]:
    """Return the synthetic signing keys fixtures may contain (the ones tools/vectors.py makes)."""
    return {
        hashlib.sha384(
            f"also-asked-sdk-conformance synthetic webhook signing key {n}".encode()
        ).hexdigest()
        for n in (1, 2)
    }


def _header_values(headers: object, name: str) -> list[str]:
    if isinstance(headers, dict):
        return [v for k, v in headers.items() if k.lower() == name and isinstance(v, str)]
    if isinstance(headers, list):
        return [
            pair[1]
            for pair in headers
            if isinstance(pair, list)
            and len(pair) == 2  # noqa: PLR2004 - a [name, value] pair
            and isinstance(pair[0], str)
            and pair[0].lower() == name
            and isinstance(pair[1], str)
        ]
    return []


def _decode(value: object) -> bytes | None:
    if isinstance(value, dict) and isinstance(value.get("base64"), str):
        try:
            return base64.b64decode(value["base64"], validate=True)
        except binascii.Error:
            return None
    if isinstance(value, str):
        try:
            return base64.b64decode(value, validate=True)
        except binascii.Error:
            return value.encode("utf-8")
    return None


def _pairs_of(value: dict[str, object]) -> Iterator[tuple[bytes, str]]:
    bodies = [_decode(value["body"])]
    stamps = [t.strip(" \t") for t in _header_values(value["headers"], TIMESTAMP_HEADER)]
    signed = value.get("signedWith")
    if isinstance(signed, dict):
        bodies.append(_decode(signed.get("signedBodyBase64")))
        if isinstance(signed.get("signedTimestamp"), str):
            stamps.append(signed["signedTimestamp"])
    yield from ((body, stamp) for body in bodies if body is not None for stamp in stamps)


def _signed_pairs(value: object) -> Iterator[tuple[bytes, str]]:
    """Yield (body, timestamp) pairs of each object with headers and a body, and its signedWith."""
    if isinstance(value, dict):
        if "headers" in value and "body" in value:
            yield from _pairs_of(value)
        for item in value.values():
            yield from _signed_pairs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _signed_pairs(item)


def synthetic_signatures(document: object) -> set[str]:
    """Return the HMACs under the synthetic keys of every body and timestamp in a document."""
    keys = [k.encode() for k in synthetic_keys()] + [bytes.fromhex(k) for k in synthetic_keys()]
    out: set[str] = set()
    for body, stamp in _signed_pairs(document):
        for message in (body + b"." + stamp.encode(), stamp.encode() + b"." + body):
            out.update(hmac.new(key, message, hashlib.sha384).hexdigest() for key in keys)
    return out


@functools.cache
def vector_signatures() -> set[str]:
    """Return the synthetic signatures of the conformance webhook vectors."""
    out: set[str] = set()
    for path in sorted((ROOT / "webhooks" / "vectors").glob("*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        out |= synthetic_signatures(document)
        signed = document.get("signedWith")
        if isinstance(signed, dict) and isinstance(signed.get("signature"), str):
            out.add(signed["signature"].lower())
        out.update(
            value.lower() for value in _header_values(document.get("headers"), SIGNATURE_HEADER)
        )
    return out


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
        value = match.group(0).lower()
        if value not in allowed_hex and len(set(value)) > 1:
            problems.append(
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
        allowed |= synthetic_signatures(document)
        allowed |= vector_signatures()
        payloads = list(_base64_payloads(document))
    if path.suffix == ".b64":
        payload = base64.b64decode(raw)
        payloads = [gzip.decompress(payload) if path.name.endswith(".gz.b64") else payload]
    problems = scan_text(where, text, allowed)
    for payload in payloads:
        problems.extend(
            scan_text(where + " (decoded body)", payload.decode("utf-8", "replace"), allowed)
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
