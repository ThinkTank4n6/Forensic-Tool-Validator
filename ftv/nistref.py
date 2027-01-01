"""NIST's layouts, turned into reference sets and proved against the images.

NIST says where each file is in prose and tables: a PDF for the deleted
file recovery (DFR) images, a web page for the basic carving images, a
text file per image for the carving-report images. They hold slips (a
fragment of D1.pdf labeled D2.pdf, a sector number that belongs to the
next row), so a layout is never taken at its word here. It says what to
look for; the image's own bytes decide.

- **Carving images.** Each fragment's bytes are found in one of NIST's
  original files. What is expected is the original file, byte for byte.
  The 2023 graphic files document gives lengths and not sectors, so a
  fragment's place is the sum of what comes before it.
- **DFR images.** NIST publishes no originals, but wrote a label into every
  sector: the file's name, its folder and the sector's number in the file.
  A deleted file is expected only if every one of its sectors is still in
  the image under its own label; its bytes are then those sectors, in
  order, cut to the size NIST's document gives.

What could not be proved is left out of the expected files and listed in
the set with the reason, and every place a layout and its image disagree
is listed too. Neither is dropped quietly.
"""

from __future__ import annotations

import fnmatch
import functools
import os
import re
import shutil

from ftv import fatbuilder, media_samples, nist, reference
from ftv.hashing import hash_file, sha256_file

SECTOR = 512
HOW = "NIST layout"
DFR_PDF = "files/layout/setup-july-10-2012.pdf"

KINDS = {"pcx": "image", "tif": "image", "3gp": "video", "ogv": "video", "m4v": "video",
         "mp3": "audio", "wav": "audio", "au": "audio", "wma": "audio",
         "pdf": "document", "doc": "document", "docx": "document", "xls": "document",
         "xlsx": "document", "ppt": "document", "pptx": "document", "txt": "text",
         "7z": "archive", "bz2": "archive", "gz": "archive", "tar": "archive",
         "wim": "archive", "rar": "archive", "zip": "archive"}


class LayoutError(nist.NistError):
    pass


# -- what every set made here shares ------------------------------------------

def _entry(path: str, state: str, extents: list, content: str, notes: str = "") -> dict:
    """An expected file, from a file holding exactly its bytes."""
    name = path.rsplit("/", 1)[-1]
    with open(content, "rb") as fh:
        fmt = media_samples.sniff(fh.read(64))
    ext = re.sub(r"\d+$", "", os.path.splitext(name)[1].lower().lstrip(".")) or "unknown"
    if name.lower().endswith((".7z", ".mp3", ".mp4", ".bz2")):
        ext = name.lower().rsplit(".", 1)[1]
    return {"path": path, "name": name, "format": fmt or ext,
            "kind": media_samples.SNIFF_KIND.get(fmt) or KINDS.get(ext, "other"),
            "state": state, "notes": notes, **hash_file(content),
            "offset": extents[0][0], "fragments": len(extents), "extents": extents}


def _runs(pieces) -> list:
    """[[first byte, length]] for (byte, length) pieces in file order, with
    pieces that follow on from each other joined."""
    out: list = []
    for at, n in pieces:
        if out and sum(out[-1]) == at:
            out[-1][1] += n
        else:
            out.append([at, n])
    return out


# -- the DFR document -----------------------------------------------------------

@functools.lru_cache(maxsize=2)
def _pdf_text(path: str) -> str:
    import pypdf
    return "\n".join(page.extract_text() for page in pypdf.PdfReader(path).pages)


_CASE = re.compile(r"^\s*\d+\s+Test Image ([a-z]+)-(\d\d)(-\w+)?\s*$")
_PART = re.compile(r"^/dev/\S+\s+(\d+)\s+(\d+)\s+\d+\+?\s+[0-9a-f]+\s+(.+?)\s*$")
_DELETED = re.compile(r"^\s*(\S.*?)\s+(\d+)\s+\((\d+)\s*\+\s*(\d+)\)")
_INTACT = re.compile(r"^\s*File: (\S.*?) (\d+) (\d+)\s*$")
_STEP = re.compile(r"^(?:ACTION \((delete)\):|\d+\s+(create|delete)\s)\s*(.+)$")
_COUNT = re.compile(r"^\s*(\d+) files? deleted\s*$")
_RANGES = re.compile(r"^(\S+)\s+((?:\d+ - \d+[,\s]*)+)$")


