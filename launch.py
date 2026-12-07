"""Start Forensic Tool Validator. Double-clicked, it opens the interface;
with arguments it is the command line (`launch.py run ...`, `launch.py verify ...`).

This is also the entry point the Windows build is made from."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ftv.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
