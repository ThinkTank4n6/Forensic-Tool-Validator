"""NIST CFReDS test data: fetched, checked, and written down.

Four of NIST's public data sets are known here. One the examiner downloads
and supplies, as NIST keeps it on Google Drive. For the rest, the files to
fetch are read from NIST's own page at the time of the fetch, never from
a list kept in this program, and so are the hashes NIST publishes. The
page itself is saved beside the files with its own hash, so a manifest
can show where every published hash it relied on came from.

What "verified" means here, and what it does not:

- **verified** -- NIST publishes a hash for the file and the file
  downloaded has it. Only the CFTT carving-report downloads have published
  hashes (MD5 and SHA-1).
- **unpublished** -- NIST publishes no hash for the file. Its hashes are
  taken here when it is first downloaded, over HTTPS from NIST's host.
  That shows a later copy is the same file; it does not show the file is
  what NIST published. It is never reported as verified.
- **mismatch** -- the file does not have the hash NIST publishes. It is
  moved to `rejected/` and never unpacked.
- **hash-not-found** -- the data set's page does publish hashes, and none
  was found there for this file. Recorded as a failure, because the usual
  cause is a page this program no longer reads correctly.
- **changed** -- an unpublished file differs from the copy first
  downloaded here.

Downloads go only to NIST's host over HTTPS; a redirect elsewhere is
refused. Archives are unpacked as untrusted data: regular files only,
and nothing outside the folder they are unpacked into.
"""

from __future__ import annotations

import bz2
import datetime as _dt
import fnmatch
import hashlib
import html.parser
import http.client
import json
import os
import re
import shutil
import tarfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from ftv import NAME, paths, signing, version
from ftv.hashing import CHUNK, hash_file

FORMAT = "ftv-dataset/1"
BASE = "https://cfreds-archive.nist.gov/"
NIST_HOSTS = ("cfreds-archive.nist.gov",)
PAGE_LIMIT = 8 * 1024 * 1024
FREE_FLOOR = 512 * 1024 * 1024

CATALOG = {
    "carving-reports": {
        "title": "CFTT file carving test report images (graphic and video)",
        "about": "The dd images NIST's CFTT project used for its published file "
                 "carving test reports, with their layouts, the original files and "
                 "NIST's creation and analysis scripts.",
        "publishes_hashes": True,
        "pages": [
            {"url": BASE + "filecarvingtestreports.html", "role": "archive",
             "links": r"/FileCarvingTestReport/[^/]+\.(?:tbz2|tar\.bz2|zip)$"},
        ],
    },
    "carving-basic": {
        "title": "Basic file carving images, levels L0 to L5",
        "about": "Thirty dd images: graphic, document, archive, audio and video "
                 "files, whole (L0), fragmented in and out of order (L1, L2), with "
                 "missing fragments (L3), nested (L4) and braided (L5); the layout "
                 "page giving each file's sectors; and the original files.",
        "publishes_hashes": False,
        "pages": [
            {"url": BASE + "FileCarving/index.html", "role": "image",
             "links": r"/FileCarving/Images/[^/]+\.dd\.bz2$"},
            {"url": BASE + "FileCarving/ImageLayouts.htm", "role": "layout", "links": None},
            {"url": BASE + "FileCarving/TestFiles/index.html", "role": "original",
             "links": r"/FileCarving/TestFiles/[^/]+/[^/]+\.[A-Za-z0-9]+$"},
        ],
    },
    "dfr": {
        "title": "Deleted file recovery (DFR) images",
        "about": "dd images for testing metadata-based deleted file recovery on "
                 "FAT, exFAT, NTFS, ext and HFS+, and NIST's document describing "
                 "how each was made and where each file's sectors are.",
        "publishes_hashes": False,
        "pages": [
            {"url": BASE + "dfr-test-images.html", "role": "image",
             "links": r"/dfr-images/[^/]+\.(?:dd\.bz2|pdf)$"},
        ],
    },
    "carving-graphic": {
        "title": "File carving graphic files (2023), with HEIC",
        "about": "Eighteen dd images of GIF, HEIC, TIFF, JPG, BMP and PNG pictures, "
                 "each whole on a sector boundary, whole off it, and fragmented; "
                 "NIST's layout document; and the original files. NIST keeps the zip "
                 "on Google Drive, so download it yourself from the links at "
                 "cfreds.nist.gov/all/NIST/FileCarvingGraphicFiles.",
        "publishes_hashes": False,
        "pages": [],
        "supplied": {"file": "file-carving-graphic-files-cftt-test-data.zip",
                     "url": "https://cfreds.nist.gov/all/NIST/FileCarvingGraphicFiles"},
    },
}

