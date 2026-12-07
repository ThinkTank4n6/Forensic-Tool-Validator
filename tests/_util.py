"""What every test script shares: its own folder, and a way to say what
it checked. Each test is run in its own interpreter by tests/runner.py.

Every test works in "/tmp/<name>-<pid>" (or the platform's equivalent):
fixed paths let two runs delete each other's work, which cost FME nine
sessions of a phantom bug.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

STRICT = os.environ.get("FTV_TESTS_STRICT") == "1"
_failed = []


def workdir(name: str) -> str:
    path = os.path.join(tempfile.gettempdir(), f"{name}-{os.getpid()}")
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path)
    os.environ["FTV_DATA_DIR"] = os.path.join(path, "data")
    if not os.environ.get("FTV_KEEP_TEST_DIRS"):
        atexit.register(shutil.rmtree, path, True)
    return path


def check(what: str, ok: bool, detail: str = "") -> None:
    if ok:
        print(f"  [ ok ] {what}")
    else:
        print(f"  [ FAILED ] {what}" + (f" -- {detail}" if detail else ""))
        _failed.append(what)


def not_checked(what: str) -> None:
    """A check that could not run. Under FTV_TESTS_STRICT=1 (the CI job)
    that is a failure: a known-answer test that quietly skipped is the gap
    the suite exists to close."""
    print(f"  not checked: {what}")
    if STRICT:
        _failed.append("not checked: " + what)


def done() -> None:
    if _failed:
        print(f"\n{len(_failed)} check(s) FAILED")
        sys.exit(1)
    print("\nall checks passed")
