"""The validation record, its report, and the log of every run.

The record (record.json) is the evidence; it is what is signed. The HTML
report is a rendering of it for people to read and print, and carries the
record inside it, so a report handed over on its own can still be checked.

Two rules this file keeps, from FME's validation script:

- Nothing is summarized as "validated". The record states what was
  asserted, what came back, and whether the lab's own criteria were met;
  what that is worth is for the reader.
- The limitations travel with the results, in the record itself, rather
  than in a document nobody opens.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import html
import json
import os
import re

from ftv import NAME, paths
from ftv.reference import STATE_WORDS

FORMAT = "ftv-record/1"

LIMITATIONS = [
    "A reference set tests only what is on it: this file system, these file "
    "formats, laid out this way. The result says nothing about other file "
    "systems, formats, image types or devices.",
    "A file counts as recovered only when a file the tool wrote has the same "
    "SHA-256. That shows the bytes came back; it does not check the path, "
    "name, time stamps or deleted status the tool reported for them.",
    "Hashes were computed by this program from the files the tool wrote. "
    "The tool's own manifest and reported hashes were not used.",
    "Additional files are not errors by themselves. Frames inside a video, "
    "thumbnails inside a picture and copies of a fragmented file are all "
    "files a tool may rightly write; they are listed so a reader can judge.",
    "The result holds for this build of the tool, on this machine, on this "
    "date. Another build is another test.",
]


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def record_sha256(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def write(record: dict, folder: str) -> dict:
    """Write record.json and report.html into a run's folder."""
    os.makedirs(folder, exist_ok=True)
    json_path = os.path.join(folder, "record.json")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2, ensure_ascii=False, sort_keys=True)
        fh.write("\n")
    html_path = os.path.join(folder, "report.html")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(render(record))
    digests = {}
    for p in (json_path, html_path):
        digests[os.path.basename(p)] = record_sha256(p)
    with open(os.path.join(folder, "SHA256SUMS.txt"), "w", encoding="utf-8") as fh:
        for name, d in digests.items():
            fh.write(f"{d}  {name}\n")
    return {"json": json_path, "html": html_path, "sha256": digests}


def read_any(path: str) -> dict:
    """A record from record.json or from the report that carries it."""
    with open(path, "rb") as fh:
        raw = fh.read()
    text = raw.decode("utf-8", errors="replace")
    if path.lower().endswith((".html", ".htm")) or text.lstrip().startswith("<"):
        m = re.search(r'<script type="application/json" id="ftv-record">(.*?)</script>',
                      text, re.S)
        if not m:
            raise ValueError("this report carries no record")
        text = m.group(1)
    rec = json.loads(text)
    if rec.get("format") != FORMAT:
        raise ValueError("not a validation record")
    return rec


# -- the log -----------------------------------------------------------------

def _log_path() -> str:
    return paths.file("validation_log.jsonl")


