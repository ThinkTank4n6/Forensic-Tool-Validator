"""The reference image is what its record says it is.

Everything this program reports rests on this: if the builder put a file
somewhere other than where the record says, every validation against it
is wrong. So the image is read here by a FAT32 reader written for this
test from the specification -- sharing no code with the builder -- and
every expected file is checked against the bytes on the image.
"""

import hashlib
import os
import shutil
import struct

from _util import check, done, workdir

from ftv import media_samples, reference

tmp = workdir("ftv-fat")
print("test_fatbuilder: the image matches its record")

ref = reference.build_fat32(f"{tmp}/ref")
with open(reference.source_path(ref), "rb") as fh:
    disk = fh.read()

# -- an independent reader ---------------------------------------------------
check("MBR signature", disk[510:512] == b"\x55\xaa")
ptype, start, count = disk[446 + 4], *struct.unpack("<II", disk[446 + 8:446 + 16])
check("one FAT32 LBA partition at sector 2048", ptype == 0x0C and start == 2048, f"{ptype:#x} {start}")
vol = disk[start * 512:]
bps, spc, rsvd, nfats = struct.unpack("<HBHB", vol[11:17])
fatsz, root = struct.unpack("<I", vol[36:40])[0], struct.unpack("<I", vol[44:48])[0]
total = struct.unpack("<I", vol[32:36])[0]
check("boot sector says FAT32", vol[82:90] == b"FAT32   " and vol[510:512] == b"\x55\xaa")
check("hidden sectors equals the partition start", struct.unpack("<I", vol[28:32])[0] == 2048)
check("the backup boot sector is a copy", vol[6 * 512:7 * 512] == vol[:512])
clusters = (total - rsvd - nfats * fatsz) // spc
check("FAT32 by the specification's rule (65,525 clusters or more)", clusters >= 65525, str(clusters))
fat_bytes = vol[rsvd * bps:(rsvd + fatsz) * bps]
check("the two FATs agree", fat_bytes == vol[(rsvd + fatsz) * bps:(rsvd + 2 * fatsz) * bps])
fat = struct.unpack(f"<{len(fat_bytes) // 4}I", fat_bytes)
data0 = (rsvd + nfats * fatsz) * bps
csize = bps * spc


def cl(c):
    return vol[data0 + (c - 2) * csize:data0 + (c - 1) * csize]


def chain(c):
    out = []
    while 2 <= c < 0x0FFFFFF8:
        out.append(c)
        c = fat[c] & 0x0FFFFFFF
    return out


def lfn_sum(short):
    s = 0
    for b in short:
        s = ((((s & 1) << 7) | (s >> 1)) + b) & 0xFF
    return s


def entries(first_cluster):
    raw = b"".join(cl(c) for c in chain(first_cluster))
    parts, out = [], []
    for i in range(0, len(raw), 32):
        e = raw[i:i + 32]
        if e[0] == 0:
            break
        if e[11] == 0x0F:
            parts.append(e)
            continue
        if e[11] & 0x08:
            parts = []
            continue
        name = None
        if parts:
            sums = {p[13] for p in parts}
            check_sum = lfn_sum(e[:11])
            text = b"".join(p[1:11] + p[14:26] + p[28:32] for p in reversed(parts))
            name = text.decode("utf-16-le").split("\0")[0]
            # A deleted short entry has lost its first byte, so its long
            # name's checksum cannot match; only a live entry's must.
            if sums != {check_sum} and e[0] != 0xE5:
                name = "!BADSUM!" + name
        if name is None:
            base, ext = e[:8].decode("latin-1").rstrip(), e[8:11].decode("latin-1").rstrip()
            name = base + ("." + ext if ext else "")
        hi, lo = struct.unpack("<H", e[20:22])[0], struct.unpack("<H", e[26:28])[0]
        out.append({"name": name, "deleted": e[0] == 0xE5, "dir": bool(e[11] & 0x10),
                    "cluster": (hi << 16) | lo, "size": struct.unpack("<I", e[28:32])[0]})
        parts = []
    return out


files = {}


def walk(cluster, path):
    for e in entries(cluster):
        if e["name"] in (".", ".."):
            continue
        p = f"{path}/{e['name']}"
        if e["dir"]:
            walk(e["cluster"], p)
        else:
            files[p.replace("\xe5", "_")] = e


walk(root, "")
check("no long name fails its checksum", not any("!BADSUM!" in p for p in files), str(list(files)))

