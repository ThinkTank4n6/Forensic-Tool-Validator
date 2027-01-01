# Forensic Tool Validator — User Manual

This manual covers installing the program, making reference sets, setting up
tools, running a validation, reading the report, and keeping the records. It
opens inside the program from **File › Manual**.

## Contents

1. [What the program is for](#what-the-program-is-for)
2. [Installing and starting](#installing-and-starting)
3. [The screen](#the-screen)
4. [First-time setup](#first-time-setup)
5. [Reference sets](#reference-sets)
6. [Tools](#tools)
7. [Running a validation](#running-a-validation)
8. [Reading the result and the report](#reading-the-result-and-the-report)
9. [Records, the log and verifying](#records-the-log-and-verifying)
10. [A validation procedure for the lab](#a-validation-procedure-for-the-lab)
11. [The command line](#the-command-line)
12. [Where things are kept](#where-things-are-kept)
13. [Troubleshooting](#troubleshooting)
14. [Ribbon reference](#ribbon-reference)

## What the program is for

Forensic Tool Validator tests a forensic tool the way a lab tests a method:
against material whose contents are known in advance.

1. A **reference set** is an image plus a list, made before the image, of
   every picture and video on it, with its hashes.
2. The tool is run against the image. Every file it writes is hashed by this
   program; the tool's own manifest and hashes are never used.
3. Each file on the list is marked recovered, truncated, with extra bytes,
   altered, or missed, and each group is judged against **acceptance
   criteria** you set in advance.
4. The result is a **signed record**, a printable **report**, and a line in a
   **log** that shows if any entry is later changed.

It answers the question *"How do you know your tool works?"* with evidence:
what was on the test image, what this build of the tool returned, the bar it
had to meet, and the date, signed.

The program never says a tool is "validated." A report says what was tested
and whether your criteria were met, and lists what the test does not show.

## Installing and starting

### The Windows release (recommended)

1. Download `FTV-v<version>-windows.zip` and `FTV-v<version>-windows.zip.sha256`
   from the GitHub releases page.
2. Check the download in Command Prompt:
   `certutil -hashfile FTV-v<version>-windows.zip SHA256`, and compare it with
   `type FTV-v<version>-windows.zip.sha256`.
3. Right-click the zip › **Properties** › tick **Unblock** › **OK**, then extract it.
4. Double-click `ForensicToolValidator.exe`. A console window opens and the
   interface opens in your browser at `http://127.0.0.1:8790/`.

Closing the console window stops the program. Python is not needed.

### From source

Python 3.11 or newer. In Command Prompt, in the program's folder:

```
python -m pip install -r requirements.txt
python launch.py
```

If `python` is not recognized, use `py` in its place. On a machine without
internet, download the packages elsewhere with
`python -m pip download -r requirements.txt -d wheels`, copy the `wheels`
folder over, and install with
`python -m pip install --no-index --find-links wheels -r requirements.txt`.

### Updating

Replace the program folder with the new release. Your reference sets, tools,
keys, runs and log are kept elsewhere (see
[Where things are kept](#where-things-are-kept)) and are not touched.

## The screen

- **The title bar** shows the program's name and version. On the right, a
  badge shows whether this machine has a signing key, and another appears
  while something is running.
- **The ribbon** has five tabs, in the order the work happens: **File**,
  **Reference sets**, **Tools**, **Validate** and **Records**. Each tab shows
  groups of buttons; hover a button to read what it does. A gray button is
  not available yet (for example, **Cancel** when nothing is running).
- **The page** under the ribbon changes with the tab. File opens windows over
  the current page rather than a page of its own.
- **Messages** appear at the bottom right and close by themselves. Errors stay
  longer and have a red edge.

## First-time setup

Do these once, before the first run.

### 1. Your name and agency

**File › Settings**. Enter the examiner name and agency as they should appear
on every report, and press **Save**. Each run can still override them.

### 2. The signing key

**File › Signing key**. Enter whose key it is (for example "Det. A. Example,
County DA CID") and, if you want, a passphrase.

- **With a passphrase**, the key cannot sign without it, so a copy of the key
  file alone is useless to someone else. You type it at each run.
- **Without one**, runs sign without asking. Anyone who can log in as you can
  sign as you.

Every record made on this machine is signed with this key. The window shows
its **fingerprint**, sixteen groups of four characters, which is also printed
on every report.

**Publish the fingerprint** where a reader can find it: the lab's SOP, your
CV, or a web page. A valid signature shows a record has not changed since it
was signed by that key. The published fingerprint is what shows the key is
yours.

**Export public key** in the same window saves the public half as a `.pem`
file, for anyone who needs to check your records. It contains nothing secret.

To **replace a key** (a new machine, a lost passphrase), open **Replace this
key** in the same window. The old key is kept beside the new one, renamed,
so records it signed can still be checked.

## Reference sets

A reference set is a folder holding:

- `reference.json`: the list of expected files (path, format, state, size,
  MD5, SHA-1, SHA-256), the image's hashes, and the acceptance criteria;
- the image itself, for a built set;
- `content\`: a copy of every expected file, used to measure partial
  recoveries.

Every set has a **reference set ID**, a hash of the image's hash and every
expected file's hash and state. A record names the ID it was judged against,
so a list changed after the fact cannot be passed off as the original.

The **Reference sets** tab lists the sets on this machine. Click one to see
its details, criteria and files.

### Building a test image

**Reference sets › Build a test image**.

| Field | What to enter |
| --- | --- |
| File system | FAT32, as memory cards and USB sticks use, or NTFS, as Windows drives use. |
| Name | How it will appear in lists and reports. Leave empty to have it named after the file system. |
| Folder for the set | Leave empty to keep it in this machine's data folder, or choose an empty folder. |
| Volume size | 64 MiB is enough; 40 MiB is the smallest that is FAT32 by the specification, and 16 MiB the smallest for NTFS. |
| In an MBR partition | On: the volume starts at sector 2048, as Windows formats a USB stick, so the tool must find the partition. Off: the image is the bare volume. |
| Folder of your own pictures and videos | Optional. Every picture and video in it is also put on the image, under `Deleted media`, and deleted. The volume grows to fit, up to 1 GB of media. Files with the same bytes as another are left out and listed. |

Use the last field to test deleted file recovery on real camera and phone files,
such as the HEIC and JPG originals in NIST's 2023 graphic files set. The image
is then yours, not NIST's, and the record says it was built here.

Besides any of your own, the image holds 21 media files and a few non-media files:

| Group | What is there | What it tests |
| --- | --- | --- |
| Allocated | 9 files in nested folders, with long and short names; one picture and one video in two pieces | Reading the file system, following a fragmented chain |
| Deleted | 5 deleted files whose data is in one piece | Recovering deleted entries |
| Deleted and fragmented | 1 deleted file in two pieces | What a tool says when the chain is gone; no tool can rebuild it, so it is reported but not required. On NTFS the deleted record still lists every piece, so there it is required |
| Unallocated | 6 files in free space with no directory entry | Carving |

Formats are JPEG, PNG, GIF, BMP, WebP, AVI (Motion JPEG) and QuickTime MOV
(Photo-JPEG). Every file decodes, and no two files share bytes. A non-media
file sits between the two pieces of each fragmented file, so a carver that
reads straight through picks up the wrong bytes rather than zeros.

On NTFS a deleted file is made as Windows leaves one: its MFT record is marked
free, its name is gone from the folder, and its clusters are released. What
these images do not hold: a deleted file small enough to sit inside its MFT
record, one partly overwritten, alternate data streams, and compressed or
encrypted files. The deletions follow published descriptions of NTFS and have
not been compared with a drive deleted by Windows; use a seeded drive for that.

The image's states are facts of how it was built and cannot be edited. The
criteria can.

### Making a set from a seeded drive

Use this for any file system the program cannot build (exFAT, APFS, HFS+,
ext4), for NTFS as Windows itself writes it, or for a real device. The order matters: the files are recorded
**before** they go on the drive.

1. Put the pictures and videos for the test in a folder. Use files that
   matter to your casework (phone photos, HEIC, MP4).
2. **Reference sets › From a seeded drive**. Choose that folder and give the
   set a name such as "NTFS 32 GB USB, Windows 11". Press **Make the set**.
   Every media file is hashed and copied into the set. Files with the same
   bytes as one already taken are left out and listed under the criteria.
   Non-media files are ignored.
3. Wipe the test drive, format it with the file system to test, and copy the
   folder onto it.
4. Delete the files you want tested as deleted. In the set, change each one's
   **State** to `deleted` (or `deleted-fragmented` if you know it was in
   pieces), and press **Save changes**.
5. Image the drive with your usual imaging tool, to a raw (`.dd`) or E01 file.
6. Select the set and press **Reference sets › Attach image**. Choose the image
   and type the file system. The image is hashed and its hash recorded.

Write down in your notes how the drive was wiped, formatted and imaged. The
set records the files and the image; the steps in between are yours to
document.

### NIST test data

**Reference sets › NIST test data** downloads test images from NIST's CFReDS
project, checks them, and writes a manifest. Four data sets are known:

| Data set | What it is | Hashes published by NIST |
| --- | --- | --- |
| `carving-reports` | The dd images behind NIST's CFTT file carving test reports (graphic and video), their layouts, the original files and NIST's scripts | MD5 and SHA-1 |
| `carving-basic` | Thirty basic carving images, levels L0 to L5, the layout page and the original files | None |
| `dfr` | The deleted file recovery images for FAT, exFAT, NTFS, ext and HFS+, and NIST's layout document | None |
| `carving-graphic` | Eighteen carving images from 2023: GIF, HEIC, TIFF, JPG, BMP and PNG, each whole on a sector boundary, whole off it, and fragmented, with the layout document and the original files | None |

NIST keeps `carving-graphic` on Google Drive, not on its own host, so this
program does not download it. Download `file-carving-graphic-files-cftt-test-data.zip`
from the links at cfreds.nist.gov/all/NIST/FileCarvingGraphicFiles, give the
folder it is in, and press **Take the zip**. The manifest says it was supplied
by hand. These images have no file system, so they test carving only.

For each of the others data set, press **Download**. To take only some files, type a
pattern first, such as `dfr-0[1-5]-fat*` or `L0_*`; several patterns can be
separated by spaces. The sets are large, so start with a pattern.

What happens:

1. NIST's page for the set is read and saved. The files to fetch, and any
   hashes NIST publishes, come from that page, not from a list in this program.
2. Each file is downloaded from NIST's host over HTTPS. An interrupted
   download carries on from where it stopped.
3. Each file's MD5, SHA-1 and SHA-256 are taken and compared.
4. NIST's own packaging (`.bz2`, `.tbz2`, `.zip`) is unpacked and every
   unpacked file hashed. The original test files are never unpacked, even
   those that are archives.
5. `dataset.json` is written in the set's folder and signed with your key.

Each file ends in one of these states:

| State | Meaning |
| --- | --- |
| verified | NIST publishes a hash for the file and the download has it. |
| unpublished | NIST publishes no hash. The hashes were taken here at first download. This shows a later copy is the same file; it does not show it is the file NIST published. |
| mismatch | The download does not have NIST's published hash. It is moved to `rejected` and not unpacked. |
| hash-not-found | The page publishes hashes, but none was found for this file. Treated as a failure. |
| changed | A file with no published hash differs from the copy first downloaded here. |

Only `carving-reports` can be **verified**. For `carving-basic` and `dfr`, the manifest
says in words that NIST publishes no hashes; cite them as "downloaded from
NIST's site on this date, with these hashes," not as verified against NIST.

**Check** hashes every file in the set again, including what was unpacked and
the saved pages, compares them with the manifest, and checks its signature.

A file already in the set's folder is never downloaded over. If one has been
altered, the next download reports it. To start a set again from nothing,
delete its folder (the **Folder** button opens it).

On a machine without internet, download the files and save NIST's page on
another machine, copy them over, and use the command line with
`--from-folder` (see [The command line](#the-command-line)).

Every deleted file recovery image unpacks to 1 GB except the exFAT ones (66
MB), and they do not compress on disk, so all 90 need about 75 GB. Fetch them a few at a
time; an unpacked image can be deleted once its runs are done, and the next
**Download** unpacks it again without downloading it.

### Reference sets from NIST's images

Once a set is downloaded, **Make reference sets** (in the same window, or
`ftv nist reference SET --only PATTERN`) makes one reference set per unpacked
image that matches the pattern. For the deleted file recovery images, download the
layout document too: add `setup*` to the pattern.

NIST's layouts hold slips, so they are checked against the image, and the
image decides:

| Data set | What is expected | How it is proved |
| --- | --- | --- |
| `carving-basic`, `carving-reports`, `carving-graphic` | NIST's original files | Each fragment's bytes are found in an original file |
| `dfr` | The deleted files NIST's document lists, if all their sectors survive | Every sector carries a label NIST wrote: file name, folder, sector number |

The set's details, and every report made with it, list:

- **where NIST's layout and its image disagree**, such as a misspelled name or
  a wrong sector number;
- **what was left out, and why**: an overwritten file, or one NIST's table
  calls deleted though its own steps never delete it.

Points to know before relying on one:

- **The deleted file recovery images hold only text files.** A tool that
  recovers only pictures and video, such as FME, recovers nothing from them.
  That is a fact about the tool and the set, not a failed recovery.
- NIST's document prints only 40 of the deleted files on its largest images
  (DFR-08-fat, 09, 10 and 13). Only those are judged, and the set says so.
- A deleted file the file system has no record of left is in the
  **unallocated** group: only carving can find it.
- On the ext images, deleted files have no criterion to start with: ext3 and
  ext4 clear a file's list of blocks when it is deleted.
- Files still live on a deleted file recovery image are not expected: NIST's
  document does not give their sizes. They appear as additional files.
- The basic images include documents, archives and audio. Lower the criteria
  for what a tool does not claim to recover before the run.
- The fragments of L1 images lie one after the other, so a carver sees them
  as whole. L2 is the first level that tests fragmentation.
- Files on L3 images have parts NIST left out. They are **unallocated,
  incomplete**, can only be partly recovered, and have no criterion.

### Acceptance criteria

In a set's details, **Acceptance criteria** lists each group with a
**Required %**: the share of that group's files that must come back byte for
byte for a run to meet the criteria. Leave a box empty to report a group
without requiring it. Press **Save changes**.

A built set starts at 100% for allocated, deleted and unallocated files, and
no requirement for deleted and fragmented on FAT32 (100% on NTFS). These are a starting point; the
right bar is your lab's decision. Set it **before** the run, and record why in
your procedures. Each record keeps a copy of the criteria in force when it ran.

### Other buttons for a selected set

- **Check the image**: hashes the image again and says whether it is still
  the one the set records. Runs do this automatically.
- **Show its folder**: opens the set's folder.
- **Remove from list**: takes the set off this machine's list. Nothing is
  deleted from disk; **Open a set** brings it back.
- **Open a set**: adds a set from another folder, a shared drive or another
  lab. Choose its `reference.json` or its folder.

## Tools

A **tool profile** says how a tool is run and how to read what it wrote. The
**Tools** tab lists the profiles; click one to edit it.

### Forensic Media Extractor

**Tools › FME**. Set **Program** to `ForensicMediaExtractor.exe` in FME's
release folder (use **Browse…**) and press **Save**. Press **Ask its
version**: it should show FME's version, such as `2026.11.337`.

**Tools › FME from source** runs FME with Python from a clone of its
repository. Set **Working folder** to the clone, for example
`%USERPROFILE%\Downloads\Claude\Forensic-Media-Extractor`.

### Any command-line tool

**Tools › Command-line tool**.

| Field | What it is |
| --- | --- |
| Name | As it will appear on reports. Include the product, not the version. |
| Program | The executable. A name on PATH (such as `python`) works too. |
| Arguments | The command line after the program. `{image}` becomes the image's path and `{out}` an empty output folder made for the run. Both must appear. Put quotes around each, as in `"{image}"`, so paths with spaces stay one argument. |
| Version arguments | What makes the tool print its version, such as `--version`. The printed version is recorded and shown on the report. |
| Working folder | Optional; the folder the tool is started in. |
| Time limit | Minutes before the tool is stopped; 0 for none. A run that hits the limit does not meet the criteria. |
| Set aside | Patterns, one per line, for the tool's own reports, previews and logs (such as `*.csv` or `_previews/`), so they are not counted as additional files. A set-aside file that matches an expected file still counts. |

Nothing is passed through a shell, so pipes and redirection do not work in
the arguments.

### A tool with no command line

**Tools › Run by hand**, for Physical Analyzer, AXIOM, Griffeye, X-Ways and
similar. Give it a name and the patterns to set aside. When you run a
validation with it:

1. Open the reference image in the tool yourself, and process it as you would
   evidence.
2. Export every recovered picture and video to an **empty** folder.
3. In **Validate**, choose the tool, give that folder, and type the version
   exactly as the tool shows it in its About window.

The report says the tool was run by the examiner, outside this program.

### Other buttons for a selected tool

- **Ask its version**: runs the version command and shows what the tool
  printed.
- **Remove**: deletes the profile. Records already made keep a copy of the
  profile they used.

## Running a validation

On the **Validate** tab:

1. Choose the **Reference set**. Sets without an image are grayed out.
2. Choose the **Tool**. For a tool run by hand, give the output folder and the
   version.
3. Check **Examiner** and **Agency**, and enter the **Reason for this run**,
   such as "v2026.11.337 before use on casework."
4. Leave **Hash the image again after the run** on.
5. If your key has a passphrase, enter it.
6. Press **Run validation** (or the ribbon button of the same name).

What happens, in order, shown under the progress bar:

1. The image is hashed and compared with the set. If it does not match, the
   tool is **not run**, and a record saying so is still signed and logged.
2. The tool is asked for its version, and its program file is hashed.
3. The tool is run into an empty folder; its console output goes to
   `tool.log`.
4. The image is hashed again, to show the tool did not change it.
5. Every file the tool wrote is hashed and compared with the set.
6. The record is signed, the report written, and the run logged.

**Cancel** stops the tool and the run. A canceled run is not logged; every
finished run is, including one that fails.

## Reading the result and the report

When the run finishes, **Result** shows the outcome, the counts, and
**Open the report**. The report is a printable page: to make a PDF of it,
press Ctrl+P in the browser and choose Save as PDF.

### The outcome

| Outcome | Meaning |
| --- | --- |
| Criteria met | Every required group reached its required percentage, and the image was unchanged. |
| Criteria not met | A required group fell short, the tool changed the image, or it ran past its time limit. The reason is given. |
| Not run | The image did not match the set, so the tool was not started. |
| No criteria set | Every group was left without a requirement; the results are reported, not judged. |

A tool that exits with an error code has its results judged as they stand,
and the report says what the exit code was.

### Each expected file

| Result | Meaning |
| --- | --- |
| Recovered | A file the tool wrote has the same SHA-256 as the original. The only result that counts toward the criteria. |
| Truncated | The tool wrote the start of the file and stopped early. The percentage is how much of it came back, in order. |
| With extra bytes | The whole file, followed by bytes that are not part of it, usually a carve that ran on past the end. |
| Altered | A file that starts as the original does and then differs, usually a fragmented file carved straight through. |
| Missed | Nothing the tool wrote starts like the file. |

Pictures of the same format and size begin with the same bytes, so a partial
result is claimed only past the bytes a file shares with the others in the
set.

### The rest of the report

- **Acceptance criteria**: each group's requirement, what was achieved, and
  whether it was met; then the same counts by kind (image, video).
- **Additional files**: files the tool wrote that are none of the expected
  ones. These are not errors in themselves; frames inside videos and
  thumbnails inside pictures are normal. **Starts like** names an expected
  file an additional file begins like. These are usually copies of a
  fragmented file carved straight through.
- **The reference set**: its name, how it was made, its ID and the image's
  hashes.
- **The image before and after**: both hashes, and whether the tool left the
  image unchanged.
- **The tool, as run**: the program, its SHA-256, the exact command line, what
  it printed for its version, its exit code and run time.
- **Where it was run**: the machine, operating system, and this program's
  version and code fingerprint.
- **Limitations**: what the test does not show. They are part of the record.
- **Signature**: who signed, when, and the key's fingerprint.

### The run's folder

Each run has a folder (**Show its folder**) holding `record.json` (the signed
record), `report.html` (which carries the record inside it), `SHA256SUMS.txt`,
`tool.log`, and `output\`, everything the tool wrote.

## Records, the log and verifying

### The log

The **Records** tab lists every run on this machine, newest first, with
buttons for each run's **Report** and **Folder**. Lines are only ever added.
Each line carries the hash of the line before it and of the record it names.

**Check the log** walks the chain and re-hashes every record on disk. The
badge shows **chain intact** or says where it breaks:

- **chain broken at entry N**: a line was changed or removed at N.
- **records changed**: a record on disk no longer matches the hash the log
  took of it.
- **missing**: a run's folder has been moved or deleted.

### Verifying a record

**Records › Verify a record**. Choose a `record.json` or a `report.html` from
this machine or another, and press **Verify**.

- **Valid signature**: the record is unchanged since it was signed by the key
  whose fingerprint is shown. Compare that fingerprint with the one its owner
  published.
- **Not valid**: the record was changed after signing, or the signature is
  damaged.

**This machine's key** says whether this machine's own key signed it.

### Giving a record to someone else

Give them `report.html` (it carries the record) or the run's whole folder,
with your published fingerprint. They can check it on any machine with this
program, using **Verify a record**, or with
`ForensicToolValidator verify report.html`.

## A validation procedure for the lab

A suggested procedure, for adapting into your SOP:

1. **Before a new release goes into casework**, run it against the lab's
   reference sets: the built FAT32 and NTFS sets, and seeded sets for the file systems
   and devices you see (APFS, exFAT, phone media).
2. **Set the criteria in advance**, in the SOP and in each set, and do not
   lower them after a run to make it pass.
3. **Keep every record**, passed or not, and check the log
   (**Records › Check the log**) at each review.
4. **Cite the record in casework reports**: tool and version, the record's
   date and reference set, and the outcome. For example: "Forensic Media
   Extractor v2026.11.337 was validated against reference set *FAT32
   reference (built)* on 2026-11-24; the lab's acceptance criteria were met
   (record 3, signed, fingerprint E3DD EDFC …)."
5. **When a run does not meet the criteria**, record the decision taken: do
   not use the release, restrict its use, or accept the limitation with a
   documented reason.
6. **Re-run after any change** to the tool, its libraries, the operating
   system, or the workstation.

On the stand, the record shows what was tested, the bar set beforehand, what
came back, that the image was unchanged, and that the record has not been
altered since. Its limitations section says what it does not show; read it
before testifying from it.

## The command line

The program is also a command-line tool. With no arguments it opens the
interface. In the Windows release, use `ForensicToolValidator`; from source,
use `python -m ftv`.

| Command | What it does |
| --- | --- |
| `version` | The version and the code's fingerprint. |
| `doctor` | What is installed, where the data folder is, and the signing key. |
| `gui [--port N] [--no-browser]` | The interface. |
| `build-reference --out FOLDER [--filesystem NTFS] [--name N] [--size MiB] [--no-partition] [--media FOLDER]` | Builds a FAT32 reference set, or an NTFS one. `--media` also puts a folder's pictures and videos on it, deleted. |
| `add-fme --program PATH` | Adds an FME profile. `--source --workdir CLONE` for FME from source. |
| `run --reference SET --tool NAME [--note TEXT]` | A validation run. `--output FOLDER --stated-version V` for a tool run by hand. The passphrase is asked for, or read from `FTV_PASSPHRASE`. |
| `verify FILE` | Checks a `record.json` or `report.html`. |
| `nist list` | The NIST data sets and what is here of each. |
| `nist files SET` | What NIST's pages offer for a set, with any published hashes, without downloading. |
| `nist fetch SET [--only PATTERN] [--dest FOLDER] [--from-folder FOLDER] [--no-unpack] [--recheck]` | Downloads, checks and unpacks a set, and writes its manifest. Exits with 1 if any file is a problem. |
| `nist reference SET [--only PATTERN] [--dest FOLDER]` | Makes a reference set for each unpacked image that matches, from NIST's layout. `--dest` is where the data set is, as for `fetch`. |
| `nist verify SET` | Hashes a set again and compares it with its manifest. |
| `log` | Lists the log and checks its chain. |
| `keygen --owner NAME` | Makes the signing key. |

`run` exits with 0 when the criteria are met and 1 when not, so it can be used
in scripts.

## Where things are kept

Everything the program remembers is in one data folder, outside the program
folder so updates do not touch it:

- Windows: `%LOCALAPPDATA%\ForensicToolValidator`
- macOS and Linux: `~/.local/share/forensic-tool-validator`

**File › Data folder** opens it. It holds:

| Item | What it is |
| --- | --- |
| `settings.json` | Examiner and agency. |
| `tools.json` | The tool profiles. |
| `references.json` | The list of known reference sets (the sets themselves may be elsewhere). |
| `references\` | Sets built or made with the default folder. |
| `runs\` | One folder per run. |
| `datasets\` | NIST test data: per set, `files\`, `unpacked\`, `pages\` (NIST's pages as saved), `rejected\` and `dataset.json`. |
| `keys\` | The signing key, its public half, and any retired keys. |
| `validation_log.jsonl` | The log. |

**Back it up**, at least `keys\`, `runs\`, `references\` and
`validation_log.jsonl`. A lost key cannot be recovered, but records it signed
can still be checked by anyone who has them.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| The browser did not open | Go to `http://127.0.0.1:8790/` yourself. |
| "Address already in use" | Another copy is running, or another program uses port 8790. Close it, or start with `gui --port 8791`. |
| "cannot find the program" | Use **Browse…** to set the full path to the executable in the tool profile. |
| Ask its version finds nothing | Check **Version arguments** against the tool's help. The run still works; type the version in the run's notes. |
| "the arguments must contain {image} and {out}" | Both placeholders are required, each in quotes. |
| "Not run: the image's SHA-256 is not the one …" | The image has changed or is a different file. Restore it from the set's folder or a copy, or remake the set. Never re-attach a changed image to an existing set. |
| "the signing key is protected" | Enter the key's passphrase on the Validate page. |
| "that passphrase does not open the signing key" | Retype it. If it is lost, make a new key under **Replace this key**. |
| A run shows many additional files | Add the tool's report and preview folders to the profile's **Set aside** list. |
| An expected file is "altered" or "truncated" | Look at **Starts like** in the additional files and at the file's notes (fragmented). This is the tool's result, and the point of the test. |
| The page says 403 Forbidden | The page is from an earlier start of the program. Reload it. |
| NIST download: "could not read https://cfreds-archive.nist.gov/…" | The machine cannot reach NIST. Check the connection or proxy, or use `nist fetch SET --from-folder FOLDER`. The saved page must be named as the message says. |
| NIST download: "hash-not-found" | NIST's page may have changed layout. Open the saved page in the set's `pages` folder and compare; report it so the program can be updated. Do not use the file as verified. |
| "python is not recognized" (from source) | Use `py` in its place, or install Python 3.11+ from python.org with "Add to PATH" ticked. |

## Ribbon reference

| Tab | Group | Button | What it does |
| --- | --- | --- | --- |
| File | Program | Settings | Examiner and agency for every record. |
| File | Program | Signing key | Makes or shows the signing key and its fingerprint. |
| File | Program | About | Version, license, data folder. |
| File | Data | Data folder | Opens the data folder. |
| File | Help | Manual | Opens this manual. |
| File | Help | Method and limits | What a run asserts, and what it does not show. |
| Reference sets | Make | Build a test image | Builds a FAT32 or NTFS reference set. |
| Reference sets | Make | From a seeded drive | Records a folder of files for a test drive. |
| Reference sets | Make | Open a set | Adds a set from another folder. |
| Reference sets | NIST | NIST test data | Downloads and checks NIST's CFReDS test images, and makes reference sets from them. |
| Reference sets | Selected set | Attach image | Hashes and records a seeded drive's image. |
| Reference sets | Selected set | Check the image | Checks the image against its recorded hash. |
| Reference sets | Selected set | Show its folder | Opens the set's folder. |
| Reference sets | Selected set | Remove from list | Takes the set off the list; deletes nothing. |
| Tools | Add | FME | A profile for FME's release. |
| Tools | Add | FME from source | A profile for FME run from a clone. |
| Tools | Add | Command-line tool | A profile for any command-line tool. |
| Tools | Add | Run by hand | A profile for a tool you run yourself. |
| Tools | Selected tool | Ask its version | Shows what the tool says its version is. |
| Tools | Selected tool | Remove | Deletes the profile. |
| Validate | Run | Run validation | Starts the run. |
| Validate | Run | Cancel | Stops the run. |
| Validate | Last result | Open report | The report of the last run. |
| Validate | Last result | Show its folder | The last run's folder. |
| Records | Log | Refresh | Reads the log again. |
| Records | Log | Check the log | Checks the chain and every record against it. |
| Records | Check | Verify a record | Checks a record's signature. |
| Records | Key | Export public key | Saves the public half of the key. |
