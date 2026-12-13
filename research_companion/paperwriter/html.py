"""The assembled paper as one HTML file that prints to a PDF.

LaTeX needs a TeX installation and its figures converted from SVG. This file
needs only a browser: open it, print, save as PDF. Tables and figures are in
place, and the figures are drawn into the file itself, so it is one file with
nothing beside it.

Everything that came from the author, a model or a PDF is escaped. A figure is
put in as an image, never as markup, so nothing in it can run.
"""
from __future__ import annotations

import base64
from html import escape

CSS = """
  @page { size: A4; margin: 22mm 20mm; }
  body { font-family: Georgia, 'Times New Roman', serif; font-size: 11pt; line-height: 1.45;
         color: #111; background: #fff; max-width: 170mm; margin: 24px auto; padding: 0 16px; }
  h1 { font-size: 18pt; text-align: center; margin: 0 0 6px; line-height: 1.25; }
  .byline { text-align: center; margin: 0 0 22px; }
  h2 { font-size: 13pt; margin: 22px 0 6px; break-after: avoid; }
  p { margin: 0 0 9px; text-align: justify; hyphens: auto; }
  figure { margin: 16px 0; break-inside: avoid; }
  figure img { display: block; max-width: 100%; margin: 0 auto; }
  figcaption { font-size: 10pt; margin: 6px 0; }
  table { border-collapse: collapse; margin: 0 auto; font-size: 10pt; }
  th, td { padding: 3px 10px; text-align: left; }
  thead tr { border-top: 1.5px solid #111; border-bottom: 1px solid #111; }
  tbody tr:last-child { border-bottom: 1.5px solid #111; }
  .note { font-size: 9pt; color: #444; text-align: center; }
  .missing { color: #8a4b00; font-style: italic; }
  ol.refs { list-style: none; padding: 0; font-size: 10pt; }
  ol.refs li { margin-bottom: 5px; padding-left: 2.2em; text-indent: -2.2em; }
  .draft { border: 1px solid #b45309; background: #fff7ed; color: #7c2d12; padding: 8px 12px;
           font: 10pt/1.4 system-ui, sans-serif; margin-bottom: 22px; }
  .how { font: 9pt/1.4 system-ui, sans-serif; color: #555; margin-bottom: 8px; }
  @media print { .how { display: none; } body { margin: 0; padding: 0; max-width: none; } }
"""

HOW = ("To make a PDF: print this page from your browser and choose “Save as PDF”. "
       "This line is not printed.")


def _svg_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode((svg or "").encode("utf-8")).decode("ascii")


def paper_html(paper: dict) -> str:
    """*paper* (what ``assemble`` returns) as a complete HTML document.

    The warning about what could not be verified is printed at the top of
    the first page. It is the author's file and they can delete the line,
    but it does not leave this tool without it.
    """
    e = escape
    out: list[str] = []
    for b in paper.get("blocks") or []:
        kind = b.get("type")
        if kind == "title":
            out.append(f"<h1>{e(b.get('text', ''))}</h1>")
        elif kind == "byline":
            out.append(f"<p class=\"byline\">{e(b.get('text', ''))}</p>")
        elif kind == "heading":
            out.append(f"<h2>{e(b.get('text', ''))}</h2>")
        elif kind == "paragraph":
            out.append(f"<p>{e(b.get('text', ''))}</p>")
        elif kind == "missing":
            out.append(f"<p class=\"missing\">{e(b.get('text', ''))}</p>")
        elif kind == "table":
            head = "".join(f"<th>{e(str(c))}</th>" for c in b.get("columns") or [])
            body = "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in row) + "</tr>"
                           for row in b.get("rows") or [])
            note = f"<p class=\"note\">{e(b['note'])}</p>" if b.get("note") else ""
            out.append(f"<figure><figcaption><b>Table {e(str(b.get('number', '')))}.</b> "
                       f"{e(b.get('caption', ''))}</figcaption>"
                       f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{note}</figure>")
        elif kind == "figure":
            caption = e(b.get("caption", ""))
            out.append(f"<figure><img alt=\"{caption}\" src=\"{_svg_uri(b.get('svg', ''))}\">"
                       f"<figcaption><b>Figure {e(str(b.get('number', '')))}.</b> {caption}</figcaption></figure>")
        elif kind == "references":
            items = "".join(
                f"<li>[{e(str(r.get('n', '')))}] {e(r.get('text', ''))}"
                + (" <i>(cited from its abstract only; not read)</i>" if r.get("basis") == "abstract" else "")
                + "</li>" for r in b.get("items") or [])
            out.append(f"<h2>References</h2><ol class=\"refs\">{items}</ol>")
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>{e(paper.get('title', '') or 'Paper')}</title><style>{CSS}</style></head><body>\n"
            f"<p class=\"how\">{e(HOW)}</p>\n"
            f"<p class=\"draft\">{e(paper.get('warning', ''))}</p>\n"
            + "\n".join(out) + "\n</body></html>\n")
