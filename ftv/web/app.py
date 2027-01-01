"""The interface: a Flask application on this machine only.

It runs programs, so it is guarded as such. It listens on 127.0.0.1 alone;
every request must name this machine as its host (a web page elsewhere
cannot reach it by a DNS name that points here); and every API call must
carry a token made when the program starts and written only into the page
it serves, so another site open in the same browser cannot drive it.
"""

from __future__ import annotations

import os
import secrets
import string
import subprocess
import sys
import threading
import webbrowser

from flask import Flask, abort, jsonify, request, send_file

from ftv import NAME, jobs, nist, nistref, paths, profiles, record, reference, runner, signing, version

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "ui")
TOKEN = secrets.token_urlsafe(24)
PORT = 8790

app = Flask(__name__)


def _page() -> str:
    def read(name):
        with open(os.path.join(UI, name), encoding="utf-8") as fh:
            return fh.read()
    page = read("page.html")
    return (page.replace("{styles}", read("styles.css"))
                .replace("{script}", read("app.js"))
                .replace("__TOKEN__", TOKEN)
                .replace("__RELEASE__", "v" + version())
                .replace("__NAME__", NAME))


@app.before_request
def guard():
    host = (request.host or "").split(":")[0].lower()
    if host not in ("127.0.0.1", "localhost"):
        abort(403)
    if request.path in ("/", "/favicon.ico"):
        return
    given = request.headers.get("X-FTV-Token") or request.args.get("t")
    if not given or not secrets.compare_digest(given, TOKEN):
        abort(403)


@app.after_request
def no_cache(resp):
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    return resp


@app.errorhandler(Exception)
def failed(exc):
    from werkzeug.exceptions import HTTPException
    if isinstance(exc, HTTPException):
        return jsonify(error=exc.description), exc.code
    return jsonify(error=str(exc) or exc.__class__.__name__), 400


def body() -> dict:
    return request.get_json(silent=True) or {}


@app.get("/favicon.ico")
def favicon():
    return "", 204


@app.get("/")
def index():
    return _page()


@app.get("/api/state")
def state():
    entries = record.log_entries()
    return jsonify(
        name=NAME, version=version(), data_dir=paths.data_dir(),
        settings=paths.settings(), key=signing.key_info(),
        signing_available=signing.AVAILABLE,
        references=reference.listing(), tools=profiles.listing(),
        presets=profiles.PRESETS, log=list(reversed(entries))[:300],
        jobs=jobs.running(), states=reference.STATE_WORDS, platform=os.name)


@app.post("/api/settings")
def settings():
    paths.save_settings(body())
    return jsonify(ok=True, settings=paths.settings())


# -- browsing for a path -------------------------------------------------------