STATUS_WORDS = {
    "verified": "matches the hash NIST publishes",
    "unpublished": "NIST publishes no hash; hashes taken here at first download",
    "mismatch": "DOES NOT match the hash NIST publishes",
    "hash-not-found": "no hash found on NIST's page, which publishes them",
    "changed": "differs from the copy first downloaded here",
    "conflict": "NIST's page gives two different hashes for this file",
    "not-fetched": "not downloaded",
}
BAD = ("mismatch", "hash-not-found", "changed", "conflict")

UNPUBLISHED_NOTE = (
    "NIST publishes no hashes for these files. The hashes recorded here were taken "
    "on this machine when each file was first downloaded over HTTPS from NIST's "
    "host. They show that a file has not changed since; they do not show that it "
    "is the file NIST published.")

SUPPLIED_NOTE = (
    "NIST publishes no hash for this file and does not keep it on its own host. It was "
    "downloaded by hand and supplied to this program, which did not see where it came "
    "from. The hashes show that it has not changed since; they do not show that it is "
    "the file NIST published.")


class NistError(Exception):
    pass


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


class _Quiet:
    """Stands in for a job when there is no one watching."""
    def update(self, stage=None, fraction=None):
        pass

    def cancelled(self):
        return False


# -- the network: one host, one scheme, and no way off it ---------------------

class Net:
    def __init__(self, hosts=NIST_HOSTS, schemes=("https",), timeout=60):
        self.hosts = tuple(h.lower() for h in hosts)
        self.schemes = tuple(schemes)
        self.timeout = timeout
        net = self

        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                net.check(newurl)        # a redirect off NIST's host stops here
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        self.opener = urllib.request.build_opener(Stay)

    def check(self, url: str) -> None:
        u = urllib.parse.urlsplit(url)
        if u.scheme not in self.schemes or (u.hostname or "").lower() not in self.hosts:
            raise NistError(f"refused {url}: only {', '.join(self.schemes)} to "
                            f"{', '.join(self.hosts)} is fetched")

    def open(self, url: str, headers: dict | None = None):
        self.check(url)
        req = urllib.request.Request(url, headers={
            "User-Agent": f"ForensicToolValidator/{version()}", **(headers or {})})
        return self.opener.open(req, timeout=self.timeout)


# -- reading NIST's pages -----------------------------------------------------

