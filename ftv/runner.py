"""One validation run, from the image's hash to the signed record.

1. Hash the reference image and check it is the one the set records.
   A run against the wrong image is not run, and the record says why.
2. Ask the tool its version, and hash the program file itself: the
   version is what a build says it is, the hash is what it is.
3. Run the tool into an empty folder (or, for a manual profile, take the
   folder the examiner exported to).
4. Hash the image again. A tool that changed its evidence has failed
   something more basic than recovery.
5. Hash every file the tool wrote, compare with the set, judge against the
   set's criteria, sign, write, and log -- every run, passed or not.
"""

from __future__ import annotations

import datetime as _dt
import os
import platform
import re
import socket
import subprocess
import sys
import time
import uuid

from ftv import NAME, compare, paths, profiles, record, reference, signing, version
from ftv.hashing import fingerprint_of, hash_file

VERSION_RE = re.compile(r"\bv?(\d+(?:\.\d+){1,3}[A-Za-z0-9.-]*)")


class RunError(Exception):
    pass


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text).strip("-")[:40] or "tool"


def machine() -> dict:
    return {"hostname": socket.gethostname(),
            "os": platform.platform(),
            "processor": platform.processor() or platform.machine(),
            "python": platform.python_version()}


def harness() -> dict:
    pkg = os.path.dirname(os.path.abspath(__file__))
    out = {"name": NAME, "version": version(), "fingerprint": fingerprint_of(pkg)}
    if getattr(sys, "frozen", False):
        # In the Windows build the Python code is inside the executable, not
        # beside it as .py files, so the fingerprint above covers only the
        # page. The executable's own hash covers the code.
        out["executable"] = sys.executable
        out["executable_sha256"] = hash_file(sys.executable)["sha256"]
    return out


def ask_version(p: dict) -> tuple[str, str]:
    """(the version it reports, what it printed). Empty where it has no
    version command or does not answer."""
    line = profiles.version_line(p)
    if not line:
        return "", ""
    try:
        done = subprocess.run(line, capture_output=True, text=True, timeout=60,
                              cwd=p.get("workdir") or None, errors="replace",
                              **_quiet())
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "", f"(the version command did not answer: {exc})"
    text = ((done.stdout or "") + (done.stderr or "")).strip()
    m = VERSION_RE.search(text)
    return (m.group(1) if m else ""), text[:2000]


