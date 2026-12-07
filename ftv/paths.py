"""Where this program keeps what it remembers.

Outside the program folder, always: an examiner updates by replacing
that folder, and a validation history that an update deletes is worse
than none, because its whole value is that it persists.
"""

from __future__ import annotations

import json
import os
import tempfile


def data_dir() -> str:
    override = os.environ.get("FTV_DATA_DIR")
    if override:
        path = override
    elif os.name == "nt":
        base = (os.environ.get("LOCALAPPDATA")
                or os.path.expanduser("~\\AppData\\Local"))
        path = os.path.join(base, "ForensicToolValidator")
    else:
        base = (os.environ.get("XDG_DATA_HOME")
                or os.path.join(os.path.expanduser("~"), ".local", "share"))
        path = os.path.join(base, "forensic-tool-validator")
    os.makedirs(path, exist_ok=True)
    return path


def sub(*parts: str) -> str:
    path = os.path.join(data_dir(), *parts)
    os.makedirs(path, exist_ok=True)
    return path


def file(name: str) -> str:
    return os.path.join(data_dir(), name)


def read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default


def write_json(path: str, value) -> None:
    """Write through a temporary file and rename, so a crash mid-write
    leaves the old file rather than half of the new one."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(value, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def settings() -> dict:
    value = read_json(file("settings.json"), {})
    value.setdefault("examiner", "")
    value.setdefault("agency", "")
    return value


def save_settings(value: dict) -> None:
    current = settings()
    for key in ("examiner", "agency"):
        if key in value:
            current[key] = str(value[key]).strip()
    write_json(file("settings.json"), current)
