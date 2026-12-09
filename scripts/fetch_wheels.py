"""Fetch the largest Python packages named in backend/uv.lock into
backend/wheelhouse, so the image build does not have to download them.

    ./run.sh            runs this before building
    make wheels         runs it on its own

It runs inside a python:3.12-slim container (nothing is installed on the
host), as the operator's user, with only this script, backend/uv.lock and
backend/wheelhouse mounted under /work - not the whole project, which holds
.env and the certificate authority's private key.

The link here limits each connection to a few kB/s, but not the number of
connections. So each file is fetched as many 1 MB ranges in parallel, every
range resumable, and the whole file is checked against the sha256 in uv.lock
before it is put in place. Standard library only.

Only packages of at least FETCH_MIN_MB (default 12) are fetched: the small
ones are quick enough for the build to download itself.
"""

import hashlib
import os
import platform
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LOCK = Path("/work/backend/uv.lock")
WHEELHOUSE = Path("/work/backend/wheelhouse")
MIN_BYTES = int(float(os.environ.get("FETCH_MIN_MB", "12")) * 1_000_000)
CONNECTIONS = int(os.environ.get("FETCH_CONNECTIONS", "32"))
CHUNK = 1_000_000
TRIES = 12
ALLOWED_HOST = "https://files.pythonhosted.org/"

WHEEL = re.compile(r'url = "([^"]+\.whl)", hash = "sha256:([0-9a-f]{64})", size = (\d+)')

# The build image (backend/Dockerfile) is python:3.12-slim -> glibc Linux (manylinux),
# on this machine's own CPU architecture. Match wheels to that, so the wheelhouse is
# correct whether the build runs on the ecs server (x86_64) or the DGX Spark (aarch64).
# FETCH_ARCH overrides it, to pre-stage wheels for a different target.
_ARCH_TAGS = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}
ARCH = os.environ.get("FETCH_ARCH") or _ARCH_TAGS.get(platform.machine().lower(), platform.machine().lower())


def usable(filename: str) -> bool:
    """True if CPython 3.12 on this machine (glibc Linux, ARCH) can install the wheel.
    Linux glibc wheels are tagged `manylinux...`; `any` is pure Python. musl, macOS and
    Windows tags are rejected (the latter two also carry an `x86_64`/`arm64` substring)."""
    parts = filename[: -len(".whl")].split("-")
    python, abi, plat = parts[-3], parts[-2], parts[-1]
    if plat == "any":
        pass  # pure-Python wheel: installs on any platform
    elif not (plat.startswith("manylinux") and ARCH in plat):
        return False
    if abi == "cp312" or (abi == "none" and python.startswith("py3")):
        return True
    return abi == "abi3" and python.startswith("cp3") and int(python[3:] or 0) <= 12


def wanted() -> list[tuple[str, str, str, int]]:
    """(package, url, sha256, size) for each large package: its smallest usable wheel."""
    found = []
    for block in LOCK.read_text().split("[[package]]")[1:]:
        name = re.search(r'name = "([^"]+)"', block)
        wheels = [
            (int(size), url, digest)
            for url, digest, size in WHEEL.findall(block)
            if usable(url.rsplit("/", 1)[-1]) and url.startswith(ALLOWED_HOST)
        ]
        if name and wheels and min(wheels)[0] >= MIN_BYTES:
            size, url, digest = min(wheels)
            found.append((name.group(1), url, digest, size))
    return found


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_range(url: str, part: Path, start: int, end: int) -> bool:
    """Downloads bytes start..end into `part`, carrying on from what is there."""
    want = end - start + 1
    for _ in range(TRIES):
        have = part.stat().st_size if part.exists() else 0
        if have == want:
            return True
        if have > want:
            part.unlink()
            have = 0
        request = urllib.request.Request(url, headers={"Range": f"bytes={start + have}-{end}"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response, part.open("ab") as out:
                if response.status != 206:
                    return False  # the server ignored the range: do not mix whole and part
                while block := response.read(64 * 1024):
                    out.write(block)
        except OSError:
            continue  # a stalled or dropped connection: try again from where it stopped
    return part.exists() and part.stat().st_size == want


def fetch(url: str, digest: str, size: int) -> bool:
    name = url.rsplit("/", 1)[-1]
    target = WHEELHOUSE / name
    if target.exists() and sha256(target) == digest:
        print(f"  {name}: already here")
        return True
    parts = WHEELHOUSE / f".parts-{name}"
    parts.mkdir(parents=True, exist_ok=True)
    ranges = [(n, start, min(start + CHUNK, size) - 1) for n, start in enumerate(range(0, size, CHUNK))]
    print(f"  {name}: {size / 1e6:.0f} MB in {len(ranges)} pieces ...", flush=True)
    with ThreadPoolExecutor(CONNECTIONS) as pool:
        done = list(pool.map(lambda r: fetch_range(url, parts / str(r[0]), r[1], r[2]), ranges))
    if not all(done):
        print(f"  {name}: {done.count(False)} pieces did not arrive - run again to carry on")
        return False
    assembling = WHEELHOUSE / f".{name}.tmp"
    with assembling.open("wb") as out:
        for number, _, _ in ranges:
            out.write((parts / str(number)).read_bytes())
    if sha256(assembling) != digest:
        print(f"  {name}: checksum does not match uv.lock - discarded")
        assembling.unlink()
        for piece in parts.iterdir():
            piece.unlink()
        return False
    assembling.replace(target)
    for piece in parts.iterdir():
        piece.unlink()
    parts.rmdir()
    print(f"  {name}: done, checksum matches uv.lock")
    return True


def main() -> None:
    packages = wanted()
    keep = {url.rsplit("/", 1)[-1] for _, url, _, _ in packages}
    # A wheel the lock no longer names (an upgrade) would only confuse the build.
    for stale in WHEELHOUSE.glob("*.whl"):
        if stale.name not in keep:
            stale.unlink()
    ok = all([fetch(url, digest, size) for _, url, digest, size in packages])
    if os.environ.get("HOST_UID"):
        for path in WHEELHOUSE.rglob("*"):
            os.chown(path, int(os.environ["HOST_UID"]), int(os.environ.get("HOST_GID", "0")))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
