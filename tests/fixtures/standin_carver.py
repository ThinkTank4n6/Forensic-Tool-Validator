"""A deliberately simple carver, standing in for a real tool in the tests.

It carves JPEG (SOI to the first EOI) and PNG (signature to IEND) and
nothing else, reading straight through. So against a built reference set
it recovers every contiguous JPEG and PNG, mangles the fragmented ones,
and misses every other format -- a known mix of results for the tests to
expect.

    standin_carver.py IMAGE OUT [--modify-image] [--exit N] [--sleep S]
    standin_carver.py --version
"""

import os
import sys
import time

if "--version" in sys.argv:
    print("Stand-in Carver 1.2.3 (test fixture)")
    sys.exit(0)

image, out = sys.argv[1], sys.argv[2]
if "--sleep" in sys.argv:
    time.sleep(float(sys.argv[sys.argv.index("--sleep") + 1]))
with open(image, "rb") as fh:
    data = fh.read()
os.makedirs(out, exist_ok=True)
n = 0
i = 0
while True:
    j = data.find(b"\xff\xd8\xff", i)
    if j < 0:
        break
    k = data.find(b"\xff\xd9", j)
    if k < 0:
        break
    with open(os.path.join(out, f"carved_{n:04d}.jpg"), "wb") as fh:
        fh.write(data[j:k + 2])
    n += 1
    i = k + 2
i = 0
while True:
    j = data.find(b"\x89PNG\r\n\x1a\n", i)
    if j < 0:
        break
    k = data.find(b"IEND", j)
    if k < 0:
        break
    with open(os.path.join(out, f"carved_{n:04d}.png"), "wb") as fh:
        fh.write(data[j:k + 8])
    n += 1
    i = k + 8
with open(os.path.join(out, "carve_log.txt"), "w") as fh:
    fh.write(f"{n} files\n")
if "--modify-image" in sys.argv:
    with open(image, "r+b") as fh:
        fh.seek(100)
        fh.write(b"X")
code = int(sys.argv[sys.argv.index("--exit") + 1]) if "--exit" in sys.argv else 0
print(f"carved {n} files")
sys.exit(code)
