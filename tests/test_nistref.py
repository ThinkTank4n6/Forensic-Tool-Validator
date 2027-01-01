"""NIST's layouts to reference sets: what is expected is proved by the image.

The layouts here are small copies of the shapes NIST's have, slips
included: every slip below was found in NIST's own (v2027.1.5). The images
are made here, so what should come out is known.
"""

import hashlib
import json
import os

from _util import check, done, workdir

tmp = workdir("ftv-nistref")
print("test_nistref: NIST's layouts, proved against the images")

from ftv import compare, nist, nistref, reference

S = 512


def sha(b): return hashlib.sha256(b).hexdigest()


def dataset(name, files, unpacked, pages=()):
    """A fetched data set as nist.fetch leaves one."""
    folder = f"{tmp}/{name}"
    def put(rel, data):
        os.makedirs(os.path.dirname(f"{folder}/{rel}"), exist_ok=True)
        with open(f"{folder}/{rel}", "wb") as fh:
            fh.write(data)
        return {"sha256": sha(data), "size": len(data)}
    man = {"files": [{"name": n, "status": "unpublished", "role": "original", **put(f"files/{n}", d)}
                     for n, d in files.items()],
           "pages": [{"role": "layout", "saved_as": f"pages/{n}", **put(f"pages/{n}", d)}
                     for n, d in pages]}
    man["files"].append({"name": "images", "status": "unpublished", "role": "image", "sha256": "0",
                         "unpacked": [{"path": f"unpacked/{n}", **put(f"unpacked/{n}", d)}
                                      for n, d in unpacked.items()]})
    with open(f"{folder}/dataset.json", "w") as fh:
        json.dump(man, fh)
    return folder


def pdf(text):
    """The smallest PDF that says this, a line at a time, so that pypdf
    itself is what reads it."""
    body = "BT /F1 8 Tf 10 TL 20 780 Td\n" + "".join(
        "({}) Tj T*\n".format(x.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)"))
        for x in text.splitlines()) + "ET"
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            f"<</Length {len(body)}>>stream\n{body}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Courier>>"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj{o}endobj\n".encode()
    start = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + "".join(f"{a:010d} 00000 n \n" for a in at).encode()
    return out + f"trailer<</Size 6/Root 1 0 R>>\nstartxref\n{start}\n%%EOF".encode()


def expected(made, image):
    ref = reference.load(next(m["path"] for m in made["made"] if m["image"] == image))
    return ref, {e["name"]: e for e in ref["expected"]}


# -- carving -------------------------------------------------------------------
print("Carving layouts")
A, B, C = (b"\xff\xd8\xff" + os.urandom(S * 5 + 97), b"BM" + os.urandom(S * 4 - 2), os.urandom(S * 3 + 10))


def pad(b): return b + b"\0" * (-len(b) % S)


FILL = b"\xb9" * (S * 4)
IMAGES = {
    "L0_Graphic.dd": FILL + pad(A) + FILL + pad(B),
    "L2_Graphic.dd": FILL + pad(A[S * 2:]) + A[:S * 2] + FILL + B[S * 2:] + B[:S * 2],
    "L3_Documents.dd": FILL + C[:S * 2] + FILL,
}
L2 = [("a.jpg (2)", len(A) - S * 2, 4), ("a.jpg (1)", S * 2, 8),
      ("b.bmp (2)", S * 2, 14), ("b.bmp (1)", S * 2, 99)]        # the last sector is a slip: it is 16
rows = lambda title, rs: (f"<table><tr><td>{title} drive layout</td></tr><tr><td>File</td><td>File Size</td>"
                          f"<td>Start Sector</td><td>End Sector</td></tr><tr><td>Fill</td><td>2,048</td><td>0</td><td>3</td></tr>"
                          + "".join(f"<tr><td>{n}</td><td>{z:,}</td><td>{s:,}</td><td>{s + (z - 1) // S:,}</td></tr>"
                                    for n, z, s in rs) + "</table>")
PAGE = (rows("L0_Graphic.dd", [("aa.jpg", len(A), 4), ("b.bmp", len(B), 14)])      # a.jpg, misspelled
        + rows("L2_Graphic.dd", L2)
        + rows("L3_Document.dd", [("c.docx (1)", S * 2, 4)])).encode()             # no s, as on NIST's page