def _quiet() -> dict:
    # No console window flashing up on Windows for each tool run.
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def run(job, ref_path: str, profile_id: str, *, manual_output: str = "",
        stated_version: str = "", examiner: str = "", agency: str = "",
        note: str = "", rehash_after: bool = True, passphrase: str = "") -> dict:
    ref = reference.load(ref_path)
    p = profiles.get(profile_id)
    if p["kind"] == "manual":
        if not manual_output or not os.path.isdir(manual_output):
            raise RunError("give the folder the tool's output was exported to")
        if not stated_version.strip():
            raise RunError("a tool run by hand needs its version typed in")
    if signing.key_info():
        signing.check_passphrase(passphrase)        # fail now, not after an hour

    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    record_id = str(uuid.uuid4())
    # The record's ID is in the name: two runs of one tool can start in the
    # same second, and the second one failed on the first one's folder.
    folder = os.path.join(paths.sub("runs"),
                          f"{stamp}-{_slug(p['name'])}-{record_id[:8]}")
    os.makedirs(folder, exist_ok=False)

    rec = {
        "format": record.FORMAT,
        "record_id": record_id,
        "created": record.now(),
        "harness": harness(),
        "examiner": examiner,
        "agency": agency,
        "note": note,
        "machine": machine(),
        "reference": {k: ref.get(k) for k in ("name", "description", "how_built",
                                              "filesystem", "created", "created_by",
                                              "reference_id", "acceptance", "layout",
                                              "layout_notes", "left_out") if k in ref},
        "tool": {"name": p["name"], "kind": p["kind"], "profile": p,
                 "stated_version": stated_version.strip()},
        "limitations": list(record.LIMITATIONS),
    }
    rec["reference"]["source"] = dict(ref.get("source") or {})
    rec["reference"]["source"]["path"] = reference.source_path(ref)
    rec["reference"]["expected_count"] = len(ref.get("expected", []))

    image = reference.source_path(ref)
    size = (ref.get("source") or {}).get("size") or 1
    done = [0]

    def hashed(n):
        done[0] += n
        job.update(fraction=base + span * min(1.0, done[0] / size))

    # 1. the image is the one the set records
    base, span = 0.0, 0.2
    job.update("Hashing the reference image", base)
    if not os.path.isfile(image):
        return _finish_not_run(rec, folder, passphrase,
                               f"the reference image is not at {image}")
    before = hash_file(image, progress=hashed, cancelled=job.cancelled)
    matches = before["sha256"] == (ref.get("source") or {}).get("sha256")
    rec["source_integrity"] = {"before": before, "matches_reference": matches}
    if not matches:
        return _finish_not_run(rec, folder, passphrase,
                               "the image's SHA-256 is not the one the reference set "
                               "records, so it is not the image the set describes")

    # 2. which tool this is
    job.update("Asking the tool its version", 0.22)
    t = rec["tool"]
    if p["kind"] == "command":
        program = profiles.resolve_program(p["program"])
        if not program:
            raise RunError(f"cannot find the program {p['program']!r}")
        t["program"] = program
        t["program_sha256"] = hash_file(program)["sha256"]
        t["reported_version"], t["version_output"] = ask_version(p)
    else:
        t["program"] = "(run by the examiner)"

    # 3. the run
    if p["kind"] == "command":
        out = os.path.join(folder, "output")
        os.makedirs(out)
        cmd = profiles.command_line(p, image, out)
        t["command"] = cmd
        t["output_folder"] = out
        log_path = os.path.join(folder, "tool.log")
        job.update(f"Running {p['name']}", 0.25)
        started = time.time()
        limit = (p.get("timeout_minutes") or 0) * 60
        with open(log_path, "wb") as log:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL,
                                    cwd=p.get("workdir") or None, **_quiet())
            job.proc = proc
            timed_out = False
            while proc.poll() is None:
                time.sleep(0.25)
                elapsed = time.time() - started
                if limit and elapsed > limit:
                    proc.kill()
                    timed_out = True
                    break
                if job.cancelled():
                    proc.terminate()
                    try:
                        proc.wait(10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    job.update()                         # raises Cancelled
                # The tool's own progress is unknown; creep towards 70%.
                job.update(f"Running {p['name']} ({int(elapsed)} s)",
                           0.25 + 0.45 * (1 - 1 / (1 + elapsed / 30)))
            proc.wait()
            job.proc = None
        t["exit_code"] = proc.returncode
        t["timed_out"] = timed_out
        t["seconds"] = round(time.time() - started, 1)
        t["log_sha256"] = hash_file(log_path)["sha256"]
        with open(log_path, "rb") as fh:
            tail = fh.read()[-4000:].decode("utf-8", errors="replace")
        t["log_tail"] = tail
    else:
        out = os.path.abspath(manual_output)
        t["output_folder"] = out
        t["command"] = None
        t["exit_code"] = None
        t["seconds"] = None

    # 4. the image again
    if rehash_after and p["kind"] == "command":
        base, span = 0.7, 0.15
        done[0] = 0
        job.update("Hashing the reference image again", base)
        after = hash_file(image, progress=hashed, cancelled=job.cancelled)
        rec["source_integrity"]["after"] = after
        rec["source_integrity"]["unchanged"] = after["sha256"] == before["sha256"]
    else:
        rec["source_integrity"]["after_note"] = (
            "Not hashed again: the tool was run outside this program"
            if p["kind"] == "manual" else "Not hashed again: turned off for this run")

    # 5. what came back
    job.update("Hashing what the tool wrote", 0.86)
    found = compare.collect(out, cancelled=job.cancelled)
    job.update("Comparing with the reference set", 0.94)
    result = compare.compare(ref, found, p.get("ignore"),
                             lambda s: reference.content_path(ref, s))
    rec["results"] = result
    outcome, reason = result["outcome"], ""
    if p["kind"] == "command" and t.get("timed_out"):
        outcome, reason = "criteria not met", "The tool did not finish within its time limit."
    elif p["kind"] == "command" and t.get("exit_code") not in (0, None):
        reason = (f"The tool exited with code {t['exit_code']}; its results were "
                  f"judged as they stand.")
    if rec["source_integrity"].get("unchanged") is False:
        outcome = "criteria not met"
        reason = "The tool changed the reference image."
    rec["outcome"] = outcome
    rec["outcome_reason"] = reason
    return _seal(rec, folder, passphrase)


def _finish_not_run(rec, folder, passphrase, why) -> dict:
    rec["outcome"] = "not run"
    rec["outcome_reason"] = f"Not run: {why}."
    rec.setdefault("source_integrity", {})
    rec["results"] = {}
    return _seal(rec, folder, passphrase)


def _seal(rec: dict, folder: str, passphrase: str) -> dict:
    if signing.key_info():
        rec = signing.sign(rec, passphrase)
    written = record.write(rec, folder)
    entry = record.append_log(rec, folder, written)
    return {"folder": folder, "record": written["json"], "report": written["html"],
            "outcome": rec["outcome"], "reason": rec.get("outcome_reason", ""),
            "totals": (rec.get("results") or {}).get("totals"),
            "signed": bool(rec.get("signature")), "log_seq": entry["seq"],
            "record_id": rec["record_id"]}

