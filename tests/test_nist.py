"""NIST data sets: only a published hash that matches is called verified.

NIST's host is not relied on here, so a stand-in
server serves pages shaped as NIST's are described: the carving-report
page has an MD5 table and a SHA-1 table, in different row orders, hashes
in bold, file names as plain text and the links elsewhere on the page.
The checks are of what this program does with them: what it calls
verified, what it refuses, what it writes down, and that it cannot be
sent anywhere but the host it was given.
"""

import bz2
import hashlib
import http.server
import io
import json
import os
import tarfile
import threading
import zipfile

from _util import check, done, workdir

tmp = workdir("ftv-nist")
print("test_nist: fetched, checked and written down")

from ftv import nist, signing

# -- what the stand-in server holds --------------------------------------------
SITE: dict[str, bytes] = {}
HITS: list[tuple[str, str]] = []


def md5(b): return hashlib.md5(b).hexdigest()
def sha1(b): return hashlib.sha1(b).hexdigest()
def sha256(b): return hashlib.sha256(b).hexdigest()


def make_zip(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in members:
            z.writestr(name, data)
    return buf.getvalue()


def make_tbz2(members, link=None):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as t:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
        if link:
            info = tarfile.TarInfo(link[0])
            info.type = tarfile.SYMTYPE
            info.linkname = link[1]
            t.addfile(info)
    return buf.getvalue()


# Ends fixed: checks below change the first or last byte, and a random one
# was already the new value about once in 128 runs.
IMG = b"\0" + os.urandom(299_998) + b"\0"
SRC = make_zip([("src/a.jpg", b"\xff\xd8\xff" + os.urandom(2000)), ("../escape.txt", b"out"),
                ("/abs.txt", b"abs")])
IMGS = make_tbz2([("images/one.dd", IMG), ("images/layout.txt", b"file 0 9\n")],
                 link=("images/passwd", "/etc/passwd"))
SCRIPTS = make_zip([("readme.txt", b"scripts")])
BIG = os.urandom(3_000_000)
SITE["/FileCarvingTestReport/graphic-src.zip"] = SRC
SITE["/FileCarvingTestReport/graphic-images.tbz2"] = IMGS
SITE["/FileCarvingTestReport/CarvingCreationAndAnalysis.zip"] = SCRIPTS
SITE["/FileCarvingTestReport/images.tar.bz2"] = make_tbz2([("v.dd", b"video image")])


def reports_page(md5_of=None):
    names = ["graphic-images.tbz2", "graphic-src.zip", "CarvingCreationAndAnalysis.zip", "images.tar.bz2"]
    def val(n, fn):
        b = SITE["/FileCarvingTestReport/" + n]
        return (md5_of or {}).get(n) if fn is md5 and (md5_of or {}).get(n) else fn(b)
    rows = lambda fn, order: "".join(
        f"<tr><td>{n}</td><td><b>{val(n, fn)}</b></td></tr>" for n in order)
    links = "".join(f'<p><a href="FileCarvingTestReport/{n}">Images ({n})</a></p>' for n in names)
    return (f"<html><body><h1>Forensic Images Used for NIST/CFTT File Carving Test Reports</h1>{links}"
            f'<p><a href="https://elsewhere.example/FileCarvingTestReport/evil.zip">mirror</a></p>'
            f"<table><tr><th><b>MD5 for Download Files</b></th><th></th></tr>{rows(md5, names)}</table>"
            f"<table><tr><th><b>SHA1 for Download Files</b></th><th></th></tr>"
            f"{rows(sha1, list(reversed(names)))}</table></body></html>").encode()


SITE["/filecarvingtestreports.html"] = reports_page()
SITE["/dfr-images/dfr-01-fat.dd.bz2"] = bz2.compress(IMG)
SITE["/dfr-images/dfr-02-fat.dd.bz2"] = bz2.compress(BIG)
SITE["/dfr-images/setup-july-10-2012.pdf"] = b"%PDF-1.4 layout document"
SITE["/dfr-test-images.html"] = (
    b'<table><tr><td>DFR-01</td><td><a href="dfr-images/dfr-01-fat.dd.bz2">FAT</a> XFAT</td></tr>'
    b'<tr><td>DFR-02</td><td><a href="dfr-images/dfr-02-fat.dd.bz2">FAT</a></td></tr></table>'
    b'<a href="dfr-images/setup-july-10-2012.pdf">layout</a> <a href="/other/thing.dd.bz2">x</a>')
SITE["/FileCarving/index.html"] = b'<a href="Images/L0_Graphic.dd.bz2">L0</a> <a href="ImageLayouts.htm">Layouts</a>'
SITE["/FileCarving/Images/L0_Graphic.dd.bz2"] = bz2.compress(b"L0 image" * 100)
SITE["/FileCarving/ImageLayouts.htm"] = b"<table><tr><td>File</td><td>File Size</td></tr></table>"
ARC = make_zip([("inside.txt", b"this archive is test content")])
SITE["/FileCarving/TestFiles/index.html"] = b'<a href="Archive/arc7.zip">arc7.zip</a> <a href="Graphic/a.jpg">a</a>'
SITE["/FileCarving/TestFiles/Archive/arc7.zip"] = ARC
SITE["/FileCarving/TestFiles/Graphic/a.jpg"] = b"\xff\xd8\xff jpeg"


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        HITS.append((self.path, self.headers.get("Range") or ""))
        if self.path == "/redirect-away.html":
            self.send_response(302)
            self.send_header("Location", "http://localhost:1/x.html")
            self.end_headers()
            return
        data = SITE.get(self.path)
        if data is None:
            self.send_error(404)
            return
        etag = '"' + sha1(data)[:16] + '"'
        rng = self.headers.get("Range")
        start = 0
        if rng and self.headers.get("If-Range", etag) == etag:
            start = int(rng.split("=")[1].split("-")[0])
            if start >= len(data):
                self.send_error(416)
                return
            self.send_response(206)
        else:
            self.send_response(200)
        self.send_header("ETag", etag)
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        self.wfile.write(data[start:])


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{server.server_port}/"
NET = nist.Net(hosts=("127.0.0.1",), schemes=("http",))
CAT = json.loads(json.dumps(nist.CATALOG).replace(nist.BASE, B))

# -- reading the page ------------------------------------------------------------
print("Reading the page")
page = nist.parse_page(SITE["/filecarvingtestreports.html"])
hashes, clash = nist.published_hashes(page)
check("all four files have an MD5 and a SHA-1 from the two tables",
      len(hashes) == 4 and all(set(v) == {"md5", "sha1"} for v in hashes.values()), str(hashes))
check("each is that file's, though the tables are in different orders",
      hashes["graphic-src.zip"] == {"md5": md5(SRC), "sha1": sha1(SRC)} and not clash)
real = nist.parse_page(b"<table><tr><td><b>MD5 for Download Files</b></td><td></td></tr>"
                       b"<tr><td>CarvingCreationAndAnalysis.zip</td><td><b>82b70933ba14ff6f3d56c495f874731d</b></td></tr></table>"
                       b"<p>graphic-src.zip: 7B882BF72B941A77744280E12BA4DF214172EF8C</p>"
                       b"<p>not a hash: abc.zip 12345</p>")
got, _ = nist.published_hashes(real)
check("the row NIST's page is reported to hold is read",
      got["carvingcreationandanalysis.zip"] == {"md5": "82b70933ba14ff6f3d56c495f874731d"})
check("a hash in a line of text is read too, in either case",
      got["graphic-src.zip"] == {"sha1": "7b882bf72b941a77744280e12ba4df214172ef8c"} and "abc.zip" not in got)
two = nist.parse_page(b"<table><tr><td>a.zip</td><td>" + b"0" * 32 + b"</td></tr><tr><td>a.zip</td><td>"
                      + b"1" * 32 + b"</td></tr></table>")
check("two different values for one file are a conflict, not a choice", nist.published_hashes(two)[1] == {"a.zip"})

# -- the real catalog ------------------------------------------------------------
print("The catalog")
import re
from urllib.parse import urlsplit
for ds in nist.CATALOG.values():
    for pg in ds["pages"]:
        u = urlsplit(pg["url"])
        check(f"{pg['url']} is HTTPS on NIST's host", u.scheme == "https" and u.hostname in nist.NIST_HOSTS)
for key, url in [("carving-reports", "https://cfreds-archive.nist.gov/FileCarvingTestReport/graphic-images.tbz2"),
                 ("carving-reports", "https://cfreds-archive.nist.gov/FileCarvingTestReport/images.tar.bz2"),
                 ("carving-reports", "https://cfreds-archive.nist.gov/FileCarvingTestReport/CarvingCreationAndAnalysis.zip"),
                 ("carving-basic", "https://cfreds-archive.nist.gov/FileCarving/Images/L0_Graphic.dd.bz2"),
                 ("carving-basic", "https://cfreds-archive.nist.gov/FileCarving/TestFiles/Archive/arc1.7z"),
                 ("carving-basic", "https://cfreds-archive.nist.gov/FileCarving/TestFiles/Graphic/100_0304crop.bmp"),
                 ("dfr", "https://cfreds-archive.nist.gov/dfr-images/dfr-01-fat.dd.bz2"),
                 ("dfr", "https://cfreds-archive.nist.gov/dfr-images/setup-july-10-2012.pdf")]:
    hit = any(pg.get("links") and re.search(pg["links"], urlsplit(url).path) for pg in nist.CATALOG[key]["pages"])
    check(f"{key} takes {url.rsplit('/', 1)[1]}", hit)
check("only the carving-report set is said to publish hashes",
      [k for k, d in nist.CATALOG.items() if d["publishes_hashes"]] == ["carving-reports"])
try:
    nist.Net().check("http://cfreds-archive.nist.gov/x")
    check("plain HTTP to NIST is refused", False)
except nist.NistError:
    check("plain HTTP to NIST is refused", True)
try:
    nist.Net().check("https://cfreds-archive.nist.gov.evil.example/x")
    check("a look-alike host is refused", False)
except nist.NistError:
    check("a look-alike host is refused", True)

# -- a set with published hashes --------------------------------------------------
print("A set NIST publishes hashes for")
signing.generate("Det. Test")
d1 = f"{tmp}/reports"
r = nist.fetch("carving-reports", dest=d1, net=NET, catalog=CAT)
man = json.load(open(r["manifest"]))
by = {f["name"]: f for f in man["files"]}
check("four files, all verified, none a problem", r["ok"] and r["summary"]["verified"] == 4, str(r["summary"]))
f = by["graphic-src.zip"]
check("a file's three hashes and NIST's two are recorded",
      f["sha256"] == sha256(SRC) and f["published"] == {"md5": md5(SRC), "sha1": sha1(SRC)})
check("with the page the published hashes came from", f["published_on"].endswith("filecarvingtestreports.html"))
pg = man["pages"][0]
check("the page is saved, with its own hash",
      sha256(open(f"{d1}/{pg['saved_as']}", "rb").read()) == pg["sha256"] == sha256(SITE["/filecarvingtestreports.html"]))
check("the link to another host was not followed, and is recorded",
      man["links_refused"] == ["https://elsewhere.example/FileCarvingTestReport/evil.zip"]
      and not any("elsewhere" in h[0] for h in HITS))
check("the manifest is signed and verifies", r["signed"] and signing.verify(man)["valid"])
check("a set with published hashes carries no 'unpublished' note", man["notes"] == [])

print("Unpacking, as untrusted data")
un = {m["path"]: m for m in by["graphic-images.tbz2"]["unpacked"]}
check("the image inside the archive is unpacked and hashed",
      un["unpacked/graphic-images/images/one.dd"]["sha256"] == sha256(IMG))
check("a symbolic link in the archive is not written, and is listed",
      [s["name"] for s in by["graphic-images.tbz2"]["unpack_skipped"]] == ["images/passwd"]
      and not os.path.lexists(f"{d1}/unpacked/graphic-images/images/passwd"))
skipped = sorted(s["name"] for s in f["unpack_skipped"])
check("members that would leave the folder are not written", skipped == ["../escape.txt", "/abs.txt"], str(skipped))
check("and nothing was written outside it",
      not os.path.exists(f"{d1}/unpacked/escape.txt") and not os.path.exists(f"{d1}/escape.txt")
      and not os.path.exists("/abs.txt"))

print("Again, and a check")
before = len(HITS)
r2 = nist.fetch("carving-reports", dest=d1, net=NET, catalog=CAT)
again = [h for h in HITS[before:] if not h[0].endswith(".html")]
check("a second fetch downloads nothing it already has", r2["ok"] and again == [], str(again))
v = nist.verify("carving-reports", dest=d1, catalog=CAT)
check("verify hashes every file again and finds nothing wrong", v["ok"] and v["checked"] == 4 and v["signature"]["valid"])
with open(f"{d1}/unpacked/graphic-images/images/one.dd", "r+b") as fh:
    fh.write(b"X")
with open(f"{d1}/files/CarvingCreationAndAnalysis.zip", "ab") as fh:
    fh.write(b"extra")
v = nist.verify("carving-reports", dest=d1, catalog=CAT)
check("a changed download and a changed unpacked image are both found",
      not v["ok"] and any("CarvingCreationAndAnalysis.zip: changed" in p for p in v["problems"])
      and any("one.dd: changed" in p for p in v["problems"])
      and any("published MD5" in p for p in v["problems"]), str(v["problems"]))
r3 = nist.fetch("carving-reports", dest=d1, net=NET, catalog=CAT)
check("the next fetch judges the changed download as it stands: a mismatch, moved aside",
      not r3["ok"] and r3["problems"][0]["status"] == "mismatch"
      and os.path.isfile(f"{d1}/rejected/CarvingCreationAndAnalysis.zip")
      and not os.path.exists(f"{d1}/files/CarvingCreationAndAnalysis.zip"))
man = json.load(open(r3["manifest"]))
man["files"][0]["status"] = "verified"
json.dump(man, open(r3["manifest"], "w"))
check("a manifest edited by hand fails its signature",
      any("dataset.json" in p for p in nist.verify("carving-reports", dest=d1, catalog=CAT)["problems"]))

print("A file that is not what NIST published")
SITE["/filecarvingtestreports.html"] = reports_page(md5_of={"graphic-src.zip": "0" * 32})
d2 = f"{tmp}/bad"
r = nist.fetch("carving-reports", dest=d2, net=NET, catalog=CAT)
by = {f["name"]: f for f in json.load(open(r["manifest"]))["files"]}
check("one hash of two not matching is a mismatch", by["graphic-src.zip"]["status"] == "mismatch" and not r["ok"])
check("it is moved to rejected/ and never unpacked",
      os.path.isfile(f"{d2}/rejected/graphic-src.zip") and "unpacked" not in by["graphic-src.zip"]
      and not os.path.exists(f"{d2}/unpacked/graphic-src"))
check("the others are still verified", r["summary"]["verified"] == 3)
SITE["/filecarvingtestreports.html"] = reports_page().replace(b"<td>images.tar.bz2</td>", b"<td>renamed.bin</td>")
d3 = f"{tmp}/nohash"
r = nist.fetch("carving-reports", dest=d3, net=NET, catalog=CAT, only=["images.tar.bz2"])
by = {f["name"]: f for f in json.load(open(r["manifest"]))["files"]}
check("no hash found, on a page that publishes them, is a failure and not a pass",
      by["images.tar.bz2"]["status"] == "hash-not-found" and not r["ok"] and "unpacked" not in by["images.tar.bz2"])
check("files not asked for are listed as not fetched", by["graphic-src.zip"]["status"] == "not-fetched"
      and not os.path.exists(f"{d3}/files/graphic-src.zip"))
SITE["/filecarvingtestreports.html"] = reports_page()

# -- a set with none ---------------------------------------------------------------
print("A set NIST publishes no hashes for")
d4 = f"{tmp}/dfr"
os.makedirs(f"{d4}/files")
half = len(SITE["/dfr-images/dfr-02-fat.dd.bz2"]) // 2
open(f"{d4}/files/dfr-02-fat.dd.bz2.part", "wb").write(SITE["/dfr-images/dfr-02-fat.dd.bz2"][:half])
json.dump({"etag": '"' + sha1(SITE["/dfr-images/dfr-02-fat.dd.bz2"])[:16] + '"'},
          open(f"{d4}/files/dfr-02-fat.dd.bz2.part.json", "w"))
HITS.clear()
r = nist.fetch("dfr", dest=d4, net=NET, catalog=CAT)
man = json.load(open(r["manifest"]))
by = {f["name"]: f for f in man["files"]}
check("three files: two images and the layout document, from the page's links",
      sorted(by) == ["dfr-01-fat.dd.bz2", "dfr-02-fat.dd.bz2", "layout/setup-july-10-2012.pdf"], str(sorted(by)))
check("none is called verified; all are 'unpublished'",
      r["summary"]["verified"] == 0 and r["summary"]["unpublished"] == 3 and r["ok"])
check("the manifest says in words what that is worth", "do not show" in man["notes"][0])
check("an image is unpacked and its hash taken",
      by["dfr-01-fat.dd.bz2"]["unpacked"][0] == {"path": "unpacked/dfr-01-fat.dd", "size": len(IMG), "sha256": sha256(IMG)})
check("the layout document is kept as it is", by["layout/setup-july-10-2012.pdf"]["role"] == "layout"
      and "unpacked" not in by["layout/setup-july-10-2012.pdf"])
resumed = [h for h in HITS if h[0].endswith("dfr-02-fat.dd.bz2")]
check("an interrupted download carries on from where it stopped",
      resumed == [("/dfr-images/dfr-02-fat.dd.bz2", f"bytes={half}-")]
      and by["dfr-02-fat.dd.bz2"]["sha256"] == sha256(SITE["/dfr-images/dfr-02-fat.dd.bz2"]), str(resumed))
check("a link outside the set's folder is not taken", not any("thing" in n for n in by))

os.remove(f"{d4}/files/dfr-01-fat.dd.bz2")
SITE["/dfr-images/dfr-01-fat.dd.bz2"] = bz2.compress(IMG[:-1] + b"!")
r = nist.fetch("dfr", dest=d4, net=NET, catalog=CAT)
by = {f["name"]: f for f in json.load(open(r["manifest"]))["files"]}
check("a later copy that differs from the first is 'changed', and a problem",
      by["dfr-01-fat.dd.bz2"]["status"] == "changed" and not r["ok"]
      and by["dfr-01-fat.dd.bz2"]["first_sha256"] == sha256(bz2.compress(IMG)))

d5 = f"{tmp}/partfile"
os.makedirs(f"{d5}/files")
open(f"{d5}/files/dfr-02-fat.dd.bz2.part", "wb").write(b"from a file that has since changed")
json.dump({"etag": '"stale"'}, open(f"{d5}/files/dfr-02-fat.dd.bz2.part.json", "w"))
r = nist.fetch("dfr", dest=d5, net=NET, catalog=CAT, only=["dfr-02*"])
by = {f["name"]: f for f in json.load(open(r["manifest"]))["files"]}
check("a part from a file the server has since changed is not built on",
      by["dfr-02-fat.dd.bz2"]["sha256"] == sha256(SITE["/dfr-images/dfr-02-fat.dd.bz2"]))

print("A download that will not unpack; two fetches at once")
SITE["/dfr-images/dfr-01-fat.dd.bz2"] = bz2.compress(IMG)[:-40]
d7 = f"{tmp}/broken"
r = nist.fetch("dfr", dest=d7, net=NET, catalog=CAT)
by = {f["name"]: f for f in json.load(open(r["manifest"]))["files"]}
check("a damaged download is recorded with why it would not unpack, and the fetch goes on",
      "unpack_error" in by["dfr-01-fat.dd.bz2"] and by["dfr-02-fat.dd.bz2"].get("unpacked")
      and not r["ok"] and r["problems"][0]["status"] == "unpack-error", str(r["problems"]))
SITE["/dfr-images/dfr-01-fat.dd.bz2"] = bz2.compress(IMG)
gate, inside = threading.Event(), threading.Event()


class Slow:
    def update(self, stage=None, fraction=None):
        inside.set()
        gate.wait(20)

    def cancelled(self):
        return False


first = threading.Thread(target=lambda: nist.fetch("dfr", dest=f"{tmp}/twice", net=NET, catalog=CAT, job=Slow()))
first.start()
inside.wait(20)
try:
    nist.fetch("dfr", dest=f"{tmp}/twice", net=NET, catalog=CAT)
    check("a second fetch into a folder being fetched is refused", False)
except nist.NistError as exc:
    check("a second fetch into a folder being fetched is refused", "already" in str(exc))
gate.set()
first.join(60)
check("and allowed again once the first has finished",
      nist.fetch("dfr", dest=f"{tmp}/twice", net=NET, catalog=CAT)["ok"])

print("Originals that are archives; pages with one name")
d6 = f"{tmp}/basic"
r = nist.fetch("carving-basic", dest=d6, net=NET, catalog=CAT)
man = json.load(open(r["manifest"]))
by = {f["name"]: f for f in man["files"]}
check("originals are kept by category", "originals/Archive/arc7.zip" in by and "originals/Graphic/a.jpg" in by, str(sorted(by)))
check("an original that is itself an archive is test content: never unpacked",
      "unpacked" not in by["originals/Archive/arc7.zip"]
      and open(f"{d6}/files/originals/Archive/arc7.zip", "rb").read() == ARC)
saved = sorted(p["saved_as"] for p in man["pages"])
check("the two pages called index.html are both saved, and the layout page",
      saved == ["pages/FileCarving_ImageLayouts.htm", "pages/FileCarving_TestFiles_index.html",
                "pages/FileCarving_index.html"], str(saved))

print("Without a connection")
stash = f"{tmp}/stash/deep"
os.makedirs(stash)
open(f"{stash}/dfr-01-fat.dd.bz2", "wb").write(bz2.compress(IMG))
open(f"{tmp}/stash/dfr-test-images.html", "wb").write(SITE["/dfr-test-images.html"])
dead = nist.Net(hosts=("127.0.0.1",), schemes=("http",))
dead.open = lambda *a, **k: (_ for _ in ()).throw(AssertionError("the network was used"))
r = nist.fetch("dfr", dest=f"{tmp}/offline", net=dead, catalog=CAT, local=f"{tmp}/stash")
by = {f["name"]: f for f in json.load(open(r["manifest"]))["files"]}
check("files and the page are taken from a folder, with no connection made",
      by["dfr-01-fat.dd.bz2"]["status"] == "unpublished" and "taken_from" in by["dfr-01-fat.dd.bz2"]["http"])
check("what the folder lacks is said, and the run is not called complete",
      sorted(r["missing_local"]) == ["dfr-02-fat.dd.bz2", "layout/setup-july-10-2012.pdf"] and not r["ok"])

print("Unpacking again, and test files that are PDFs")
r = nist.fetch("dfr", dest=f"{tmp}/later", net=NET, catalog=CAT, only=["dfr-01*"], do_unpack=False)
check("a file can be fetched and left packed", not os.path.exists(f"{tmp}/later/unpacked"))
for what in ("a file fetched without unpacking", "an unpacked image deleted for room"):
    HITS.clear()
    nist.fetch("dfr", dest=f"{tmp}/later", net=NET, catalog=CAT, only=["dfr-01*"])
    check(f"{what} is unpacked when asked for again, and not downloaded again",
          os.path.isfile(f"{tmp}/later/unpacked/dfr-01-fat.dd") and not any(".bz2" in h[0] for h in HITS))
    os.remove(f"{tmp}/later/unpacked/dfr-01-fat.dd")
check("a PDF among the original files is an original, not a layout",
      nist._local_name("/FileCarving/TestFiles/Document/D1.pdf", "original") == ("originals/Document/D1.pdf", "original")
      and nist._local_name("/dfr-images/setup.pdf", "image") == ("layout/setup.pdf", "layout"))

print("A set the examiner downloads and supplies")
OWN = nist.CATALOG["carving-graphic"]["supplied"]["file"]
before = len(HITS)
try:
    nist.fetch("carving-graphic", dest=f"{tmp}/own", net=NET, catalog=CAT)
    check("without the zip, where to get it is said", False)
except nist.NistError as exc:
    check("without the zip, where to get it is said", "cfreds.nist.gov/all/NIST" in str(exc))
os.makedirs(f"{tmp}/hand/deep")
open(f"{tmp}/hand/deep/{OWN}", "wb").write(make_zip([("g/images/a.dd", IMG)]))
r = nist.fetch("carving-graphic", dest=f"{tmp}/own", net=NET, catalog=CAT, local=f"{tmp}/hand")
man = json.load(open(r["manifest"]))
check("the zip is found, hashed and unpacked, and nothing is downloaded",
      r["ok"] and len(HITS) == before and man["files"][0]["unpacked"][0]["sha256"] == sha256(IMG))
check("the manifest does not claim it came from NIST's host",
      man["files"][0]["status"] == "unpublished" and "supplied" in man["notes"][0] and "HTTPS" not in man["notes"][0])

print("Refusals")
for what, call in [
    ("a redirect to another host", lambda: NET.open(B + "redirect-away.html")),
    ("a pattern matching nothing", lambda: nist.fetch("dfr", dest=f"{tmp}/x", net=NET, catalog=CAT, only=["nope*"])),
    ("an unknown data set", lambda: nist.fetch("nope", dest=f"{tmp}/y", net=NET, catalog=CAT)),
]:
    try:
        call()
        check(f"{what} is refused", False)
    except nist.NistError:
        check(f"{what} is refused", True)
signing.generate("Det. Test", passphrase="pw", replace=True)
HITS.clear()
try:
    nist.fetch("dfr", dest=f"{tmp}/z", net=NET, catalog=CAT)
    check("a protected key without its passphrase stops the fetch first", False)
except signing.SigningError:
    check("a protected key without its passphrase stops the fetch first", HITS == [])
server.shutdown()
done()
