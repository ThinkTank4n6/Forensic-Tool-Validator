"""Build an NTFS volume whose every byte is accounted for.

NTFS keeps more of a deleted file than FAT does. Deleting one clears the
"in use" flag of its MFT record, takes its name out of its folder's index
and frees its clusters; the record itself, with the file's name, its
folder, its size and the list of every run of clusters, stays until the
record is used again. So a deleted file in two pieces can be returned
whole here, where on FAT32 it cannot, and a set built on NTFS requires it.

What is written is NTFS 3.1 as the format's published descriptions give
it: 4 KB clusters, 1 KB MFT records, the sixteen system files, B+ tree
folder indexes. The journal is written empty, as a freshly formatted
volume's is. `NtfsImage` has the methods of `fatbuilder.Fat32Image`, so
the same layout goes on either.
"""

from __future__ import annotations

import datetime as _dt
import struct
from dataclasses import dataclass, field

from ftv.fatbuilder import PARTITION_START, SECTOR, STAMP, mbr

CLUSTER = 4096
RECORD = 1024
BLOCK = 4096                      # an index block
ROOT = 5
FIRST_USER = 24
LOGFILE = 2 * 1024 * 1024
FILETIME = int((STAMP - _dt.datetime(1601, 1, 1)).total_seconds()) * 10_000_000
IN_USE, IS_DIR, VIEW_INDEX = 1, 2, 8
HIDDEN_SYSTEM, ARCHIVE, DIRECTORY, VIEW = 0x06, 0x20, 0x10000000, 0x20000000
SECURITY_ID = 0x100
I30 = "$I30"

# name, type, collation, flags, smallest, largest
_ATTRDEF = [
    ("$STANDARD_INFORMATION", 0x10, 0, 0x40, 48, 72), ("$ATTRIBUTE_LIST", 0x20, 0, 0x80, 0, -1),
    ("$FILE_NAME", 0x30, 1, 0x42, 68, 578), ("$OBJECT_ID", 0x40, 0, 0x40, 0, 256),
    ("$SECURITY_DESCRIPTOR", 0x50, 0, 0x80, 0, -1), ("$VOLUME_NAME", 0x60, 0, 0x40, 2, 256),
    ("$VOLUME_INFORMATION", 0x70, 0, 0x40, 12, 12), ("$DATA", 0x80, 0, 0, 0, -1),
    ("$INDEX_ROOT", 0x90, 0, 0x40, 0, -1), ("$INDEX_ALLOCATION", 0xA0, 0, 0x80, 0, -1),
    ("$BITMAP", 0xB0, 0, 0x80, 0, -1), ("$REPARSE_POINT", 0xC0, 0, 0x80, 0, 16384),
    ("$EA_INFORMATION", 0xD0, 0, 0x40, 8, 8), ("$EA", 0xE0, 0, 0, 0, 65536),
    ("$LOGGED_UTILITY_STREAM", 0x100, 0, 0x80, 0, 65536),
]


def _upcase_table() -> list[int]:
    out = []
    for c in range(0x10000):
        up = chr(c).upper()
        out.append(ord(up) if len(up) == 1 and ord(up) < 0x10000 else c)
    return out


UPCASE = _upcase_table()


def _pad8(b: bytes) -> bytes:
    return b + b"\0" * (-len(b) % 8)


def _ref(record: int, seq: int) -> int:
    return record | seq << 48


def _units(name: str) -> tuple:
    raw = name.encode("utf-16-le")
    return struct.unpack(f"<{len(raw) // 2}H", raw)