class _Page(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self.rows: list[list[str]] = []
        self._row = None
        self._cell = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        if tag in ("br", "p", "tr", "li", "div", "table", "h1", "h2", "h3"):
            self._text.append("\n")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        self._text.append(data)

    @property
    def lines(self) -> list[str]:
        return [" ".join(x.split()) for x in "".join(self._text).splitlines() if x.strip()]


_ALGO = {32: "md5", 40: "sha1", 64: "sha256"}
_HEX = re.compile(r"^[0-9a-fA-F]+$")
_FILE = re.compile(r"^[\w.()+ -]*\.[A-Za-z0-9][\w.]*$")
_LINE = re.compile(r"([\w()+-][\w.()+-]*\.[A-Za-z0-9][\w.]*)\W{1,6}"
                   r"([0-9a-fA-F]{64}|[0-9a-fA-F]{40}|[0-9a-fA-F]{32})(?![0-9a-fA-F])")


def parse_page(raw: bytes) -> _Page:
    page = _Page()
    page.feed(raw.decode("utf-8", errors="replace"))
    page.close()
    return page


def published_hashes(page: _Page) -> tuple[dict, set]:
    """({file name, lowercased: {algorithm: hex}}, names NIST's page gives two
    different values for). A table row holding one file name and a value
    that is exactly an MD5, SHA-1 or SHA-256 is a published hash; so is a
    line of text with a file name followed by one."""
    found: dict[str, dict] = {}
    conflicts: set[str] = set()

    def note(name: str, value: str):
        name, value = name.strip().lower(), value.lower()
        algo = _ALGO[len(value)]
        have = found.setdefault(name, {})
        if have.get(algo, value) != value:
            conflicts.add(name)
        have[algo] = value

    in_rows = set()
    for row in page.rows:
        cells = [c.strip() for c in row if c.strip()]
        hexes = [c.replace(" ", "") for c in cells
                 if _HEX.match(c.replace(" ", "")) and len(c.replace(" ", "")) in _ALGO]
        names = [c for c in cells if _FILE.match(c) and not _HEX.match(c.replace(" ", ""))]
        if len(names) == 1 and hexes:
            for h in hexes:
                note(names[0], h)
                in_rows.add((names[0].lower(), h.lower()))
    for line in page.lines:
        for m in _LINE.finditer(line):
            if (m.group(1).lower(), m.group(2).lower()) not in in_rows:
                note(m.group(1), m.group(2))
    return found, conflicts


_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ ()+-]*$")


def _local_name(url_path: str, role: str) -> tuple[str, str] | None:
    """(where the file is kept, its role), or None for a name not kept."""
    parts = [urllib.parse.unquote(p) for p in url_path.split("/") if p]
    if not parts or not all(_SEGMENT.match(p) and ".." not in p for p in parts[-2:]):
        return None
    base = parts[-1]
    if base.lower().endswith(".pdf") and role != "original":   # D1.pdf is a test file
        return f"layout/{base}", "layout"
    if role == "original" and len(parts) >= 2:
        return f"originals/{parts[-2]}/{base}", role
    return base, role


def _page_name(url: str) -> str:
    """A page's saved name, from its whole path: two of NIST's pages are
    both called index.html."""
    return "_".join(p for p in urllib.parse.urlsplit(url).path.split("/") if p)


def dataset_dir(dataset: str, dest: str = "", catalog=None) -> str:
    catalog = CATALOG if catalog is None else catalog
    if dataset not in catalog:
        raise NistError(f"no such data set {dataset!r}; have: {', '.join(catalog)}")
    path = os.path.abspath(dest) if dest else os.path.join(paths.sub("datasets"), dataset)
    os.makedirs(path, exist_ok=True)
    return path


def _find_local(folder: str, base: str) -> str | None:
    for root, _dirs, files in os.walk(folder):
        for name in files:
            if name.lower() == base.lower():
                return os.path.join(root, name)
    return None


