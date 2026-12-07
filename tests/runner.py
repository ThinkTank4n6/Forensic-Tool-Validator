"""Run every test script, each in its own interpreter, and say how it went.

    python tests/runner.py            every test
    python tests/runner.py web fme    only test_web.py and test_fme.py

Separate interpreters, because each test sets its own data folder at
import and a module imported by one must not carry its state into the next.
"""

import glob
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def main(names) -> int:
    scripts = sorted(glob.glob(os.path.join(HERE, "test_*.py")))
    if names:
        scripts = [s for s in scripts if any(f"test_{n}" in s for n in names)]
    failed, unchecked = [], []
    for path in scripts:
        name = os.path.basename(path)
        t0 = time.time()
        done = subprocess.run([sys.executable, path], capture_output=True, text=True,
                              cwd=os.path.dirname(HERE))
        out = done.stdout + done.stderr
        unchecked += [f"{name}: {line.strip()}" for line in out.splitlines()
                      if line.strip().startswith("not checked:")]
        state = "passed" if done.returncode == 0 else "FAILED"
        print(f"{state:>7}  {name}  ({time.time() - t0:.1f} s)")
        if done.returncode:
            failed.append(name)
            print("\n".join("         " + line for line in out.strip().splitlines()[-25:]))
    print()
    for line in unchecked:
        print(f"  {line}")
    print(f"{len(scripts) - len(failed)} of {len(scripts)} passed"
          + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
