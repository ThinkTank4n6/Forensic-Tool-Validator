"""The command line. `ftv gui` is what an examiner runs; the rest are for
scripts, and for checking a record on a machine without the interface."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time

from ftv import NAME, jobs, nist, nistref, paths, profiles, record, reference, runner, signing, version


def _print_job(job) -> int:
    last = ""
    while job.state == "running":
        line = f"  {job.stage} ({int(job.fraction * 100)}%)"
        if line != last:
            print(line, flush=True)
            last = line
        time.sleep(0.5)
    if job.state != "done":
        print(f"{job.state}: {job.error}", file=sys.stderr)
        return 1
    return 0


def cmd_version(_args) -> int:
    print(f"{NAME} v{version()}")
    print(f"Code fingerprint {runner.harness()['fingerprint'][:32]}")
    print("Copyright (c) 2026 Christopher A. Tankelewicz (ThinkTank4n6).")
    print('MIT License; provided "as is", without warranty of any kind (LICENSE).')
    return 0


def cmd_doctor(_args) -> int:
    print(f"{NAME} v{version()}  (Python {sys.version.split()[0]})")
    print(f"Data folder: {paths.data_dir()}")
    ok = True
    for module, what in (("flask", "the interface"), ("PIL", "building test media"),
                         ("cryptography", "signing records"),
                         ("pypdf", "reading NIST's layout document")):
        try:
            __import__(module)
            print(f"  yes  {module:<13} {what}")
        except ImportError:
            print(f"  NO   {module:<13} {what}")
            ok = False
    info = signing.key_info()
    print(f"Signing key: {info['fingerprint'] if info else 'none yet'}")
    return 0 if ok else 1


def cmd_gui(args) -> int:
    from ftv.web.app import serve
    serve(port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_build(args) -> int:
    name = args.name or f"{args.filesystem} reference (built)"
    folder = args.out or reference.default_folder(name)
    ref = reference.build_image(folder, name=name, size_mb=args.size,
                                partitioned=not args.no_partition,
                                creator=paths.settings().get("examiner", ""),
                                media_dir=args.media, filesystem=args.filesystem)
    reference.remember(ref["_path"])
    s = reference.summary(ref)
    print(f"Reference set written to {s['folder']}")
    print(f"  {s['expected']} expected files: {s['by_state']}")
    print(f"  image SHA-256 {s['source_sha256']}")
    return 0


def cmd_run(args) -> int:
    match = [p for p in profiles.listing()
             if p["id"] == args.tool or p["name"].lower() == args.tool.lower()]
    if not match:
        print(f"no tool profile named {args.tool!r}; have: "
              + ", ".join(p["name"] for p in profiles.listing()), file=sys.stderr)
        return 2
    passphrase = os.environ.get("FTV_PASSPHRASE", "")
    info = signing.key_info()
    if info and info.get("protected") and not passphrase:
        passphrase = getpass.getpass("Signing key passphrase: ")
    s = paths.settings()
    job = jobs.start("run", "validation", lambda j: runner.run(
        j, args.reference, match[0]["id"], manual_output=args.output or "",
        stated_version=args.stated_version or "", examiner=args.examiner or s["examiner"],
        agency=args.agency or s["agency"], note=args.note or "",
        rehash_after=not args.no_rehash, passphrase=passphrase))
    code = _print_job(job)
    if code == 0:
        r = job.result
        print(f"\n{r['outcome'].upper()}  {r.get('reason', '')}")
        if r.get("totals"):
            t = r["totals"]
            print(f"  {t['recovered']} of {t['expected']} recovered byte for byte, "
                  f"{t['partial']} partly, {t['missed']} missed")
        print(f"  report  {r['report']}")
        print(f"  record  {r['record']}  ({'signed' if r['signed'] else 'NOT signed'})")
        return 0 if r["outcome"] == "criteria met" else 1
    return code


def cmd_verify(args) -> int:
    try:
        rec = record.read_any(args.file)
    except (OSError, ValueError) as exc:
        print(f"cannot read a record from {args.file}: {exc}", file=sys.stderr)
        return 2
    v = signing.verify(rec)
    print("VALID" if v["valid"] else "NOT VALID", "-", v["reason"])
    if v.get("fingerprint"):
        print(f"  key fingerprint {v['fingerprint']}")
    if v.get("owner"):
        print(f"  key owner (as the key says) {v['owner']}")
    print(f"  tool {rec['tool'].get('name')} "
          f"{rec['tool'].get('reported_version') or rec['tool'].get('stated_version')}, "
          f"outcome: {rec.get('outcome')}")
    return 0 if v["valid"] else 1


def cmd_log(_args) -> int:
    for e in record.log_entries():
        print(f"{e['seq']:>4}  {e['time']}  {e['outcome']:<17} {e['tool']} "
              f"{e.get('tool_version') or ''}  [{e['reference']}]")
    c = record.check_log()
    print(f"\nChain: {'intact' if c['intact'] else 'BROKEN at entry %s' % c['broken_at']}; "
          f"records changed since logged: {c['records_changed'] or 'none'}; "
          f"missing: {c['records_missing'] or 'none'}")
    return 0 if c["intact"] and not c["records_changed"] else 1


def cmd_keygen(args) -> int:
    phrase = ""
    if not args.no_passphrase:
        phrase = getpass.getpass("Passphrase for the new key (blank for none): ")
        if phrase and phrase != getpass.getpass("Again: "):
            print("the two did not match", file=sys.stderr)
            return 2
    info = signing.generate(args.owner, phrase, replace=args.replace)
    print(f"Key made for {info['owner']}\n  fingerprint {info['fingerprint']}\n"
          f"  public key  {info['public_pem_path']}")
    return 0


def cmd_add_fme(args) -> int:
    preset = dict(profiles.PRESETS["fme-source" if args.source else "fme"])
    if args.program:
        preset["program"] = args.program
    if args.workdir:
        preset["workdir"] = args.workdir
    p = profiles.save(preset)
    print(json.dumps(p, indent=2))
    return 0


def cmd_nist(args) -> int:
    if args.action == "list":
        for d in nist.status():
            s = d["summary"]
            have = (f"{s['files'] - s['not-fetched']} of {s['files']} files here, "
                    f"{s['verified']} verified, {s['unpublished']} unpublished, "
                    f"{s['problems']} problem(s)" if s else "not fetched")
            print(f"{d['id']:<16} {d['title']}\n{'':<16} NIST publishes hashes: "
                  f"{'yes' if d['publishes_hashes'] else 'no'}; {have}\n{'':<16} {d['folder']}")
        return 0
    if not args.dataset:
        print("name a data set: " + ", ".join(nist.CATALOG), file=sys.stderr)
        return 2
    try:
        if args.action == "files":
            got = nist.listing(args.dataset)
            for f in got["files"]:
                pub = ", ".join(f"{k} {v}" for k, v in f["published"].items()) or "no published hash"
                print(f"{f['name']:<44} {pub}")
            print(f"\n{len(got['files'])} files on NIST's pages")
            return 0
        if args.action == "verify":
            job = jobs.start("nist", "check", lambda j: nist.verify(args.dataset, args.dest or "", j))
            if _print_job(job):
                return 1
            v = job.result
            for p in v["problems"]:
                print(f"  PROBLEM  {p}")
            print(f"{v['checked']} file(s) hashed again; signature: {v['signature']['reason']}")
            print("Nothing has changed." if v["ok"] else f"{len(v['problems'])} problem(s).")
            return 0 if v["ok"] else 1
        if args.action == "reference":
            job = jobs.start("nist", "reference", lambda j: nistref.build(
                args.dataset, only=args.only, data=args.dest or "",
                creator=paths.settings().get("examiner", ""), job=j))
            if _print_job(job):
                return 1
            for r in job.result["made"]:
                reference.remember(r["path"])
                print(f"{r['image']}: {r['expected']} expected {r['by_state']}, "
                      f"{r['left_out']} left out, {len(r['notes'])} layout note(s)\n  {r['folder']}")
                for line in r["notes"]:
                    print(f"    {line}")
            for s in job.result["skipped"]:
                print(f"  not made  {s['image']}: {s['why']}")
            return 0 if job.result["made"] else 1
        passphrase = os.environ.get("FTV_PASSPHRASE", "")
        info = signing.key_info()
        if info and info.get("protected") and not passphrase:
            passphrase = getpass.getpass("Signing key passphrase: ")
        job = jobs.start("nist", "fetch", lambda j: nist.fetch(
            args.dataset, only=args.only, dest=args.dest or "", do_unpack=not args.no_unpack,
            recheck=args.recheck, local=args.from_folder or "", passphrase=passphrase, job=j))
        if _print_job(job):
            return 1
        r = job.result
        s = r["summary"]
        print(f"\n{s['verified']} verified against NIST's published hashes; "
              f"{s['unpublished']} with no published hash (recorded as first downloaded); "
              f"{s['not-fetched']} not fetched")
        for p in r["problems"]:
            print(f"  PROBLEM  {p['name']}: {p['why']}")
        for name in r["missing_local"]:
            print(f"  not in the folder given: {name}")
        print(f"manifest  {r['manifest']}  ({'signed' if r['signed'] else 'NOT signed'})")
        return 0 if r["ok"] else 1
    except nist.NistError as exc:
        print(str(exc), file=sys.stderr)
        return 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ftv", description=f"{NAME} v{version()}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("version").set_defaults(fn=cmd_version)
    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)
    g = sub.add_parser("gui", help="the interface, in a browser")
    g.add_argument("--port", type=int, default=8790)
    g.add_argument("--no-browser", action="store_true")
    g.set_defaults(fn=cmd_gui)
    b = sub.add_parser("build-reference", help="build a FAT32 or NTFS reference set")
    b.add_argument("--filesystem", choices=list(reference.BUILDERS), default="FAT32")
    b.add_argument("--name", default="")
    b.add_argument("--out", default="")
    b.add_argument("--size", type=int, default=64, help="MiB, at least 40 for FAT32, 16 for NTFS")
    b.add_argument("--no-partition", action="store_true")
    b.add_argument("--media", default="", help="a folder of pictures and videos to put on it and delete")
    b.set_defaults(fn=cmd_build)
    r = sub.add_parser("run", help="validate a tool against a reference set")
    r.add_argument("--reference", required=True)
    r.add_argument("--tool", required=True, help="a profile's name or id")
    r.add_argument("--output", help="for a manual profile: the exported folder")
    r.add_argument("--stated-version")
    r.add_argument("--examiner")
    r.add_argument("--agency")
    r.add_argument("--note")
    r.add_argument("--no-rehash", action="store_true")
    r.set_defaults(fn=cmd_run)
    v = sub.add_parser("verify", help="check a record's signature")
    v.add_argument("file")
    v.set_defaults(fn=cmd_verify)
    sub.add_parser("log", help="the validation log, and whether its chain holds").set_defaults(fn=cmd_log)
    k = sub.add_parser("keygen", help="make this machine's signing key")
    k.add_argument("--owner", required=True)
    k.add_argument("--no-passphrase", action="store_true")
    k.add_argument("--replace", action="store_true")
    k.set_defaults(fn=cmd_keygen)
    f = sub.add_parser("add-fme", help="add a tool profile for FME")
    f.add_argument("--program", default="")
    f.add_argument("--workdir", default="")
    f.add_argument("--source", action="store_true", help="run FME from a source clone")
    f.set_defaults(fn=cmd_add_fme)
    n = sub.add_parser("nist", help="NIST CFReDS test data: list, files, fetch, verify, reference")
    n.add_argument("action", choices=["list", "files", "fetch", "verify", "reference"])
    n.add_argument("dataset", nargs="?", help=", ".join(nist.CATALOG))
    n.add_argument("--only", action="append", help="a file name pattern, e.g. dfr-0[1-5]-fat*; repeatable")
    n.add_argument("--dest", help="folder for the data set (default: the data folder)")
    n.add_argument("--from-folder", help="take files and saved pages from here, not the network")
    n.add_argument("--no-unpack", action="store_true")
    n.add_argument("--recheck", action="store_true", help="hash files already here again")
    n.set_defaults(fn=cmd_nist)
    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        # Double-clicked, or run with nothing: the interface is what was meant.
        args = ap.parse_args(["gui"] + (argv or []))
    return args.fn(args)
