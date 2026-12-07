"""Test media that decodes, each file's bytes unique.

Two rules from FME's own history. Fixtures must be real media: header stubs
let a carver pass every check while being wrong about real files. And no
two files in a reference set may share bytes: tools store identical bytes
once (FME's dedupe), so a duplicate would make one recovery count for two
expected files and the record would overstate.

Pictures come from Pillow. The two video formats are written here by hand,
because there is no video encoder to rely on: an AVI holding Motion JPEG,
and a QuickTime movie holding Photo-JPEG frames. Both are formats players
and FFmpeg decode, and both are carved by their structure, which is what
a tool is being tested on.
"""

from __future__ import annotations

import io
import struct

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - reported by `ftv doctor`
    Image = None
    ImageDraw = None

PICTURE_FORMATS = ("jpeg", "png", "gif", "bmp", "webp")
VIDEO_FORMATS = ("avi", "mov")
EXTENSION = {"jpeg": "jpg", "png": "png", "gif": "gif", "bmp": "bmp",
             "webp": "webp", "avi": "avi", "mov": "mov"}
KIND = {**{f: "image" for f in PICTURE_FORMATS},
        **{f: "video" for f in VIDEO_FORMATS}}


def need_pillow() -> None:
    if Image is None:
        raise RuntimeError("Pillow is needed to build test media "
                           "(pip install pillow)")


def _palette(n: int) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    # A cheap deterministic generator: the same n gives the same picture.
    a = (n * 97 + 31) % 256, (n * 57 + 101) % 256, (n * 131 + 17) % 256
    b = (255 - a[0]) // 2 + 40, (255 - a[1]) // 2 + 30, (255 - a[2]) // 2 + 60
    return a, b


def picture(n: int, width: int = 640, height: int = 480, frame: int = 0):
    """A picture no other n produces: a gradient, shapes, and its number."""
    need_pillow()
    a, b = _palette(n)
    img = Image.new("RGB", (width, height), a)
    draw = ImageDraw.Draw(img)
    for y in range(0, height, 4):
        t = y / max(1, height - 1)
        color = tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))
        draw.rectangle([0, y, width, y + 3], fill=color)
    step = 37 + n % 23
    for i in range(6):
        x = (n * 53 + i * step * 3 + frame * 11) % max(1, width - 80)
        y = (n * 29 + i * step * 2) % max(1, height - 80)
        box = [x, y, x + 40 + (n + i) % 50, y + 30 + (n * i) % 40]
        fill = ((a[0] + i * 40) % 256, (b[1] + i * 25) % 256, (n * 7 + i * 60) % 256)
        (draw.ellipse if i % 2 else draw.rectangle)(box, fill=fill, outline=(0, 0, 0))
    label = f"FTV test media #{n}" + (f"  frame {frame}" if frame else "")
    draw.rectangle([8, height - 30, 16 + 7 * len(label), height - 8], fill=(0, 0, 0))
    draw.text((12, height - 26), label, fill=(255, 255, 255))
    return img


def encode_picture(fmt: str, n: int, width: int = 640, height: int = 480) -> bytes:
    img = picture(n, width, height)
    out = io.BytesIO()
    if fmt == "jpeg":
        img.save(out, "JPEG", quality=88)
    elif fmt == "png":
        img.save(out, "PNG", optimize=False)
    elif fmt == "gif":
        img.convert("P", palette=Image.Palette.ADAPTIVE, colors=128).save(out, "GIF")
    elif fmt == "bmp":
        img.save(out, "BMP")
    elif fmt == "webp":
        img.save(out, "WEBP", quality=80, method=4)
    else:
        raise ValueError(f"not a picture format: {fmt}")
    return out.getvalue()


def _jpeg_frames(n: int, frames: int, width: int, height: int) -> list[bytes]:
    out = []
    for f in range(frames):
        buf = io.BytesIO()
        picture(n, width, height, frame=f + 1).save(buf, "JPEG", quality=80)
        out.append(buf.getvalue())
    return out


def avi_mjpeg(n: int, frames: int = 10, width: int = 320, height: int = 240,
              fps: int = 10) -> bytes:
    """An AVI 1.0 file of Motion JPEG frames, with an idx1 index."""
    need_pillow()
    jpegs = _jpeg_frames(n, frames, width, height)

    def chunk(tag: bytes, data: bytes) -> bytes:
        pad = b"\0" if len(data) % 2 else b""
        return tag + struct.pack("<I", len(data)) + data + pad

    def lst(kind: bytes, body: bytes) -> bytes:
        return b"LIST" + struct.pack("<I", len(body) + 4) + kind + body

    biggest = max(len(j) for j in jpegs)
    avih = struct.pack("<IIIIIIIIII4I",
                       1_000_000 // fps, biggest * fps, 0, 0x10,
                       frames, 0, 1, biggest, width, height, 0, 0, 0, 0)
    strh = (b"vids" + b"MJPG" + struct.pack("<IHHIIIIIIIi", 0, 0, 0, 0, 1, fps, 0,
                                            frames, biggest, 0xFFFFFFFF, 0)
            + struct.pack("<4h", 0, 0, width, height))
    strf = struct.pack("<IiiHH4sIiiII", 40, width, height, 1, 24, b"MJPG",
                       width * height * 3, 0, 0, 0, 0)
    hdrl = lst(b"hdrl", chunk(b"avih", avih)
               + lst(b"strl", chunk(b"strh", strh) + chunk(b"strf", strf)))

    movi_body = b""
    index = b""
    for j in jpegs:
        offset = 4 + len(movi_body)          # from the 'movi' fourcc
        movi_body += chunk(b"00dc", j)
        index += b"00dc" + struct.pack("<III", 0x10, offset, len(j))
    movi = lst(b"movi", movi_body)
    body = b"AVI " + hdrl + movi + chunk(b"idx1", index)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _atom(kind: bytes, *parts: bytes) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I", 8 + len(body)) + kind + body


