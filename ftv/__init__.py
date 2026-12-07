"""Forensic Tool Validator -- black-box validation of forensic tools.

A tool is run against a reference image whose contents were recorded
before the image was made; what it returns is hashed here, independently
of anything the tool says about itself, and compared with that record.
The result is a signed record of what was asserted and what came back.
"""

from __future__ import annotations

import os
import sys

MIN_PYTHON = (3, 11)
if sys.version_info < MIN_PYTHON:  # pragma: no cover - checked at import
    raise SystemExit(
        "Forensic Tool Validator needs Python %d.%d or newer; this is %s"
        % (MIN_PYTHON + (sys.version.split()[0],)))

NAME = "Forensic Tool Validator"
SHORT = "FTV"


def _package_dir() -> str:
    # A frozen build unpacks the package beside the executable's own files;
    # __file__ still points into it, so this works in both.
    return os.path.dirname(os.path.abspath(__file__))


def version() -> str:
    for path in (os.path.join(_package_dir(), "VERSION"),
                 os.path.join(os.path.dirname(_package_dir()), "VERSION")):
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                return fh.read().strip()
    return "0.0.0"


def build_number() -> int:
    """The build counter, the only part that orders releases.

    Releases are Year.Month.Build; the year and month say when, the build
    says which came first. Compare these, never the first number.
    """
    try:
        return int(version().split(".")[-1])
    except ValueError:
        return 0


__version__ = version()
