"""The interface's server: guarded, and every call the page makes answers.

It runs programs, so: no token, no answer; a request naming another host
(DNS rebinding) is refused; and the page's token is the server's. Then
every endpoint app.js calls is found in the routes -- FME shipped buttons
that called nothing -- and a set is built and a run made through the API.
"""

import os
import re
import sys
import time

from _util import ROOT, check, done, workdir

tmp = workdir("ftv-web")
print("test_web: the server is guarded and complete")

from ftv.web import app as web

c = web.app.test_client()
H = {"X-FTV-Token": web.TOKEN}

page = c.get("/")
check("the page is served without a token", page.status_code == 200)
html = page.get_data(as_text=True)
check("the page carries this launch's token", web.TOKEN in html)
check("the page is assembled (no placeholders left)",
      "{styles}" not in html and "{script}" not in html and "__RELEASE__" not in html)
check("an API call without the token is refused", c.get("/api/state").status_code == 403)
check("an API call with a wrong token is refused",
      c.get("/api/state", headers={"X-FTV-Token": "x" * 32}).status_code == 403)
check("a request naming another host is refused",
      c.get("/", headers={"Host": "evil.example:8790"}).status_code == 403)
check("a POST without the token is refused",
      c.post("/api/tools/save", json={"name": "x"}).status_code == 403)
check("a report link needs the token too", c.get("/runs/1/report").status_code == 403)
check("pages may not be framed", page.headers.get("X-Frame-Options") == "DENY")

with open(os.path.join(ROOT, "ftv", "web", "ui", "app.js"), encoding="utf-8") as fh:
    js = fh.read()
called = set(re.findall(r'api\(\s*[`"](/api/[a-z/]+)', js))
called |= {m for m in re.findall(r'[`"](/(?:runs|keys)/[^`"?$]*)', js)}
rules = [r.rule for r in web.app.url_map.iter_rules()]
for path in sorted(called):
    norm = re.sub(r"\$\{[^}]+\}", "X", path)
    ok = any(re.fullmatch(re.sub(r"<[^>]+>", "[^/]+", rule), norm.rstrip("/") or "/")
             or rule.startswith(norm) for rule in rules)
    check(f"the page's call {path} has a route", ok)
check("the page calls at least a dozen endpoints", len(called) >= 12, str(len(called)))

s = c.get("/api/state", headers=H).get_json()
check("state answers", s["version"] and s["references"] == [] and s["tools"] == [])


def wait(job):
    while True:
        j = c.get(f"/api/jobs/{job['id']}", headers=H).get_json()["job"]
        if j["state"] != "running":
            return j
        time.sleep(0.1)


j = wait(c.post("/api/references/build", headers=H,
                json={"name": "Web test set", "folder": f"{tmp}/ref"}).get_json()["job"])
check("a set is built through the API", j["state"] == "done", j["error"])
ref_path = j["result"]["path"]
d = c.get(f"/api/references/detail?path={ref_path}", headers=H).get_json()["reference"]
check("its detail lists every expected file", len(d["expected"]) == 21)
r = c.post("/api/references/update", headers=H,
           json={"path": ref_path, "states": {d["expected"][0]["sha256"]: "deleted"}})
check("a built set's states cannot be changed", r.status_code == 400)
r = c.post("/api/references/update", headers=H,
           json={"path": ref_path, "acceptance": {"allocated": 150}})
check("a criterion over 100% is refused", r.status_code == 400)
r = c.post("/api/references/update", headers=H,
           json={"path": ref_path, "acceptance": {"allocated": 20, "deleted": 20,
                                                  "unallocated": 20, "deleted-fragmented": ""}})
check("criteria are saved", r.status_code == 200)

j = wait(c.post("/api/references/build", headers=H,
                json={"name": "", "folder": f"{tmp}/ntfs", "filesystem": "NTFS"}).get_json()["job"])
check("an NTFS set is built, and named after its file system",
      j["state"] == "done" and j["result"]["name"] == "NTFS reference (built)", j["error"])
check("a file system with no builder is refused", c.post(
    "/api/references/build", headers=H, json={"filesystem": "ext4"}).status_code == 400)

seed = f"{tmp}/seed"
os.makedirs(f"{seed}/a")
from ftv import media_samples
for n, fmt in enumerate(("jpeg", "png", "mov"), 1):
    open(f"{seed}/a/f{n}.{media_samples.EXTENSION[fmt]}", "wb").write(media_samples.make(fmt, 900 + n))
open(f"{seed}/a/dup.jpg", "wb").write(media_samples.make("jpeg", 901))
open(f"{seed}/notes.txt", "w").write("not media")
j = wait(c.post("/api/references/seed", headers=H,
                json={"seed": seed, "name": "Seeded", "folder": f"{tmp}/seeded"}).get_json()["job"])