def _full(kind: bytes, version_flags: int, *parts: bytes) -> bytes:
    return _atom(kind, struct.pack(">I", version_flags), *parts)


_MATRIX = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


def mov_photojpeg(n: int, frames: int = 10, width: int = 320, height: int = 240,
                  fps: int = 10) -> bytes:
    """A QuickTime movie of Photo-JPEG frames: ftyp, mdat, then moov."""
    need_pillow()
    jpegs = _jpeg_frames(n + 5000, frames, width, height)
    timescale = 600
    per_frame = timescale // fps
    duration = per_frame * frames
    stamp = 3_800_000_000 + n          # seconds since 1904, fixed

    ftyp = _atom(b"ftyp", b"qt  ", struct.pack(">I", 0x20050300), b"qt  ")
    mdat_data = b"".join(jpegs)
    mdat = _atom(b"mdat", mdat_data)
    first_sample = len(ftyp) + 8

    mvhd = _full(b"mvhd", 0, struct.pack(">IIII", stamp, stamp, timescale, duration),
                 struct.pack(">IH", 0x10000, 0x100), b"\0" * 10, _MATRIX,
                 struct.pack(">7I", 0, 0, 0, 0, 0, 0, 2))
    tkhd = _full(b"tkhd", 0x0F, struct.pack(">IIII", stamp, stamp, 1, 0),
                 struct.pack(">I", duration), b"\0" * 8,
                 struct.pack(">hhhH", 0, 0, 0, 0), _MATRIX,
                 struct.pack(">II", width << 16, height << 16))
    mdhd = _full(b"mdhd", 0, struct.pack(">IIII", stamp, stamp, timescale, duration),
                 struct.pack(">HH", 0, 0))
    hdlr_m = _full(b"hdlr", 0, b"mhlr", b"vide", b"\0" * 12, b"\x0cVideoHandler")
    vmhd = _full(b"vmhd", 1, struct.pack(">H3H", 0x40, 0x8000, 0x8000, 0x8000))
    hdlr_d = _full(b"hdlr", 0, b"dhlr", b"alis", b"\0" * 12, b"\x0bDataHandler")
    dinf = _atom(b"dinf", _full(b"dref", 0, struct.pack(">I", 1),
                                _full(b"alis", 1)))
    name = b"Photo - JPEG"
    entry_body = (b"\0" * 6 + struct.pack(">H", 1) + struct.pack(">HH", 0, 0)
                  + b"appl" + struct.pack(">II", 0, 512)
                  + struct.pack(">HH", width, height)
                  + struct.pack(">II", 72 << 16, 72 << 16)
                  + struct.pack(">IH", 0, 1)
                  + bytes([len(name)]) + name + b"\0" * (31 - len(name))
                  + struct.pack(">Hh", 24, -1))
    stsd = _full(b"stsd", 0, struct.pack(">I", 1), _atom(b"jpeg", entry_body))
    stts = _full(b"stts", 0, struct.pack(">III", 1, frames, per_frame))
    stsc = _full(b"stsc", 0, struct.pack(">IIII", 1, 1, frames, 1))
    stsz = _full(b"stsz", 0, struct.pack(">II", 0, frames),
                 b"".join(struct.pack(">I", len(j)) for j in jpegs))
    stco = _full(b"stco", 0, struct.pack(">II", 1, first_sample))
    stbl = _atom(b"stbl", stsd, stts, stsc, stsz, stco)
    minf = _atom(b"minf", vmhd, hdlr_d, dinf, stbl)
    mdia = _atom(b"mdia", mdhd, hdlr_m, minf)
    trak = _atom(b"trak", tkhd, mdia)
    moov = _atom(b"moov", mvhd, trak)
    return ftyp + mdat + moov


def make(fmt: str, n: int, size: str = "normal") -> bytes:
    """One sample of a format. `size` large makes a picture big enough to
    span many clusters, which is what fragmentation needs to matter."""
    if fmt in PICTURE_FORMATS:
        w, h = (1600, 1200) if size == "large" else (640, 480)
        return encode_picture(fmt, n, w, h)
    if fmt == "avi":
        return avi_mjpeg(n, frames=16 if size == "large" else 8)
    if fmt == "mov":
        return mov_photojpeg(n, frames=16 if size == "large" else 8)
    raise ValueError(f"unknown format {fmt}")


def sniff(data: bytes) -> str | None:
    """What a file is by its first bytes, for the seeded-drive path."""
    head = data[:16]
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head.startswith(b"BM"):
        return "bmp"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "avi"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"msf1", b"avif"):
            return "heic"
        return "mov" if brand == b"qt  " else "mp4"
    if head[4:8] in (b"moov", b"mdat", b"wide", b"free"):
        return "mov"
    if head[:4] in (b"II*\0", b"MM\0*"):
        return "tiff"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "mkv"
    if head[:3] == b"FLV":
        return "flv"
    if head[:4] == b"0&\xb2u":
        return "wmv"
    if head[:4] in (b"\x00\x00\x01\xba", b"\x00\x00\x01\xb3"):
        return "mpg"
    return None


SNIFF_KIND = {"jpeg": "image", "png": "image", "gif": "image", "bmp": "image",
              "webp": "image", "heic": "image", "tiff": "image",
              "avi": "video", "mov": "video", "mp4": "video", "mkv": "video",
              "flv": "video", "wmv": "video", "mpg": "video"}