data = dataset("carving-basic", {"originals/Graphic/a.jpg": A, "originals/Graphic/b.bmp": B,
                                 "originals/Document/c.docx": C}, IMAGES, [("ImageLayouts.htm", PAGE)])
got = nistref.build("carving-basic", data=data, dest=f"{tmp}/refs")
check("a set is made for every image", len(got["made"]) == 3 and not got["skipped"], str(got["skipped"]))
ref, by = expected(got, "L0_Graphic")
check("whole files are expected byte for byte, by NIST's original",
      by["a.jpg"]["sha256"] == sha(A) and by["b.bmp"]["sha256"] == sha(B)
      and {e["state"] for e in by.values()} == {"unallocated"})
check("a misspelled name is settled by the bytes, and said", len(ref["layout_notes"]) == 1
      and "aa.jpg" in ref["layout_notes"][0])
check("the set's image, hashes and criteria are recorded",
      reference.verify_source(ref)["ok"] and ref["acceptance"] == {"unallocated": 100}
      and ref["layout"]["sha256"] == sha(PAGE))
ref, by = expected(got, "L2_Graphic")
check("fragments out of order are put together and called fragmented",
      by["a.jpg"]["state"] == by["b.bmp"]["state"] == "unallocated-fragmented" and by["a.jpg"]["fragments"] == 2)
check("a wrong sector is corrected from the row before it, and said",
      by["b.bmp"]["extents"] == [[16 * S, 2 * S], [14 * S, 2 * S]] and len(ref["layout_notes"]) == 1,
      str(by["b.bmp"]["extents"]))
ref, by = expected(got, "L3_Documents")
check("a file NIST left part of out is incomplete, and nothing is required of it",
      by["c.docx"]["state"] == "unallocated-incomplete" and ref["acceptance"] == {"unallocated-incomplete": None})
os.makedirs(f"{tmp}/out")
with open(f"{tmp}/out/x", "wb") as fh:
    fh.write(C[:S * 2])
res = compare.compare(ref, compare.collect(f"{tmp}/out"), content_of=lambda s: reference.content_path(ref, s))
check("the part that is there is judged a partial recovery, never a recovery",
      res["files"][0]["result"] == "truncated" and res["outcome"] == "no criteria set")

print("Carving-report layouts, with files off the sector")
IP = b"Image: g.dd\nLBA;Length;End;Content;First;Last\n0;1;0;Filler;;\n1;6;6;a.jpg;0;5\n7;1;7;Filler;;\n8;5;12;b.bmp;0;4\n"
folder = dataset("carving-reports", {}, {"g.dd": b"\xb9" * (S + 1) + pad(A) + b"\xb9" * (S + 510) + B + FILL,
                                         "graphic-src/a.jpg": A, "graphic-src/b.bmp": B, "graphic-src/g-ip.txt": IP})
ref, by = expected(nistref.build("carving-reports", data=folder, dest=f"{tmp}/refs"), "g")
check("a file 1 to 511 bytes into its sector is found, at its byte",
      by["a.jpg"]["offset"] == S + 1 and by["b.bmp"]["state"] == "unallocated" and len(by) == 2)

