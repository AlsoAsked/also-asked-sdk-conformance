"""Helpers shared by the release scripts: GitHub API calls, versions, the changelog and SHA256SUMS.

Standard library only: the scripts run on the owner's machine and in unprivileged release jobs from
each SDK's conformance submodule (plan section 4.3).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

API = "https://api.github.com"
ORG = "AlsoAsked"
TAG = re.compile(r"^v(?P<version>(?P<core>\d+\.\d+\.\d+)(?:-beta\.(?P<beta>\d+))?)$")
USER_AGENT = "also-asked-sdk-conformance-release-scripts"
TIMEOUT = 30


class ReleaseError(Exception):
    """A release check failed; the message says what to do."""


def parse_tag(tag: str) -> tuple[str, str, int | None]:
    """Return (version, core, beta number) for `vX.Y.Z` or `vX.Y.Z-beta.N`."""
    match = TAG.fullmatch(tag)
    if match is None:
        msg = f"{tag} isn't vX.Y.Z or vX.Y.Z-beta.N"
        raise ReleaseError(msg)
    beta = match.group("beta")
    return match.group("version"), match.group("core"), int(beta) if beta is not None else None


def pep440(tag: str) -> str:
    """Return the PEP 440 form of a tag: v1.0.0-beta.1 is 1.0.0b1."""
    _, core, beta = parse_tag(tag)
    return core if beta is None else f"{core}b{beta}"


def token() -> str | None:
    """Return a GitHub token from the environment, or from the gh CLI on the owner's machine."""
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(name)
        if value:
            return value
    try:
        out = subprocess.run(
            ["gh", "auth", "token"],  # noqa: S607 - gh comes from PATH (mise)
            capture_output=True,
            text=True,
            check=True,
            timeout=TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def request(
    url: str,
    *,
    method: str = "GET",
    body: object = None,
    auth: bool = True,
    accept: str | None = None,
) -> Any:  # noqa: ANN401
    """Call a JSON HTTP API with a time limit; GitHub calls send the token."""
    headers = {"User-Agent": USER_AGENT, "Accept": accept or "application/json"}
    if auth and url.startswith(API):
        found = token()
        if found:
            headers["Authorization"] = f"Bearer {found}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)  # noqa: S310 - https URLs only
    if not url.startswith("https://"):
        msg = f"refusing a non-https URL {url}"
        raise ReleaseError(msg)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as response:  # noqa: S310
        payload = response.read()
    return json.loads(payload) if payload else None


def fetch(url: str) -> bytes:
    """Download bytes over https with a time limit."""
    if not url.startswith("https://"):
        msg = f"refusing a non-https URL {url}"
        raise ReleaseError(msg)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(req, timeout=TIMEOUT * 4) as response:  # noqa: S310
        return response.read()  # type: ignore[no-any-return]


def retry(attempts: int, wait: float, func: Any, *args: Any) -> Any:  # noqa: ANN401
    """Call `func` up to `attempts` times, `wait` seconds apart; re-raise the last error."""
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return func(*args)
        except (ReleaseError, urllib.error.URLError, TimeoutError) as exc:
            last = exc
            if attempt + 1 < attempts:
                time.sleep(wait)
    assert last is not None  # noqa: S101
    raise last


def changelog_entry(text: str, version: str) -> tuple[str, str]:
    """Return (heading line, body) of the CHANGELOG entry for `version`."""
    lines = text.splitlines()
    heading = re.compile(rf"^## \[{re.escape(version)}\] - (\d{{4}}-\d{{2}}-\d{{2}})$")
    for index, line in enumerate(lines):
        if heading.match(line):
            end = next(
                (j for j in range(index + 1, len(lines)) if lines[j].startswith("## ")), len(lines)
            )
            return line, "\n".join(lines[index + 1 : end]).strip("\n")
    msg = f"CHANGELOG.md has no `## [{version}] - YYYY-MM-DD` entry"
    raise ReleaseError(msg)


def top_changelog_heading(text: str) -> str | None:
    """Return the first release heading after `## [Unreleased]`, or None."""
    for line in text.splitlines():
        if line.startswith("## [") and not line.startswith("## [Unreleased]"):
            return line
    return None


def read_sums(path: Path) -> dict[str, str]:
    """Read a SHA256SUMS file: file name to hex digest."""
    sums = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, name = line.split(maxsplit=1)
        sums[name.lstrip("*")] = digest
    return sums


def sha256(path: Path) -> str:
    """Return a file's SHA-256 hex digest."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def git(*args: str, cwd: Path | None = None) -> str:
    """Run git and return its stripped output."""
    return subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
        cwd=cwd,
        timeout=TIMEOUT * 4,
    ).stdout.strip()
