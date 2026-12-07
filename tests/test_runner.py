"""A run, end to end, with a stand-in tool whose results are known.

Covers: the tool's version and program hash are recorded; what it wrote
is judged; the record is signed and logged; a tool that changes the image
fails; a run against the wrong image is not run but is logged; a non-zero
exit is reported; a time limit and a cancel stop the tool; a manual run
takes the examiner's folder; and the log catches a changed record and a
changed line.
"""

import os
import shutil
import sys
import time

from _util import ROOT, check, done, workdir

from ftv import jobs, profiles, record, reference, runner, signing

tmp = workdir("ftv-runner")
print("test_runner: a run from image hash to signed record")

CARVER = os.path.join(ROOT, "tests", "fixtures", "standin_carver.py")
signing.generate("Det. Test")


def tool(name, extra="", timeout=5):
    return profiles.save({"name": name, "kind": "command", "program": sys.executable,
                          "args": f'"{CARVER}" "{{image}}" "{{out}}" {extra}',
                          "version_args": f'"{CARVER}" --version',
                          "timeout_minutes": timeout, "ignore": ["*.txt"]})


def run(ref, prof, **kw):
    job = jobs.start("run", "t", lambda j: runner.run(j, ref["_path"], prof["id"], **kw))
    while job.state == "running":
        time.sleep(0.1)
    return job


ref = reference.build_fat32(f"{tmp}/ref")
good = tool("Stand-in")
job = run(ref, good, examiner="Det. Test", note="first")
check("the run finishes", job.state == "done", job.error)
r = job.result
rec = record.read_any(r["record"])
t = rec["tool"]
check("the version the tool reports is recorded", t["reported_version"] == "1.2.3", t["reported_version"])
check("the program file's SHA-256 is recorded", len(t.get("program_sha256", "")) == 64)
check("the command line is recorded", t["command"][1] == CARVER and "{image}" not in " ".join(t["command"]))
check("the exit code and log hash are recorded", t["exit_code"] == 0 and len(t["log_sha256"]) == 64)
si = rec["source_integrity"]
check("the image matched the set before the run", si["matches_reference"] is True)
check("the image was unchanged after the run", si["unchanged"] is True)

want = sum(1 for e in ref["expected"] if e["format"] in ("jpeg", "png")
           and "fragmented" not in e["notes"])
tot = rec["results"]["totals"]
check(f"it recovered the {want} contiguous JPEG and PNG files", tot["recovered"] == want, str(tot))
rows = {x["path"]: x for x in rec["results"]["files"]}
check("a fragmented JPEG carved straight through is altered, not recovered",
      rows["/DCIM/100CAMERA/IMG_0003.JPG"]["result"] == "altered",
      rows["/DCIM/100CAMERA/IMG_0003.JPG"]["result"])
check("a video it cannot carve is missed", rows["/DCIM/100CAMERA/VID_0004.MOV"]["result"] == "missed")
check("its own log file is set aside, not counted as additional",
      tot["ignored"] == 1 and not any(a["rel"].endswith(".txt") for a in rec["results"]["additional"]))
check("missing formats mean the criteria are not met", rec["outcome"] == "criteria not met")
check("the record is signed and verifies", signing.verify(rec)["valid"] is True)
html_rec = record.read_any(r["report"])
check("the report carries the same record, and it verifies",
      html_rec == rec and signing.verify(html_rec)["valid"])
check("the limitations travel with the record", len(rec["limitations"]) >= 4)
check("a profile's copy is in the record", t["profile"]["args"].startswith('"'))

# Two runs started in the same second each get a folder of their own.
pair = [jobs.start("run", "t", lambda j: runner.run(j, ref["_path"], good["id"])) for _ in range(2)]
while any(j.state == "running" for j in pair):
    time.sleep(0.1)
check("two runs at once both finish, in folders of their own",
      all(j.state == "done" for j in pair) and pair[0].result["folder"] != pair[1].result["folder"],
      "; ".join(j.error for j in pair))

# The lab's own criteria: JPEG and PNG only would be met; here, lowered.
ref["acceptance"] = {"allocated": 30, "deleted": 60, "unallocated": 50, "deleted-fragmented": None}
reference.save(ref)
r2 = run(ref, good).result
check("with criteria the stand-in meets, the outcome is met", r2["outcome"] == "criteria met", r2["outcome"])

