"""The NTFS image is what its record says it is.

Read here by two programs that share no code with the builder or with each
other: The Sleuth Kit (fls, icat), which reads deleted records, and NTFS-3G's
tools, which follow the folder indexes and account for every cluster, as a
driver does. Without them on the PATH the check says it did not run.
"""

import hashlib
import os
import shutil
import struct
import subprocess

from _util import check, done, not_checked, workdir

from ftv import media_samples, ntfsbuilder, reference

tmp = workdir("ftv-ntfs")
print("test_ntfsbuilder: the image matches its record")


def run(*cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True)


def sha(b): return hashlib.sha256(b).hexdigest()


# More files than one index block or one level of blocks holds, in names whose
# order differs by case, and one folder inside another.
mine = f"{tmp}/mine"
os.makedirs(f"{mine}/trip/Été")
for i in range(700):
    name = f"{'aBcDé'[i % 5]} picture with a name long enough to fill the index quickly {i:03}.jpg"
    with open(f"{mine}/trip/{'Été/' if i % 7 == 0 else ''}{name}", "wb") as fh:
        fh.write(b"\xff\xd8\xff" + os.urandom(900))
with open(f"{mine}/phone.heic", "wb") as fh:
    fh.write(b"\0\0\0\x18ftypheic" + os.urandom(3_000_000))

plain = reference.build_image(f"{tmp}/plain", filesystem="NTFS")
own = reference.build_image(f"{tmp}/own", filesystem="NTFS", media_dir=mine)
bare = reference.build_image(f"{tmp}/bare", filesystem="NTFS", partitioned=False)
check("the record says NTFS, and requires the deleted file in two pieces",
      plain["filesystem"] == "NTFS in an MBR partition" and plain["name"].startswith("NTFS")
      and plain["acceptance"]["deleted-fragmented"] == 100)
for ref in (plain, own):
    with open(reference.source_path(ref), "rb") as fh:
        disk = fh.read()
    check("one NTFS partition at sector 2048; the boot sector's copy is the volume's last sector",
          disk[450] == 7 and struct.unpack_from("<I", disk, 454)[0] == 2048
          and disk[2048 * 512:2049 * 512] == disk[-512:] and disk[-509:-501] == b"NTFS    ")
    check("every file whose bytes lie in one piece is at its offset", all(
        sha(disk[e["offset"]:e["offset"] + e["size"]]) == e["sha256"]
        for e in ref["expected"] if e["fragments"] == 1))
try:
    reference.build_image(f"{tmp}/ext", filesystem="ext4")
    check("a file system with no builder is refused", False)
except reference.ReferenceError:
    check("a file system with no builder is refused", not os.path.exists(f"{tmp}/ext"))

# A folder of live files as large, which only an index search finds.
live = [(f"/{'aBcDé'[i % 5]} long enough a name to need a second level of index blocks {i:04}.bin",
         "jpeg", "allocated", "normal", "") for i in range(900)]
fs = ntfsbuilder.NtfsImage(64, partitioned=False)
wrote = {}
for path, *_ in live:
    data = os.urandom(50)
    fs.add_file(path, data, [fs.take(1)])
    wrote[path] = data
with open(f"{tmp}/live.dd", "wb") as fh:
    fh.write(fs.image())

if shutil.which("fls") and shutil.which("icat"):
    print("The Sleuth Kit")
    for label, ref in (("standard set", plain), ("700 pictures deleted", own)):
        image, seen = reference.source_path(ref), {}
        for line in run("fls", "-o", 2048, "-rp", image).stdout.decode().splitlines():
            kind, path = line.split("\t")
            seen["/" + path] = ("*" in kind, kind.replace("*", "").split()[1].rstrip(":").split("-")[0])
        named = [e for e in ref["expected"] if not e["state"].startswith("unallocated")]
        check(f"{label}: every file is listed by its full path, deleted or not as recorded",
              all(seen.get(e["path"], (None,))[0] == e["state"].startswith("deleted") for e in named),
              str([e["path"] for e in named if e["path"] not in seen][:3]))
        bad = [e["path"] for e in named if e["path"] in seen
               and sha(run("icat", "-o", 2048, image, seen[e["path"]][1]).stdout) != e["sha256"]]
        check(f"{label}: every one comes back byte for byte, the one in two pieces too", not bad, str(bad[:3]))
else:
    not_checked("the image against The Sleuth Kit: fls and icat are not installed")

if shutil.which("ntfsresize") and shutil.which("ntfscat"):
    print("NTFS-3G")
    for label, image in (("standard set", reference.source_path(bare)), ("900 live files", f"{tmp}/live.dd")):
        r = run("ntfsresize", "-i", "-f", image)
        check(f"{label}: every cluster is accounted for, none claimed twice", r.returncode == 0
              and b"Accounting clusters" in r.stdout, (r.stdout + r.stderr).decode()[-300:])
        r = run("ntfsfix", "-n", image)
        check(f"{label}: the MFT, its mirror and the second boot sector pass",
              r.returncode == 0 and b"processed successfully" in r.stdout, r.stdout.decode()[-300:])
    bad = [e["path"] for e in bare["expected"] if e["state"] == "allocated"
           and sha(run("ntfscat", reference.source_path(bare), e["path"]).stdout) != e["sha256"]]
    bad += [p for p, data in wrote.items() if run("ntfscat", f"{tmp}/live.dd", p).stdout != data]
    check("every live file is found through its folder's index, and is right", not bad, str(bad[:3]))
else:
    not_checked("the image against NTFS-3G: ntfsresize and ntfscat are not installed")

done()
