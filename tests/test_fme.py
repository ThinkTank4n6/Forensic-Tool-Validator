"""The real Forensic Media Extractor, against a built reference set.

Needs a clone of FME: set FTV_FME_SOURCE to its folder (the CI job clones
it). This is the check that the FME preset's command line is right and
that the whole chain works with the tool it was written for. It asserts
only what the default criteria require -- every allocated, deleted and
unallocated file back byte for byte -- so it fails when FME regresses,
which is what it is for.
"""

import os
import sys
import time

from _util import check, done, not_checked, workdir

tmp = workdir("ftv-fme")
print("test_fme: FME against a built reference set")

src = os.environ.get("FTV_FME_SOURCE", "")
if not src or not os.path.isfile(os.path.join(src, "fme", "__init__.py")):
    not_checked("FME itself: set FTV_FME_SOURCE to a clone of Forensic-Media-Extractor")
    done()
    sys.exit(0)

from ftv import jobs, profiles, record, reference, runner, signing

preset = dict(profiles.PRESETS["fme-source"], program=sys.executable, workdir=src)
prof = profiles.save(preset)
signing.generate("CI")
for filesystem in reference.BUILDERS:
    print(filesystem)
    ref = reference.build_image(f"{tmp}/{filesystem}", filesystem=filesystem)
    job = jobs.start("run", "fme", lambda j: runner.run(j, ref["_path"], prof["id"],
                                                        note="CI known-answer run"))
    while job.state == "running":
        time.sleep(0.2)
    check("the run finished", job.state == "done", job.error)
    if job.state == "done":
        rec = record.read_any(job.result["record"])
        t = rec["tool"]
        print(f"  FME reported version {t['reported_version']}, exit {t['exit_code']}, {t['seconds']} s")
        check("FME's version was read", bool(t["reported_version"]))
        check("FME exited cleanly", t["exit_code"] == 0, rec["tool"].get("log_tail", "")[-400:])
        check("FME did not change the image", rec["source_integrity"]["unchanged"] is True)
        for a in rec["results"]["acceptance"]:
            print(f"    {a['group']:<20} required {a['required']}  achieved {a['achieved']}")
        check("FME meets the default criteria", rec["outcome"] == "criteria met", rec["outcome"])
        frag = [f for f in rec["results"]["files"] if f["state"] == "deleted-fragmented"]
        print(f"  the deleted, fragmented file: {frag[0]['result']}")
done()