# A tool that exits with an error.
r3 = run(ref, tool("Exits 3", "--exit 3")).result
check("a non-zero exit is reported in the outcome", "code 3" in r3["reason"], r3["reason"])

# A tool that writes to its evidence.
ref2 = reference.build_fat32(f"{tmp}/ref2")
r4 = run(ref2, tool("Writes to the image", "--modify-image")).result
rec4 = record.read_any(r4["record"])
check("a tool that changed the image fails", r4["outcome"] == "criteria not met"
      and rec4["source_integrity"]["unchanged"] is False, r4["reason"])
check("and the reason says so", "changed the reference image" in r4["reason"])

# The same set again: its image is no longer the one recorded.
r5 = run(ref2, good).result
check("a run against an image that does not match the set is not run",
      r5["outcome"] == "not run" and "SHA-256" in r5["reason"], r5["reason"])
check("a run that was not run is still signed and logged", r5["signed"] and r5["log_seq"] > 0)

# A time limit.
slow = tool("Slow", "--sleep 30", timeout=0.03)
t0 = time.time()
r6 = run(ref, slow).result
rec6 = record.read_any(r6["record"])
check("a tool past its time limit is stopped", time.time() - t0 < 20 and rec6["tool"]["timed_out"])
check("and the outcome is not met", r6["outcome"] == "criteria not met" and "time limit" in r6["reason"])

# Cancel.
slow2 = tool("Slow 2", "--sleep 30", timeout=10)
log_before = len(record.log_entries())
job = jobs.start("run", "t", lambda j: runner.run(j, ref["_path"], slow2["id"]))
while job.proc is None and job.state == "running":
    time.sleep(0.05)
proc = job.proc
job.cancel()
while job.state == "running":
    time.sleep(0.05)
check("a canceled run says so", job.state == "cancelled", job.state)
check("its tool was stopped", proc is not None and proc.poll() is not None)
check("a canceled run is not logged", len(record.log_entries()) == log_before)

# By hand.
manual = profiles.save({"name": "Run by hand", "kind": "manual", "ignore": ["*.txt"]})
exported = f"{tmp}/exported"
shutil.copytree(os.path.join(r["folder"], "output"), exported)
job = run(ref, manual)
check("a manual run without a folder is refused", job.state == "failed" and "folder" in job.error, job.error)
job = run(ref, manual, manual_output=exported)
check("a manual run without a typed version is refused", job.state == "failed" and "version" in job.error, job.error)
r7 = run(ref, manual, manual_output=exported, stated_version="4.5").result
rec7 = record.read_any(r7["record"])
check("a manual run judges the exported folder", rec7["results"]["totals"]["recovered"] == want)
check("and records the version as stated, the program as run by the examiner",
      rec7["tool"]["stated_version"] == "4.5" and rec7["tool"]["program"] == "(run by the examiner)")
check("and says the image was not hashed again", "outside this program" in rec7["source_integrity"]["after_note"])

# The log.
c = record.check_log()
check("the log's chain is intact", c["intact"] and not c["records_changed"], str(c))
entries = record.log_entries()
check("every finished run is in the log, the canceled one not", len(entries) == 9, str(len(entries)))
with open(r["record"], encoding="utf-8") as fh:
    txt = fh.read()
with open(r["record"], "w", encoding="utf-8") as fh:
    fh.write(txt.replace('"recovered": %d' % want, '"recovered": %d' % (want + 1), 1))
c = record.check_log()
check("a record changed on disk is caught by the log", c["records_changed"] == [1], str(c))
check("and by its signature", signing.verify(record.read_any(r["record"]))["valid"] is False)
log_path = record._log_path()
lines = open(log_path, encoding="utf-8").read().splitlines()
lines[4] = lines[4].replace('"tool": "Exits 3"', '"tool": "Exits 0"')
open(log_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
c = record.check_log()
check("a line changed in the log breaks the chain there", c["broken_at"] == 5, str(c))

# A protected key, and no passphrase: refused before anything runs.
signing.generate("Det. Test", passphrase="pw", replace=True)
runs_before = len(os.listdir(os.path.join(os.environ["FTV_DATA_DIR"], "runs")))
job = run(ref, good)
check("a protected key without its passphrase stops the run first",
      job.state == "failed" and "passphrase" in job.error, job.error)
check("and nothing was run", len(os.listdir(os.path.join(os.environ["FTV_DATA_DIR"], "runs"))) == runs_before)
done()