check("a seeded set is made", j["state"] == "done", j["error"])
sp = j["result"]["path"]
sd = c.get(f"/api/references/detail?path={sp}", headers=H).get_json()["reference"]
check("it holds the three media files, not the text file or the duplicate",
      len(sd["expected"]) == 3, str([e["path"] for e in sd["expected"]]))
check("the duplicate is noted, not silently merged", len(sd.get("seed_notes", [])) == 1)
check("a seeded set has no image yet", not sd["summary"]["has_source"])
r = c.post("/api/references/update", headers=H,
           json={"path": sp, "states": {sd["expected"][0]["sha256"]: "deleted"}})
check("a seeded set's states can be marked", r.status_code == 200)
image = f"{tmp}/drive.dd"
open(image, "wb").write(os.urandom(1 << 20))
j = wait(c.post("/api/references/attach", headers=H, json={"path": sp, "image": image,
                                                         "filesystem": "NTFS"}).get_json()["job"])
check("an image is attached and hashed", j["state"] == "done" and j["result"]["has_source"], j["error"])
j = wait(c.post("/api/references/verify", headers=H, json={"path": sp}).get_json()["job"])
check("checking the image says it matches", j["result"]["ok"] is True)

carver = os.path.join(ROOT, "tests", "fixtures", "standin_carver.py")
r = c.post("/api/tools/save", headers=H, json={"name": "No placeholders", "kind": "command",
                                               "program": sys.executable, "args": "x"})
check("a command profile without {image} and {out} is refused", r.status_code == 400)
tool = c.post("/api/tools/save", headers=H, json={
    "name": "Stand-in", "kind": "command", "program": sys.executable,
    "args": f'"{carver}" "{{image}}" "{{out}}"', "version_args": f'"{carver}" --version',
    "ignore": "*.txt"}).get_json()["tool"]
check("a tool is saved", tool["ignore"] == ["*.txt"])
v = c.post("/api/tools/test", headers=H, json=tool).get_json()
check("asking its version finds 1.2.3", v["version"] == "1.2.3", str(v))

r = c.post("/api/keys/generate", headers=H, json={"owner": "Det. Web"})
check("a key is made through the API", r.status_code == 200)
check("the public key downloads", c.get(f"/keys/public.pem?t={web.TOKEN}").status_code == 200)

j = wait(c.post("/api/runs/start", headers=H, json={
    "reference": ref_path, "tool": tool["id"], "examiner": "Det. Web"}).get_json()["job"])
check("a run is made through the API", j["state"] == "done", j["error"])
check("and meets the lowered criteria", j["result"]["outcome"] == "criteria met", j["result"]["outcome"])
seq = j["result"]["log_seq"]
rep = c.get(f"/runs/{seq}/report?t={web.TOKEN}")
check("its report is served", rep.status_code == 200 and b"Tool validation record" in rep.data)
v = c.post("/api/verify", headers=H, json={"path": j["result"]["report"]}).get_json()
check("verifying the report through the API says valid", v["result"]["valid"] is True)
lc = c.post("/api/log/check", headers=H, json={}).get_json()["check"]
check("the log check answers, intact", lc["intact"] and lc["entries"] == 1)
s = c.get("/api/state", headers=H).get_json()
check("the log shows the run", s["log"][0]["seq"] == seq)
n = c.get("/api/nist/state", headers=H).get_json()
check("the NIST data sets are listed, none downloaded",
      [d["id"] for d in n["datasets"]] == ["carving-reports", "carving-basic", "dfr", "carving-graphic"]
      and all(d["summary"] is None for d in n["datasets"]))
check("NIST routes need the token", c.get("/api/nist/state").status_code == 403
      and c.post("/api/nist/fetch", json={"dataset": "dfr"}).status_code == 403)
check("an unknown data set is refused before anything starts",
      c.post("/api/nist/fetch", headers=H, json={"dataset": "../x"}).status_code == 400
      and c.post("/api/nist/verify", headers=H, json={"dataset": "nope"}).status_code == 400)
r = c.post("/api/nist/reference", headers=H, json={"dataset": "dfr"})
job = r.get_json()["job"]
while job["state"] == "running":
    time.sleep(0.05)
    job = c.get(f"/api/jobs/{job['id']}", headers=H).get_json()["job"]
check("reference sets from a NIST set not downloaded: refused, saying to fetch it",
      job["state"] != "done" and "fetch the data set first" in job["error"], str(job))
for path in ("/api/nist/state", "/api/nist/fetch", "/api/nist/verify", "/api/nist/reference"):
    check(f"the page's call {path} has a route", path in js and path in rules)
b = c.get(f"/api/browse?path={tmp}", headers=H).get_json()
check("browsing lists folders", "ref" in b["dirs"])
done()