def discover(dataset: str, folder: str, net: Net, catalog=CATALOG,
             local: str = "", job=None) -> dict:
    """Read the data set's pages: what there is to fetch, and what hashes
    NIST publishes. Pages are saved under pages/ with their own hashes."""
    job = job or _Quiet()
    ds = catalog[dataset]
    pages_dir = os.path.join(folder, "pages")
    os.makedirs(pages_dir, exist_ok=True)
    pages, files, published, conflicts, refused = [], {}, {}, set(), []
    for pg in ds["pages"]:
        url = pg["url"]
        base = _page_name(url)
        job.update(f"Reading NIST's page {base}")
        saved = _find_local(local, base) if local else None
        if saved:
            with open(saved, "rb") as fh:
                raw = fh.read(PAGE_LIMIT)
            how = f"a saved copy, {saved}"
        else:
            try:
                with net.open(url) as resp:
                    raw = resp.read(PAGE_LIMIT)
            except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
                hint = (f" Save the page as {base} into {local} to work without a "
                        f"connection." if local else "")
                raise NistError(f"could not read {url}: {exc}.{hint}") from None
            how = "fetched"
        with open(os.path.join(pages_dir, base), "wb") as fh:
            fh.write(raw)
        pages.append({"url": url, "role": pg["role"], "saved_as": f"pages/{base}",
                      "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw),
                      "retrieved": now(), "how": how})
        page = parse_page(raw)
        hashes, clash = published_hashes(page)
        conflicts |= clash
        for name, values in hashes.items():
            have = published.setdefault(name, {"page": url})
            for algo, value in values.items():
                if have.get(algo, value) != value:
                    conflicts.add(name)
                have[algo] = value
        if not pg.get("links"):
            continue
        wanted = re.compile(pg["links"])
        for href in page.hrefs:
            full = urllib.parse.urldefrag(urllib.parse.urljoin(url, href.strip()))[0]
            u = urllib.parse.urlsplit(full)
            if not wanted.search(u.path):
                continue
            try:
                net.check(full)
            except NistError:
                refused.append(full)
                continue
            named = _local_name(u.path, pg["role"])
            if named is None:
                refused.append(full)
                continue
            rel, role = named
            if rel in files and files[rel]["url"] != full:
                raise NistError(f"two different links on NIST's pages would both be "
                                f"kept as {rel}: {files[rel]['url']} and {full}")
            files[rel] = {"name": rel, "url": full, "role": role, "listed_on": url}
    if own := ds.get("supplied"):
        files[own["file"]] = {"name": own["file"], "url": own["url"], "role": "archive",
                              "listed_on": own["url"]}
    return {"pages": pages, "files": files, "published": published,
            "conflicts": conflicts, "refused": sorted(set(refused))}


# -- downloading --------------------------------------------------------------

def _download(net: Net, url: str, dest: str, job, label: str, span=(0.0, 1.0)) -> dict:
    part, meta_path = dest + ".part", dest + ".part.json"
    last_error = None
    for _attempt in range(4):
        have = os.path.getsize(part) if os.path.isfile(part) else 0
        meta = paths.read_json(meta_path, {}) if have else {}
        headers = {}
        # If-Range: the server resumes only if the file is still the one the
        # first part came from; otherwise it sends the whole file again.
        validator = meta.get("etag") or meta.get("last_modified")
        if have and validator:
            headers = {"Range": f"bytes={have}-", "If-Range": validator}
        else:
            have = 0
        try:
            resp = net.open(url, headers)
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and have:
                os.remove(part)
                continue
            raise NistError(f"NIST's server answered {exc.code} for {url}") from None
        except (urllib.error.URLError, OSError) as exc:
            last_error = exc
            continue
        try:
            with resp:
                if have and resp.status != 206:
                    have = 0
                length = resp.headers.get("Content-Length")
                total = have + int(length) if length and length.isdigit() else None
                if total and shutil.disk_usage(os.path.dirname(dest)).free < (total - have) + FREE_FLOOR:
                    raise NistError(f"not enough free space for {label} "
                                    f"({total:,} bytes) in {os.path.dirname(dest)}")
                info = {"etag": resp.headers.get("ETag") or "",
                        "last_modified": resp.headers.get("Last-Modified") or ""}
                paths.write_json(meta_path, info)
                done = have
                with open(part, "ab" if have else "wb") as out:
                    while True:
                        if job.cancelled():
                            raise InterruptedError("cancelled")
                        block = resp.read(1024 * 1024)
                        if not block:
                            break
                        out.write(block)
                        done += len(block)
                        share = done / total if total else 0
                        job.update(f"Downloading {label} ({done // (1 << 20):,} MB"
                                   + (f" of {total // (1 << 20):,}" if total else "") + ")",
                                   span[0] + (span[1] - span[0]) * share)
            if total is not None and done != total:
                last_error = NistError(f"the connection ended at {done:,} of {total:,} bytes")
                continue
            os.replace(part, dest)
            os.remove(meta_path)
            return info
        except (http.client.HTTPException, ConnectionError, TimeoutError) as exc:
            last_error = exc
    raise NistError(f"could not download {url}: {last_error}. What arrived is kept, "
                    f"and the next fetch carries on from it.")