def parse_dfr(text: str) -> dict:
    """{image name: what NIST's document says of it}. `deleted` holds
    (name, size, whole sectors, bytes in the tail); `created` and `removed`
    are the names in the steps NIST took to make the image; `no_entry` is the
    files the file system has no record of left, which only carving finds."""
    cases: dict = {}
    case, in_list, in_lost = None, False, False
    for line in text.splitlines():
        m = _CASE.match(line)
        if m:
            fs, number, more = m.groups()
            case = cases[f"dfr-{number}{more or ''}-{fs}"] = {
                "partitions": [], "deleted": [], "count": None, "intact": {}, "sectors": {},
                "created": set(), "removed": set(), "no_entry": [], "renamed": number == "04"}
            in_list = in_lost = False
        elif case is None:
            continue
        elif line.startswith("Deleted files without metadata"):
            in_lost = True
        elif in_lost and line.strip() == "Layout History":
            in_lost = False
        elif in_lost and not line.startswith(("Last save", "Deleted files")):
            case["no_entry"] += line.split()
        elif m := _PART.match(line):
            case["partitions"].append((int(m[1]), int(m[2]), m[3]))
        elif m := _STEP.match(line):
            case["created" if m[2] == "create" else "removed"].update(m[3].split())
        elif m := _COUNT.match(line):
            case["count"] = int(m[1])
        elif m := _INTACT.match(line):
            case["intact"].setdefault(m[1], []).append((int(m[2]), int(m[3])))
        elif m := _DELETED.match(line):
            case["deleted"].append((m[1], int(m[2]), int(m[3]), int(m[4])))
        elif line.strip() == "Sector List":
            in_list = True
        elif in_list and (m := _RANGES.match(line.strip())):
            case["sectors"].setdefault(m[1], []).append(
                {s for a, b in re.findall(r"(\d+) - (\d+)", m[2])
                 for s in range(int(a), int(b) + 1)})
    return cases


_LABEL = re.compile(rb"\nDFR\n(?:File ([^\n\0]+?) path ([^\n\0]*)"
                    rb"|Block (\d+) Segment \d+ file ([^\n\0]+?) path ([^\n\0]*)"
                    rb"|Tail ([^\n\0]+))\n\0")


def read_labels(image: str, partitions: list, job) -> tuple[dict, dict]:
    """({(partition, name, folder): {sector of the file: [sectors]}},
        {(partition, name): [tail sectors]}), from NIST's label in each sector.

    A whole sector also ends with its file's name; one that does not was
    partly written over, and is not counted."""
    files: dict = {}
    tails: dict = {}
    size, pos = os.path.getsize(image), 0

    def part(sector):
        for i, (a, b, _) in enumerate(partitions):
            if a <= sector <= b:
                return i
        return None

    with open(image, "rb") as fh:
        while block := fh.read(8192 * SECTOR):
            if job.cancelled():
                raise InterruptedError("cancelled")
            for m in _LABEL.finditer(block):
                if m.start() % SECTOR:
                    continue
                sector = (pos + m.start()) // SECTOR
                if m[6] is not None:
                    tails.setdefault((part(sector), m[6].decode("latin-1")), []).append(sector)
                    continue
                name = m[1] or m[4]
                if not block[m.start():m.start() + SECTOR].endswith(b"\n" + name + b"\n\0"):
                    continue
                folder = (m[2] if m[1] else m[5]).decode("latin-1")
                key = (part(sector), name.decode("latin-1"), "" if folder == "root" else folder)
                files.setdefault(key, {}).setdefault(int(m[3] or 0), []).append(sector)
            pos += len(block)
            job.update(f"Reading NIST's labels in {os.path.basename(image)}", 0.1 + 0.6 * pos / size)
    return files, tails


def _sector(fh, n: int) -> bytes:
    fh.seek(n * SECTOR)
    return fh.read(SECTOR)


