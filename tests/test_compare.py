"""Each kind of result is called what it is, and only an exact match counts.

A made-up tool output is laid out by hand: an exact copy, a truncated
copy, a copy with bytes after it, a copy with bytes changed, a file that
is not there, and files that are none of the expected. Then the criteria
arithmetic, and the patterns that set a tool's own records aside.
"""

import os

from _util import check, done, workdir

from ftv import compare, fatbuilder, reference

tmp = workdir("ftv-compare")
print("test_compare: results are named for what they are")

ref = reference.build_fat32(f"{tmp}/ref")
exp = {e["path"]: e for e in ref["expected"]}
content = lambda s: reference.content_path(ref, s)


def original(path):
    with open(content(exp[path]["sha256"]), "rb") as fh:
        return fh.read()


out = f"{tmp}/out"
os.makedirs(f"{out}/sub")
write = lambda name, data: open(f"{out}/{name}", "wb").write(data)
a, b, c, d = ("/DCIM/100CAMERA/IMG_0001.JPG", "/DCIM/100CAMERA/IMG_0002.JPG",
              "/Pictures/scan.bmp", "/Pictures/diagram.png")
write("sub/exact.jpg", original(a))
write("exact-again.jpg", original(a))                         # a second copy
write("short.jpg", original(b)[:len(original(b)) // 3])
write("long.bmp", original(c) + b"\0" * 777)
mid = len(original(d)) // 2
write("changed.png", original(d)[:mid] + b"XXXX" + original(d)[mid + 4:])
write("other.jpg", b"\xff\xd8\xff\xe0 not any expected file")
write("report.csv", b"a,b\n")
os.makedirs(f"{out}/_previews")
write("_previews/p.jpg", b"preview")

found = compare.collect(out)
check("every file the tool wrote was hashed", len(found) == 8, str(len(found)))
res = compare.compare(ref, found, ["*.csv", "_previews/"], content)
rows = {r["path"]: r for r in res["files"]}
check("an exact copy is recovered", rows[a]["result"] == "recovered")
check("both copies are named", sorted(rows[a]["found_as"]) == ["exact-again.jpg", "sub/exact.jpg"],
      str(rows[a]["found_as"]))
check("a short copy is truncated, not recovered", rows[b]["result"] == "truncated", rows[b]["result"])
check("its percent is the share of the file's bytes it has",
      abs(rows[b]["partial"]["percent"] - 100 * (len(original(b)) // 3) / len(original(b))) < 0.2,
      str(rows[b]["partial"]))
check("a copy with bytes after it is 'with extra bytes'", rows[c]["result"] == "with extra bytes", rows[c]["result"])
check("a copy with bytes changed is altered", rows[d]["result"] == "altered", rows[d]["result"])
check("altered: matching bytes stop where the change is", rows[d]["partial"]["matching_bytes"] == mid)
check("a file not written is missed", rows["/Pictures/clip.avi"]["result"] == "missed")
t = res["totals"]
check("totals: 1 recovered, 3 partial, the rest missed",
      (t["recovered"], t["partial"], t["missed"]) == (1, 3, len(ref["expected"]) - 4), str(t))
add = [x["rel"] for x in res["additional"]]
check("an unrelated file is additional", add == ["other.jpg"], str(add))
check("the tool's own records are set aside, and counted", t["ignored"] == 2, str(t["ignored"]))
check("an additional JPEG that starts like none of them resembles nothing",
      res["additional"][0]["resembles"] == "")

g = res["groups"]["allocated"]
check("allocated group: 1 of 9", (g["recovered"], g["expected"]) == (1, 9), str(g))
acc = {x["group"]: x for x in res["acceptance"]}
check("a required group below its criterion is not met", acc["allocated"]["met"] is False)
check("a group with no criterion is reported, not judged", acc["deleted-fragmented"]["met"] is None)
check("the outcome is 'criteria not met'", res["outcome"] == "criteria not met")

# Every file back, exactly: criteria met.
full = f"{tmp}/full"
os.makedirs(full)
for e in ref["expected"]:
    if e["state"] != "deleted-fragmented":
        with open(f"{full}/{e['sha256'][:12]}.bin", "wb") as fh:
            fh.write(original(e["path"]))
res2 = compare.compare(ref, compare.collect(full), [], content)
check("everything required back exactly: criteria met", res2["outcome"] == "criteria met",
      str(res2["acceptance"]))

# Without the originals, a near miss is a miss.
res3 = compare.compare(ref, found, [], None)
r3 = {r["path"]: r for r in res3["files"]}
check("with no copies of the originals, a truncated file is a miss", r3[b]["result"] == "missed")
check("and the record says partials were not judged", res3["partials_judged"] is False)

# A lab's criteria are its own.
ref["acceptance"] = {"allocated": 10, "deleted": None, "unallocated": None,
                     "deleted-fragmented": None}
res4 = compare.compare(ref, found, [], content)
check("criteria the lab lowered are met by 1 of 9 (11%)", res4["outcome"] == "criteria met",
      str(res4["acceptance"]))
check("the default criteria require allocated, deleted and unallocated in full",
      fatbuilder.DEFAULT_ACCEPTANCE == {"allocated": 100, "deleted": 100,
                                        "deleted-fragmented": None, "unallocated": 100})
done()