def _roots() -> list[str]:
    if os.name == "nt":
        return [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    return ["/", os.path.expanduser("~")]


@app.get("/api/browse")
def browse():
    path = request.args.get("path") or os.path.expanduser("~")
    path = os.path.abspath(path)
    if os.path.isfile(path):
        path = os.path.dirname(path)
    dirs, files = [], []
    try:
        with os.scandir(path) as it:
            for e in it:
                if e.name.startswith((".", "$")):
                    continue
                try:
                    if e.is_dir():
                        dirs.append(e.name)
                    elif e.is_file():
                        files.append({"name": e.name, "size": e.stat().st_size})
                except OSError:
                    continue
    except OSError as exc:
        return jsonify(error=f"cannot open {path}: {exc.strerror or exc}"), 400
    parent = os.path.dirname(path)
    return jsonify(path=path, parent=parent if parent != path else "",
                   dirs=sorted(dirs, key=str.lower),
                   files=sorted(files, key=lambda f: f["name"].lower()),
                   roots=_roots())


@app.post("/api/mkdir")
def mkdir():
    b = body()
    parent, name = b.get("parent", ""), (b.get("name") or "").strip()
    if not name or any(c in name for c in '\\/:*?"<>|'):
        return jsonify(error="give the folder a name without \\ / : * ? \" < > |"), 400
    target = os.path.join(parent, name)
    os.makedirs(target, exist_ok=False)
    return jsonify(path=target)


@app.post("/api/open")
def open_path():
    """Show a folder or file with the system's own program."""
    path = body().get("path", "")
    if not os.path.exists(path):
        return jsonify(error=f"{path} is not there"), 400
    if os.name == "nt":
        os.startfile(path)  # noqa: S606 - the examiner asked for it
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    return jsonify(ok=True)


# -- reference sets ------------------------------------------------------------

def _creator() -> str:
    return paths.settings().get("examiner", "")


@app.post("/api/references/build")
def ref_build():
    b = body()
    filesystem = b.get("filesystem") or "FAT32"
    if filesystem not in reference.BUILDERS:
        return jsonify(error=f"no {filesystem} builder"), 400
    name = (b.get("name") or "").strip() or f"{filesystem} reference (built)"
    folder = (b.get("folder") or "").strip() or reference.default_folder(name)
    size = int(b.get("size_mb") or 64)
    part = bool(b.get("partitioned", True))

    def work(job):
        job.update("Building the image and its media", 0.1)
        ref = reference.build_image(folder, name=name, size_mb=size,
                                    partitioned=part, creator=_creator(), filesystem=filesystem,
                                    media_dir=(b.get("media_dir") or "").strip())
        reference.remember(ref["_path"])
        return reference.summary(ref)
    return jsonify(job=jobs.start("build", f"Building {name}", work).view())


@app.post("/api/references/seed")
def ref_seed():
    b = body()
    seed = (b.get("seed") or "").strip()
    name = (b.get("name") or "").strip() or "Seeded drive"
    folder = (b.get("folder") or "").strip() or reference.default_folder(name)

    def work(job):
        job.update("Hashing the seed files", 0.2)
        ref = reference.from_seed(folder, seed, name, creator=_creator(),
                                  description=b.get("description", ""))
        reference.remember(ref["_path"])
        return reference.summary(ref)
    return jsonify(job=jobs.start("seed", f"Making {name}", work).view())


@app.post("/api/references/attach")
def ref_attach():
    b = body()
    ref = reference.load(b.get("path", ""))
    image = (b.get("image") or "").strip()
    size = os.path.getsize(image) if os.path.isfile(image) else 1

    def work(job):
        done = [0]

        def prog(n):
            done[0] += n
            job.update(f"Hashing the image ({done[0] * 100 // size}%)", done[0] / size)
        reference.attach_image(ref, image, filesystem=b.get("filesystem", ""),
                               progress=prog)
        return reference.summary(ref)
    return jsonify(job=jobs.start("attach", "Hashing the image", work).view())


@app.post("/api/references/open")
def ref_open():
    path = (body().get("path") or "").strip()
    ref = reference.load(path)
    reference.remember(ref["_path"])
    return jsonify(reference=reference.summary(ref))


@app.post("/api/references/forget")
def ref_forget():
    reference.forget(body().get("path", ""))
    return jsonify(ok=True)


@app.get("/api/references/detail")
def ref_detail():
    ref = reference.load(request.args.get("path", ""))
    out = {k: v for k, v in ref.items() if not k.startswith("_")}
    out["summary"] = reference.summary(ref)
    out["has_content"] = {e["sha256"]: bool(reference.content_path(ref, e["sha256"]))
                          for e in ref.get("expected", [])}
    return jsonify(reference=out)


@app.post("/api/references/update")
def ref_update():
    b = body()
    ref = reference.load(b.get("path", ""))
    for key in ("name", "description", "filesystem"):
        if key in b:
            ref[key] = str(b[key]).strip()
    if "acceptance" in b:
        acc = {}
        for state, v in (b["acceptance"] or {}).items():
            if state not in reference.STATES:
                continue
            if v in (None, ""):
                acc[state] = None
            else:
                v = float(v)
                if not 0 <= v <= 100:
                    return jsonify(error="a criterion is a percent from 0 to 100"), 400
                acc[state] = v
        ref["acceptance"] = acc
    if b.get("states"):
        # A built set's states are facts of how it was made; only a seeded
        # drive's are the examiner's to say, as only they know what they did.
        if ref.get("how_built") != "seeded drive":
            return jsonify(error="the files on a built or NIST image are where they were "
                                 "put; their states cannot be changed"), 400
        for e in ref["expected"]:
            s = b["states"].get(e["sha256"])
            if s in reference.STATES:
                e["state"] = s
    reference.save(ref)
    return jsonify(ok=True, summary=reference.summary(ref))


@app.post("/api/references/verify")
def ref_verify():
    ref = reference.load(body().get("path", ""))
    size = (ref.get("source") or {}).get("size") or 1

    def work(job):
        done = [0]

        def prog(n):
            done[0] += n
            job.update(f"Hashing the image ({done[0] * 100 // size}%)", done[0] / size)
        return reference.verify_source(ref, progress=prog, cancelled=job.cancelled)
    return jsonify(job=jobs.start("verify", "Checking the image", work).view())


# -- NIST test data -------------------------------------------------------------

@app.get("/api/nist/state")
def nist_state():
    return jsonify(datasets=nist.status(), words=nist.STATUS_WORDS)


@app.post("/api/nist/fetch")
def nist_fetch():
    b = body()
    dataset = b.get("dataset", "")
    if dataset not in nist.CATALOG:
        return jsonify(error="no such data set"), 400
    only = [p.strip() for p in str(b.get("only") or "").replace(",", " ").split() if p.strip()]
    job = jobs.start("nist", f"Fetching {dataset}", lambda j: nist.fetch(
        dataset, only=only, recheck=bool(b.get("recheck")), local=(b.get("local") or "").strip(),
        passphrase=b.get("passphrase") or "", job=j))
    return jsonify(job=job.view())


@app.post("/api/nist/reference")
def nist_reference():
    b = body()
    dataset = b.get("dataset", "")
    if dataset not in nist.CATALOG:
        return jsonify(error="no such data set"), 400
    only = str(b.get("only") or "").replace(",", " ").split()

    def work(job):
        got = nistref.build(dataset, only=only, creator=paths.settings()["examiner"], job=job)
        for r in got["made"]:
            reference.remember(r["path"])
        return got
    return jsonify(job=jobs.start("nist", f"Making reference sets from {dataset}", work).view())


@app.post("/api/nist/verify")
def nist_verify():
    dataset = body().get("dataset", "")
    if dataset not in nist.CATALOG:
        return jsonify(error="no such data set"), 400
    job = jobs.start("nist", f"Checking {dataset}", lambda j: nist.verify(dataset, job=j))
    return jsonify(job=job.view())


# -- tools --------------------------------------------------------------------

@app.post("/api/tools/save")
def tool_save():
    return jsonify(tool=profiles.save(body()))


@app.post("/api/tools/delete")
def tool_delete():
    profiles.delete(body().get("id", ""))
    return jsonify(ok=True)


@app.post("/api/tools/test")
def tool_test():
    p = profiles.clean(body())
    program = profiles.resolve_program(p["program"]) if p["kind"] == "command" else None
    if p["kind"] == "command" and not program:
        return jsonify(error=f"cannot find the program {p['program']!r}"), 400
    found, text = runner.ask_version(p)
    return jsonify(program=program, version=found, output=text)


# -- runs ---------------------------------------------------------------------

@app.post("/api/runs/start")
def run_start():
    b = body()
    s = paths.settings()
    p = profiles.get(b.get("tool", ""))
    args = dict(manual_output=(b.get("manual_output") or "").strip(),
                stated_version=b.get("stated_version") or "",
                examiner=(b.get("examiner") or s["examiner"]).strip(),
                agency=(b.get("agency") or s["agency"]).strip(),
                note=b.get("note") or "", rehash_after=bool(b.get("rehash_after", True)),
                passphrase=b.get("passphrase") or "")
    ref_path = b.get("reference", "")
    job = jobs.start("run", f"Validating {p['name']}",
                     lambda j: runner.run(j, ref_path, p["id"], **args))
    return jsonify(job=job.view())


@app.get("/api/jobs/<job_id>")
def job_view(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify(error="no such job"), 404
    return jsonify(job=job.view())


@app.post("/api/jobs/<job_id>/cancel")
def job_cancel(job_id):
    job = jobs.get(job_id)
    if job:
        job.cancel()
    return jsonify(ok=True)


# -- records ------------------------------------------------------------------

def _entry(seq: int) -> dict:
    for e in record.log_entries():
        if e.get("seq") == seq:
            return e
    abort(404)


# -- the manual -----------------------------------------------------------------

DOCS = {"manual": "MANUAL.md", "method": "METHOD.md"}


def doc_path(name: str) -> str | None:
    """A document beside the package (the Windows build puts them there),
    or in the source tree."""
    pkg = os.path.dirname(HERE)
    root = os.path.dirname(pkg)
    for folder in (pkg, root, os.path.join(root, "docs")):
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            return path
    return None


@app.get("/docs/<name>")
def show_doc(name):
    filename = DOCS.get(name)
    path = doc_path(filename) if filename else None
    if not path:
        abort(404)
    from ftv.web.markdown import page
    with open(path, encoding="utf-8") as fh:
        return page(fh.read(), NAME, "v" + version())


@app.get("/runs/<int:seq>/report")
def run_report(seq):
    path = os.path.join(_entry(seq)["folder"], "report.html")
    if not os.path.isfile(path):
        abort(404)
    return send_file(path, mimetype="text/html")


@app.get("/runs/<int:seq>/record")
def run_record(seq):
    path = os.path.join(_entry(seq)["folder"], "record.json")
    if not os.path.isfile(path):
        abort(404)
    return send_file(path, mimetype="application/json", as_attachment=True,
                     download_name=f"record-{seq}.json")


@app.post("/api/verify")
def verify():
    path = (body().get("path") or "").strip()
    rec = record.read_any(path)
    v = signing.verify(rec)
    t = rec.get("tool") or {}
    return jsonify(result=v, record={
        "tool": t.get("name"), "version": t.get("reported_version") or t.get("stated_version"),
        "reference": (rec.get("reference") or {}).get("name"),
        "outcome": rec.get("outcome"), "created": rec.get("created"),
        "examiner": rec.get("examiner"), "totals": (rec.get("results") or {}).get("totals")})


@app.post("/api/log/check")
def log_check():
    return jsonify(check=record.check_log())


@app.post("/api/keys/generate")
def key_generate():
    b = body()
    owner = (b.get("owner") or "").strip()
    if not owner:
        return jsonify(error="say whose key this is"), 400
    return jsonify(key=signing.generate(owner, b.get("passphrase") or "",
                                        replace=bool(b.get("replace"))))


@app.get("/keys/public.pem")
def key_public():
    info = signing.key_info()
    if not info:
        abort(404)
    return send_file(info["public_pem_path"], mimetype="application/x-pem-file",
                     as_attachment=True, download_name="ftv_public_key.pem")


def serve(port: int = PORT, open_browser: bool = True) -> None:
    url = f"http://127.0.0.1:{port}/"
    print(f"{NAME} v{version()} at {url}  (Ctrl-C to stop)")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        from waitress import serve as wserve
        wserve(app, host="127.0.0.1", port=port, threads=8)
    except ImportError:
        app.run(host="127.0.0.1", port=port, threaded=True, use_reloader=False)