def dfr_expected(case: dict, image: str, store: str, job) -> tuple[list, list, list]:
    """(expected, left out, notes) for one DFR image."""
    expected, left, notes = [], [], []
    parts = case["partitions"]
    files, tails = read_labels(image, parts, job)
    if case["count"] is not None and case["count"] != len(case["deleted"]):
        notes.append(f"NIST's document says {case['count']} files were deleted and lists "
                     f"{len(case['deleted'])}; only those listed are judged.")
    no_entry = case["no_entry"]
    if case["renamed"]:
        # NIST's script found no entry for any DFR-04 file, as it looked for
        # the Latin names. The entries are there, as 北京.txt and the like.
        no_entry = []
        notes.append("NIST's document and the labels give these files' names in Latin letters. On "
                     "the image the names are in other scripts (BeiJing.txt is 北京.txt).")
    by_name: dict = {}
    # A row with a folder names one file however often it is listed: osx-04
    # gives each of its twelve four times.
    rows_ = [r for i, r in enumerate(case["deleted"]) if "/" not in r[0] or r not in case["deleted"][:i]]
    for name, size, whole, tail in rows_:
        by_name.setdefault(name.rsplit("/", 1)[-1], []).append((size, whole, tail))

    def leave(name, why):
        left.append({"path": name, "why": why})

    with open(image, "rb") as fh:
        for name, rows in by_name.items():
            found = [k for k in files if k[1] == name]
            if name in case["created"] and name not in case["removed"]:
                # fat-07-two lists ElNath.TXT, which its steps only create. It
                # is a live file, and would have been recorded as deleted.
                for _ in rows:
                    leave(name, "NIST's document lists it as deleted, but the steps it gives for "
                                "making the image never delete it")
                continue
            if len(found) > len(rows):
                for _ in rows:
                    leave(name, "more than one file of this name is on the image, and NIST's "
                                "document does not say which was deleted")
                continue
            if len(set(rows)) > 1 and len(rows) > 1:
                for _ in rows:
                    leave(name, "NIST's document lists this name with different sizes, and does "
                                "not say which is where")
                continue
            for _ in range(len(rows) - len(found)):
                leave(name, "none of its sectors is on the image under its own label: overwritten, "
                            "or not stored as plain sectors (compressed, or inside the MFT)")
            entry_lost = no_entry.count(name)
            if 0 < entry_lost < len(rows):
                for _ in found:
                    leave(name, "NIST's document says one of the files of this name has no file "
                                "system record left, and not which")
                continue
            size, whole, tail = rows[0]
            for key in sorted(found, key=str):
                have = files[key]
                where = "/" + (key[2] + "/" if key[2] else "") + name
                if len(parts) > 1 and key[0] is not None:
                    where = f"partition {key[0] + 1} ({parts[key[0]][2]}): {where}"
                order = [have.get(i) for i in range(whole)]
                if tail:
                    order.append(tails.get((key[0], name)))
                lost = sum(1 for s in order if not s)
                said = case["intact"].get(name) or []
                if len(rows) == 1 and len(said) == 1 and (said[0][0] == said[0][1]) != (not lost):
                    notes.append(f"{where}: NIST's document says {said[0][1]} of {said[0][0]} sectors "
                                 f"are intact; the image holds {len(order) - lost} of {len(order)}.")
                if lost:
                    leave(where, f"{lost} of its {len(order)} sectors are overwritten")
                    continue
                if any(i >= whole for i in have) or size != whole * SECTOR + tail:
                    leave(where, "the image holds more of it than the size NIST's document gives")
                    continue
                if any(len(s) > 1 and len({_sector(fh, n) for n in s}) > 1 for s in order):
                    leave(where, "a sector of it is on the image twice, with different bytes")
                    continue
                listed = case["sectors"].get(name) or []
                if len(rows) == 1 and len(listed) == 1 and len(listed[0]) == whole \
                        and not listed[0] <= {n for s in order for n in s}:
                    notes.append(f"{where}: NIST's sector list and the labels on the image give "
                                 f"different sectors. The labels were followed.")
                runs = _runs((s[0] * SECTOR, SECTOR) for s in order)
                runs[-1][1] -= sum(n for _, n in runs) - size          # the tail's padding
                tmp = os.path.join(store, "part")
                with open(tmp, "wb") as out:
                    for start, n in runs:
                        fh.seek(start)
                        while n:
                            out.write(block := fh.read(min(n, 1 << 22)))
                            n -= len(block)
                e = _entry(where, ("unallocated" if entry_lost else "deleted")
                           + ("" if len(runs) == 1 else "-fragmented"), runs, tmp,
                           "NIST's document says the file system has no record of it left" if entry_lost else "")
                os.replace(tmp, os.path.join(store, e["sha256"]))
                expected.append(e)
    return expected, left, notes


