"""Build a FAT32 reference image whose every byte is accounted for.

What goes on it, and why each is there:

- allocated files, in nested folders, with long file names -- what any
  file system reader must return;
- an allocated file in two pieces (fragmented) -- returned by a reader
  that follows the FAT chain, and not by one that carves;
- deleted files, contiguous -- recoverable from their directory entries,
  as FAT leaves the first cluster and the size behind;
- a deleted file in two pieces -- its chain is gone, so no reader can
  return it whole; it is in the set to show what a tool says about it,
  and the default criteria do not require it;
- files written into free space with no directory entry at all -- found
  only by carving;
- non-media files, one of them sitting between the pieces of the
  fragmented file, so a carver that reads straight through gets the
  wrong bytes rather than zeros.

The volume is FAT32 by the specification's own rule (at least 65,525
clusters), so The Sleuth Kit reads it as FAT32 rather than refusing it --
FME found that its own small fixtures were silently testing its fallback
reader instead of TSK. By default it sits in an MBR partition at sector
2048, as a USB stick formatted by Windows does, so a tool must find the
partition before it finds the files.
"""

from __future__ import annotations

import datetime as _dt
import struct
from dataclasses import dataclass, field

from ftv import media_samples
from ftv.hashing import hash_bytes

SECTOR = 512
MIN_FAT32_CLUSTERS = 65525
EOC = 0x0FFFFFFF
PARTITION_START = 2048            # sectors, as Windows aligns it

# path, format, state, size, notes. Every one gets bytes no other file has.
STANDARD_LAYOUT = [
    ("/DCIM/100CAMERA/IMG_0001.JPG", "jpeg", "allocated", "normal", ""),
    ("/DCIM/100CAMERA/IMG_0002.JPG", "jpeg", "allocated", "large", ""),
    ("/DCIM/100CAMERA/IMG_0003.JPG", "jpeg", "allocated", "large", "fragmented"),
    ("/DCIM/100CAMERA/VID_0004.MOV", "mov", "allocated", "normal", ""),
    ("/DCIM/100CAMERA/VID_0005.AVI", "avi", "allocated", "large", "fragmented"),
    ("/DCIM/100CAMERA/IMG_0006.JPG", "jpeg", "deleted", "normal", ""),
    ("/DCIM/100CAMERA/VID_0007.MOV", "mov", "deleted", "normal", ""),
    ("/DCIM/100CAMERA/IMG_0008.JPG", "jpeg", "deleted-fragmented", "large", "fragmented"),
    ("/Pictures/Screenshot 2024-06-15 at 10.30.00.png", "png", "allocated", "normal", "long name"),
    ("/Pictures/scan.bmp", "bmp", "allocated", "normal", "long name (lowercase)"),
    ("/Pictures/animation.gif", "gif", "allocated", "normal", "long name"),
    ("/Pictures/sticker.webp", "webp", "allocated", "normal", "long name"),
    ("/Pictures/holiday photo.jpg", "jpeg", "deleted", "normal", "long name"),
    ("/Pictures/diagram.png", "png", "deleted", "normal", "long name"),
    ("/Pictures/clip.avi", "avi", "deleted", "normal", "long name"),
    (None, "jpeg", "unallocated", "normal", "no directory entry"),
    (None, "jpeg", "unallocated", "large", "no directory entry"),
    (None, "png", "unallocated", "normal", "no directory entry"),
    (None, "gif", "unallocated", "normal", "no directory entry"),
    (None, "avi", "unallocated", "normal", "no directory entry"),
    (None, "mov", "unallocated", "normal", "no directory entry"),
]

DECOYS = [
    ("/readme.txt", b"FTV reference volume. Not media; not expected.\r\n" * 40),
    ("/DCIM/100CAMERA/.index.dat", bytes(range(256)) * 24),
]

# The criteria a new reference set starts with: percent of each group that
# must come back byte for byte. A lab changes these to its own policy; an
# empty value means the group is reported and not required.
DEFAULT_ACCEPTANCE = {"allocated": 100, "deleted": 100,
                      "deleted-fragmented": None, "unallocated": 100}

STAMP = _dt.datetime(2024, 6, 15, 10, 30, 0)


def _fat_date(t: _dt.datetime) -> int:
    return ((t.year - 1980) << 9) | (t.month << 5) | t.day


