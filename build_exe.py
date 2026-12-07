"""Build the Windows folder: python build_exe.py [--clean]

Writes dist/ForensicToolValidator/, which runs without Python installed.
The Windows Release Build workflow runs this on every v* tag."""

import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))

if "--clean" in sys.argv:
    for d in ("build", "dist"):
        shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)

sys.exit(subprocess.call([sys.executable, "-m", "PyInstaller", "--noconfirm",
                          os.path.join(ROOT, "packaging", "ftv.spec")], cwd=ROOT))