# -- unpacking, as untrusted data ---------------------------------------------

def _safe_rel(name: str) -> str | None:
    name = name.replace("\\", "/")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if (not parts or name.startswith("/") or ".." in parts
            or re.match(r"^[A-Za-z]:", parts[0])):
        return None
    return os.path.join(*parts)


def _copy_out(src, target: str, job) -> dict:
    os.makedirs(os.path.dirname(target), exist_ok=True)
    digest, size = hashlib.sha256(), 0
    with open(target, "wb") as out:
        while True:
            if job.cancelled():
                raise InterruptedError("cancelled")
            block = src.read(CHUNK)
            if not block:
                break
            if shutil.disk_usage(os.path.dirname(target)).free < FREE_FLOOR:
                raise NistError(f"the disk filled while unpacking into {os.path.dirname(target)}")
            out.write(block)
            digest.update(block)
            size += len(block)
    return {"size": size, "sha256": digest.hexdigest()}


def unpack(path: str, folder: str, rel: str, job=None) -> tuple[list, list]:
    """Unpack one download under folder/unpacked/. Returns (members, skipped).
    Only regular files are written, and only inside that folder."""
    job = job or _Quiet()
    root = os.path.join(folder, "unpacked")
    base = os.path.basename(rel)
    low = base.lower()
    members, skipped = [], []

    def keep(member_name: str, src, under: str):
        safe = _safe_rel(member_name)
        if safe is None:
            skipped.append({"name": member_name, "why": "its path leaves the folder"})
            return
        out_rel = os.path.join(under, safe)
        try:
            got = _copy_out(src, os.path.join(root, out_rel), job)
        except OSError as exc:
            skipped.append({"name": member_name, "why": f"could not be written: {exc}"})
            return
        members.append({"path": "unpacked/" + out_rel.replace(os.sep, "/"), **got})

    job.update(f"Unpacking {base}")
    if low.endswith((".tbz2", ".tar.bz2", ".tar", ".tgz", ".tar.gz")):
        under = re.sub(r"\.(tbz2|tar\.bz2|tar|tgz|tar\.gz)$", "", base, flags=re.I)
        with tarfile.open(path, "r:*") as tf:
            for m in tf:
                if not m.isreg():
                    if not m.isdir():
                        skipped.append({"name": m.name, "why": "not a regular file"})
                    continue
                keep(m.name, tf.extractfile(m), under)
    elif low.endswith(".zip"):
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    skipped.append({"name": info.filename, "why": "a symbolic link"})
                    continue
                with zf.open(info) as src:
                    keep(info.filename, src, base[:-4])
    elif low.endswith(".bz2"):
        with bz2.open(path, "rb") as src:
            keep(base[:-4], src, "")
    return members, skipped


# -- the manifest ---------------------------------------------------------------

def manifest_path(folder: str) -> str:
    return os.path.join(folder, "dataset.json")


def load_manifest(folder: str) -> dict | None:
    return paths.read_json(manifest_path(folder), None)


def _summary(files: list) -> dict:
    out = {k: 0 for k in STATUS_WORDS}
    for f in files:
        out[f["status"]] = out.get(f["status"], 0) + 1
    out["files"] = len(files)
    out["problems"] = sum(out[k] for k in BAD)
    return out


def _write(folder: str, man: dict, passphrase: str, sign: bool) -> dict:
    man = {k: v for k, v in man.items() if k != "signature"}
    man["updated"] = now()
    man["summary"] = _summary(man["files"])
    if sign and signing.key_info():
        man = signing.sign(man, passphrase)
    paths.write_json(manifest_path(folder), man)
    return man