def _protect(block: bytearray, at: int) -> bytes:
    """The update sequence: the last two bytes of every sector are moved to
    the header and replaced by a number, so a half-written block shows."""
    struct.pack_into("<H", block, at, 1)
    for i in range(len(block) // SECTOR):
        end = (i + 1) * SECTOR - 2
        block[at + 2 + i * 2:at + 4 + i * 2] = block[end:end + 2]
        struct.pack_into("<H", block, end, 1)
    return bytes(block)


def _runlist(runs: list[tuple[int | None, int]]) -> bytes:
    """Mapping pairs from (first cluster or None for sparse, length)."""
    out, before = b"", 0
    for start, n in runs:
        size = n.to_bytes(n.bit_length() // 8 + 1, "little")
        step = b""
        if start is not None:
            delta, before = start - before, start
            step = delta.to_bytes((delta if delta >= 0 else ~delta).bit_length() // 8 + 1,
                                  "little", signed=True)
        out += bytes([len(step) << 4 | len(size)]) + size + step
    return out + b"\0"


def _runs(clusters: list[int]) -> list[tuple[int, int]]:
    out: list = []
    for c in clusters:
        if out and sum(out[-1]) == c:
            out[-1][1] += 1
        else:
            out.append([c, 1])
    return [tuple(r) for r in out]


def _index_header(entries: bytes, allocated: int, start: int, branch: bool) -> bytes:
    return struct.pack("<IIIB3x", start, start + len(entries), allocated, branch)


def _index_entry(ref: int, key: bytes, child: int | None = None, last: bool = False) -> bytes:
    body = _pad8(struct.pack("<QHHHH", ref, 0, len(key), (child is not None) | last << 1, 0) + key)
    if child is not None:
        body += struct.pack("<Q", child)
    return body[:8] + struct.pack("<H", len(body)) + body[10:]


@dataclass
class _Dir:
    record: int
    seq: int
    name: str
    parent: "_Dir | None"
    flags: int = DIRECTORY
    children: dict = field(default_factory=dict)          # name -> _Dir
    files: dict = field(default_factory=dict)             # name -> its $FILE_NAME, with its record


class NtfsImage:
    cluster_size = CLUSTER

    def __init__(self, size_mb: int = 64, label: str = "FTV REF", partitioned: bool = True):
        if size_mb < 16:
            raise ValueError("an NTFS reference volume needs 16 MiB or more")
        self.partitioned = partitioned
        self.base = PARTITION_START * SECTOR if partitioned else 0
        self.sectors = size_mb * 1024 * 1024 // SECTOR     # the last holds the boot sector's copy
        self.clusters = (self.sectors - 1) * SECTOR // CLUSTER
        self.label = label
        self.vol = bytearray(self.sectors * SECTOR)
        self.used = bytearray(self.clusters)               # one byte a cluster, until it is written
        self.next = 0
        self.records: dict[int, bytes] = {}
        self.boot = self._own(2)
        self.mft = self._own(64)                           # 256 records; grown at the end if need be
        self.mft_bitmap = self._own(1)
        self.mirror = self._own(1)
        self.log = self._own(LOGFILE // CLUSTER)
        self.next_record = FIRST_USER
        self.root = _Dir(ROOT, ROOT, ".", None, DIRECTORY | HIDDEN_SYSTEM)

    # -- clusters: the same three as Fat32Image ------------------------------
    def offset(self, cluster: int) -> int:
        return cluster * CLUSTER

    def take(self, count: int) -> list[int]:
        if self.next + count > self.clusters:
            raise ValueError("the reference volume is full; make it larger")
        self.next += count
        return list(range(self.next - count, self.next))

    def need(self, size: int) -> int:
        return max(1, -(-size // CLUSTER))

    def put(self, clusters: list[int], data: bytes) -> None:
        for start, n in _runs(clusters):
            piece, data = data[:n * CLUSTER], data[n * CLUSTER:]
            self.vol[start * CLUSTER:start * CLUSTER + len(piece)] = piece

    def _own(self, count: int) -> list[int]:
        got = self.take(count)
        for c in got:
            self.used[c] = 1
        return got

    def _write(self, data: bytes) -> list[int]:
        got = self._own(self.need(len(data)))
        self.put(got, data)
        return got

    # -- attributes and records ---------------------------------------------
    @staticmethod
    def _resident(kind: int, body: bytes, name: str = "", indexed: bool = False) -> tuple:
        raw = name.encode("utf-16-le")
        at = len(_pad8(b"\0" * 24 + raw))
        head = struct.pack("<BBHHHIHBB", 0, len(name), 24, 0, 0, len(body), at, indexed, 0)
        return kind, _units(name), _pad8((b"\0" * 8 + head + raw).ljust(at, b"\0") + body)

    @staticmethod
    def _nonresident(kind: int, runs: list, size: int, name: str = "", initialized=None) -> tuple:
        raw = name.encode("utf-16-le")
        at = len(_pad8(b"\0" * 64 + raw))
        total = sum(n for _, n in runs)
        head = struct.pack("<BBHHHQQHHIQQQ", 1, len(name), 64, 0, 0, 0, total - 1, at, 0, 0,
                           total * CLUSTER, size, size if initialized is None else initialized)
        return kind, _units(name), _pad8((b"\0" * 8 + head + raw).ljust(at, b"\0") + _runlist(runs))

    @staticmethod
    def _standard(flags: int) -> tuple:
        return NtfsImage._resident(0x10, struct.pack(
            "<4QIIIIIIQQ", *[FILETIME] * 4, flags & 0xFFFF, 0, 0, 0, 0, SECURITY_ID, 0, 0))

    @staticmethod
    def _name(parent: _Dir | None, name: str, size: int, allocated: int, flags: int) -> bytes:
        up = ROOT if parent is None else parent.record
        up_seq = ROOT if parent is None else parent.seq
        base, _, ext = name.partition(".")
        plain = name == "." or (name.isascii() and name == name.upper() and " " not in name
                                and 1 <= len(base) <= 8 and len(ext) <= 3 and "." not in ext)
        units = name.encode("utf-16-le")
        return struct.pack("<Q4QQQIIBB", _ref(up, up_seq), *[FILETIME] * 4, allocated, size, flags, 0,
                           len(units) // 2, 3 if plain else 1) + units

    def _record(self, number: int, seq: int, flags: int, attributes: list, links: int = 1) -> None:
        out = bytearray(RECORD)
        at = 0x38
        for i, (kind, _, body) in enumerate(sorted(attributes, key=lambda a: a[:2])):
            body = bytearray(body)
            struct.pack_into("<II", body, 0, kind, len(body))
            struct.pack_into("<H", body, 14, i)
            if at + len(body) + 8 > RECORD:
                raise ValueError("an MFT record would overflow; use shorter names")
            out[at:at + len(body)] = body
            at += len(body)
        struct.pack_into("<I", out, at, 0xFFFFFFFF)
        struct.pack_into("<4sHHQHHHHIIQHHI", out, 0, b"FILE", 0x30, RECORD // SECTOR + 1, 0, seq, links,
                         0x38, flags, at + 8, RECORD, 0, len(attributes), 0, number)
        self.records[number] = bytes(out)

    # -- files and folders --------------------------------------------------
    def folder(self, path: str) -> _Dir:
        d = self.root
        for part in [p for p in path.split("/") if p]:
            if part not in d.children:
                d.children[part] = _Dir(self._number(), 1, part, d)
            d = d.children[part]
        return d

    def _number(self) -> int:
        self.next_record += 1
        return self.next_record - 1

    def _file(self, d: _Dir, number: int, seq: int, name: str, flags: int, attributes: list,
              size: int = 0, allocated: int = 0, record_flags: int = IN_USE) -> None:
        fn = self._name(d, name, size, allocated, flags)
        d.files[name] = (_ref(number, seq), fn)
        self._record(number, seq, record_flags,
                     [self._standard(flags), self._resident(0x30, fn, indexed=True), *attributes])

    def add_file(self, path: str, data: bytes, pieces: list[list[int]]) -> tuple[_Dir, int]:
        folder, _, name = path.rpartition("/")
        d = self.folder(folder)
        flat = [c for piece in pieces for c in piece]
        for c in flat:
            self.used[c] = 1
        self.put(flat, data)
        number = self._number()
        self._file(d, number, 1, name, ARCHIVE, [self._nonresident(0x80, _runs(flat), len(data))],
                   len(data), len(flat) * CLUSTER)
        return d, number

    def delete(self, d: _Dir, number: int, clusters: list[int]) -> None:
        # The record loses its "in use" flag and its sequence number goes up
        # by one; its name leaves the folder's index; its clusters are freed.
        # Nothing else of it changes.
        out = bytearray(self.records[number])
        struct.pack_into("<H", out, 16, struct.unpack_from("<H", out, 16)[0] + 1)
        struct.pack_into("<H", out, 22, 0)
        self.records[number] = bytes(out)
        for name, (ref, _) in list(d.files.items()):
            if ref & 0xFFFFFFFFFFFF == number:
                del d.files[name]
        for c in clusters:
            self.used[c] = 0

    # -- folder indexes -----------------------------------------------------
    def _index(self, d: _Dir) -> list:
        """A folder's index: in its record if it is small, else a B+ tree of
        4 KB blocks whose top is in the record."""
        names = dict(d.files)
        for child in d.children.values():
            names[child.name] = (_ref(child.record, child.seq),
                                 self._name(d, child.name, 0, 0, child.flags))
        level = [(ref, key, None) for _, (ref, key) in
                 sorted(names.items(), key=lambda kv: [UPCASE[u] for u in _units(kv[0])])]
        blocks: list[bytes] = []
        tail = None                                        # the block after the last entry
        # What the record has left beside its other attributes and, at most,
        # the two that say where the blocks are.
        room = RECORD - 56 - 96 - 48 - 80 - 40 - 8 - len(
            self._resident(0x30, self._name(None, d.name, 0, 0, 0))[2])

        def size(entries):
            return sum(len(_index_entry(r, k, c)) for r, k, c in entries) + 24

        while size(level) > room:
            above, here = [], []
            for entry in level:
                if size(here + [entry]) > BLOCK - 0x40:
                    # The last entry that fits goes up, and points at this block.
                    *here, top = here
                    above.append((top[0], top[1], self._block(blocks, here, top[2])))
                    here = []
                here.append(entry)
            level, tail = above, self._block(blocks, here, tail)
        body = b"".join(_index_entry(*e) for e in level) + _index_entry(0, b"", tail, last=True)
        root = struct.pack("<IIIB3x", 0x30, 1, BLOCK, BLOCK // CLUSTER) \
            + _index_header(body, 16 + len(body), 16, tail is not None) + body
        out = [self._resident(0x90, root, I30)]
        if blocks:
            where = self._write(b"".join(blocks))
            bits = bytearray(-(-len(blocks) // 64) * 8)
            for i in range(len(blocks)):
                bits[i // 8] |= 1 << i % 8
            out += [self._nonresident(0xA0, _runs(where), len(blocks) * BLOCK, I30),
                    self._resident(0xB0, bytes(bits), I30)]
        return out

    @staticmethod
    def _block(blocks: list, entries: list, tail: int | None) -> int:
        body = b"".join(_index_entry(*e) for e in entries) + _index_entry(0, b"", tail, last=True)
        out = bytearray(BLOCK)
        struct.pack_into("<4sHHQQ", out, 0, b"INDX", 0x28, BLOCK // SECTOR + 1, 0, len(blocks))
        out[0x18:0x28] = _index_header(body, BLOCK - 0x18, 0x28, tail is not None)
        out[0x40:0x40 + len(body)] = body
        blocks.append(_protect(out, 0x28))
        return len(blocks) - 1

    def _folders(self, d: _Dir) -> None:
        for child in d.children.values():
            self._folders(child)
        if d is self.root:
            return
        self._record(d.record, d.seq, IN_USE | IS_DIR, [
            self._standard(d.flags), self._resident(0x30, self._name(d.parent, d.name, 0, 0, d.flags),
                                                    indexed=True), *self._index(d)])

    # -- the system files ---------------------------------------------------
    def _secure(self) -> list:
        """$Secure, with the one security descriptor every file here has:
        owned by Administrators, full control to Everyone."""
        admins = struct.pack("<BB6s2I", 1, 2, b"\0\0\0\0\0\5", 32, 544)
        everyone = struct.pack("<BB6sI", 1, 1, b"\0\0\0\0\0\1", 0)
        ace = struct.pack("<BBHI", 0, 3, 8 + len(everyone), 0x1F01FF) + everyone
        acl = struct.pack("<BBHHH", 2, 0, 8 + len(ace), 1, 0) + ace
        sd = struct.pack("<BBHIIII", 1, 0, 0x8004, 20 + len(acl), 20 + len(acl) + len(admins), 0, 20) \
            + acl + admins * 2
        digest = 0
        for (word,) in struct.iter_unpack("<I", sd):
            digest = (word + (digest << 3 | digest >> 29)) & 0xFFFFFFFF
        head = struct.pack("<IIQI", digest, SECURITY_ID, 0, 20 + len(sd))
        sds = (head + sd).ljust(0x40000, b"\0") + head + sd             # and its copy

        def view(name, collation, key, data):
            entry = struct.pack("<HHIHHHH", 16 + len(key), len(data), 0, 0, len(key), 0, 0) + key + data
            entry = _pad8(entry)
            entry = entry[:8] + struct.pack("<H", len(entry)) + entry[10:]
            body = entry + _index_entry(0, b"", None, last=True)
            return self._resident(0x90, struct.pack("<IIIB3x", 0, collation, BLOCK, BLOCK // CLUSTER)
                                  + _index_header(body, 16 + len(body), 16, False) + body, name)
        return [self._nonresident(0x80, _runs(self._write(sds)), len(sds), "$SDS"),
                view("$SDH", 0x12, struct.pack("<II", digest, SECURITY_ID), head + b"I\0I\0"),
                view("$SII", 0x10, struct.pack("<I", SECURITY_ID), head)]

    def _system(self) -> None:
        def add(number, name, attributes, clusters=(), size=0, flags=HIDDEN_SYSTEM, record_flags=IN_USE):
            self._file(self.root, number, number or 1, name, flags, attributes, size,
                       len(clusters) * CLUSTER, record_flags)

        def data(clusters, size):
            return [self._nonresident(0x80, _runs(clusters), size)]

        empty = self._resident(0x80, b"")
        self.put(self.log, b"\xff" * LOGFILE)
        table = b"".join(n.encode("utf-16-le").ljust(128, b"\0") + struct.pack("<IIIIqq", t, 0, c, f, lo, hi)
                         for n, t, c, f, lo, hi in _ATTRDEF).ljust(2560, b"\0")
        up = struct.pack("<65536H", *UPCASE)
        at_table, at_up = self._write(table), self._write(up)
        bitmap_size = -(-self.clusters // 64) * 8
        at_bitmap = self._own(self.need(bitmap_size))
        label = self.label.encode("utf-16-le")
        add(1, "$MFTMirr", data(self.mirror, CLUSTER), self.mirror, CLUSTER)
        add(2, "$LogFile", data(self.log, LOGFILE), self.log, LOGFILE)
        add(3, "$Volume", [self._resident(0x60, label), self._resident(0x70, b"\0" * 8 + b"\3\1\0\0"), empty])
        add(4, "$AttrDef", data(at_table, len(table)), at_table, len(table))
        add(6, "$Bitmap", data(at_bitmap, bitmap_size), at_bitmap, bitmap_size)
        add(7, "$Boot", data(self.boot, 2 * CLUSTER), self.boot, 2 * CLUSTER)
        add(8, "$BadClus", [empty, self._nonresident(
            0x80, [(None, self.clusters)], self.clusters * CLUSTER, "$Bad", initialized=0)])
        add(9, "$Secure", self._secure(), flags=HIDDEN_SYSTEM | VIEW, record_flags=IN_USE | VIEW_INDEX)
        add(10, "$UpCase", data(at_up, len(up)), at_up, len(up))
        extend = _Dir(11, 11, "$Extend", self.root, DIRECTORY | HIDDEN_SYSTEM)
        add(11, "$Extend", self._index(extend), flags=extend.flags, record_flags=IN_USE | IS_DIR)
        for number in range(12, 16):                       # kept by NTFS for itself, and empty
            self._record(number, number, IN_USE, [self._standard(HIDDEN_SYSTEM), empty], links=0)

        records = -(-max(self.next_record, 64) // 4) * 4   # whole clusters
        if records > CLUSTER * 8:
            raise ValueError("too many files for one built image")
        more = self.need(records * RECORD) - len(self.mft)
        if more > 0:
            self.mft += self._own(more)
        records = len(self.mft) * CLUSTER // RECORD
        bits = bytearray(-(-records // 64) * 8)
        add(0, "$MFT", data(self.mft, records * RECORD) + [
            self._nonresident(0xB0, _runs(self.mft_bitmap), len(bits))], self.mft, records * RECORD)
        here = (_ref(ROOT, ROOT), self._name(None, ".", 0, 0, self.root.flags))
        self.root.files["."] = here
        self._record(ROOT, ROOT, IN_USE | IS_DIR, [
            self._standard(self.root.flags), self._resident(0x30, here[1], indexed=True),
            *self._index(self.root)])

        for number in range(records):
            if number not in self.records:
                self._record(number, 1 if number >= 16 else number, 0, [], links=0)
            if struct.unpack_from("<H", self.records[number], 22)[0] & IN_USE:
                bits[number // 8] |= 1 << number % 8
        raw = [_protect(bytearray(self.records[n]), 0x30) for n in range(records)]
        self.put(self.mft, b"".join(raw))
        self.put(self.mirror, b"".join(raw[:4]))
        self.put(self.mft_bitmap, bytes(bits))
        # Last: every cluster the volume uses is now known.
        free = bytearray(bitmap_size)
        for c in range(bitmap_size * 8):
            if c >= self.clusters or self.used[c]:
                free[c // 8] |= 1 << c % 8
        self.put(at_bitmap, bytes(free))

    def _boot_sector(self) -> bytes:
        b = bytearray(SECTOR)
        b[0:11] = b"\xEB\x52\x90NTFS    "
        struct.pack_into("<HB7xBHHHIIIQQQb3xb3xQI", b, 11, SECTOR, CLUSTER // SECTOR, 0xF8, 0, 63, 255,
                         self.base // SECTOR, 0, 0x00800080, self.sectors - 1, self.mft[0], self.mirror[0],
                         -10, BLOCK // CLUSTER, 0x4654562120240615, 0)
        b[510:512] = b"\x55\xAA"
        return bytes(b)

    def image(self) -> bytes:
        self._folders(self.root)
        self._system()
        boot = self._boot_sector()
        self.vol[:SECTOR] = self.vol[-SECTOR:] = boot
        if not self.partitioned:
            return bytes(self.vol)
        return mbr(0x07, self.sectors) + b"\0" * (self.base - SECTOR) + bytes(self.vol)