def _fat_time(t: _dt.datetime) -> int:
    return (t.hour << 11) | (t.minute << 5) | (t.second // 2)


def mbr(kind: int, sectors: int) -> bytes:
    """A partition table with one partition of this type."""
    b = bytearray(SECTOR)
    struct.pack_into("<I", b, 440, 0x46545621)      # disk signature
    b[446:462] = struct.pack("<B3sB3sII", 0x00, b"\xFE\xFF\xFF", kind,
                             b"\xFE\xFF\xFF", PARTITION_START, sectors)
    b[510:512] = b"\x55\xAA"
    return bytes(b)


def _lfn_checksum(short11: bytes) -> int:
    s = 0
    for b in short11:
        s = ((((s & 1) << 7) | (s >> 1)) + b) & 0xFF
    return s


_SHORT_OK = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789$%'-_@~`!(){}^#&")


def _plain_short(name: str) -> bytes | None:
    """The 8.3 name if `name` is one already, uppercase, needing no LFN."""
    base, _, ext = name.rpartition(".") if "." in name else (name, "", "")
    if not base:
        base, ext = name, ""
    if name != name.upper() or not (1 <= len(base) <= 8) or len(ext) > 3:
        return None
    raw = (base + ext).encode("ascii", "replace")
    if any(c not in _SHORT_OK for c in raw):
        return None
    return base.encode().ljust(8) + ext.encode().ljust(3)


def _basis_short(name: str, taken: set[bytes]) -> bytes:
    base, _, ext = name.rpartition(".") if "." in name else (name, "", "")
    clean = bytes(c for c in base.upper().encode("ascii", "replace") if c in _SHORT_OK)
    ext_b = bytes(c for c in ext.upper().encode("ascii", "replace") if c in _SHORT_OK)[:3]
    clean = clean or b"FILE"
    for n in range(1, 1000):
        tail = b"~" + str(n).encode()
        short = (clean[:8 - len(tail)] + tail).ljust(8) + ext_b.ljust(3)
        if short not in taken:
            return short
    raise ValueError("too many similar names")


def _lfn_entries(name: str, short11: bytes) -> list[bytearray]:
    units = name.encode("utf-16-le")
    chars = [units[i:i + 2] for i in range(0, len(units), 2)]
    if len(chars) % 13:
        chars.append(b"\0\0")
    while len(chars) % 13:
        chars.append(b"\xff\xff")
    check = _lfn_checksum(short11)
    pieces = [chars[i:i + 13] for i in range(0, len(chars), 13)]
    entries = []
    for i, piece in enumerate(pieces, 1):
        e = bytearray(32)
        e[0] = i | (0x40 if i == len(pieces) else 0)
        e[1:11] = b"".join(piece[0:5])
        e[11] = 0x0F
        e[13] = check
        e[14:26] = b"".join(piece[5:11])
        e[28:32] = b"".join(piece[11:13])
        entries.append(e)
    return list(reversed(entries))


def _short_entry(short11: bytes, attr: int, cluster: int, size: int) -> bytearray:
    e = bytearray(32)
    e[0:11] = short11
    e[11] = attr
    d, t = _fat_date(STAMP), _fat_time(STAMP)
    struct.pack_into("<BHHHHHHHI", e, 13, 0, t, d, d, cluster >> 16, t, d,
                     cluster & 0xFFFF, size)
    return e


@dataclass
class _Dir:
    path: str
    clusters: list[int]
    parent: "_Dir | None"
    entries: list[bytearray] = field(default_factory=list)
    shorts: set[bytes] = field(default_factory=set)


class Fat32Image:
    def __init__(self, size_mb: int = 64, label: str = "FTV REF",
                 partitioned: bool = True):
        self.partitioned = partitioned
        self.base = PARTITION_START * SECTOR if partitioned else 0
        self.spc = 1                                   # 512-byte clusters
        self.cluster_size = SECTOR * self.spc
        self.reserved = 32
        self.nfats = 2
        self.total = size_mb * 1024 * 1024 // SECTOR  # the volume's sectors
        fatsz = 1
        while True:
            clusters = (self.total - self.reserved - self.nfats * fatsz) // self.spc
            need = ((clusters + 2) * 4 + SECTOR - 1) // SECTOR
            if need <= fatsz:
                break
            fatsz = need
        if clusters < MIN_FAT32_CLUSTERS:
            raise ValueError(f"{size_mb} MiB gives {clusters} clusters; FAT32 "
                             f"needs {MIN_FAT32_CLUSTERS}. Use 40 MiB or more.")
        self.fatsz = fatsz
        self.clusters = clusters
        self.fat = [0] * (clusters + 2)
        self.fat[0], self.fat[1] = 0x0FFFFFF8, EOC
        self.data_start = (self.reserved + self.nfats * fatsz) * SECTOR
        self.vol = bytearray(self.total * SECTOR)
        self.next = 2
        self.dir_clusters: dict[str, int] = {}         # folders needing more than 8
        self.label = label.upper()[:11].ljust(11).encode("ascii")
        self.root = self._new_dir("/", None)

    # -- clusters ---------------------------------------------------------
    def offset(self, cluster: int) -> int:
        """Where a cluster is, counted from the start of the volume."""
        return self.data_start + (cluster - 2) * self.cluster_size

    def take(self, count: int) -> list[int]:
        start = self.next
        if start + count > self.clusters + 2:
            raise ValueError("the reference volume is full; make it larger")
        self.next += count
        return list(range(start, start + count))

    def chain(self, clusters: list[int]) -> None:
        for a, b in zip(clusters, clusters[1:]):
            self.fat[a] = b
        self.fat[clusters[-1]] = EOC

    def put(self, clusters: list[int], data: bytes) -> None:
        for i, c in enumerate(clusters):
            piece = data[i * self.cluster_size:(i + 1) * self.cluster_size]
            o = self.offset(c)
            self.vol[o:o + len(piece)] = piece

    def need(self, size: int) -> int:
        return max(1, -(-size // self.cluster_size))

    # -- directories --------------------------------------------------------
    def _new_dir(self, path: str, parent: _Dir | None) -> _Dir:
        d = _Dir(path, self.take(self.dir_clusters.get(path, 8)), parent)
        self.chain(d.clusters)
        if parent is None:
            vol = bytearray(32)
            vol[0:11] = self.label
            vol[11] = 0x08
            d.entries.append(vol)
        else:
            d.entries.append(_short_entry(b".          ", 0x10, d.clusters[0], 0))
            up = 0 if parent.parent is None else parent.clusters[0]
            d.entries.append(_short_entry(b"..         ", 0x10, up, 0))
        return d

    def _add_entry(self, d: _Dir, name: str, attr: int, cluster: int,
                   size: int) -> list[int]:
        short = _plain_short(name)
        lfn = []
        if short is None or short in d.shorts:
            short = _basis_short(name, d.shorts)
            lfn = _lfn_entries(name, short)
        d.shorts.add(short)
        first = len(d.entries)
        d.entries.extend(lfn)
        d.entries.append(_short_entry(short, attr, cluster, size))
        if len(d.entries) * 32 > len(d.clusters) * self.cluster_size:
            raise ValueError(f"too many entries in {d.path}")
        return list(range(first, len(d.entries)))

    def folder(self, path: str) -> _Dir:
        d = self.root
        built = ""
        for part in [p for p in path.split("/") if p]:
            built += "/" + part
            found = getattr(d, "_children", {}).get(part)
            if found is None:
                child = self._new_dir(built, d)
                self._add_entry(d, part, 0x10, child.clusters[0], 0)
                d.__dict__.setdefault("_children", {})[part] = child
                found = child
            d = found
        return d

    def add_file(self, path: str, data: bytes, pieces: list[list[int]]) -> tuple[_Dir, list[int]]:
        folder, _, name = path.rpartition("/")
        d = self.folder(folder or "/")
        flat = [c for piece in pieces for c in piece]
        self.chain(flat)
        self.put(flat, data)
        return d, self._add_entry(d, name, 0x20, flat[0], len(data))

    def delete(self, d: _Dir, entry_ids: list[int], clusters: list[int]) -> None:
        # What Windows does: the first byte of every entry becomes 0xE5 and
        # the chain is released. The first cluster and size stay in the entry.
        for i in entry_ids:
            d.entries[i][0] = 0xE5
        for c in clusters:
            self.fat[c] = 0

    # -- writing ------------------------------------------------------------
    def _flush_dirs(self, d: _Dir) -> None:
        self.put(d.clusters, b"".join(bytes(e) for e in d.entries))
        for child in getattr(d, "_children", {}).values():
            self._flush_dirs(child)

    def _boot(self) -> bytes:
        b = bytearray(SECTOR)
        b[0:3] = b"\xEB\x58\x90"
        b[3:11] = b"MSWIN4.1"
        struct.pack_into("<HBHBHHBHHHII", b, 11, SECTOR, self.spc, self.reserved,
                         self.nfats, 0, 0, 0xF8, 0, 63, 255, self.base // SECTOR,
                         self.total)
        struct.pack_into("<IHHIHH", b, 36, self.fatsz, 0, 0, self.root.clusters[0], 1, 6)
        b[64] = 0x80
        b[66] = 0x29
        struct.pack_into("<I", b, 67, 0x20240615)
        b[71:82] = self.label
        b[82:90] = b"FAT32   "
        b[510:512] = b"\x55\xAA"
        return bytes(b)

    def _fsinfo(self) -> bytes:
        b = bytearray(SECTOR)
        free = sum(1 for v in self.fat[2:] if v == 0)
        struct.pack_into("<I", b, 0, 0x41615252)
        struct.pack_into("<III", b, 484, 0x61417272, free, self.next)
        struct.pack_into("<I", b, 508, 0xAA550000)
        return bytes(b)

    def image(self) -> bytes:
        self._flush_dirs(self.root)
        boot, info = self._boot(), self._fsinfo()
        for at in (0, 6):
            self.vol[at * SECTOR:(at + 1) * SECTOR] = boot
            self.vol[(at + 1) * SECTOR:(at + 2) * SECTOR] = info
        table = struct.pack(f"<{len(self.fat)}I", *self.fat)
        for n in range(self.nfats):
            at = (self.reserved + n * self.fatsz) * SECTOR
            self.vol[at:at + len(table)] = table
        if not self.partitioned:
            return bytes(self.vol)
        return mbr(0x0C, self.total) + b"\0" * (self.base - SECTOR) + bytes(self.vol)


def _dir_clusters(files: list[str]) -> dict[str, int]:
    """Clusters each folder needs: a file or folder takes one entry and one
    more for every 13 characters of its name."""
    names = set()
    for path in files:
        while path and path != "/":
            names.add(path)
            path = path.rpartition("/")[0]
    entries: dict[str, int] = {}
    for path in names:
        folder, _, name = path.rpartition("/")
        entries[folder or "/"] = entries.get(folder or "/", 2) + 2 + len(name.encode("utf-16-le")) // 26
    return {folder: max(8, -(-n * 32 // SECTOR)) for folder, n in entries.items()}


def build(out_path: str, size_mb: int = 64, layout=None, partitioned: bool = True,
          first_number: int = 1, media=(), volume=Fat32Image) -> tuple[list[dict], list[dict]]:
    """Write the image to `out_path`. Returns (expected, contents), where
    contents are (sha256, bytes) for every expected file, so the reference
    can keep a copy to judge partial recoveries against. `media` is
    (path on the image, format, file to read): each is put on it whole and
    deleted. `volume` is the file system's builder."""
    layout = list(layout or STANDARD_LAYOUT) + [
        (path, fmt, "deleted", source, "") for path, fmt, source in media]
    sources = {path for path, *_ in media}
    fs = volume(size_mb, partitioned=partitioned)
    fs.dir_clusters = _dir_clusters([path for path, *_ in media])
    for folder in sorted({p.rpartition("/")[0] for p, *_ in layout if p}):
        fs.folder(folder or "/")

    expected, contents, seen = [], [], set()
    pending_delete = []
    unallocated = []
    n = first_number
    decoys = list(DECOYS)
    for path, fmt, state, size, notes in layout:
        if path in sources:
            with open(size, "rb") as fh:
                data = fh.read()
        else:
            data = media_samples.make(fmt, n, size)
            n += 1
        digest = hash_bytes(data)
        if digest["sha256"] in seen:
            raise AssertionError("two reference files share bytes")
        seen.add(digest["sha256"])
        if path is None:
            unallocated.append((fmt, state, notes, data, digest))
            continue
        count = fs.need(len(data))
        if "fragmented" in notes:
            # The second piece starts after a decoy's clusters, so reading
            # straight on from the first piece gives the decoy's bytes.
            first = fs.take(count // 2)
            dpath, ddata = decoys.pop(0) if decoys else ("/filler.bin", b"\x5A" * 4096)
            fs.add_file(dpath, ddata, [fs.take(fs.need(len(ddata)))])
            pieces = [first, fs.take(count - len(first))]
        else:
            pieces = [fs.take(count)]
        d, ids = fs.add_file(path, data, pieces)
        flat = [c for p in pieces for c in p]
        if state.startswith("deleted"):
            pending_delete.append((d, ids, flat))
        expected.append(_entry(path, fmt, state, notes, digest, fs, flat, pieces))
        contents.append((digest["sha256"], data))

    for dpath, ddata in decoys:
        fs.add_file(dpath, ddata, [fs.take(fs.need(len(ddata)))])

    for d, ids, flat in pending_delete:
        fs.delete(d, ids, flat)

    # Free space, then each carve-only file at a cluster boundary with free
    # (zeroed) clusters between them.
    fs.take(64)
    for i, (fmt, state, notes, data, digest) in enumerate(unallocated, 1):
        clusters = fs.take(fs.need(len(data)))
        fs.put(clusters, data)                 # written, never chained
        fs.take(16)
        expected.append(_entry(f"(unallocated #{i})", fmt, state, notes, digest,
                               fs, clusters, [clusters]))
        contents.append((digest["sha256"], data))

    with open(out_path, "wb") as fh:
        fh.write(fs.image())
    return expected, contents


def _entry(path, fmt, state, notes, digest, fs, flat, pieces) -> dict:
    return {
        "path": path,
        "name": path.rpartition("/")[2] if path.startswith("/") else "",
        "format": fmt,
        "kind": media_samples.SNIFF_KIND[fmt],
        "state": state,
        "notes": notes,
        "size": digest["size"],
        "md5": digest["md5"],
        "sha1": digest["sha1"],
        "sha256": digest["sha256"],
        "offset": fs.base + fs.offset(flat[0]),
        "fragments": len(pieces),
    }