# -- the carving layouts ----------------------------------------------------------

def _number(text: str) -> int | None:
    text = text.replace(",", "").strip()
    return int(text) if text.isdigit() else None


def parse_layout_page(raw: bytes) -> dict:
    """{image name, lowercased: [(file, bytes, first sector)]} from NIST's
    ImageLayouts.htm. Filler rows are left out."""
    out: dict = {}
    rows = None
    for cells in nist.parse_page(raw).rows:
        if len(cells) == 1 and (m := re.match(r"(\S+)\.dd\b", cells[0])):
            rows = out.setdefault(m[1].lower(), [])
        elif rows is not None and len(cells) == 4 and cells[0] not in ("", "File", "Fill"):
            size, first = _number(cells[1]), _number(cells[2])
            if size is None or first is None:
                raise LayoutError(f"NIST's layout page has a row this program cannot read: {cells}")
            rows.append((re.sub(r"\s*\([\d,]+\)$", "", cells[0]), size, first))
    # NIST's page says L0_Document.dd for the image named L0_Documents.dd.
    return {re.sub(r"_document$", "_documents", k): v for k, v in out.items()}


def parse_profile(text: str) -> list:
    """The same rows from a carving-report layout (`*-ip.txt`), whose table
    is LBA;Length;End;Content;First;Last, all in sectors."""
    out = []
    for line in text.splitlines():
        c = line.split(";")
        if len(c) == 6 and c[0].isdigit() and c[4].strip().isdigit():
            out.append((c[3].strip(), int(c[1]) * SECTOR, int(c[0])))
    return out


_GRAPHIC = re.compile(r"^Layout for (Contiguous|Non-Aligned|Fragmented)\b.* of ([A-Z]+) Files")
_CHUNK = re.compile(r"^\d+ (?:\d+ )?(\S+\.\w+) ([\d,]+) \d+ ([\d,]+) [\d.]+ (\d+)\s*$")


def parse_graphic(text: str) -> dict:
    """The same rows by image from the 2023 graphic files document, which
    gives each fragment's length and the fill after it, but not its sector.
    Every image opens with 8 sectors of fill the document does not mention.
    Checked on January 1, 2027: every row of all 18 is then where it says."""
    out: dict = {}
    rows, at = None, 0
    for line in text.splitlines():
        if m := _GRAPHIC.match(line):
            how = {"Contiguous": "contig", "Non-Aligned": "non", "Fragmented": "frag"}[m[1]]
            rows, at = out.setdefault(f"image-{how}-{m[2].lower()}", []), 8
        elif rows is not None and (m := _CHUNK.match(line)):
            if rows and rows[-1][0] != m[1] and rows[-1][1] % SECTOR == 0:
                at += 1       # a file that ends on a sector boundary was padded with a whole sector
            rows.append((m[1], _number(m[2]), at))
            at += _number(m[3]) + int(m[4])
    return out


def _find(originals: dict, piece: bytes, named: str) -> tuple | None:
    """(original, offset) holding these bytes, the named file tried first."""
    for path in sorted(originals, key=lambda p: os.path.basename(p).lower() != named.lower()):
        # Found by its first bytes, then compared: a search for the whole of a
        # large piece is many times slower.
        whole, head = originals[path], piece[:4096]
        at = whole.find(head)
        while at >= 0 and (at % SECTOR or whole[at:at + len(piece)] != piece):
            at = whole.find(head, at - at % SECTOR + SECTOR)      # the next aligned place
        if at >= 0:
            return path, at
    return None


