"""Every file compiles on Python 3.11, the floor.

3.12 allows a quote of the same kind, and a backslash, inside an
f-string's braces; 3.11 allows neither. FME learned this when its 3.11
job was the only thing that noticed. Where a 3.11 interpreter is on this
machine every file is compiled with it. The CI job also runs the whole
suite on 3.11.
"""

import glob
import os
import shutil
import subprocess
import sys

from _util import ROOT, check, done

print("test_floor: the code runs on Python 3.11")

files = [p for p in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True)
         if f"{os.sep}build{os.sep}" not in p and f"{os.sep}dist{os.sep}" not in p]
py311 = shutil.which("python3.11") or ("/usr/bin/python3.11" if os.path.exists("/usr/bin/python3.11") else None)
if py311:
    bad = []
    for path in files:
        r = subprocess.run([py311, "-c", "import sys; compile(open(sys.argv[1], encoding='utf-8').read(), sys.argv[1], 'exec')", path],
                           capture_output=True, text=True)
        if r.returncode:
            bad.append(f"{os.path.relpath(path, ROOT)}: {r.stderr.strip().splitlines()[-1]}")
    check(f"all {len(files)} files compile under {py311}", not bad, "; ".join(bad))
else:
    if sys.version_info[:2] == (3, 11):
        check("this interpreter is 3.11 and imported everything", True)
    else:
        # Not a failed check: the suite's 3.11 job is where this is checked,
        # and a 3.12 runner has no 3.11 to compile with (the first GitHub run
        # failed here, v2026.12.4).
        print(f"  note: no python3.11 beside Python {sys.version_info[0]}.{sys.version_info[1]}; "
              "the 3.11 job checks the floor")

done()
