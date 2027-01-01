# Third-party notices

The Windows build bundles these packages, each under its own license; the
license files PyInstaller copies from each package are in the build folder.

| Package | License | Used for |
| --- | --- | --- |
| Flask, Werkzeug, Jinja2, MarkupSafe, ItsDangerous, Click, Blinker | BSD-3-Clause | the interface |
| Waitress | ZPL 2.1 | serving the interface |
| Pillow | MIT-CMU (HPND) | building the test pictures |
| cryptography | Apache-2.0 or BSD-3-Clause | Ed25519 signing |
| pypdf | BSD-3-Clause | reading NIST's layout document |
| CFFI, pycparser | MIT, BSD-3-Clause | used by cryptography |
| Python | PSF License | the interpreter in the Windows build |

The page's look (colors, title bar and ribbon) is taken from Forensic Media
Extractor, by the same author, under the same MIT License.
