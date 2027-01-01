# Changelog

Releases are numbered Year.Month.Build. The build counter orders releases and
never resets.

## v2027.1.7

- **Build a test image** makes an NTFS image too (`ftv/ntfsbuilder.py`;
  `build-reference --filesystem NTFS`), with the same files as the FAT32 one
  and, if you give a folder, your own pictures deleted on it. The deleted file
  in two pieces is required on NTFS, as its record still lists every piece.
- Checked by The Sleuth Kit, which lists every file by its full path and returns
  each byte for byte, and by NTFS-3G's tools, which account for every cluster.
  Both now run in CI. **Not checked:** mounting one in Windows.
- The manual's table for this window was broken in two by a blank line.

## v2027.1.6

- **NIST's 2023 graphic files** (`carving-graphic`): eighteen images of GIF,
  HEIC, TIFF, JPG, BMP and PNG pictures, whole, off the sector boundary, and
  fragmented. NIST keeps the zip on Google Drive, so it is supplied by hand, and
  the manifest says so. All 18 images make a set, and each of their 108 files is
  found where NIST's document puts it.
- **Build a test image** takes a folder of your own pictures and videos, puts
  them on the image and deletes them (`build-reference --media`). NIST's deleted
  file images hold only text, so this is how to test a tool that keeps only
  media. Checked with NIST's 36 graphic originals: The Sleuth Kit returns all
  36 byte for byte.

## v2027.1.5

- **Reference sets from NIST's images** (`ftv/nistref.py`; Reference sets ›
  NIST test data › Make reference sets; `ftv nist reference SET`). NIST's
  deleted file recovery document, its basic carving layout page and its
  carving-report layouts become reference sets, one per image. Each expected
  file is proved against the image: carving fragments by finding their bytes
  in NIST's original files, deleted files by the label NIST wrote in every
  sector. Where a layout and its image disagree, the image is followed and the
  disagreement is listed in the set and in every report.
- Two more file states: **unallocated and fragmented**, and **unallocated,
  part of the file missing**. Neither has a criterion by default.
- **Run against NIST's live site for the first time, January 1, 2027.** All
  three pages are read correctly. Found there, and fixed:
  - `D1.pdf` and `D2.pdf`, test files, were filed as layout documents.
  - A file fetched with `--no-unpack`, or whose unpacked copy was deleted for
    room, was never unpacked by a later fetch.
- **Checked on NIST's images.** All 30 basic carving images and the 8 CFTT
  graphic images make a set. Of the 90 deleted-file images 72 do; the other 18
  have no deleted file whose bytes can be proved, and are refused with the
  reason. The Sleuth Kit finds none of the files listed as deleted still live,
  and returns the same bytes for 361 of the 729 by record. The rest it did not
  return whole, so NIST's labels are the only proof of them. For 56 of the 72 the
  counts equal NIST's own totals; 13 differ because NIST's document prints 40
  names of more, 2 have no total, and DFR-06-ext counts a grown file differently.
- **Slips in NIST's own material**, each followed by the image: twelve rows of
  the basic carving layout (a fragment of D1.pdf labeled D2.pdf, six wrong
  sector or size figures, misspelled names); DFR-07-two, whose table lists as
  deleted files its steps never delete; DFR-04, whose document says no
  directory entry is left where all of them are. NIST's
  `CarvingCreationAndAnalysis.zip` does not have the hash NIST publishes, and
  is rejected.
- `tests/test_nist.py` failed about once in 128 runs: it changed a byte of a
  random image to a value the byte could already have.
- **Not checked:** the CFTT video carving images (12 GB compressed).
- New requirement: `pypdf`, to read NIST's document.

## v2026.12.4

- Fixed the test suite on GitHub's Python 3.12 job: `tests/test_floor.py`
  failed there because the runner has no Python 3.11 to compile with. The
  3.11 job is where the floor is checked; other versions now note that and
  pass. No change to the program.

## v2026.12.3

- **NIST test data** (`ftv/nist.py`; Reference sets › NIST test data; `ftv nist
  list | files | fetch | verify`). Fetches three of NIST's CFReDS data sets:
  the CFTT carving-report images, the basic carving images (L0 to L5) with
  their layout page and original files, and the deleted file recovery images
  with their layout document. The files to fetch and the hashes NIST publishes
  are read from NIST's own pages at fetch time, and the pages are saved with
  their hashes. Writes a signed `dataset.json`.
- **What is called verified.** Only the carving-report downloads have hashes
  published by NIST (MD5 and SHA-1), so only they can be `verified`. Files
  from the other two sets are `unpublished`: hashed at first download, and
  reported as `changed` if a later copy differs. A `mismatch` is moved to
  `rejected/` and never unpacked. No hash found on a page that publishes them
  is a failure, not a pass.
- Downloads go only to NIST's host over HTTPS; a redirect or link elsewhere is
  refused and recorded. Interrupted downloads resume, and only if the server's
  file is unchanged. Archives are unpacked as untrusted data: regular files
  only, nothing outside the folder. Original test files that are themselves
  archives are never unpacked.
- `--from-folder` takes files and saved pages from a folder, for a machine
  without a connection.
- **Not tested against NIST's live site.** It was built where NIST's host
  cannot be reached; `tests/test_nist.py` uses a stand-in server shaped as the
  pages are described. The first real `ftv nist files carving-reports` is the
  check that the page is read correctly.
- Not in this release: turning NIST's layouts into a reference set's expected
  files (the adapters). The manifest and saved layout pages are what they will read.

## v2026.11.2

- A user manual (`MANUAL.md`): installing, first-time setup, reference sets
  (built and seeded), tool profiles, running, reading the report, records and
  verifying, a suggested lab procedure, the command line, where data is kept,
  troubleshooting, and a reference of every ribbon button.
- File › Help on the ribbon: **Manual** and **Method and limits** open the
  manual and `docs/METHOD.md` inside the program, rendered by a small built-in
  Markdown reader (no new package). The Windows build carries both.
- `tests/test_manual.py`: every ribbon button the manual names exists, and
  every button on the ribbon is in the manual's ribbon reference.
- American spelling in what the examiner reads ("canceled").
- Fixed: two runs of one tool started in the same second shared a folder name,
  and the second failed. A run's folder now carries its record ID.

## v2026.11.1

First release.

- Reference sets: a built FAT32 image (allocated, fragmented, deleted,
  deleted-and-fragmented and carve-only files; JPEG, PNG, GIF, BMP, WebP,
  AVI and QuickTime, all decodable), or a seeded drive of any file system.
- Tool profiles: command line (FME and FME-from-source presets) and run by hand.
- Runs: image hashed before and after, tool version and program hash
  recorded, output hashed independently, results recovered / truncated /
  with extra bytes / altered / missed, judged against per-group criteria.
- Signed records (Ed25519), printable HTML report carrying the record, and a
  hash-chained validation log.
- The interface: FME's title bar and ribbon, on 127.0.0.1:8790, guarded by a
  per-launch token and a host check.
- Found while building: pictures of one format and size share their first
  32 bytes, so a partial match on the header alone named the wrong file. A
  partial now counts only past the bytes a file shares with any other in the
  set, assigned best match first (`tests/test_compare.py`).
