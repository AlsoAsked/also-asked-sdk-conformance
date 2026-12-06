"""Check that what a registry serves is what was built and attested (plan section 4.4).

One mode per registry.

Usage:
    same_bytes.py pypi --package alsoasked --version 1.0.0 --sums SHA256SUMS
    same_bytes.py npm --package alsoasked --version 1.0.0 --sha512 <tarball sha512>
    same_bytes.py nuget --package AlsoAsked --version 1.0.0 --nupkg dist/AlsoAsked.1.0.0.nupkg
    same_bytes.py crates --package alsoasked --version 1.0.0 --crate dist/alsoasked-1.0.0.crate
    same_bytes.py packagist --package alsoasked/also-asked-php --version 2.0.0 --commit <tag commit>
    same_bytes.py go --module github.com/AlsoAsked/also-asked-go --version v1.0.0 --commit <sha>

Each mode is safe to re-run. A mismatch fails loudly: never upload over it, ship a new patch version
instead.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import ReleaseError, fetch, read_sums, request, retry, sha256

PHP_SOURCE = "https://github.com/AlsoAsked/also-asked-php.git"


def check_pypi(package: str, version: str, sums: dict[str, str]) -> str:
    """Each file PyPI lists for the version has the built file's sha256."""
    data = request(f"https://pypi.org/pypi/{package}/{version}/json", auth=False)
    served = {item["filename"]: item["digests"]["sha256"] for item in data["urls"]}
    if set(served) != set(sums):
        msg = f"PyPI lists {sorted(served)}, the build made {sorted(sums)}"
        raise ReleaseError(msg)
    for name, digest in sums.items():
        if served[name] != digest:
            msg = f"PyPI's {name} has sha256 {served[name]}, the build {digest}"
            raise ReleaseError(msg)
    return f"PyPI serves the built files for {package} {version}"


def _sha512_b64(value: str) -> str:
    try:
        return base64.b64encode(bytes.fromhex(value)).decode()
    except ValueError:
        return value


def check_npm(package: str, version: str, sha512: str) -> str:
    """The version's dist.integrity equals the tarball's sha512 (finish-npm, after approval)."""
    url = f"https://registry.npmjs.org/{urllib.parse.quote(package, safe='@')}/{version}"
    try:
        data = request(url, auth=False)
    except OSError as exc:
        msg = (
            f"{package}@{version} isn't on the registry yet ({exc}); "
            "approve it on npm, then re-run this job"
        )
        raise ReleaseError(msg) from exc
    expected = "sha512-" + _sha512_b64(sha512)
    if data["dist"]["integrity"] != expected:
        msg = f"npm's dist.integrity is {data['dist']['integrity']}, the build's tarball {expected}"
        raise ReleaseError(msg)
    return f"npm serves the built tarball for {package}@{version}"


