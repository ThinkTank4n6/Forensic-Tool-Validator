"""Every kind of test media decodes, and no two samples share bytes.

Header stubs let a carver pass every check while being wrong about real
files, so each picture is opened by Pillow and each video's structure is
walked; where OpenCV or FFmpeg is present, the videos are decoded too.
"""

import io
import shutil
import struct
import subprocess

from _util import check, done, not_checked, workdir

from ftv import media_samples as m

tmp = workdir("ftv-media")
print("test_media: test media is real and unique")

from PIL import Image

seen = set()
for fmt in m.PICTURE_FORMATS:
    data = m.make(fmt, 7)
    img = Image.open(io.BytesIO(data))
    img.load()
    check(f"{fmt} opens in Pillow as {img.format}", img.size == (640, 480))
    check(f"{fmt} is what sniff() says", m.sniff(data) == fmt, str(m.sniff(data)))
    seen.add(data)

avi = m.make("avi", 7)
check("AVI: RIFF size is the file's size less 8", struct.unpack("<I", avi[4:8])[0] == len(avi) - 8)
check("AVI: has an idx1 index", b"idx1" in avi)
check("AVI: sniffs as avi", m.sniff(avi) == "avi")
mov = m.make("mov", 7)
offset, atoms = 0, []
while offset < len(mov):
    size = struct.unpack(">I", mov[offset:offset + 4])[0]
    atoms.append(mov[offset + 4:offset + 8])
    offset += size
check("MOV: top-level atoms are ftyp, mdat, moov and fill the file exactly",
      atoms == [b"ftyp", b"mdat", b"moov"] and offset == len(mov), str(atoms))
check("MOV: sniffs as mov", m.sniff(mov) == "mov")
seen.update([avi, mov])

big = m.make("jpeg", 7, "large")
check("a large picture is larger", len(big) > len(m.make("jpeg", 7)))
check("the same number twice gives the same bytes", m.make("png", 3) == m.make("png", 3))
many = {m.make(f, n) for f in ("jpeg", "png", "gif") for n in range(1, 8)}
check("21 samples, 21 different files", len(many) == 21)

for name, data in (("avi", avi), ("mov", mov)):
    path = f"{tmp}/t.{name}"
    with open(path, "wb") as fh:
        fh.write(data)
    if shutil.which("ffmpeg"):
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "null", "-"],
                           capture_output=True, text=True)
        check(f"{name}: FFmpeg decodes it without an error", r.returncode == 0 and not r.stderr.strip(),
              r.stderr[:200])
    else:
        try:
            import cv2
        except ImportError:
            not_checked(f"{name} decoding: neither FFmpeg nor OpenCV is installed")
            continue
        cap = cv2.VideoCapture(path)
        frames = 0
        while cap.read()[0]:
            frames += 1
        check(f"{name}: OpenCV decodes all 8 frames", frames == 8, str(frames))

done()
