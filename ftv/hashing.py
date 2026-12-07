"""Hashing, done here and nowhere else.

Every hash this program reports is computed by this module from the bytes
on disk. A tool's own manifest is never read for its hashes: a record that
took the tool's word for what it recovered would be the tool validating
itself.
"""

from __future__ import annotations

import hashlib
import os
from typing import Callable, Iterable

CHUNK = 4 * 1024 * 1024
ALGORITHMS = ("md5", "sha1", "sha256")


def hash_file(path: str, progress: Callable[[int], None] | None = None,
              cancelled: Callable[[], bool] | None = None) -> dict:
    """MD5, SHA-1 and SHA-256 of a file in one read, and its size."""
    digests = {name: hashlib.new(name) for name in ALGORITHMS}
    size = 0
    with open(path, "rb") as fh:
        while True:
            if cancelled and cancelled():
                raise InterruptedError("cancelled")
            block = fh.read(CHUNK)
            if not block:
                break
            size += len(block)
            for d in digests.values():
                d.update(block)
            if progress:
                progress(len(block))
    out = {name: d.hexdigest() for name, d in digests.items()}
    out["size"] = size
    return out


def hash_bytes(data: bytes) -> dict:
    out = {name: hashlib.new(name, data).hexdigest() for name in ALGORITHMS}
    out["size"] = len(data)
    return out


def sha256_file(path: str) -> str:
    return hash_file(path)["sha256"]


def walk_files(folder: str) -> Iterable[str]:
    """Every regular file under a folder, in a stable order."""
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(root, name)
            if os.path.isfile(path) and not os.path.islink(path):
                yield path


def fingerprint_of(folder: str) -> str:
    """One hash over the code in a folder, so a record names its own build.

    The version string says what a build claims to be; this says what it
    is. Two copies with the same version and different code differ here.
    """
    total = hashlib.sha256()
    for path in walk_files(folder):
        if "__pycache__" in path or not path.endswith(
                (".py", ".html", ".css", ".js", "VERSION")):
            continue
        rel = os.path.relpath(path, folder).replace(os.sep, "/")
        total.update(rel.encode("utf-8") + b"\0")
        with open(path, "rb") as fh:
            total.update(hashlib.sha256(fh.read()).digest())
    return total.hexdigest()