def _zip_entries(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {
            info.filename: archive.read(info)
            for info in archive.infolist()
            if info.filename != ".signature.p7s"
        }


def check_nuget(package: str, version: str, nupkg: Path) -> str:
    """Download from the flat container, verify, compare every entry but the signature."""
    lower = package.lower()
    url = f"https://api.nuget.org/v3-flatcontainer/{lower}/{version.lower()}/{lower}.{version.lower()}.nupkg"
    served = retry(10, 30.0, fetch, url)
    dotnet = shutil.which("dotnet")
    if dotnet is not None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"{lower}.{version}.nupkg"
            path.write_bytes(served)
            subprocess.run([dotnet, "nuget", "verify", "--all", str(path)], check=True, timeout=300)  # noqa: S603
    built = _zip_entries(nupkg.read_bytes())
    remote = _zip_entries(served)
    if built != remote:
        differ = sorted(
            name for name in set(built) | set(remote) if built.get(name) != remote.get(name)
        )
        msg = f"nuget.org's package differs from the build in: {', '.join(differ[:10])}"
        raise ReleaseError(msg)
    return f"nuget.org serves the built package for {package} {version} (re-signed)"


def check_crates(package: str, version: str, crate: Path) -> str:
    """The version's checksum equals the attested .crate."""
    data = request(f"https://crates.io/api/v1/crates/{package}/{version}", auth=False)
    served = data["version"]["checksum"]
    built = sha256(crate)
    if served != built:
        msg = f"crates.io's checksum is {served}, the attested .crate {built}"
        raise ReleaseError(msg)
    return f"crates.io serves the attested crate for {package} {version}"


def expand_p2(versions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expand Composer's minified p2 versions: each inherits the last; "__unset" drops a key."""
    expanded: list[dict[str, Any]] = []
    previous: dict[str, Any] = {}
    for item in versions:
        current = dict(previous)
        for key, value in item.items():
            if value == "__unset":
                current.pop(key, None)
            else:
                current[key] = value
        expanded.append(current)
        previous = current
    return expanded


def check_packagist(package: str, version: str, commit: str) -> str:
    """Every source.url is our repo, and this version's source.reference is the tag commit."""
    data = request(f"https://repo.packagist.org/p2/{package}.json", auth=False)
    versions = expand_p2(data["packages"][package])
    found = None
    for item in versions:
        url = item.get("source", {}).get("url")
        if url != PHP_SOURCE:
            msg = f"Packagist version {item.get('version')} has source.url {url}, not {PHP_SOURCE}"
            raise ReleaseError(msg)
        if item.get("version") in {version, f"v{version}"}:
            found = item
    if found is None:
        msg = f"Packagist has no version {version} yet; check the push hook, then re-run"
        raise ReleaseError(msg)
    if found["source"]["reference"] != commit:
        reference = found["source"]["reference"]
        msg = f"Packagist's source.reference for {version} is {reference}, the tag commit {commit}"
        raise ReleaseError(msg)
    return f"Packagist points {version} at {commit[:12]}"


def _go_escape(module: str) -> str:
    return "".join(f"!{c.lower()}" if c.isupper() else c for c in module)


def check_go(module: str, version: str, commit: str) -> str:
    """The proxy's Origin.Hash is the tag commit; proxy and direct downloads pass the sumdb."""
    info = retry(
        10, 30.0, request, f"https://proxy.golang.org/{_go_escape(module)}/@v/{version}.info"
    )
    origin = info.get("Origin", {}).get("Hash")
    if origin != commit:
        msg = f"proxy.golang.org's Origin.Hash for {version} is {origin}, the tag commit {commit}"
        raise ReleaseError(msg)
    go = shutil.which("go")
    if go is None:
        msg = "go isn't on PATH; it runs the two `go mod download` checks"
        raise ReleaseError(msg)
    sums = []
    for proxy in ("https://proxy.golang.org,direct", "direct"):
        with tempfile.TemporaryDirectory() as cache:
            env = {**os.environ, "GOPROXY": proxy, "GOMODCACHE": cache, "GOFLAGS": "-modcacherw"}
            env.pop("GONOSUMDB", None)
            env.pop("GONOSUMCHECK", None)
            env.pop("GOSUMDB", None)
            out = subprocess.run(  # noqa: S603
                [go, "mod", "download", "-json", f"{module}@{version}"],
                capture_output=True,
                text=True,
                check=True,
                env=env,
                timeout=300,
            ).stdout
            sums.append(json.loads(out)["Sum"])
    if sums[0] != sums[1]:
        msg = f"the proxy and direct downloads differ: {sums[0]} and {sums[1]}"
        raise ReleaseError(msg)
    return str(sums[0])


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=["pypi", "npm", "nuget", "crates", "packagist", "go"])
    parser.add_argument("--package")
    parser.add_argument("--module")
    parser.add_argument("--version", required=True)
    parser.add_argument("--sums", type=Path)
    parser.add_argument("--sha512")
    parser.add_argument("--nupkg", type=Path)
    parser.add_argument("--crate", type=Path)
    parser.add_argument("--commit")
    args = parser.parse_args(argv)
    try:
        if args.mode == "pypi":
            message = check_pypi(args.package, args.version, read_sums(args.sums))
        elif args.mode == "npm":
            message = check_npm(args.package, args.version, args.sha512)
        elif args.mode == "nuget":
            message = check_nuget(args.package, args.version, args.nupkg)
        elif args.mode == "crates":
            message = check_crates(args.package, args.version, args.crate)
        elif args.mode == "packagist":
            message = check_packagist(args.package, args.version, args.commit)
        else:
            message = check_go(args.module, args.version, args.commit)
    except (ReleaseError, OSError, KeyError, binascii.Error, subprocess.CalledProcessError) as exc:
        print(f"same-bytes check failed: {exc}", file=sys.stderr)  # noqa: T201
        return 1
    print(message)  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())

__all__ = ["expand_p2", "hashlib"]