def _entry_hash(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def log_entries() -> list[dict]:
    out = []
    try:
        with open(_log_path(), encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
    except FileNotFoundError:
        pass
    return out


def append_log(record: dict, folder: str, written: dict) -> dict:
    """One line per run, never edited, each carrying the hash of the line
    before it. A failed run stays here: a log that only records successes
    is not a log. Removing or changing a line breaks the chain after it."""
    entries = log_entries()
    prev = entries[-1]["hash"] if entries else "0" * 64
    tool = record.get("tool", {})
    entry = {
        "seq": len(entries) + 1,
        "time": record.get("created"),
        "record_id": record.get("record_id"),
        "outcome": record.get("outcome"),
        "tool": tool.get("name"),
        "tool_version": tool.get("reported_version") or tool.get("stated_version"),
        "reference": record.get("reference", {}).get("name"),
        "reference_id": record.get("reference", {}).get("reference_id"),
        "examiner": record.get("examiner"),
        "signed_by": (record.get("signature") or {}).get("fingerprint", ""),
        "folder": os.path.abspath(folder),
        "record_sha256": written["sha256"]["record.json"],
        "report_sha256": written["sha256"]["report.html"],
        "prev": prev,
    }
    entry["hash"] = _entry_hash(entry)
    with open(_log_path(), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
    return entry


def check_log() -> dict:
    """Walk the chain; say where it first breaks, and which records on disk
    no longer match the hash the log took of them."""
    entries = log_entries()
    prev = "0" * 64
    broken_at = None
    changed, missing = [], []
    for e in entries:
        if broken_at is None and (e.get("prev") != prev or _entry_hash(e) != e.get("hash")):
            broken_at = e.get("seq")
        prev = e.get("hash")
        rj = os.path.join(e.get("folder", ""), "record.json")
        if not os.path.isfile(rj):
            missing.append(e.get("seq"))
        elif record_sha256(rj) != e.get("record_sha256"):
            changed.append(e.get("seq"))
    return {"entries": len(entries), "intact": broken_at is None,
            "broken_at": broken_at, "records_changed": changed,
            "records_missing": missing}


# -- the report --------------------------------------------------------------

RESULT_WORDS = {"recovered": "Recovered", "truncated": "Truncated",
                "with extra bytes": "With extra bytes", "altered": "Altered",
                "missed": "Missed"}


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def _pct(v) -> str:
    return "—" if v is None else f"{v:g}%"


def _size(n) -> str:
    if n is None:
        return ""
    for unit in ("bytes", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:,} bytes" if unit == "bytes" else f"{n:,.1f} {unit}"
        n /= 1024
    return ""


CSS = """
body{font-family:"Segoe UI",system-ui,-apple-system,sans-serif;color:#1b1f24;
 margin:0;background:#fff;font-size:13px;line-height:1.45}
.page{max-width:1000px;margin:0 auto;padding:28px 34px 50px}
h1{font-size:21px;margin:0 0 2px}h2{font-size:14px;text-transform:uppercase;
 letter-spacing:.05em;color:#3d4753;border-bottom:2px solid #1b1f24;
 padding-bottom:3px;margin:26px 0 10px}
.sub{color:#57606a;margin:0 0 14px}
table{border-collapse:collapse;width:100%;margin:4px 0 8px}
th,td{text-align:left;padding:5px 7px;border-bottom:1px solid #d0d7de;vertical-align:top}
th{background:#f3f5f7;font-weight:600;font-size:12px}
td.k{width:200px;color:#57606a}
.mono{font-family:Consolas,ui-monospace,Menlo,monospace;font-size:11.5px;word-break:break-all}
.outcome{display:inline-block;padding:6px 14px;border-radius:5px;font-weight:700;
 font-size:14px;margin:6px 0}
.met{background:#dafbe1;color:#116329;border:1px solid #4ac26b}
.notmet{background:#ffebe9;color:#a40e26;border:1px solid #ff8182}
.neutral{background:#eef1f4;color:#3d4753;border:1px solid #afb8c1}
.r-recovered{color:#116329;font-weight:600}.r-missed{color:#a40e26;font-weight:600}
.r-partial{color:#9a6700;font-weight:600}
.note{background:#f6f8fa;border-left:3px solid #8c959f;padding:8px 12px;margin:8px 0}
.sig{border:1px solid #d0d7de;border-radius:6px;padding:10px 14px;background:#f6f8fa}
.fp{font-family:Consolas,ui-monospace,monospace;font-size:13px;letter-spacing:.03em}
ul{margin:4px 0 8px 18px;padding:0}li{margin:3px 0}
.small{font-size:11.5px;color:#57606a}
td.nw{white-space:nowrap}
@media print{.page{padding:0}h2{break-after:avoid}tr{break-inside:avoid}}
"""


def render(rec: dict) -> str:
    res = rec.get("results") or {}
    tool = rec.get("tool") or {}
    ref = rec.get("reference") or {}
    integ = rec.get("source_integrity") or {}
    sig = rec.get("signature") or {}
    outcome = rec.get("outcome", "")
    cls = {"criteria met": "met", "criteria not met": "notmet"}.get(outcome, "neutral")
    t = res.get("totals") or {}

    out = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
           f"<title>Tool validation record — {_e(tool.get('name'))} "
           f"{_e(tool.get('reported_version') or tool.get('stated_version'))}</title>"
           f"<style>{CSS}</style></head><body><div class='page'>"]
    out.append(f"<h1>Tool validation record</h1><p class='sub'>{_e(rec.get('agency'))}"
               f"{' — ' if rec.get('agency') else ''}{_e(NAME)} v{_e(rec['harness']['version'])}</p>")
    out.append(f"<div class='outcome {cls}'>{_e(outcome.capitalize() if outcome else '')}</div>")
    if rec.get("outcome_reason"):
        out.append(f"<p>{_e(rec['outcome_reason'])}</p>")
    out.append("<p class='note'>This records what was run and what came back. It is "
               "not a statement that the tool is correct: it is evidence of what was "
               "tested, on what, and when, judged against criteria the lab set in "
               "advance. Read it with the limitations at the end.</p>")

    out.append("<h2>Summary</h2><table>")
    rows = [
        ("Tool", f"{tool.get('name', '')}"),
        ("Version (as the tool reports it)", tool.get("reported_version") or "—"),
        ("Version (as the examiner states it)", tool.get("stated_version") or "—"),
        ("How it was run", "By this program" if tool.get("kind") == "command"
         else "By the examiner, outside this program; its output folder was given"),
        ("Reference set", ref.get("name")),
        ("Examiner", rec.get("examiner") or "(not given)"),
        ("Run at (UTC)", rec.get("created")),
        ("Expected files", t.get("expected")),
        ("Recovered byte for byte", t.get("recovered")),
        ("Partly recovered", t.get("partial")),
        ("Missed", t.get("missed")),
        ("Files the tool wrote", t.get("found_files")),
        ("Reason for this run", rec.get("note") or "(not given)"),
    ]
    out += [f"<tr><td class='k'>{_e(k)}</td><td>{_e(v)}</td></tr>" for k, v in rows]
    out.append("</table>")

    out.append("<h2>Acceptance criteria</h2>"
               "<p class='small'>Set in the reference set before the run: the share of "
               "each group that must be recovered byte for byte. A dash means the group "
               "is reported and not required.</p><table><tr><th>Group</th><th>Required</th>"
               "<th>Achieved</th><th>Recovered / expected</th><th>Met</th></tr>")
    groups = res.get("groups") or {}
    for a in res.get("acceptance") or []:
        g = groups.get(a["group"], {})
        met = "—" if a["met"] is None else ("Yes" if a["met"] else "<b>No</b>")
        out.append(f"<tr><td>{_e(STATE_WORDS.get(a['group'], a['group']))}</td>"
                   f"<td>{_pct(a['required'])}</td><td>{_pct(a['achieved'])}</td>"
                   f"<td>{g.get('recovered', 0)} / {g.get('expected', 0)}</td><td>{met}</td></tr>")
    out.append("</table><table><tr><th>By kind</th><th>Expected</th><th>Recovered</th>"
               "<th>Partial</th><th>Missed</th></tr>")
    for key, g in sorted(groups.items()):
        if key.startswith("kind:"):
            out.append(f"<tr><td>{_e(key[5:].capitalize())}</td><td>{g['expected']}</td>"
                       f"<td>{g['recovered']}</td><td>{g['partial']}</td><td>{g['missed']}</td></tr>")
    out.append("</table>")

    out.append("<h2>Every expected file</h2><table><tr><th>File on the reference "
               "image</th><th>State</th><th>Size</th><th>SHA-256 (expected)</th>"
               "<th>Result</th><th>Written by the tool as</th></tr>")
    for f in res.get("files") or []:
        r = f.get("result", "")
        rc = {"recovered": "r-recovered", "missed": "r-missed"}.get(r, "r-partial")
        detail = ""
        if f.get("partial"):
            p = f["partial"]
            detail = (f"<div class='small'>{p['percent']:g}% of the file's bytes, in order; "
                      f"wrote {_size(p['found_size'])}</div>")
        notes = f" <span class='small'>({_e(f['notes'])})</span>" if f.get("notes") else ""
        out.append(f"<tr><td class='mono'>{_e(f['path'])}{notes}</td><td>{_e(f['state'])}</td>"
                   f"<td class='nw'>{_size(f.get('size'))}</td><td class='mono'>{_e(f['sha256'])}</td>"
                   f"<td class='{rc}'>{_e(RESULT_WORDS.get(r, r))}{detail}</td>"
                   f"<td class='mono'>{'<br>'.join(_e(x) for x in f.get('found_as') or []) or '—'}</td></tr>")
    out.append("</table>")
    if not res.get("partials_judged"):
        out.append("<p class='small'>This reference set keeps no copy of the original "
                   "files, so a file that did not match was not measured for a partial "
                   "recovery: it is shown as missed.</p>")

    add = res.get("additional") or []
    # Built outside the f-string: Python 3.11, the floor, refuses a quote of
    # the same kind inside an f-string's braces.
    set_aside = (f", and {t['ignored']} of its own records and previews, set aside "
                 f"by the profile" if t.get("ignored") else "")
    out.append(f"<h2>Additional files</h2><p>The tool wrote {t.get('additional', 0)} file(s) "
               f"that are none of the expected files{set_aside}."
               f" These are not errors by themselves: see the limitations.</p>")
    if add:
        out.append("<table><tr><th>Written as</th><th>Size</th><th>SHA-256</th>"
                   "<th>Starts like</th></tr>")
        for a in add:
            out.append(f"<tr><td class='mono'>{_e(a['rel'])}</td><td>{_size(a['size'])}</td>"
                       f"<td class='mono'>{_e(a['sha256'])}</td>"
                       f"<td class='mono'>{_e(a.get('resembles') or '')}</td></tr>")
        out.append("</table>")
        if t.get("additional", 0) > len(add):
            out.append(f"<p class='small'>The first {len(add)} are listed.</p>")

    out.append("<h2>The reference set</h2><table>")
    src = ref.get("source") or {}
    for k, v in [("Name", ref.get("name")), ("How it was made", ref.get("how_built")),
                 ("File system", ref.get("filesystem")),
                 ("Description", ref.get("description")),
                 ("Reference set ID", ref.get("reference_id")),
                 ("Image", src.get("path")), ("Image size", _size(src.get("size"))),
                 ("Image MD5", src.get("md5")), ("Image SHA-1", src.get("sha1")),
                 ("Image SHA-256", src.get("sha256"))]:
        mono = " class='mono'" if k.startswith(("Image ", "Reference set ID")) else ""
        out.append(f"<tr><td class='k'>{_e(k)}</td><td{mono}>{_e(v)}</td></tr>")
    if ref.get("layout"):
        out.append(f"<tr><td class='k'>NIST layout</td><td class='mono'>{_e(ref['layout']['file'])}, "
                   f"SHA-256 {_e(ref['layout']['sha256'])}</td></tr>")
    out.append("</table>")
    for heading, lines in (
            ("Where NIST's layout and its image disagree", ref.get("layout_notes") or []),
            ("Files NIST lists that this set does not judge",
             [f"{x['path']}: {x['why']}" for x in ref.get("left_out") or []])):
        if lines:
            out.append(f"<h3>{heading} ({len(lines)})</h3><ul class='small'>"
                       + "".join(f"<li>{_e(x)}</li>" for x in lines) + "</ul>")

    out.append("<h2>The image before and after</h2><table>")
    before, after = integ.get("before") or {}, integ.get("after") or {}
    out.append(f"<tr><td class='k'>Before the run</td><td class='mono'>{_e(before.get('sha256'))}</td></tr>")
    out.append(f"<tr><td class='k'>Matches the reference set</td><td>"
               f"{'Yes' if integ.get('matches_reference') else '<b>No</b>'}</td></tr>")
    if after:
        out.append(f"<tr><td class='k'>After the run</td><td class='mono'>{_e(after.get('sha256'))}</td></tr>")
        out.append(f"<tr><td class='k'>Unchanged by the tool</td><td>"
                   f"{'Yes' if integ.get('unchanged') else '<b>No — the tool changed the image</b>'}</td></tr>")
    else:
        out.append(f"<tr><td class='k'>After the run</td><td>{_e(integ.get('after_note') or 'Not hashed again')}</td></tr>")
    out.append("</table>")

    out.append("<h2>The tool, as run</h2><table>")
    cmd = tool.get("command")
    for k, v, mono in [
        ("Program", tool.get("program"), True),
        ("Program SHA-256", tool.get("program_sha256"), True),
        ("Command line", " ".join(f'"{c}"' if " " in c else c for c in cmd) if cmd else "—", True),
        ("Version output", tool.get("version_output"), True),
        ("Exit code", tool.get("exit_code"), False),
        ("Time taken", f"{tool['seconds']:g} s" if tool.get("seconds") is not None else "—", False),
        ("Output folder", tool.get("output_folder"), True),
        ("Tool's log SHA-256", tool.get("log_sha256"), True),
    ]:
        out.append(f"<tr><td class='k'>{_e(k)}</td><td{' class=mono' if mono else ''}>{_e(v)}</td></tr>")
    out.append("</table>")

    m = rec.get("machine") or {}
    h = rec.get("harness") or {}
    out.append("<h2>Where it was run</h2><table>")
    for k, v in [("Machine", m.get("hostname")), ("Operating system", m.get("os")),
                 ("Processor", m.get("processor")), ("Python", m.get("python")),
                 (f"{NAME}", f"v{h.get('version')}"),
                 ("Its code fingerprint", h.get("fingerprint")),
                 ("Record ID", rec.get("record_id"))]:
        out.append(f"<tr><td class='k'>{_e(k)}</td><td class='mono'>{_e(v)}</td></tr>")
    out.append("</table>")

    out.append("<h2>Limitations</h2><ul>" +
               "".join(f"<li>{_e(x)}</li>" for x in rec.get("limitations") or []) + "</ul>")

    out.append("<h2>Signature</h2>")
    if sig:
        out.append(f"<div class='sig'><div>Signed with Ed25519 by "
                   f"<b>{_e(sig.get('owner') or 'an unnamed key')}</b> at {_e(sig.get('signed_at'))} (UTC).</div>"
                   f"<div style='margin-top:6px'>Key fingerprint</div>"
                   f"<div class='fp'>{_e(sig.get('fingerprint'))}</div>"
                   f"<p class='small' style='margin-bottom:0'>The signature covers record.json, "
                   f"which this report also carries. To check it, open this file or record.json "
                   f"in {_e(NAME)} (Records &gt; Verify a record), or run "
                   f"<span class='mono'>ftv verify report.html</span>. A valid signature shows the "
                   f"record is unchanged since it was signed by the key with this fingerprint; "
                   f"compare the fingerprint with the one the examiner has published.</p></div>")
    else:
        out.append("<p><b>This record is not signed.</b></p>")

    blob = json.dumps(rec, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    out.append(f"<script type=\"application/json\" id=\"ftv-record\">{blob}</script>")
    out.append("</div></body></html>")
    return "\n".join(out)