# -- deleted file recovery -------------------------------------------------------
print("The 2023 graphic files document")
W, X = b"GIF89a" + os.urandom(S * 4 - 6), b"GIF89a" + os.urandom(S * 3 + 14)     # W ends on a sector
LEAD, GAP = FILL * 2, b"\xb9" * S
GDOC = """Layout for Contiguous Image of GIF Files 304
Chunk Source_file Bytes Spill Blocks % Fill_Blocks
0 w.gif 2,048 0 4 100.00 1
2 x.gif 1,556 20 4 100.00 2
Layout for Non-Aligned on Clusters Image (Offset 313 bytes) of GIF Files 317
Chunk Source_file Bytes Spill Blocks % Fill_Blocks
0 w.gif 2,048 0 4 100.00 1
graphic file carving test data draft 1.docx 13 of 14 9/13/23 9:07:00 AM
Chunk Source_file Bytes Spill Blocks % Fill_Blocks
2 x.gif 1,556 20 4 100.00 2
Layout for Fragmented in Order Image of GIF Files 330
Chunk Seq Source_file Bytes Spill Blocks % Fill_Blocks
0 1 w.gif 1,024 0 2 50.00 3
2 2 w.gif 1,024 0 2 50.00 1
4 1 x.gif 512 0 1 33.00 2
6 2 x.gif 1,044 20 3 67.00 1
"""
whole = W + b"\0" * S + GAP + pad(X) + GAP * 2
in_bits = (W[:1024] + GAP * 3 + W[1024:] + b"\0" * S + GAP + X[:512] + GAP * 2 + pad(X[512:]) + GAP)
Z = "graphic/"
got = nistref.build("carving-graphic", dest=f"{tmp}/refs", data=dataset("gfx", {}, {
    Z + "draft 1.pdf": pdf(GDOC), Z + "source/w.gif": W, Z + "source/x.gif": X, Z + "source/._w.gif": b"mac",
    Z + "images/._image-contig-gif.dd": b"mac", Z + "images/image-contig-gif.dd": LEAD + whole,
    Z + "images/image-non-gif.dd": LEAD + GAP[:313] + whole + GAP[313:],
    Z + "images/image-frag-gif.dd": LEAD + in_bits}))
for image, state in (("contig", "unallocated"), ("non", "unallocated"), ("frag", "unallocated-fragmented")):
    ref, by = expected(got, f"image-{image}-gif")
    check(f"{image}: both pictures are where the document's lengths put them",
          {n: (e["sha256"], e["state"]) for n, e in by.items()} == {"w.gif": (sha(W), state), "x.gif": (sha(X), state)}
          and not ref["layout_notes"], str([(e["name"], e["state"], e["size"], e["extents"]) for e in ref["expected"]]))
check("macOS's ._ files are neither images nor originals", len(got["made"]) == 3 and not got["skipped"])

print("The deleted file recovery document")


def labeled(name, blocks, path="root", tail=0):
    out = []
    for i in range(blocks):
        head = f"File {name} path {path}" if i == 0 else f"Block {i:05d} Segment 001 file {name} path {path}"
        end = f"\n{name}\n\0".encode()
        head = f"\nDFR\n{head}\n\0".encode()
        out.append(head + b"+" * (S - len(head) - len(end)) + end)
    if tail:
        out.append((f"\nDFR\nTail {name}\n\0".encode() + b"abc" * 99)[:tail].ljust(S, b"\0"))
    return out


one, frag, gone, live, cut = (labeled("One.txt", 2, tail=200), labeled("Frag.TXT", 4, "Lyra"),
                              labeled("Gone.txt", 2), labeled("Live.txt", 2), labeled("Cut.txt", 2))
fill = [f"\nDFR\nFill sector {i:012d} fill\n\0".encode().ljust(S, b"#") for i in range(40)]
disk = fill[:10] + one + fill[:2] + frag[:2] + fill[:3] + frag[2:] + gone[:1] + live + labeled("Lost.txt", 2) + fill[:3]
disk += cut[:1] + [cut[1][:300] + b"\0" * 212]
disk = disk[:30] + fill[:10] + labeled("One.txt", 2, tail=200)
disk += fill[:60 - len(disk)]
DOC = """Test Image fat-07 ........................ 117
32 Test Image fat-07
Partition Table Layout
   Device Boot      Start         End      Blocks   Id  System
/dev/sdd1               1          35        8192    1  FAT12
/dev/sdd2              36          59        32768    6  FAT16
9 files deleted
Deleted files (9)
Name Size F-Hd F-Bks
One.txt 1224 (2+200) 1   1
One.txt 1224 (2+200) 1   1
/tmp/x/Frag.TXT 2048 (4+0) 1   3
/tmp/x/Frag.TXT 2048 (4+0) 1   3
Lost.txt 1024 (2+0) 1   1
Gone.txt 1024 (2+0) 1   1
Live.txt 1024 (2+0) 1   1
Cut.txt 1024 (2+0) 1   1
ACTION (delete): One.txt Frag.TXT Gone.txt
1 create  One.txt Gone.txt Live.txt Cut.txt
2 delete  Cut.txt
File: Gone.txt 2 2
Summary: 5 2 1 1
Deleted files without metadata (cannot be found)
Lost.txt
Last save 7/10/2012 12:49:00 PM Page 118 of 290 Test Images layout.docx
Gone.txt
Layout History
Sector List
Frag.TXT   17 - 18   22 - 23
33 Test Image fat-15
Partition Table Layout
"""