def _place(fh, originals: dict, name: str, size: int, first: int) -> tuple | None:
    """(original, offset in it, bytes, byte on the image) of what the image
    holds at a sector.

    The row's whole length is tried, then, as a length can be the slip, the
    longest stretch from there that is one original's bytes. Last, the whole
    original anywhere in the sector: graphic-shifted has every file 1 to 511
    bytes into the sector its layout gives."""
    start = first * SECTOR
    fh.seek(start)
    data = fh.read(size + SECTOR)
    shifted, data = data, data[:size]
    for end in dict.fromkeys((size, size - size % SECTOR)):
        if end and len(data) >= end and (hit := _find(originals, data[:end], name)):
            path, at = hit
            return path, at, min(size, len(originals[path]) - at), start
    # The last sector of a file is padded, so the file's own end decides it.
    hit = _find(originals, data[:SECTOR], name) if len(data) >= SECTOR else None
    if not hit:
        for path, whole in originals.items():
            if os.path.basename(path).lower() == name.lower():
                at = shifted.find(whole)
                if at >= 0:
                    return path, 0, len(whole), start + at
        return None
    path, at = hit
    whole = originals[path]
    n = SECTOR
    while n < len(data) and data[n:n + SECTOR] == whole[at + n:at + n + SECTOR]:
        n += SECTOR
    rest = len(whole) - at
    if n < rest < n + SECTOR and data[n:rest] == whole[at + n:]:
        n = rest
    return path, at, min(n, rest), start


