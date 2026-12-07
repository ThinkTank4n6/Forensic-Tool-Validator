Forensic Tool Validator
=======================

Double-click ForensicToolValidator.exe. A console window opens and shows
the address; the interface opens in your browser at http://127.0.0.1:8790/.
Close the console window to stop it.

First time:
  1. File > Settings: your name and agency.
  2. File > Signing key: make the key, and note its fingerprint. Publish
     the fingerprint where a reader can find it; it is printed on every report.
  3. Reference sets > Build a test image.
  4. Tools > FME: point Program at ForensicMediaExtractor.exe.
  5. Validate > Run validation.

From a command prompt in this folder:
  ForensicToolValidator version
  ForensicToolValidator doctor
  ForensicToolValidator verify C:\path\to\report.html
  ForensicToolValidator log

Your reference sets, runs, keys and log are kept in
%LOCALAPPDATA%\ForensicToolValidator, not in this folder, so replacing this
folder with a new release keeps them.
