"""Build the paper from what the researcher ticked. No model, no network.

One pass decides the order of everything, so the preview, the Markdown and
the LaTeX always agree: sections in outline order, each followed by the
tables and figures placed in it, then anything unplaced, then the references
numbered by first citation.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from research_companion import store
from research_companion.interop.bibtex import cite_key, paper_to_bibtex
from research_companion.paperwriter.html import paper_html
from research_companion.paperwriter.literature import record_for
from research_companion.paperwriter.project import LATEX_STYLE_RE
from research_companion.paperwriter.tables import table_markdown
from research_companion.paperwriter.tikz import TikzError, svg_to_tikz

_MARKER_RUN_RE = re.compile(r"(?:\[S\d+\]\s*)+")
_MARKER_RE = re.compile(r"\[S(\d+)\]")
_REF_RE = re.compile(r"\{\{((?:tab|fig)-\d+)\}\}")
_DEFAULT_HOME = {"table": ("results", "experiments"), "chart": ("results", "experiments"),
                 "diagram": ("method",)}
_TEX_ESCAPES = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
                "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
                "^": r"\textasciicircum{}"}


def tex(text: str) -> str:
    return "".join(_TEX_ESCAPES.get(ch, ch) for ch in str(text))


def _author_names(names: list[str]) -> str:
    names = list(names or [])
    if not names:
        return ""
    return ", ".join(names[:6]) + (" et al." if len(names) > 6 else "")


def _authors(meta) -> str:
    return _author_names(getattr(meta, "authors", None) or [])


def _placement(project: dict, included: list[dict]) -> tuple[dict[str, list[dict]], list[dict]]:
    """Which tables and figures follow which section, and which follow none."""
    ids = [s["id"] for s in included]
    by_kind = {}
    for s in included:
        by_kind.setdefault(s.get("kind", "other"), s["id"])
    placed: dict[str, list[dict]] = {i: [] for i in ids}
    loose: list[dict] = []
    items = [("table", t) for t in project.get("tables") or [] if t.get("include", True)]
    items += [(f.get("kind", "chart"), f) for f in project.get("figures") or [] if f.get("include", True)]
    for kind, item in items:
        home = item.get("section") if item.get("section") in placed else None
        if home is None:
            home = next((by_kind[k] for k in _DEFAULT_HOME.get(kind, ()) if k in by_kind), None)
        entry = {"what": "table" if kind == "table" else "figure", "item": item}
        (placed[home] if home else loose).append(entry)
    return placed, loose


def assemble(project: dict) -> dict:
    """The paper as blocks for the preview, Markdown, LaTeX and BibTeX, with
    counts of what is and is not verified."""
    sections = project.get("sections") or {}
    included = [s for s in project.get("outline") or [] if s.get("include", True)]
    placed, loose = _placement(project, included)

    # Number tables and figures in the order they will appear.
    numbers: dict[str, str] = {}
    n_table = n_figure = 0
    for entry in [e for s in included for e in placed[s["id"]]] + loose:
        if entry["what"] == "table":
            n_table += 1
            entry["number"] = n_table
            numbers[entry["item"]["id"]] = f"Table {n_table}"
        else:
            n_figure += 1
            entry["number"] = n_figure
            numbers[entry["item"]["id"]] = f"Figure {n_figure}"

    ref_number: dict[str, int] = {}
    ref_title: dict[str, str] = {}
    figures_tikz: dict[str, str] = {}
    stats = {"sections_included": len(included), "sections_written": 0, "sections_missing": [],
             "figures_not_in_latex": [],
             "citations": 0, "citations_verified": 0, "citations_abstract_only": 0,
             "numbers": 0, "numbers_not_found": 0,
             "todos": 0, "refers_to_excluded": []}
    blocks: list[dict] = [{"type": "title", "text": project.get("title", "")}]
    authors = (project.get("authors") or "").strip()
    if authors:
        blocks.append({"type": "byline", "text": authors})
    tex_ref: list[tuple[str, str]] = []   # (placeholder, paper_id list) resolved once keys exist

    def cite(section: dict, text: str, *, latex: bool) -> str:
        by_n = {s["n"]: s for s in section.get("sources") or []}

        def run(match: re.Match) -> str:
            pids = []
            for n in _MARKER_RE.findall(match.group(0)):
                source = by_n.get(int(n))
                if source and source["paper_id"] not in pids:
                    pids.append(source["paper_id"])
                    ref_number.setdefault(source["paper_id"], len(ref_number) + 1)
                    ref_title.setdefault(source["paper_id"], source.get("title", ""))
            if not pids:
                return ""
            if latex:
                token = f"@@CITE{len(tex_ref)}@@"
                tex_ref.append((token, ",".join(pids)))
                return token + " "
            return "[" + ", ".join(str(ref_number[p]) for p in pids) + "] "

        return re.sub(r" +([.,;:])", r"\1", _MARKER_RUN_RE.sub(run, text)).strip()

    def refs(text: str) -> str:
        def one(match: re.Match) -> str:
            key = match.group(1)
            if key in numbers:
                return numbers[key]
            if key not in stats["refers_to_excluded"]:
                stats["refers_to_excluded"].append(key)
            return "[a table or figure that is not included]"
        return _REF_RE.sub(one, text)

    md: list[str] = []
    tx: list[str] = []

    def emit_items(entries: list[dict]) -> None:
        for entry in entries:
            item, number = entry["item"], entry["number"]
            caption = item.get("caption", "")
            if entry["what"] == "table":
                note = ""
                if item.get("rows_dropped") or item.get("columns_dropped"):
                    note = (f"Shows the first {len(item.get('rows') or [])} of "
                            f"{item.get('n_rows_total', 0)} rows"
                            + (f" and leaves out {item['columns_dropped']} columns"
                               if item.get("columns_dropped") else "") + ".")
                blocks.append({"type": "table", "id": item["id"], "number": number, "caption": caption,
                               "columns": item.get("columns") or [], "rows": item.get("rows") or [],
                               "source": item.get("source", ""), "note": note})
                md.append(f"**Table {number}.** {caption}\n\n{table_markdown(item)}"
                          + (f"\n\n_{note}_" if note else ""))
                cols = item.get("columns") or []
                body = " \\\\\n".join(" & ".join(tex(c) for c in row) for row in item.get("rows") or [])
                tx.append("\\begin{table}[t]\n\\centering\n"
                          f"\\caption{{{tex(caption)}}}\n"
                          f"\\begin{{tabular}}{{{'l' * len(cols)}}}\n\\hline\n"
                          + " & ".join(tex(c) for c in cols) + " \\\\\n\\hline\n"
                          + body + " \\\\\n\\hline\n\\end{tabular}\n\\end{table}")
            else:
                blocks.append({"type": "figure", "id": item["id"], "number": number,
                               "caption": caption, "svg": item.get("svg", "")})
                md.append(f"![Figure {number}. {caption}](figures/{item['id']}.svg)\n\n"
                          f"**Figure {number}.** {caption}")
                # LaTeX cannot read SVG, so the figure is written again as
                # TikZ (figures/fig-N.tex) and drawn by LaTeX itself. A PDF of
                # the same name, if the author made one, is used first. A
                # figure that could not be written as TikZ keeps a box that
                # says what is missing, and is counted: the paper still compiles.
                fid = item["id"]
                try:
                    figures_tikz[fid] = svg_to_tikz(item.get("svg", ""), tex)
                except TikzError as exc:
                    stats["figures_not_in_latex"].append({"id": fid, "reason": str(exc)})
                drawn = (f"{{\\resizebox{{\\linewidth}}{{!}}{{\\input{{figures/{fid}.tex}}}}}}"
                         if fid in figures_tikz else
                         f"{{\\fbox{{\\parbox{{0.9\\linewidth}}{{\\centering Figure not included yet: "
                         f"convert figures/{fid}.svg to figures/{fid}.pdf.}}}}}}")
                tx.append("\\begin{figure}[t]\n\\centering\n"
                          f"\\IfFileExists{{figures/{fid}.pdf}}"
                          f"{{\\includegraphics[width=\\linewidth]{{figures/{fid}.pdf}}}}"
                          f"{drawn}\n"
                          f"\\caption{{{tex(caption)}}}\n\\end{{figure}}")

    for item in included:
        section = sections.get(item["id"]) or {}
        text = section.get("text", "")
        title = item.get("title", "")
        blocks.append({"type": "heading", "id": item["id"], "text": title})
        md.append(f"## {title}")
        tx.append(f"\\section{{{tex(title)}}}" if item.get("kind") != "abstract" else "\\begin{abstract}")
        if not text:
            stats["sections_missing"].append(title)
            blocks.append({"type": "missing", "text": f"{title} has not been written yet."})
            md.append(f"<!-- {title}: not written yet -->")
            tx.append(f"% {title}: not written yet")
        else:
            stats["sections_written"] += 1
            counts = (section.get("check") or {}).get("counts") or {}
            stats["citations"] += counts.get("citations", 0)
            stats["citations_verified"] += counts.get("citations_verified", 0)
            stats["citations_abstract_only"] += sum(
                1 for c in (section.get("check") or {}).get("citations") or []
                if c.get("basis") == "abstract")
            stats["numbers"] += counts.get("numbers", 0)
            stats["numbers_not_found"] += counts.get("numbers_not_found", 0)
            stats["todos"] += (section.get("check") or {}).get("todos", 0)
            for para in [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]:
                shown = refs(cite(section, para, latex=False))
                blocks.append({"type": "paragraph", "text": shown})
                md.append(shown)
                tx.append(tex(refs(cite(section, para, latex=True))))
        if item.get("kind") == "abstract":
            tx.append("\\end{abstract}")
        emit_items(placed[item["id"]])
    emit_items(loose)

    # References, in order of first citation.
    ordered = sorted(ref_number, key=ref_number.get)
    used: dict[str, int] = {}
    keys: dict[str, str] = {}
    references, bib = [], []
    for pid in ordered:
        found = record_for(project, pid)
        meta = None if found else store.PaperMetadata.load(pid)
        record = found or (meta if meta is not None else
                           {"paper_id": pid, "title": ref_title.get(pid, pid), "authors": [], "year": None})
        base = cite_key(record)
        used[base] = used.get(base, 0) + 1
        key = base if used[base] == 1 else f"{base}{chr(ord('a') + used[base] - 1)}"
        keys[pid] = key
        bib.append(paper_to_bibtex(record, key=key))
        title = found["title"] if found else meta.title if meta is not None else ref_title.get(pid, pid)
        year = found["year"] if found else getattr(meta, "year", None)
        names = _author_names(found["authors"]) if found else _authors(meta)
        # "Authors. Title. Year." is the order the reference checker reads a
        # title out of. With the year in brackets before the title it took an
        # author's name for the title of a two-word paper.
        text = ". ".join(p for p in (names, title.rstrip("."), str(year) if year else "") if p) + "."
        # A paper found in a catalogue was cited from its abstract; it was not read.
        references.append({"n": ref_number[pid], "paper_id": pid, "key": key, "text": text,
                           "in_library": meta is not None,
                           "basis": "abstract" if found else "text"})
    if references:
        blocks.append({"type": "references", "items": references})
        md.append("## References\n\n" + "\n".join(f"[{r['n']}] {r['text']}" for r in references))

    latex_body = "\n\n".join(tx)
    for token, pids in tex_ref:
        latex_body = latex_body.replace(tex(token), "\\cite{" + ",".join(keys[p] for p in pids.split(",")) + "}")
    unverified = stats["citations"] - stats["citations_verified"]
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    warning = (f"Draft assembled by Research Companion on {stamp}. "
               f"{unverified} of {stats['citations']} citations could not be verified, "
               f"{stats['numbers_not_found']} of {stats['numbers']} numbers were not found in the results, "
               f"{stats['todos']} TODO left. "
               + (f"{stats['citations_abstract_only']} of the citations rest on an abstract only; "
                  "those papers were not read. " if stats["citations_abstract_only"] else "")
               + "Read and check every line before you submit.")
    markdown = (f"<!-- {warning} -->\n\n# {project.get('title', '')}\n\n"
                + (f"{authors}\n\n" if authors else "") + "\n\n".join(md) + "\n")
    # A venue's style file is named by the author and put beside paper.tex by
    # them; it is not shipped here. Only a plain name is accepted, so the
    # line can never pull in a path.
    style = (project.get("latex_style") or "").strip()
    style_line = f"\\usepackage{{{style}}}\n" if LATEX_STYLE_RE.match(style) else ""
    tikz_line = "\\usepackage{tikz}\n" if figures_tikz else ""
    latex = (f"% {warning}\n\\documentclass{{article}}\n{style_line}\\usepackage{{graphicx}}\n{tikz_line}"
             f"\\title{{{tex(project.get('title', ''))}}}\n\\author{{{tex(authors)}}}\n\\date{{}}\n"
             "\\begin{document}\n\\maketitle\n\n" + latex_body
             + ("\n\n\\bibliographystyle{plain}\n\\bibliography{refs}" if references else "")
             + "\n\\end{document}\n")
    figures = {f["id"]: f.get("svg", "") for f in project.get("figures") or [] if f.get("include", True)}
    paper = {"title": project.get("title", ""), "blocks": blocks, "markdown": markdown, "latex": latex,
             "bibtex": "\n\n".join(bib) + ("\n" if bib else ""), "references": references,
             "figures": figures, "figures_tikz": figures_tikz, "stats": stats, "warning": warning,
             "latex_style": style if style_line else ""}
    paper["html"] = paper_html(paper)
    return paper
