"""What came back, against what was put there.

An expected file is **recovered** only when a file the tool wrote has the
same SHA-256. Anything less is reported for what it is and never counted
as recovered:

- **truncated** -- the tool wrote the start of the file and stopped early;
- **with extra bytes** -- every byte of the file, followed by bytes that
  are not part of it (a carve that ran on past the end);
- **altered** -- the right kind of file, starting the same way, whose
  bytes then differ (a fragmented file carved straight through);
- **missed** -- nothing the tool wrote starts like it.

The partial kinds need the original bytes, which a reference set keeps in
its `content` folder. Without them a file that did not match is a miss.

A match proves the bytes were recovered, not where from. If two expected
files had the same bytes, one recovery would answer for both, which is
why reference sets refuse duplicates.
"""

from __future__ import annotations

import fnmatch
import os

from ftv.hashing import hash_file, walk_files

HEAD = 32               # bytes compared to find a partial candidate
CAP_ADDITIONAL = 500     # additional files listed in a record by name


def collect(out_dir: str, progress=None, cancelled=None) -> list[dict]:
    """Hash every file a tool wrote. Its own manifest is not consulted."""
    found = []
    for path in walk_files(out_dir):
        if cancelled and cancelled():
            raise InterruptedError("cancelled")
        h = hash_file(path)
        with open(path, "rb") as fh:
            head = fh.read(HEAD)
        found.append({"rel": os.path.relpath(path, out_dir).replace(os.sep, "/"),
                      "path": path, "head": head.hex(), **h})
        if progress:
            progress(len(found))
    return found


def _ignored(rel: str, patterns: list[str]) -> bool:
    low = rel.lower()
    for p in patterns:
        p = p.strip().lower().replace("\\", "/")
        if not p:
            continue
        if fnmatch.fnmatch(low, p) or fnmatch.fnmatch(os.path.basename(low), p):
            return True
        if p.endswith("/") and (low.startswith(p) or f"/{p}" in f"/{low}"):
            return True
    return False


def _common_prefix(a_path: str, b_path: str) -> int:
    """How many leading bytes two files share."""
    n = 0
    with open(a_path, "rb") as a, open(b_path, "rb") as b:
        while True:
            x, y = a.read(65536), b.read(65536)
            if not x or not y:
                return n
            m = _prefix_len(x, y)
            n += m
            if m < len(x) or m < len(y):
                return n


def _prefix_len(x: bytes, y: bytes) -> int:
    m = min(len(x), len(y))
    for i in range(m):
        if x[i] != y[i]:
            return i
    return m


