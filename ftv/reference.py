"""A reference set: an image, and what is on it, written down beforehand.

Stored as a folder:

    reference.json      the record of what the image holds (the ground truth)
    image.dd            the image, for a set built here (a seeded drive's
                        image may live elsewhere; its path is recorded)
    content/<sha256>    a copy of each expected file, so a recovery that
                        does not match can be measured against the original
                        rather than just called a miss

A set is identified by a hash of its ground truth (`reference_id`), so a
validation record names exactly which list of files it was judged against,
and an edit to that list after the fact gives a different identity.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import shutil

from ftv import fatbuilder, media_samples, ntfsbuilder, paths
from ftv.hashing import hash_file, walk_files

FORMAT = "ftv-reference/1"
BUILDERS = {"FAT32": fatbuilder.Fat32Image, "NTFS": ntfsbuilder.NtfsImage}
MEDIA_LIMIT = 1_000_000_000        # bytes of a lab's own media on a built image
STATES = ("allocated", "deleted", "deleted-fragmented", "unallocated",
          "unallocated-fragmented", "unallocated-incomplete")
STATE_WORDS = {
    "allocated": "Allocated (a file the file system lists)",
    "deleted": "Deleted (entry marked deleted, data contiguous)",
    "deleted-fragmented": "Deleted and fragmented",
    "unallocated": "Unallocated (no entry; carving only)",
    "unallocated-fragmented": "Unallocated and fragmented (carving only)",
    "unallocated-incomplete": "Unallocated, part of the file missing (cannot come back whole)",
}


class ReferenceError(Exception):
    pass


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def reference_id(ref: dict) -> str:
    """A hash of what the set asserts: the source's hash and every expected
    file's hash and state. Names, notes and descriptions are left out, so
    a typo fixed in a note does not make it a different set."""
    facts = {
        "source_sha256": (ref.get("source") or {}).get("sha256", ""),
        "expected": sorted((e["sha256"], e["state"]) for e in ref.get("expected", [])),
    }
    blob = json.dumps(facts, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def load(path: str) -> dict:
    """Read a reference set from its folder or its reference.json."""
    if os.path.isdir(path):
        path = os.path.join(path, "reference.json")
    try:
        with open(path, encoding="utf-8") as fh:
            ref = json.load(fh)
    except FileNotFoundError:
        raise ReferenceError(f"no reference set at {path}")
    except json.JSONDecodeError as exc:
        raise ReferenceError(f"{path} is not a reference set: {exc}")
    if ref.get("format") != FORMAT:
        raise ReferenceError(f"{path} is not a reference set this version reads "
                             f"(format {ref.get('format')!r})")
    ref["_path"] = os.path.abspath(path)
    ref["_folder"] = os.path.dirname(ref["_path"])
    for e in ref.get("expected", []):
        if e.get("state") not in STATES:
            raise ReferenceError(f"{e.get('path')}: unknown state {e.get('state')!r}")
    return ref


def save(ref: dict) -> str:
    out = {k: v for k, v in ref.items() if not k.startswith("_")}
    out["reference_id"] = reference_id(out)
    out["modified"] = now()
    paths.write_json(ref["_path"], out)
    ref.update(reference_id=out["reference_id"], modified=out["modified"])
    return ref["_path"]


def source_path(ref: dict) -> str:
    """The image's path, which may be relative to the set's folder."""
    p = (ref.get("source") or {}).get("path", "")
    if p and not os.path.isabs(p):
        p = os.path.join(ref["_folder"], p)
    return os.path.normpath(p) if p else ""


def content_path(ref: dict, sha256: str) -> str | None:
    p = os.path.join(ref["_folder"], "content", sha256)
    return p if os.path.isfile(p) else None


def _new(folder: str, name: str, how: str, creator: str) -> dict:
    os.makedirs(folder, exist_ok=True)
    if os.path.exists(os.path.join(folder, "reference.json")):
        raise ReferenceError(f"{folder} already holds a reference set")
    return {
        "format": FORMAT,
        "name": name,
        "description": "",
        "created": now(),
        "created_by": creator,
        "how_built": how,
        "filesystem": "",
        "source": {},
        "expected": [],
        "acceptance": dict(fatbuilder.DEFAULT_ACCEPTANCE),
        "_path": os.path.join(os.path.abspath(folder), "reference.json"),
        "_folder": os.path.abspath(folder),
    }


def _media_in(folder: str) -> tuple[list[tuple[str, str, str, dict]], list[str]]:
    """The pictures and videos in a folder, as (file, path below it, format,
    hashes), and a note for each left out as a duplicate. Not silently
    merged: a tool that stores identical bytes once would make one recovery
    count for two expected files."""
    if not os.path.isdir(folder):
        raise ReferenceError(f"{folder} is not a folder")
    found, seen, notes = [], {}, []
    for path in walk_files(folder):
        with open(path, "rb") as fh:
            fmt = media_samples.sniff(fh.read(64))
        if fmt is None:
            continue                       # not media: not expected of a media tool
        h = hash_file(path)
        rel = "/" + os.path.relpath(path, folder).replace(os.sep, "/")
        if h["sha256"] in seen:
            notes.append("Left out, as the same bytes as a file already in the "
                         f"set: {rel} has the same bytes as {seen[h['sha256']]}")
            continue
        seen[h["sha256"]] = rel
        found.append((path, rel, fmt, h))
    return found, notes


def build_image(folder: str, name: str = "",
                size_mb: int = 64, partitioned: bool = True,
                creator: str = "", media_dir: str = "",
                filesystem: str = "FAT32") -> dict:
    """A reference set whose image is built here, every byte accounted for.

    Every picture and video in `media_dir` is also put on it and deleted,
    and the volume is made larger by their size."""
    if filesystem not in BUILDERS:
        raise ReferenceError(f"no {filesystem} builder; have: {', '.join(BUILDERS)}")
    media, duplicates = [], []
    if media_dir:
        found, duplicates = _media_in(media_dir)
        if not found:
            raise ReferenceError(f"no picture or video files found in {media_dir}")
        media = [("/Deleted media" + rel, fmt, path) for path, rel, fmt, _ in found]
        total = sum(h["size"] for *_, h in found)
        # shortcut: the image is built in memory, stream it if larger sets are needed
        if total > MEDIA_LIMIT:
            raise ReferenceError(f"{media_dir} holds {total / 1e9:.1f} GB of media; "
                                 f"the most a built image takes is 1 GB")
        size_mb += total * 103 // 100 // 1024 ** 2 + 1     # 3% for the FATs and cluster ends
    ref = _new(folder, name or f"{filesystem} reference (built)", "built", creator)
    image = os.path.join(ref["_folder"], "image.dd")
    expected, contents = fatbuilder.build(image, size_mb=size_mb,
                                          partitioned=partitioned, media=media,
                                          volume=BUILDERS[filesystem])
    store = os.path.join(ref["_folder"], "content")
    os.makedirs(store, exist_ok=True)
    for digest, data in contents:
        with open(os.path.join(store, digest), "wb") as fh:
            fh.write(data)
    h = hash_file(image)
    ref.update(
        filesystem=filesystem + (" in an MBR partition" if partitioned else " (no partition table)"),
        description=(
            "Built by Forensic Tool Validator. Allocated files in nested "
            "folders with long names; one allocated picture and one video in "
            "two fragments; deleted files, contiguous; one deleted file in two "
            "fragments; and files written to free space with no directory "
            "entry. Every file's bytes are unique."
            + (f" {len(media)} files from {media_dir} were put on it and "
               "deleted, contiguous." if media else "")),
        source={"path": "image.dd", "kind": "raw", **h, "hashed": now()},
        expected=expected,
    )
    if filesystem == "NTFS":
        # The record of a deleted file keeps the place of every piece.
        ref["acceptance"]["deleted-fragmented"] = 100
    if media:
        ref["seed_folder"] = os.path.abspath(media_dir)
    if duplicates:
        ref["seed_notes"] = duplicates
    save(ref)
    return ref


def from_seed(folder: str, seed_dir: str, name: str, creator: str = "",
              description: str = "") -> dict:
    """A reference set from the folder of files copied onto a test drive.

    The lab's way of making a set for a file system this program cannot
    build: wipe a drive, copy these files on, delete the ones to be tested
    as deleted, image it, and attach the image. Every file is hashed here
    and copied into the set, so the record of what went on the drive is
    made before the drive is imaged, not reconstructed from it.
    """
    found, duplicates = _media_in(seed_dir)
    if not found:
        raise ReferenceError(f"no picture or video files found in {seed_dir}")
    ref = _new(folder, name, "seeded drive", creator)
    store = os.path.join(ref["_folder"], "content")
    os.makedirs(store, exist_ok=True)
    for path, rel, fmt, h in found:
        shutil.copyfile(path, os.path.join(store, h["sha256"]))
        ref["expected"].append({
            "path": rel, "name": os.path.basename(path), "format": fmt,
            "kind": media_samples.SNIFF_KIND.get(fmt, "image"),
            "state": "allocated", "notes": "", "size": h["size"],
            "md5": h["md5"], "sha1": h["sha1"], "sha256": h["sha256"],
            "offset": None, "fragments": None,
        })
    ref["description"] = description or (
        f"Seeded drive. {len(ref['expected'])} files hashed from {seed_dir} "
        f"before they were copied to the drive.")
    if duplicates:
        ref["seed_notes"] = duplicates
    ref["seed_folder"] = os.path.abspath(seed_dir)
    save(ref)
    return ref


def attach_image(ref: dict, image_path: str, kind: str = "",
                 filesystem: str = "", progress=None) -> dict:
    """Record the image a seeded set is to be run against, with its hash."""
    if not os.path.isfile(image_path):
        raise ReferenceError(f"{image_path} is not a file")
    h = hash_file(image_path, progress=progress)
    ext = os.path.splitext(image_path)[1].lower().lstrip(".")
    ref["source"] = {"path": os.path.abspath(image_path),
                     "kind": kind or {"e01": "E01", "ex01": "Ex01", "aff4": "AFF4",
                                      "dmg": "DMG"}.get(ext, "raw"),
                     **h, "hashed": now()}
    if filesystem:
        ref["filesystem"] = filesystem
    save(ref)
    return ref


def verify_source(ref: dict, progress=None, cancelled=None) -> dict:
    """Hash the image again and say whether it is the one the set records."""
    p = source_path(ref)
    if not p or not os.path.isfile(p):
        return {"ok": False, "reason": f"the image is not at {p or '(no path)'}"}
    h = hash_file(p, progress=progress, cancelled=cancelled)
    want = (ref.get("source") or {}).get("sha256")
    return {"ok": h["sha256"] == want, "hashes": h, "expected_sha256": want,
            "reason": "" if h["sha256"] == want else
            "the image's SHA-256 is not the one recorded for this set"}


def summary(ref: dict) -> dict:
    counts: dict[str, int] = {}
    for e in ref.get("expected", []):
        counts[e["state"]] = counts.get(e["state"], 0) + 1
    src = ref.get("source") or {}
    return {
        "path": ref.get("_path"), "folder": ref.get("_folder"),
        "name": ref.get("name"), "how_built": ref.get("how_built"),
        "filesystem": ref.get("filesystem"), "created": ref.get("created"),
        "reference_id": ref.get("reference_id"), "expected": len(ref.get("expected", [])),
        "by_state": counts, "source_path": source_path(ref),
        "source_sha256": src.get("sha256", ""), "source_size": src.get("size"),
        "has_source": bool(src.get("sha256")),
    }


# -- the list of sets this machine knows about ------------------------------

def _registry_path() -> str:
    return paths.file("references.json")


def known() -> list[str]:
    return [p for p in paths.read_json(_registry_path(), []) if isinstance(p, str)]


def remember(path: str) -> None:
    path = os.path.abspath(path if path.endswith(".json")
                           else os.path.join(path, "reference.json"))
    items = [p for p in known() if os.path.normcase(p) != os.path.normcase(path)]
    items.insert(0, path)
    paths.write_json(_registry_path(), items)


def forget(path: str) -> None:
    items = [p for p in known() if os.path.normcase(p) != os.path.normcase(path)]
    paths.write_json(_registry_path(), items)


def listing() -> list[dict]:
    out = []
    for p in known():
        try:
            out.append(summary(load(p)))
        except ReferenceError as exc:
            out.append({"path": p, "missing": True, "reason": str(exc),
                        "name": os.path.basename(os.path.dirname(p))})
    return out


def default_folder(name: str, unique: bool = True) -> str:
    slug = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")[:48]
    base = os.path.join(paths.sub("references"), slug or "reference")
    folder, n = base, 2
    while unique and os.path.exists(folder):
        folder, n = f"{base}-{n}", n + 1
    return folder
