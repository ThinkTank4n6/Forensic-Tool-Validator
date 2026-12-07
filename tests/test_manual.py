"""The manual describes the program that exists, and opens from the ribbon.

Every ribbon button the manual names (as "Tab › Button", and in its ribbon
reference table) is a real button, and every real button is in that table:
a manual that names a button that is not there, or leaves one out, is
wrong in a way an examiner finds at the worst moment. Its table of
contents links work, it renders without letting raw HTML through, and
File › Help opens it.
"""

import os
import re

from _util import ROOT, check, done, workdir

workdir("ftv-manual")
print("test_manual: the manual matches the ribbon")

from ftv.web import app as web
from ftv.web.markdown import render, slug

with open(os.path.join(ROOT, "ftv", "web", "ui", "app.js"), encoding="utf-8") as fh:
    js = fh.read()
block = js[js.index("function ribbonDefinition()"):js.index("function renderRibbon()")]
ribbon = set()
tab = group = None
for m in re.finditer(r'^\s{4}"([a-z ]+)": \[|\{name: "([^"]+)", items|\{label: "([^"]+)"', block, re.M):
    if m.group(1):
        tab = m.group(1)
    elif m.group(2):
        group = m.group(2)
    else:
        ribbon.add((tab.lower(), group.lower(), m.group(3).lower()))
check("the ribbon has its five tabs", {t for t, _, _ in ribbon} ==
      {"file", "reference sets", "tools", "validate", "records"})
check("File has a Help group with Manual in it", ("file", "help", "manual") in ribbon)

with open(os.path.join(ROOT, "MANUAL.md"), encoding="utf-8") as fh:
    md = fh.read()
ref_table = md[md.index("## Ribbon reference"):]
listed = set()
for line in ref_table.splitlines():
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    if len(cells) == 4 and cells[0] not in ("Tab", "---"):
        listed.add((cells[0].lower(), cells[1].lower(), cells[2].lower()))
missing = ribbon - listed
extra = listed - ribbon
check("every ribbon button is in the manual's ribbon reference", not missing, str(sorted(missing)))
check("the ribbon reference names no button that is not there", not extra, str(sorted(extra)))

labels = {(t, b) for t, _, b in ribbon}
named = set(re.findall(r"\*\*([A-Z][a-z ]+) › ([A-Za-z ]+?)\*\*", md))
bad = [f"{t} › {b}" for t, b in named if (t.lower(), b.lower()) not in labels]
check(f"every 'Tab › Button' in the text ({len(named)}) is a real button", not bad, str(bad))
check("the text names buttons that way at least a dozen times", len(named) >= 12, str(len(named)))

title, body = render(md)
check("the manual has a title", title.startswith("Forensic Tool Validator"))
ids = set(re.findall(r'id="([^"]+)"', body))
anchors = set(re.findall(r'href="#([^"]+)"', body))
check("every contents link has a heading to go to", anchors and anchors <= ids,
      str(sorted(anchors - ids)))
check("all nine tables are rendered", body.count("<table>") == sum(1 for ln in md.splitlines() if ln.startswith("| ---")) and body.count("<table>") >= 9,
      str(body.count("<table>")))
check("code blocks are rendered", "<pre><code>" in body)
_, evil = render("Hello <script>alert(1)</script> [x](javascript:alert(1)) `<b>`")
check("raw HTML is escaped, not passed through", "<script>" not in evil and "&lt;script&gt;" in evil)
check("only anchors and web links become links", "javascript:" not in evil)
check("a heading's anchor is GitHub's", slug("Records, the log and verifying") == "records-the-log-and-verifying")

with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
    readme = fh.read()
check("the README points to the manual", "MANUAL.md" in readme)
with open(os.path.join(ROOT, "packaging", "ftv.spec"), encoding="utf-8") as fh:
    spec = fh.read()
check("the Windows build carries the manual and the method", "MANUAL.md" in spec and "METHOD.md" in spec)

c = web.app.test_client()
check("the manual needs the token like everything else", c.get("/docs/manual").status_code == 403)
for name, words in (("manual", "User Manual"), ("method", "what it does not show")):
    r = c.get(f"/docs/{name}?t={web.TOKEN}")
    check(f"File › Help opens the {name}", r.status_code == 200 and words in r.get_data(as_text=True))
check("no other file is served that way", c.get(f"/docs/LICENSE?t={web.TOKEN}").status_code == 404)
check("the page calls it", "/docs/${name}" in js)
done()
