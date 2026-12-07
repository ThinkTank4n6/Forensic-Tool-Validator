"""Just enough Markdown to show the manual inside the program.

The manual is written in Markdown so it also reads on GitHub. This turns
the parts of Markdown it uses -- headings, paragraphs, lists, tables, code
blocks, and inline code, bold, italics and links -- into HTML, without
adding a package to the program. Everything is escaped first; the only
HTML in the output is what this module writes.
"""

from __future__ import annotations

import html
import re


def slug(text: str) -> str:
    """A heading's anchor, made the way GitHub makes it, so the manual's
    table of contents works both there and here."""
    text = re.sub(r"[`*_\[\]()]", "", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def inline(text: str) -> str:
    out, last = [], 0
    # Code first, so nothing inside backticks is read as emphasis or a link.
    for m in re.finditer(r"`([^`]+)`", text):
        out.append(_emphasis(html.escape(text[last:m.start()], quote=False)))
        out.append(f"<code>{html.escape(m.group(1), quote=False)}</code>")
        last = m.end()
    out.append(_emphasis(html.escape(text[last:], quote=False)))
    return "".join(out)


def _emphasis(s: str) -> str:
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)

    def link(m):
        href = m.group(2)
        # Anchors and web addresses only: a manual has no business linking
        # to anything else from inside the program.
        if not (href.startswith("#") or href.startswith(("https://", "http://"))):
            return m.group(1)
        target = "" if href.startswith("#") else ' target="_blank" rel="noopener"'
        return f'<a href="{html.escape(href)}"{target}>{m.group(1)}</a>'
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render(md: str) -> tuple[str, str]:
    """(title, body HTML)."""
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    title = ""
    i = 0
    para: list[str] = []

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush()
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(code), quote=False)}</code></pre>")
            i += 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            flush()
            level, text = len(m.group(1)), m.group(2).strip()
            if level == 1 and not title:
                title = re.sub(r"[`*]", "", text)
            out.append(f'<h{level} id="{slug(text)}">{inline(text)}</h{level}>')
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(
                r"^\|?\s*:?-{3,}", lines[i + 1].strip()):
            flush()
            head = _cells(stripped)
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            out.append("<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head)
                       + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>"
                                 for r in rows) + "</tbody></table>")
            continue
        m = re.match(r"^(\d+\.|[-*])\s+(.*)$", stripped)
        if m:
            flush()
            ordered = m.group(1)[0].isdigit()
            items = []
            while i < len(lines):
                s = lines[i].strip()
                m2 = re.match(r"^(\d+\.|[-*])\s+(.*)$", s)
                if m2 and (m2.group(1)[0].isdigit()) == ordered:
                    items.append(m2.group(2))
                elif s and items and lines[i].startswith((" ", "\t")):
                    items[-1] += " " + s           # a wrapped line of the item
                else:
                    break
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
            continue
        if not stripped:
            flush()
        else:
            para.append(stripped)
        i += 1
    flush()
    return title, "\n".join(out)


PAGE_CSS = """
:root{--bg:#0e1116;--panel:#161b22;--panel-2:#1c222b;--border:#2b3240;--text:#e6edf3;
 --muted:#8b98a8;--accent:#4a9eff;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
 font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.6}
.titlebar{display:flex;align-items:center;gap:8px;padding:5px 12px;background:#0b0e13;
 border-bottom:1px solid var(--border);position:sticky;top:0;z-index:2}
.titlebar .title{font-size:12.5px;font-weight:600}.titlebar .release{font-size:12px;color:var(--muted)}
.titlebar .sp{flex:1}.titlebar button{background:var(--panel-2);color:var(--text);
 border:1px solid var(--border);border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer}
.doc{max-width:940px;margin:0 auto;padding:22px 32px 60px}
h1{font-size:22px;margin:6px 0 12px}h2{font-size:17px;margin:34px 0 8px;padding-bottom:4px;
 border-bottom:1px solid var(--border)}h3{font-size:14.5px;margin:22px 0 6px}h4{font-size:13.5px}
h2,h3{scroll-margin-top:48px}
a{color:var(--accent)}p,li{color:var(--text)}
code{font-family:var(--mono);font-size:12.5px;background:var(--panel-2);border:1px solid var(--border);
 border-radius:4px;padding:0 4px}
pre{background:#0b0e13;border:1px solid var(--border);border-radius:6px;padding:10px 12px;overflow:auto}
pre code{border:0;background:none;padding:0}
table{border-collapse:collapse;width:100%;margin:8px 0 14px;font-size:13px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--border);vertical-align:top}
th{color:var(--muted);font-weight:500;background:var(--panel)}
strong{color:#fff}
@media print{body{background:#fff;color:#000}.titlebar{display:none}p,li,strong{color:#000}
 th{background:#f3f5f7;color:#333}code,pre{background:#f6f8fa;border-color:#d0d7de}a{color:#0550ae}}
"""


def page(md: str, name: str, release: str) -> str:
    title, body = render(md)
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>{html.escape(title)}</title><style>{PAGE_CSS}</style></head><body>"
            f"<div class='titlebar'><span class='title'>{html.escape(name)}</span>"
            f"<span class='release'>{html.escape(release)}</span><span class='sp'></span>"
            f"<button onclick='window.print()'>Print</button></div>"
            f"<div class='doc'>{body}</div></body></html>")