def carving_expected(rows: list, image: str, originals: dict, store: str,
                     job) -> tuple[list, list, list]:
    """(expected, left out, notes) for one carving image. `originals` is
    {path: bytes} of NIST's original files."""
    notes, copies = [], []              # a copy: [original, {offset: (byte, bytes)}]
    after = None
    with open(image, "rb") as fh:
        for i, (name, size, first) in enumerate(rows):
            job.update(f"Finding NIST's fragments in {os.path.basename(image)}",
                       0.1 + 0.7 * i / len(rows))
            if job.cancelled():
                raise InterruptedError("cancelled")
            tries = [first] + ([after] if after not in (None, first) else [])
            got = [p for s in tries if (p := _place(fh, originals, name, size, s))]
            row = f"{name}, {size:,} bytes at sector {first:,}"
            if not got:
                notes.append(f"NIST's layout row ({row}) matches none of the original files there; "
                             f"it was not used.")
                after = first + -(-size // SECTOR)
                continue
            # Of two readings, the one that holds more of what the row says.
            path, at, n, where = max(got, key=lambda p: p[2])
            sector = where // SECTOR
            base = os.path.basename(path)
            if base.lower() != name.lower() or sector != first or -(-n // SECTOR) != -(-size // SECTOR):
                notes.append(f"NIST's layout row ({row}) is not what the image holds: {base}, from byte "
                             f"{at:,}, {n:,} bytes at sector {sector:,}. The image was followed.")
            after = sector + -(-n // SECTOR)
            # The same original can be on an image twice, split differently. A
            # fragment that overlaps what is already placed starts a new copy.
            for c in copies:
                if c[0] == path and all(at >= o + m or at + n <= o for o, (_, m) in c[1].items()):
                    c[1][at] = (where, n)
                    break
            else:
                copies.append([path, {at: (where, n)}])

    best: dict = {}
    for path, frags in copies:
        runs = _runs(piece for _, piece in sorted(frags.items()))
        missing = len(originals[path]) - sum(n for _, n in frags.values())
        state = ("unallocated-incomplete" if missing else
                 "unallocated" if len(runs) == 1 else "unallocated-fragmented")
        note = f"{missing:,} of its bytes are not on the image" if missing else ""
        rank = ("unallocated", "unallocated-fragmented", "unallocated-incomplete").index(state)
        best.setdefault(path, []).append((rank, state, runs, note))
    expected = []
    for path, found in best.items():
        # One expected file per original, judged as its easiest copy: one
        # recovery cannot say which copy it came from.
        _, state, runs, note = min(found, key=lambda x: x[:1])
        if len(found) > 1:
            note = "; ".join(x for x in (note, f"on the image {len(found)} times") if x)
        e = _entry("/" + os.path.basename(path), state, runs, path, note)
        shutil.copyfile(path, os.path.join(store, e["sha256"]))
        expected.append(e)
    return expected, [], notes


# -- from a fetched data set to reference sets --------------------------------------

def _members(folder: str, man: dict) -> dict:
    """{path in the data set: its entry} for every file here that is usable."""
    out = {}
    for f in man["files"]:
        if f.get("sha256") and f["status"] not in nist.BAD:
            out["files/" + f["name"]] = f
            for m in f.get("unpacked") or []:
                out[m["path"]] = m
    return {k: v for k, v in out.items() if os.path.isfile(os.path.join(folder, *k.split("/")))}


def _mac(rel: str) -> bool:
    """macOS's own files in a zip: ._image.dd is not an image."""
    return os.path.basename(rel).startswith(".")


def _load(folder: str, members: dict, paths_: list) -> dict:
    """Original files' bytes, each checked against the data set's manifest."""
    out = {}
    for rel in paths_:
        path = os.path.join(folder, *rel.split("/"))
        if sha256_file(path) != members[rel]["sha256"]:
            raise LayoutError(f"{rel} has changed since it was fetched")
        with open(path, "rb") as fh:
            out[path] = fh.read()
    return out


def _layouts(dataset: str, folder: str, man: dict, members: dict):
    """(layout of an image by its name, the file each came from, originals)."""
    real = lambda rel: os.path.join(folder, *rel.split("/"))
    if dataset == "dfr":
        if DFR_PDF not in members:
            raise LayoutError("NIST's layout document is not here: fetch setup-july-10-2012.pdf too")
        if sha256_file(real(DFR_PDF)) != members[DFR_PDF]["sha256"]:
            raise LayoutError(f"{DFR_PDF} has changed since it was fetched")
        cases = parse_dfr(_pdf_text(real(DFR_PDF)))
        if not cases:
            raise LayoutError("no test image was found in NIST's layout document")
        return cases, {k: DFR_PDF for k in cases}, []
    if dataset == "carving-basic":
        page = next((p for p in man["pages"] if p["role"] == "layout"), None)
        if page is None:
            raise LayoutError("NIST's layout page is not here; fetch the data set again")
        if sha256_file(real(page["saved_as"])) != page["sha256"]:
            raise LayoutError(f"{page['saved_as']} has changed since it was fetched")
        with open(real(page["saved_as"]), "rb") as fh:
            rows = parse_layout_page(fh.read())
        return rows, {k: page["saved_as"] for k in rows}, \
            [r for r in members if r.startswith("files/originals/")]
    if dataset == "carving-graphic":
        rel = next((r for r in members if r.endswith(".pdf") and not _mac(r)), None)
        if rel is None:
            raise LayoutError("NIST's layout document is not in the zip")
        if sha256_file(real(rel)) != members[rel]["sha256"]:
            raise LayoutError(f"{rel} has changed since it was unpacked")
        rows = parse_graphic(_pdf_text(real(rel)))
        return rows, {k: rel for k in rows}, [r for r in members if "/source/" in r and not _mac(r)]
    rows, source = {}, {}
    for rel in members:
        if rel.endswith("-ip.txt") and not os.path.basename(rel).startswith("._"):
            key = os.path.basename(rel)[:-7].lower()
            with open(real(rel), encoding="utf-8", errors="replace") as fh:
                rows[key], source[key] = parse_profile(fh.read()), rel
    return rows, source, [r for r in members if "-src/" in r and not r.endswith(".txt")
                          and not os.path.basename(r).startswith(".")]


def build(dataset: str, only=None, data: str = "", dest: str = "", creator: str = "",
          job=None, catalog=nist.CATALOG) -> dict:
    """A reference set for each fetched, unpacked image that matches `only`."""
    job = job or nist._Quiet()
    folder = nist.dataset_dir(dataset, data, catalog)
    man = nist.load_manifest(folder)
    if not man:
        raise LayoutError(f"{folder} holds no dataset.json; fetch the data set first")
    members = _members(folder, man)
    patterns = [p.lower().removesuffix(".bz2") for p in (only or []) if p.strip()]
    images = [r for r in sorted(members) if r.startswith("unpacked/") and r.endswith(".dd") and not _mac(r)
              and (not patterns or any(fnmatch.fnmatch(os.path.basename(r).lower(), p)
                                       or fnmatch.fnmatch(os.path.basename(r)[:-3].lower(), p)
                                       for p in patterns))]
    if not images:
        raise LayoutError("no unpacked image here matches; fetch it first (`ftv nist fetch "
                          f"{dataset} --only ...`)")
    job.update("Reading NIST's layout")
    layouts, source, original_paths = _layouts(dataset, folder, man, members)
    originals = _load(folder, members, original_paths)
    made, skipped = [], []
    for rel in images:
        stem = os.path.basename(rel)[:-3]
        layout = layouts.get(stem.lower())
        if not layout:
            skipped.append({"image": stem, "why": "NIST's layout does not describe it"})
            continue
        name = f"NIST {stem}"
        out = os.path.join(dest, stem) if dest else reference.default_folder(name, unique=False)
        if os.path.exists(out):
            skipped.append({"image": stem, "why": f"{out} is already there"})
            continue
        try:
            made.append(_build_one(dataset, folder, rel, name, out, layout, source[stem.lower()],
                                   members, originals, creator, job))
        except BaseException as exc:
            shutil.rmtree(out, ignore_errors=True)     # made here, and not finished
            if not isinstance(exc, LayoutError):
                raise
            skipped.append({"image": stem, "why": str(exc)})
    return {"made": made, "skipped": skipped}


def _build_one(dataset, folder, rel, name, out, layout, layout_rel, members, originals,
               creator, job) -> dict:
    image = os.path.join(folder, *rel.split("/"))
    job.update(f"Hashing {os.path.basename(image)}", 0.0)
    hashes = hash_file(image, cancelled=job.cancelled)
    if hashes["sha256"] != members[rel]["sha256"]:
        raise LayoutError("the image has changed since it was unpacked")
    ref = reference._new(out, name, HOW, creator)
    store = os.path.join(ref["_folder"], "content")
    os.makedirs(store)
    if dataset == "dfr":
        expected, left, notes = dfr_expected(layout, image, store, job)
        filesystem = ", ".join(dict.fromkeys(p[2] for p in layout["partitions"])) \
            or {"xfat": "exFAT", "osx": "HFS+"}.get(name.rsplit("-", 1)[-1], "")
        about = ("Deleted files NIST's layout document lists, each proved by the labels NIST "
                 "wrote in its sectors. Files still live on the image are not in the set: NIST's "
                 "document does not give their sizes.")
    else:
        expected, left, notes = carving_expected(layout, image, originals, store, job)
        filesystem = "none (carving only)"
        about = ("NIST's original files, each fragment found on the image by its bytes. There is "
                 "no file system; everything is for carving.")
    unique = {}
    for e in expected:
        if e["sha256"] in unique:
            left.append({"path": e["path"], "why": f"the same bytes as {unique[e['sha256']]}"})
        else:
            unique[e["sha256"]] = e["path"]
    kept = {}
    for e in expected:
        kept.setdefault(e["sha256"], e)
    criteria = {s: fatbuilder.DEFAULT_ACCEPTANCE.get(s) for s in reference.STATES
                if any(e["state"] == s for e in kept.values())}
    if dataset == "dfr" and name.endswith("-ext") and "deleted" in criteria:
        # Requiring these would fail every tool that reads the file system.
        criteria["deleted"] = None
        about += (" ext3 and ext4 clear a file's list of blocks when it is deleted, so no criterion "
                  "is set for deleted files here.")
    if not kept:
        why = left[0]["why"] if left else "NIST's layout lists no deleted file on it" \
            if dataset == "dfr" else "none of its layout's rows matches the original files"
        raise LayoutError(f"no file on it can be expected back whole ({why})")
    layout_path = os.path.join(folder, *layout_rel.split("/"))
    ref.update(
        filesystem=filesystem, description=about,
        source={"path": image, "kind": "raw", **hashes, "hashed": reference.now()},
        expected=list(kept.values()), left_out=left, layout_notes=notes,
        layout={"data_set": dataset, "file": layout_rel, "sha256": sha256_file(layout_path)},
        acceptance=criteria)
    reference.save(ref)
    return {"image": os.path.basename(image)[:-3], "left_out": len(left), "notes": notes,
            **reference.summary(ref)}
