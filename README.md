# Forensic Tool Validator

Black-box validation of forensic tools. A tool is run against a **reference
image** whose contents were written down before the image was made; every
file it writes is hashed by this program, independently of anything the
tool says about itself; and the result is kept as a **signed record**, with
a printable report and a line in a hash-chained log.

It answers the question asked on cross-examination: *how do you know your
tool works?* With a record of what was put on a test image, what this build
of the tool returned, judged against criteria the lab set in advance, signed
on the day.

By Christopher A. Tankelewicz (ThinkTank4n6). Written for, and first used on,
[Forensic Media Extractor](https://github.com/ThinkTank4n6/Forensic-Media-Extractor),
and works with any tool that writes recovered files to a folder.

## What it does

1. **Reference sets.** Two ways to make one:
   - **Build a test image.** A FAT32 or NTFS image, in an MBR partition as Windows
     formats a USB stick, every byte accounted for: allocated files in nested
     folders with long names; a picture and a video in two fragments; deleted
     files; a deleted file in two fragments; and files written to free space
     with no directory entry. Pictures are JPEG, PNG, GIF, BMP and WebP;
     videos are AVI (Motion JPEG) and QuickTime (Photo-JPEG), which decode.
     No two files share bytes.
   - **From a seeded drive.** For NTFS, exFAT, APFS, HFS+, ext4 or a real
     device. Choose a folder of media; it is hashed and copied into the set
     first. Copy it onto a wiped test drive, delete the files to be tested as
     deleted (and mark them), image the drive, and attach the image.
2. **Tools.** A tool with a command line is run by this program
   (`{image}` and `{out}` in its arguments; FME is a preset). A tool without
   one (Physical Analyzer, AXIOM, Griffeye, X-Ways) is run by the examiner,
   who exports what it recovered to a folder and types its version.
3. **A run.** The image is hashed and checked against the set; the tool's
   version is asked for and its program file hashed; the tool is run; the
   image is hashed again to show the tool did not change it; every file the
   tool wrote is hashed and compared with the set.
4. **The record.** Each expected file is *recovered* (same SHA-256),
   *truncated*, *with extra bytes*, *altered*, or *missed*. Each group
   (allocated, deleted, deleted and fragmented, unallocated) is judged
   against the set's acceptance criteria. Extra files are listed, and those
   that begin like an expected file are named. The record is signed with
   the examiner's Ed25519 key, written as `record.json` and `report.html`,
   and logged.

Nothing is summarized as "validated." The record says what was asserted, what
came back, and whether the lab's criteria were met, and its limitations
travel with it. See [docs/METHOD.md](docs/METHOD.md).

## NIST test data

**Reference sets › NIST test data**, or `ftv nist fetch <set>`, downloads
NIST's CFReDS carving and deleted-file-recovery test images, checks them
against the hashes NIST publishes where it publishes any, unpacks them, and
writes a signed manifest. **Make reference sets**, or `ftv nist reference
<set>`, turns NIST's layouts into reference sets, each file proved against the
image. See the manual for what "verified" does and does
not mean there.

## Running it

Windows: download `FTV-v<version>-windows.zip` from the
[releases](../../releases), check its SHA-256 against the `.sha256` beside it,
unzip, and double-click `ForensicToolValidator.exe`. The interface opens at
<http://127.0.0.1:8790/>.

From source (Python 3.11 or newer):

```
pip install -r requirements.txt
python launch.py            # the interface
python -m ftv --help        # the command line
```

The full how-to is the [user manual](MANUAL.md), which also opens inside the
program from **File › Manual**.

First time: **File › Settings** (name, agency), **File › Signing key** (make
it; publish its fingerprint), **Reference sets › Build a test image**,
**Tools › FME**, **Validate › Run validation**.

### Command line

```
ftv build-reference --out D:\ftv\fat32-ref
ftv add-fme --program "C:\Tools\FME\ForensicMediaExtractor.exe"
ftv run --reference D:\ftv\fat32-ref --tool "Forensic Media Extractor" --note "v2026.11.337 before casework"
ftv verify report.html
ftv log
```

## Where things are kept

Reference sets, runs, keys and the log are in
`%LOCALAPPDATA%\ForensicToolValidator` (Windows) or
`~/.local/share/forensic-tool-validator`, never in the program folder, so an
update cannot delete them. Each run is a folder holding `record.json`,
`report.html`, `SHA256SUMS.txt`, the tool's log and its output.

## Checking a record somewhere else

The report carries its record. On any machine with this program:
**Records › Verify a record**, or `ftv verify report.html`. A valid signature
shows the record is unchanged since it was signed by the key with the
printed fingerprint; compare that fingerprint with the one the examiner
published.

## Tests

```
python tests/runner.py
```

Each test is a script that prints what it checked. `test_fatbuilder.py`
reads every built image with a FAT32 reader written for the test from the
specification, sharing no code with the builder. `test_ntfsbuilder.py` reads
the NTFS ones with The Sleuth Kit and NTFS-3G. `test_fme.py` runs the real
FME when `FTV_FME_SOURCE` points at a clone of it (the CI job clones it).

## License

MIT. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
