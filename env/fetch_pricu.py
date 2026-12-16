"""Fetch the source of pricu v0.1.0 into external/pricu (or the given directory).

The comparison and the benchmark use files that the PyPI package does not ship: the comparison suite
with its R harness (tests/comparison/) and the benchmark code (benchmarks/). This script downloads
the GitHub archive of the release tag, checks its SHA-256 and unpacks it. An existing directory is
left as it is.

    python env/fetch_pricu.py [external/pricu]
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

TAG = "v0.1.0"
URL = f"https://github.com/ratschlab/pricu/archive/refs/tags/{TAG}.tar.gz"
SHA256 = "a680cf3b4a00d3e2092790ec4e125fd90c72629678978ed8d98d0416ff392327"
NEEDED = ("benchmarks/measure.py", "tests/comparison/conftest.py")


def fetch(dest: Path) -> None:
    if dest.exists():
        missing = [p for p in NEEDED if not (dest / p).exists()]
        if missing:
            raise SystemExit(f"{dest} exists but lacks {missing[0]}. Remove it and run again.")
        print(f"{dest}: present, not fetched again")
        return
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "pricu.tar.gz"
        with urllib.request.urlopen(URL, timeout=120) as resp:
            archive.write_bytes(resp.read())
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != SHA256:
            raise SystemExit(f"checksum mismatch for {URL}: got {digest}, expected {SHA256}")
        unpacked = Path(tmp) / "src"
        with tarfile.open(archive) as tar:
            try:
                tar.extractall(unpacked, filter="data")
            except TypeError:  # Python without extraction filters: check the member paths by hand
                if any(m.name.startswith(("/", "..")) or "/../" in m.name or m.issym() or m.islnk()
                       for m in tar.getmembers()):
                    raise SystemExit(f"unexpected member paths in {URL}") from None
                tar.extractall(unpacked)
        (top,) = unpacked.iterdir()
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(top), dest)
    print(f"{dest}: pricu {TAG} source, checksum ok")


if __name__ == "__main__":
    fetch(Path(sys.argv[1] if len(sys.argv) > 1 else "external/pricu"))