folder = dataset("dfr", {"layout/setup-july-10-2012.pdf": pdf(DOC)},
                 {"dfr-07-fat.dd": b"".join(disk), "dfr-15-fat.dd": b"".join(fill)})
got = nistref.build("dfr", data=folder, dest=f"{tmp}/refs")
ref = reference.load(got["made"][0]["path"])
paths_ = {e["path"]: e for e in ref["expected"]}
frag_e = paths_.get("partition 1 (FAT12): /Lyra/Frag.TXT")
check("a deleted file is expected with the bytes of its own sectors, in order",
      frag_e and frag_e["sha256"] == sha(b"".join(frag)) and frag_e["state"] == "deleted-fragmented",
      str(list(paths_)))
one_e = paths_.get("partition 1 (FAT12): /One.txt")
check("a tail is cut to the size NIST gives", one_e and one_e["size"] == 1224
      and one_e["sha256"] == sha(b"".join(one)[:1224]) and one_e["state"] == "deleted")
why = {x["path"]: x["why"] for x in ref["left_out"]}
lost_e = paths_.get("partition 1 (FAT12): /Lost.txt")
check("a file whose directory entry is gone is for carving, not for recovery by its entry",
      lost_e and lost_e["state"] == "unallocated")
check("nothing else is expected", len(paths_) == 3, str(list(paths_)))
check("a file with a sector overwritten is left out, with the count",
      "1 of its 2 sectors" in why.get("partition 1 (FAT12): /Gone.txt", ""), str(why))
check("so is one whose sector was partly written over", any("Cut.txt" in k for k in why), str(why))
check("a file NIST's steps never delete is not called deleted",
      "never delete" in why.get("Live.txt", ""), str(why))
check("the same bytes in two partitions are expected once", sum(
      "the same bytes" in x for x in why.values()) == 1, str(why))
check("where the document and the image disagree is said",
      any("2 of 2 sectors are intact" in n for n in ref["layout_notes"])
      and any("lists 8" in n for n in ref["layout_notes"]), str(ref["layout_notes"]))
check("an image with no deleted file makes no set", got["skipped"][0]["image"] == "dfr-15-fat")

case = nistref.parse_dfr(DOC.replace("fat-07", "fat-04"))["dfr-04-fat"]
os.makedirs(f"{tmp}/four")
exp, _, _ = nistref.dfr_expected(case, f"{folder}/unpacked/dfr-07-fat.dd", f"{tmp}/four", nist._Quiet())
check("DFR-04's entries, which NIST's document misses for their other names, still count",
      {e["state"] for e in exp if e["name"] == "Lost.txt"} == {"deleted"})

print("Refusals")
again = nistref.build("dfr", data=folder, dest=f"{tmp}/refs", only=["dfr-07*"])
check("a set already there is not written over", not again["made"] and "already there" in again["skipped"][0]["why"])
with open(f"{folder}/unpacked/dfr-07-fat.dd", "r+b") as fh:
    fh.write(b"changed")
r = nistref.build("dfr", data=folder, dest=f"{tmp}/refs2", only=["dfr-07*"])
check("an image changed since it was unpacked is refused, and leaves nothing behind",
      not r["made"] and "changed" in r["skipped"][0]["why"] and not os.path.exists(f"{tmp}/refs2/dfr-07-fat"))
for what, call in [("an unfetched data set", lambda: nistref.build("dfr", data=f"{tmp}/empty")),
                   ("a pattern matching nothing", lambda: nistref.build("dfr", data=folder, only=["nope*"]))]:
    try:
        call()
        check(f"{what} is refused", False)
    except nist.NistError:
        check(f"{what} is refused", True)
done()
