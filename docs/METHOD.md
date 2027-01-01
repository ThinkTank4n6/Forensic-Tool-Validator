# Method, and what it does not show

Written to be disclosed. Every record carries a short form of the
limitations below; this is the long form.

## What a run asserts

For each file recorded in a reference set, a run asserts one of:

| Result | Meaning |
| --- | --- |
| Recovered | A file the tool wrote has the same SHA-256 as the original. |
| Truncated | A file the tool wrote is the start of the original, and stops early. |
| With extra bytes | A file the tool wrote is the whole original followed by other bytes. |
| Altered | A file the tool wrote begins as the original does and then differs. |
| Missed | Nothing the tool wrote begins like the original. |

Only **recovered** counts towards the acceptance criteria. The other three
are reported so a reader can see how the tool failed, not only that it did.
A partial result is claimed only past the bytes the original shares with any
other file in the set: pictures of one format and size begin identically, and
a shared header is not evidence of recovering a particular file. Candidates
are assigned best match first across the whole set.

Hashes are computed by this program from the files the tool wrote. The
tool's manifest, report and stated hashes are not read.

## Acceptance criteria

Each reference set holds, per group, the share of files that must be
recovered for a run to meet the criteria. They are set before the run and
copied into the record, so a record shows what the bar was on the day. The
defaults for a built set are 100% of allocated, 100% of deleted (contiguous)
and 100% of unallocated files. The deleted-and-fragmented group is reported
and not required on FAT32: once FAT releases a chain, no tool can know where the
second piece was. On NTFS it is required: the deleted record still lists every
piece.

These are a starting point. Setting them is the lab's decision, recorded in
its own procedures.

## The image

Before the tool runs, the image is hashed and compared with the hash the set
records; a mismatch means the run is not made, and that is recorded and
logged. After the tool runs, the image is hashed again: a tool that changed
its evidence does not meet the criteria, whatever it recovered.

For a manual run the image is checked before, but the tool ran outside this
program, so the record says the after-hash was not taken.

## What it does not show

- **Only what is on the set.** A built set tests FAT32 or NTFS, its file formats,
  this layout. It says nothing about exFAT, APFS, a phone extraction or
  an encrypted volume. Use seeded-drive sets for those.
- **Bytes, not metadata.** A match shows the bytes came back. It does not
  check the path, name, time stamps, deleted flag or source the tool reported.
- **Where from.** A match shows the bytes came back, not from which location
  on the image. Sets refuse two files with the same bytes for this reason.
- **Additional files are not errors by themselves.** Frames inside a video,
  thumbnails inside a picture, and copies of a fragmented file are files a
  tool may rightly write. They are listed, and those that begin like an
  expected file are named.
- **One build, one machine, one day.** Another build of the tool, another
  version of its libraries or another machine is another test.
- **Whose key.** A valid signature shows the record is unchanged since the key
  with the printed fingerprint signed it. That the key is the examiner's is
  shown outside the record, by the examiner publishing the fingerprint.
- **A NIST deleted-file set's hashes come from NIST's image.** NIST publishes no
  originals or hashes for those files. Each one is put together from the
  sectors NIST labeled as its own, cut to the size NIST's document gives. That
  shows a tool returned those sectors in the right order; it cannot show the
  sectors themselves are as NIST first wrote them. The carving sets do not
  have this limit: NIST publishes the original files.
- **The built image is made by this program.** Its correctness is checked by
  `tests/test_fatbuilder.py`, which reads every image with a FAT32 reader
  written for the test from the specification, sharing no code with the
  builder, by `tests/test_ntfsbuilder.py`, which reads the NTFS images with The
  Sleuth Kit and NTFS-3G's tools, and by the real FME reading both in CI. It
  has not been checked against Windows' own FAT32 and NTFS drivers; a seeded drive formatted by Windows is
  the check for that.

## The log

`validation_log.jsonl`: one line per finished run, appended and never edited.
Each line carries the SHA-256 of the line before it and of the record it
names. **Records › Check the log** walks the chain and re-hashes every record
on disk; a line removed or changed breaks the chain from there, and a record
changed after it was logged no longer matches its line. A canceled run is not
logged; a run that fails, or is not run, is.