def _judge(entry: dict, hashes: dict, pub: dict | None, conflict: bool,
           publishes: bool, before: dict | None) -> None:
    entry.update(size=hashes["size"], md5=hashes["md5"], sha1=hashes["sha1"],
                 sha256=hashes["sha256"])
    entry["published"] = {k: v for k, v in (pub or {}).items() if k in _ALGO.values()}
    entry["published_on"] = (pub or {}).get("page", "")
    if conflict:
        entry["status"] = "conflict"
    elif entry["published"]:
        ok = all(hashes[a] == v for a, v in entry["published"].items())
        entry["status"] = "verified" if ok else "mismatch"
    elif publishes:
        entry["status"] = "hash-not-found"
    elif before and before.get("first_sha256", hashes["sha256"]) != hashes["sha256"]:
        entry["status"] = "changed"
    else:
        entry["status"] = "unpublished"
    entry["first_sha256"] = (before or {}).get("first_sha256") or hashes["sha256"]
    entry["first_downloaded"] = (before or {}).get("first_downloaded") or now()


_BUSY: set[str] = set()
_BUSY_LOCK = threading.Lock()


def fetch(dataset: str, only=None, dest: str = "", do_unpack: bool = True,
          recheck: bool = False, local: str = "", passphrase: str = "",
          job=None, net: Net | None = None, catalog=CATALOG) -> dict:
    """Fetch a data set (or the files matching `only`), check each file, and
    write dataset.json. With `local`, files and pages already downloaded
    into that folder are used instead of the network."""
    folder = dataset_dir(dataset, dest, catalog)
    key = os.path.normcase(folder)
    # Two fetches into one folder would append to each other's part files.
    with _BUSY_LOCK:
        if key in _BUSY:
            raise NistError(f"{dataset} is already being fetched into {folder}")
        _BUSY.add(key)
    try:
        return _fetch(dataset, folder, only, do_unpack, recheck, local, passphrase,
                      job or _Quiet(), net, catalog)
    finally:
        with _BUSY_LOCK:
            _BUSY.discard(key)