by_path = {e["path"]: e for e in ref["expected"]}
for e in ref["expected"]:
    want = e["sha256"]
    if e["state"] == "allocated":
        f = files.get(e["path"])
        ok = f is not None and not f["deleted"] and f["size"] == e["size"]
        if ok:
            body = b"".join(cl(c) for c in chain(f["cluster"]))[:f["size"]]
            ok = hashlib.sha256(body).hexdigest() == want
            if e["fragments"] == 2:
                cs = chain(f["cluster"])
                breaks = sum(1 for a, b in zip(cs, cs[1:]) if b != a + 1)
                check(f"{e['path']} really is in two pieces", breaks == 1, str(breaks))
        check(f"allocated {e['path']}: found by name, bytes match", ok)
    elif e["state"].startswith("deleted"):
        # A deleted entry keeps its name's tail, first cluster and size;
        # its chain is gone. Read it as a recoverer would: contiguously.
        hits = [f for p, f in files.items() if f["deleted"] and f["size"] == e["size"]]
        check(f"deleted {e['path']}: one deleted entry of that size", len(hits) == 1, str(len(hits)))
        if hits:
            f = hits[0]
            check(f"deleted {e['path']}: its chain is released", fat[f["cluster"]] == 0)
            start_off = data0 + (f["cluster"] - 2) * csize
            body = vol[start_off:start_off + f["size"]]
            contiguous = hashlib.sha256(body).hexdigest() == want
            if e["state"] == "deleted":
                check(f"deleted {e['path']}: contiguous bytes are the file", contiguous)
            else:
                check(f"deleted-fragmented {e['path']}: contiguous bytes are NOT the file", not contiguous)
    else:
        body = disk[e["offset"]:e["offset"] + e["size"]]
        check(f"{e['path']} ({e['format']}): bytes at its offset are the file",
              hashlib.sha256(body).hexdigest() == want)
        c = (e["offset"] - start * 512 - data0) // csize + 2
        check(f"{e['path']}: its clusters are free in the FAT",
              all(fat[c + i] == 0 for i in range(-(-e["size"] // csize))))

check("every expected file's bytes are unique",
      len({e["sha256"] for e in ref["expected"]}) == len(ref["expected"]))
check("the record's image hash is the image's",
      hashlib.sha256(disk).hexdigest() == ref["source"]["sha256"])
check("a copy of every expected file is kept",
      all(reference.content_path(ref, e["sha256"]) for e in ref["expected"]))
states = {e["state"] for e in ref["expected"]}
check("all four states a built set has are present",
      states == {"allocated", "deleted", "deleted-fragmented", "unallocated"}, str(states))

mine = f"{tmp}/mine"
os.makedirs(f"{mine}/trip")
for i in range(60):           # more entries than the 128 a folder starts with room for
    with open(f"{mine}/trip/a picture with a long name {i:02}.jpg", "wb") as fh:
        fh.write(media_samples.make("jpeg", 500 + i))
shutil.copy(f"{mine}/trip/a picture with a long name 00.jpg", f"{mine}/copy.jpg")
with open(f"{mine}/phone.heic", "wb") as fh:
    fh.write(b"\0\0\0\x18ftypheic" + os.urandom(3_000_000))
own = reference.build_fat32(f"{tmp}/own", media_dir=mine)
with open(reference.source_path(own), "rb") as fh:
    disk = fh.read()
vol = disk[2048 * 512:]
fatsz, root = struct.unpack("<I", vol[36:40])[0], struct.unpack("<I", vol[44:48])[0]
fat = struct.unpack(f"<{fatsz * 128}I", vol[rsvd * bps:(rsvd + fatsz) * bps])
data0 = (rsvd + nfats * fatsz) * bps
files = {}
walk(root, "")
mine_e = [e for e in own["expected"] if e["path"].startswith("/Deleted media/")]
check("a lab's own pictures: all on it once, the duplicate left out and said",
      len(mine_e) == 61 and len(own["expected"]) == 82 and len(own["seed_notes"]) == 1, str(len(mine_e)))
check("each is a deleted entry, its chain released, its bytes whole",
      all((f := files.get(e["path"])) and f["deleted"] and fat[f["cluster"]] == 0 and hashlib.sha256(
          vol[data0 + (f["cluster"] - 2) * csize:][:f["size"]]).hexdigest() == e["sha256"] for e in mine_e))
try:
    reference.build_fat32(f"{tmp}/none", media_dir=f"{tmp}/ref/content/none")
    check("a folder that is not there is refused before anything is written", False)
except reference.ReferenceError:
    check("a folder that is not there is refused before anything is written", not os.path.exists(f"{tmp}/none"))

flat = reference.build_fat32(f"{tmp}/flat", partitioned=False)
with open(reference.source_path(flat), "rb") as fh:
    head = fh.read(512)
check("unpartitioned: the image starts with the boot sector", head[82:90] == b"FAT32   ")
try:
    reference.build_fat32(f"{tmp}/tiny", size_mb=16)
    check("a volume too small for FAT32 is refused", False)
except ValueError:
    check("a volume too small for FAT32 is refused", True)

done()
