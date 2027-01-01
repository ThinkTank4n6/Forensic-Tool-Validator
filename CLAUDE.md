# CLAUDE.md — engineering handbook

Read this before changing anything. It is for whoever works on this next,
usually a new session with no memory of the last one. The conventions are
Forensic Media Extractor's; where this says less, FME's CLAUDE.md applies.

**What this program is for.** A record from here may be produced in court to
show a tool was tested. A record that overstates is worse than none. So: a
check that did not run is never reported as passed; nothing is called
"validated"; the limitations travel in the record.

## Architecture

```
ftv/media_samples.py  test media that decodes; hand-written AVI and QuickTime
ftv/fatbuilder.py     the FAT32 image and its ground truth
ftv/ntfsbuilder.py    the NTFS image, with the same methods as the FAT32 one
ftv/reference.py      reference sets: built, seeded, image attached, registry
ftv/nist.py           NIST CFReDS data sets: fetch, check against published hashes, manifest
ftv/nistref.py        NIST's layouts to reference sets, proved against the image
ftv/profiles.py       how a tool is run (command / manual)
ftv/compare.py        expected against found: recovered/truncated/extra/altered/missed
ftv/runner.py         one run: hash, run, hash again, compare, seal
ftv/signing.py        Ed25519 keys, canonical JSON, sign, verify
ftv/record.py         record.json, report.html, the hash-chained log
ftv/jobs.py           long work on threads the page polls
ftv/web/app.py        Flask; ui/page.html + styles.css + app.js assembled at load
ftv/web/markdown.py   renders MANUAL.md and docs/METHOD.md for File › Help
ftv/cli.py            the command line; no arguments opens the interface
```

The arrow points one way: web → runner → compare/record/signing → reference
→ ntfsbuilder → fatbuilder → media_samples.

## Rules

- **Hashes come from `hashing.py`, from bytes on disk.** Never read a tool's
  manifest for its hashes; that is the tool validating itself.
- **Only an exact SHA-256 is "recovered."** Partials are reported, never counted.
- **No two expected files may share bytes.** Tools dedupe; one recovery would
  answer for two. The builder asserts it; seeded sets leave duplicates out
  and say so.
- **A partial counts only past the prefix a file shares with any other
  expected file**, assigned best match first. Shared headers named the wrong
  file once.
- **A built set's states are facts.** Only a seeded set's can be edited.
- **Every finished run is logged, including failures and "not run."** A
  canceled run is not.
- **The signature covers the canonical JSON with the signature block removed.**
  Anything added to a record must be JSON-serializable and deterministic.
- **The server runs programs.** 127.0.0.1 only, host check, per-launch token
  on every route but `/` and `/favicon.ico`. Report and key links carry it as `?t=`.
- **"Verified" needs a hash NIST published.** `nist.py` reads the file list
  and the hashes from NIST's pages at fetch time; no NIST hash is ever written
  into this program. A file with no published hash is `unpublished`, never
  verified. Hosts and schemes are fixed in `Net`; tests pass their own `Net`
  and catalog rather than an environment switch.
- **A NIST layout is never taken at its word.** It says what to look for; the
  image's bytes decide, and every disagreement goes in the set and the report.
  Checked on January 1, 2027 against NIST's own totals and The Sleuth Kit.
- **Python 3.11 is the floor.** No same-kind quote or backslash inside an
  f-string's braces. `tests/test_floor.py` compiles everything with 3.11.
- **American English** in everything the examiner reads.
- **The manual follows the ribbon.** A button added, renamed or removed is
  changed in `MANUAL.md`'s ribbon reference in the same change;
  `tests/test_manual.py` fails until it is.
- **Version:** bump `VERSION`, `ftv/VERSION` and `pyproject.toml` together,
  with a CHANGELOG entry, for every change that ships. Year.Month.Build; the
  build counter never resets.

## Tests

```
python tests/runner.py              # everything
python tests/test_compare.py        # one
FTV_FME_SOURCE=<fme clone> python tests/test_fme.py
```

Scripts, not a framework; each prints what it checked and uses its own
`/tmp/<name>-<pid>` folder. `FTV_TESTS_STRICT=1` (the CI job) fails a check
that could not run. `test_fatbuilder.py` is the independent reader of the
built image: change the builder, and that test is the proof it is still right.

## Open

- NIST's `CarvingCreationAndAnalysis.zip` does not have the MD5 or SHA-1 its
  page publishes (seen January 1, 2027). It holds only scripts; nothing here needs it.
- NIST's 2023 graphic files document never says that each image opens with 8
  sectors of fill, or that a file ending on a sector boundary is padded with a
  whole extra sector. `parse_graphic` allows for both; all 108 files are then
  where it says.
- `nistref.py` has not been run on the CFTT video images (12 GB compressed).
- NIST's pages change on every fetch: its host adds a script. A saved page's
  hash shows the copy is unchanged, not that NIST's page is.
- NIST's DFR document prints 40 of the deleted files on its largest images.
- On dfr-08-ntfs NIST says Azha, Diphda and Mimosa keep their metadata; The
  Sleuth Kit finds no record for them. The set follows NIST: a miss there may
  be NIST's slip, not the tool's.
- Every file on NIST's DFR images is text. A tool that keeps only media
  recovers none of them, and that says nothing about its deleted-file recovery.
- The Windows build (`packaging/ftv.spec`) is exercised only by the release
  workflow; run its smoke steps after any packaging change.
- Built sets are FAT32 and NTFS. An exFAT builder would need the same
  independent-reader test. The NTFS one has not been mounted by Windows, and
  holds no resident, overwritten, compressed or encrypted files.
- Trusted keys: a record shows its key's fingerprint, and the examiner
  publishes theirs. A list of a lab's trusted fingerprints is not built yet.
