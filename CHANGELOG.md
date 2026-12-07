# Changelog

Releases are numbered Year.Month.Build. The build counter orders releases and
never resets.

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
