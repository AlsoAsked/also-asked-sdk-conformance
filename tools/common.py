"""Helpers shared by the repository tools: paths, JSON files and hashes."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def load_json(path: Path) -> Any:  # noqa: ANN401 - JSON documents have no fixed type
    """Read a UTF-8 JSON file."""
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def dump_json(value: object) -> str:
    """Serialise a JSON value the way the repository stores generated JSON files."""
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def write_json(path: Path, value: object) -> None:
    """Write a JSON value to a file, creating its directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_json(value), encoding="utf-8", newline="\n")


def sha256_bytes(data: bytes) -> str:
    """Return the lowercase hex SHA-256 of some bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Return the lowercase hex SHA-256 of a file's bytes."""
    return sha256_bytes(path.read_bytes())


def relative(path: Path) -> str:
    """Return a path relative to the repository root, with forward slashes."""
    return path.resolve().relative_to(ROOT).as_posix()


class CheckError(Exception):
    """A check found a problem; the message says what and how to fix it."""
