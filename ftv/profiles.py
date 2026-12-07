"""How a tool is run, and how what it wrote is found.

Three kinds:

- **command**: a program this machine runs, with `{image}` and `{out}` in
  its arguments. FME's command line is the preset.
- **manual**: a tool with no command line (Physical Analyzer, AXIOM,
  Griffeye, X-Ways): the examiner runs it on the reference image, exports
  what it recovered to a folder, and points the run at that folder. The
  record says the run was made outside this program.

Arguments are split once, here, and the placeholders replaced inside each
argument, so a path with spaces stays one argument and nothing is ever
passed through a shell.
"""

from __future__ import annotations

import os
import shlex
import shutil
import sys
import uuid

from ftv import paths

KINDS = ("command", "manual")

# What FME writes beside the files it recovered. Excluded only from the
# count of additional files -- a file here that matches an expected hash
# still counts.
FME_IGNORE = ["_previews/", "_playable/", "_thumbs/", "_storyboards/",
              "*.csv", "*.json", "*.db", "*.db-wal", "*.db-shm", "*.sha256",
              "*.log", "*.kml", "*.html", "*.txt", "*.xml", ".fme_*"]

PRESETS = {
    "fme": {
        "name": "Forensic Media Extractor",
        "kind": "command",
        "program": "ForensicMediaExtractor.exe" if os.name == "nt" else "ForensicMediaExtractor",
        "args": 'extract -i "{image}" -o "{out}" --no-progress',
        "version_args": "version",
        "workdir": "",
        "timeout_minutes": 120,
        "ignore": FME_IGNORE,
        "notes": "Point Program at ForensicMediaExtractor.exe in the release folder.",
    },
    "fme-source": {
        "name": "Forensic Media Extractor (from source)",
        "kind": "command",
        "program": "python" if os.name == "nt" else "python3",
        "args": '-m fme extract -i "{image}" -o "{out}" --no-progress',
        "version_args": "-m fme version",
        "workdir": "",
        "timeout_minutes": 120,
        "ignore": FME_IGNORE,
        "notes": "Set Working folder to the FME clone, e.g. "
                 "%USERPROFILE%\\Downloads\\Claude\\Forensic-Media-Extractor.",
    },
    "command": {
        "name": "", "kind": "command", "program": "", "args": '"{image}" "{out}"',
        "version_args": "", "workdir": "", "timeout_minutes": 120, "ignore": [],
        "notes": "",
    },
    "manual": {
        "name": "", "kind": "manual", "program": "", "args": "", "version_args": "",
        "workdir": "", "timeout_minutes": 0, "ignore": [],
        "notes": "Run the tool on the reference image yourself, export what it "
                 "recovered to an empty folder, and give that folder when you run.",
    },
}


class ProfileError(Exception):
    pass


def _store() -> str:
    return paths.file("tools.json")


def listing() -> list[dict]:
    return paths.read_json(_store(), [])


def get(profile_id: str) -> dict:
    for p in listing():
        if p.get("id") == profile_id:
            return p
    raise ProfileError("no such tool profile")


def clean(p: dict) -> dict:
    kind = p.get("kind", "command")
    if kind not in KINDS:
        raise ProfileError(f"unknown kind {kind!r}")
    name = str(p.get("name", "")).strip()
    if not name:
        raise ProfileError("give the tool a name")
    out = {
        "id": p.get("id") or uuid.uuid4().hex[:12],
        "name": name,
        "kind": kind,
        "program": str(p.get("program", "")).strip().strip('"'),
        "args": str(p.get("args", "")),
        "version_args": str(p.get("version_args", "")),
        "workdir": str(p.get("workdir", "")).strip().strip('"'),
        "timeout_minutes": float(p.get("timeout_minutes") or 0),
        "ignore": [s for s in (p.get("ignore") or []) if str(s).strip()]
                  if isinstance(p.get("ignore"), list)
                  else [s.strip() for s in str(p.get("ignore", "")).splitlines() if s.strip()],
        "notes": str(p.get("notes", "")),
    }
    if kind == "command":
        if not out["program"]:
            raise ProfileError("a command profile needs a program")
        if "{image}" not in out["args"] or "{out}" not in out["args"]:
            raise ProfileError("the arguments must contain {image} and {out}")
        split(out["args"])                       # refuse unbalanced quotes now
    return out


def save(p: dict) -> dict:
    p = clean(p)
    items = [x for x in listing() if x.get("id") != p["id"]]
    items.append(p)
    items.sort(key=lambda x: x["name"].lower())
    paths.write_json(_store(), items)
    return p


def delete(profile_id: str) -> None:
    paths.write_json(_store(), [x for x in listing() if x.get("id") != profile_id])


def split(args: str) -> list[str]:
    try:
        parts = shlex.split(args, posix=True) if os.name != "nt" else _split_windows(args)
    except ValueError as exc:
        raise ProfileError(f"the arguments do not parse: {exc}")
    return parts


def _split_windows(args: str) -> list[str]:
    # shlex in POSIX mode treats backslashes as escapes, which mangles
    # C:\paths. Quotes group; backslashes are kept as typed.
    lex = shlex.shlex(args, posix=True)
    lex.whitespace_split = True
    lex.escape = ""
    lex.commenters = ""
    return list(lex)


def resolve_program(program: str) -> str | None:
    """The program's full path, or None where it cannot be found."""
    if not program:
        return None
    if os.path.isfile(program):
        return os.path.abspath(program)
    found = shutil.which(program)
    if found:
        return os.path.abspath(found)
    if program in ("python", "python3") and not getattr(sys, "frozen", False):
        return sys.executable
    return None


def command_line(p: dict, image: str, out: str) -> list[str]:
    program = resolve_program(p["program"])
    if not program:
        raise ProfileError(f"cannot find the program {p['program']!r}")
    return [program] + [a.replace("{image}", image).replace("{out}", out)
                        for a in split(p["args"])]


def version_line(p: dict) -> list[str] | None:
    if p["kind"] != "command" or not p.get("version_args", "").strip():
        return None
    program = resolve_program(p["program"])
    return [program] + split(p["version_args"]) if program else None