def _fetch(dataset, folder, only, do_unpack, recheck, local, passphrase, job, net,
           catalog) -> dict:
    if signing.key_info():
        signing.check_passphrase(passphrase)       # fail now, not after 40 GB
    net = net or Net()
    ds = catalog[dataset]
    if local and not os.path.isdir(local):
        raise NistError(f"{local} is not a folder")
    found = discover(dataset, folder, net, catalog, local, job)
    patterns = [p for p in (only or []) if p.strip()]

    def wanted(rel: str) -> bool:
        return not patterns or any(fnmatch.fnmatch(rel.lower(), p.lower())
                                   or fnmatch.fnmatch(os.path.basename(rel).lower(), p.lower())
                                   for p in patterns)

    old = load_manifest(folder) or {}
    before = {f["name"]: f for f in old.get("files", [])}
    man = {
        "format": FORMAT, "dataset": dataset, "title": ds["title"], "about": ds["about"],
        "source": "NIST CFReDS (Computer Forensic Reference Data Sets)",
        "nist_publishes_hashes": bool(ds["publishes_hashes"]),
        "created": old.get("created") or now(),
        "harness": {"name": NAME, "version": version()},
        "pages": found["pages"], "links_refused": found["refused"],
        "notes": [] if ds["publishes_hashes"] else
                 [SUPPLIED_NOTE if ds.get("supplied") else UNPUBLISHED_NOTE],
        "files": [],
    }
    todo = sorted(found["files"])
    picked = [r for r in todo if wanted(r)]
    if patterns and not picked:
        raise NistError(f"nothing on NIST's pages matches {', '.join(patterns)}; "
                        f"`ftv nist files {dataset}` lists what is there")
    missing_local = []
    for i, rel in enumerate(todo):
        link = found["files"][rel]
        prev = before.get(rel)
        entry = {**link}
        target = os.path.join(folder, "files", rel.replace("/", os.sep))
        span = (picked.index(rel) / len(picked), (picked.index(rel) + 1) / len(picked)) \
            if rel in picked else (0, 0)
        if rel not in picked:
            # Not asked for this time: what is already known about it is kept.
            man["files"].append(prev if prev and prev.get("status") != "not-fetched"
                                else {**entry, "status": "not-fetched"})
            continue
        base = os.path.basename(rel)
        exists = os.path.isfile(target)
        # Only NIST's own packaging is unpacked. The original test files
        # include archives (arc4.tar, arc7.zip); those are the test
        # content and stay exactly as they are.
        packed = (do_unpack and entry["role"] in ("image", "archive")
                  and base.lower().endswith((".bz2", ".tbz2", ".zip")))
        settled = (exists and prev and prev.get("status") in ("verified", "unpublished")
                   and os.path.getsize(target) == prev.get("size")
                   # Fetched without unpacking, or unpacked and since deleted
                   # for room: asked for again, it is unpacked again.
                   and (not packed or prev.get("unpacked") and all(
                       os.path.isfile(os.path.join(folder, *m["path"].split("/")))
                       for m in prev["unpacked"])))
        if settled and not recheck:
            man["files"].append(prev)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if exists:
            # Already here: judged as it stands, never quietly replaced. A file
            # that has changed is reported, not downloaded over.
            entry["http"] = (prev or {}).get("http", {})
        elif local:
            src = _find_local(local, base)
            if not src:
                missing_local.append(rel)
                man["files"].append(prev or {**entry, "status": "not-fetched"})
                continue
            job.update(f"Copying {base}", span[0])
            shutil.copyfile(src, target)
            entry["http"] = {"taken_from": src}
        elif ds.get("supplied"):
            raise NistError(f"NIST does not keep {base} on its own host. Download it from "
                            f"{link['url']} and give the folder it is in.")
        else:
            entry["http"] = _download(net, link["url"], target, job, base,
                                      (span[0], span[0] + (span[1] - span[0]) * 0.8))
        job.update(f"Hashing {base}", span[0] + (span[1] - span[0]) * 0.85)
        hashes = hash_file(target, cancelled=job.cancelled)
        pub = found["published"].get(base.lower())
        _judge(entry, hashes, pub, base.lower() in found["conflicts"],
               bool(ds["publishes_hashes"]), prev)
        entry["checked"] = now()
        if entry["status"] in ("mismatch", "conflict"):
            # Kept for whoever looks into it, where nothing will use it.
            away = os.path.join(folder, "rejected", base)
            os.makedirs(os.path.dirname(away), exist_ok=True)
            os.replace(target, away)
            entry["moved_to"] = f"rejected/{base}"
        elif packed and entry["status"] in ("verified", "unpublished"):
            try:
                entry["unpacked"], entry["unpack_skipped"] = unpack(target, folder, rel, job)
            except InterruptedError:
                raise
            except (tarfile.TarError, zipfile.BadZipFile, EOFError, OSError, NistError) as exc:
                # The download is what it is; that it will not unpack is said,
                # and counted, rather than ending the fetch.
                entry["unpack_error"] = str(exc) or exc.__class__.__name__
        elif prev and prev.get("unpacked"):
            entry["unpacked"] = prev["unpacked"]
        man["files"].append(entry)
        # Written after every file: an interrupted fetch keeps what it checked.
        partial = dict(man, files=man["files"] + [
            before.get(r) or {**found["files"][r], "status": "not-fetched"} for r in todo[i + 1:]])
        _write(folder, partial, passphrase, sign=False)
    man = _write(folder, man, passphrase, sign=True)
    s = man["summary"]
    return {"folder": folder, "manifest": manifest_path(folder), "summary": s,
            "signed": bool(man.get("signature")), "missing_local": missing_local,
            "problems": [{"name": f["name"], "status": f["status"],
                          "why": STATUS_WORDS[f["status"]]}
                         for f in man["files"] if f["status"] in BAD]
                        + [{"name": f["name"], "status": "unpack-error",
                            "why": f"could not be unpacked: {f['unpack_error']}"}
                           for f in man["files"] if f.get("unpack_error")],
            "ok": s["problems"] == 0 and not missing_local
                  and not any(f.get("unpack_error") for f in man["files"])}