def compare(ref: dict, found: list[dict], ignore: list[str] | None = None,
            content_of=None) -> dict:
    """Judge every expected file. `content_of(sha256)` gives the path of the
    original's bytes, or None where the set kept none."""
    ignore = ignore or []
    by_sha: dict[str, list[dict]] = {}
    for f in found:
        by_sha.setdefault(f["sha256"], []).append(f)
    by_head: dict[str, list[dict]] = {}
    for f in found:
        by_head.setdefault(f["head"][:HEAD * 2], []).append(f)

    # A file that is some expected file exactly is never a partial of another.
    exact = {e["sha256"] for e in ref.get("expected", [])}
    used: set[str] = set()
    files = []
    for e in ref.get("expected", []):
        row = {k: e.get(k) for k in ("path", "name", "format", "kind", "state",
                                     "notes", "size", "md5", "sha1", "sha256",
                                     "offset", "fragments")}
        hits = by_sha.get(e["sha256"], [])
        if hits:
            row.update(result="recovered", found_as=[h["rel"] for h in hits])
            used.update(h["rel"] for h in hits)
        else:
            row.update(result="missed", found_as=[])
        files.append(row)

    # Partials. Files of one format and size often begin with the same bytes
    # (a PNG's signature and header are identical for every 640 x 480
    # picture), so a match counts only past the longest start this file
    # shares with any other expected file -- otherwise one PNG's header
    # would be called a partial recovery of another. And candidates are
    # given out best match first, across every file, not first come.
    originals = {}
    if content_of:
        for row in files:
            p = content_of(row["sha256"])
            if p:
                with open(p, "rb") as fh:
                    originals[row["sha256"]] = (p, fh.read(HEAD).hex())
    pairs = []
    for row in files:
        if row["result"] != "missed" or row["sha256"] not in originals:
            continue
        path, head = originals[row["sha256"]]
        floor = HEAD
        for other, (opath, ohead) in originals.items():
            if other != row["sha256"] and ohead == head:
                floor = max(floor, _common_prefix(path, opath) + 1)
        for cand in by_head.get(head, []):
            if cand["rel"] in used or cand["sha256"] in exact:
                continue
            same = _common_prefix(path, cand["path"])
            if same >= floor:
                pairs.append((same, row["path"], row, cand))
    pairs.sort(key=lambda x: (-x[0], x[1]))
    taken_rows: set[int] = set()
    for same, _, row, cand in pairs:
        if id(row) in taken_rows or cand["rel"] in used:
            continue
        if same >= row["size"] and cand["size"] > row["size"]:
            kind = "with extra bytes"
        elif same == cand["size"] and cand["size"] < row["size"]:
            kind = "truncated"
        else:
            kind = "altered"
        row.update(result=kind, found_as=[cand["rel"]],
                   partial={"found_size": cand["size"], "matching_bytes": same,
                            "percent": round(100 * min(same, row["size"]) / row["size"], 1)})
        used.add(cand["rel"])
        taken_rows.add(id(row))

    additional = [f for f in found if f["rel"] not in used
                  and not _ignored(f["rel"], ignore)]
    ignored = sum(1 for f in found if f["rel"] not in used and _ignored(f["rel"], ignore))

    groups = {}
    for row in files:
        for key in (row["state"], "kind:" + (row["kind"] or "other")):
            g = groups.setdefault(key, {"expected": 0, "recovered": 0, "partial": 0, "missed": 0})
            g["expected"] += 1
            if row["result"] == "recovered":
                g["recovered"] += 1
            elif row["result"] == "missed":
                g["missed"] += 1
            else:
                g["partial"] += 1
    for g in groups.values():
        g["percent"] = round(100 * g["recovered"] / g["expected"], 1) if g["expected"] else None

    acceptance = []
    for state, need in (ref.get("acceptance") or {}).items():
        g = groups.get(state)
        if g is None:
            continue
        if need is None or need == "":
            acceptance.append({"group": state, "required": None,
                               "achieved": g["percent"], "met": None})
        else:
            acceptance.append({"group": state, "required": float(need),
                               "achieved": g["percent"],
                               "met": g["percent"] is not None and g["percent"] >= float(need)})
    judged = [a for a in acceptance if a["met"] is not None]
    if not judged:
        outcome = "no criteria set"
    elif all(a["met"] for a in judged):
        outcome = "criteria met"
    else:
        outcome = "criteria not met"

    totals = {"expected": len(files),
              "recovered": sum(r["result"] == "recovered" for r in files),
              "partial": sum(r["result"] not in ("recovered", "missed") for r in files),
              "missed": sum(r["result"] == "missed" for r in files),
              "found_files": len(found), "additional": len(additional),
              "ignored": ignored}
    # An additional file that starts as an expected file does, past the
    # bytes that file shares with the others, is named as resembling it:
    # usually a carve of a fragmented file, read straight on into whatever
    # followed its first piece.
    def resembles(f) -> str:
        best, name = 0, ""
        for row in files:
            o = originals.get(row["sha256"])
            if not o or o[1] != f["head"][:HEAD * 2]:
                continue
            floor = HEAD
            for other, (opath, ohead) in originals.items():
                if other != row["sha256"] and ohead == o[1]:
                    floor = max(floor, _common_prefix(o[0], opath) + 1)
            same = _common_prefix(o[0], f["path"])
            if same >= floor and same > best:
                best, name = same, row["path"]
        return name

    return {
        "files": files,
        "groups": groups,
        "acceptance": acceptance,
        "outcome": outcome,
        "totals": totals,
        "additional": [{"rel": f["rel"], "size": f["size"], "sha256": f["sha256"],
                        "resembles": resembles(f)}
                       for f in additional[:CAP_ADDITIONAL]],
        "additional_listed": min(len(additional), CAP_ADDITIONAL),
        "partials_judged": content_of is not None,
    }