def verify(dataset: str, dest: str = "", job=None, catalog=CATALOG) -> dict:
    """Hash every file again and compare with the manifest: the downloads,
    NIST's published hashes as recorded, what was unpacked, and the saved
    pages. Also checks the manifest's signature."""
    job = job or _Quiet()
    folder = dataset_dir(dataset, dest, catalog)
    man = load_manifest(folder)
    if not man:
        raise NistError(f"{folder} holds no dataset.json; fetch the data set first")
    problems, checked = [], 0
    kept = [f for f in man["files"] if f.get("sha256")]
    for i, f in enumerate(kept):
        job.update(f"Checking {os.path.basename(f['name'])}", i / max(1, len(kept)))
        if f["status"] in BAD:
            problems.append(f"{f['name']}: {STATUS_WORDS[f['status']]}")
            continue
        path = os.path.join(folder, "files", f["name"].replace("/", os.sep))
        if not os.path.isfile(path):
            problems.append(f"{f['name']}: the file is gone")
            continue
        h = hash_file(path, cancelled=job.cancelled)
        checked += 1
        if h["sha256"] != f["sha256"]:
            problems.append(f"{f['name']}: changed since the manifest was written")
        for algo, value in (f.get("published") or {}).items():
            if h[algo] != value:
                problems.append(f"{f['name']}: no longer matches NIST's published {algo.upper()}")
        for m in f.get("unpacked") or []:
            mp = os.path.join(folder, m["path"].replace("/", os.sep))
            if not os.path.isfile(mp):
                problems.append(f"{m['path']}: the unpacked file is gone")
            elif hash_file(mp, cancelled=job.cancelled)["sha256"] != m["sha256"]:
                problems.append(f"{m['path']}: changed since it was unpacked")
    for pg in man.get("pages", []):
        pp = os.path.join(folder, pg["saved_as"].replace("/", os.sep))
        if not os.path.isfile(pp):
            problems.append(f"{pg['saved_as']}: the saved page is gone")
        else:
            with open(pp, "rb") as fh:
                if hashlib.sha256(fh.read()).hexdigest() != pg["sha256"]:
                    problems.append(f"{pg['saved_as']}: the saved page has changed")
    sig = signing.verify(man) if man.get("signature") else {"valid": None,
                                                          "reason": "the manifest is not signed"}
    if sig["valid"] is False:
        problems.append(f"dataset.json: {sig['reason']}")
    return {"folder": folder, "checked": checked, "problems": problems,
            "ok": not problems, "signature": sig, "summary": man.get("summary")}


def status(catalog=CATALOG) -> list[dict]:
    out = []
    for key, ds in catalog.items():
        folder = os.path.join(paths.sub("datasets"), key)
        man = load_manifest(folder) if os.path.isdir(folder) else None
        out.append({"id": key, "title": ds["title"], "about": ds["about"],
                    "publishes_hashes": ds["publishes_hashes"],
                    "supplied": (ds.get("supplied") or {}).get("file", ""),
                    "pages": [p["url"] for p in ds["pages"]], "folder": folder,
                    "summary": (man or {}).get("summary"),
                    "updated": (man or {}).get("updated"),
                    "signed": bool((man or {}).get("signature"))})
    return out


def listing(dataset: str, net: Net | None = None, catalog=CATALOG) -> dict:
    """What NIST's pages offer for a data set, without downloading it."""
    folder = dataset_dir(dataset, "", catalog)
    found = discover(dataset, folder, net or Net(), catalog)
    return {"files": [{**f, "published": {k: v for k, v in
                                           found["published"].get(os.path.basename(f["name"]).lower(), {}).items()
                                           if k != "page"}}
                      for _r, f in sorted(found["files"].items())],
            "refused": found["refused"]}
