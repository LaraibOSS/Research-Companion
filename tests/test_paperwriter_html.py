"""The paper as one HTML file that prints to a PDF."""
from __future__ import annotations

import base64
import re

import pytest

from research_companion.paperwriter import assemble as asm
from research_companion.paperwriter import outline, project
from research_companion.paperwriter.html import HOW, paper_html

SVG = '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script><rect width="4" height="4"/></svg>'


@pytest.fixture
def paper(isolated_papergraph_dir):
    p = project.new_project("Depth <script>alert(1)</script> & loops", "An idea.")
    p["authors"] = "A. Author <a@b>"
    p["outline"] = outline.standard_outline()
    intro = next(s["id"] for s in p["outline"] if s["kind"] == "introduction")
    p["sections"] = {intro: {"text": "First <b>point</b>.\n\nSee {{tab-1}} and {{fig-1}}.", "status": "edited",
                             "sources": [], "check": {"counts": {}, "citations": [], "numbers": [], "todos": 0}}}
    p["tables"] = [{"id": "tab-1", "caption": "Accuracy <by> loops", "source": "acc.csv",
                    "columns": ["loops", "acc"], "rows": [["4", "84.25"], ["8", "<10.50>"]],
                    "n_rows_total": 2, "rows_dropped": 0, "columns_dropped": 0, "include": True, "section": ""}]
    p["figures"] = [{"id": "fig-1", "caption": "A \"chart\"", "svg": SVG, "include": True, "section": ""}]
    return asm.assemble(p)


def test_the_file_is_a_whole_document_with_the_paper_in_order(paper):
    html = paper["html"]
    assert html.startswith("<!DOCTYPE html>") and html.rstrip().endswith("</html>")
    assert html.index("<h1>") < html.index("<h2>Introduction</h2>") < html.index("Table 1.")
    assert "See Table 1 and Figure 1." in html


def test_nothing_from_the_author_a_model_or_a_file_reaches_the_page_as_markup(paper):
    html = paper["html"]
    assert "<script>" not in html and "<b>point</b>" not in html
    assert "Depth &lt;script&gt;alert(1)&lt;/script&gt; &amp; loops" in html
    assert "&lt;10.50&gt;" in html and "Accuracy &lt;by&gt; loops" in html
    assert "A. Author &lt;a@b&gt;" in html


def test_a_figure_is_an_image_inside_the_file_never_markup(paper):
    src = re.search(r'<img alt="A &quot;chart&quot;" src="(data:image/svg\+xml;base64,[A-Za-z0-9+/=]+)"', paper["html"])
    assert src, "the figure should be one <img> with its SVG inside the file"
    assert base64.b64decode(src.group(1).split(",", 1)[1]).decode("utf-8") == SVG
    assert "<svg" not in paper["html"]


def test_the_warning_is_printed_and_the_how_to_line_is_not(paper):
    html = paper["html"]
    assert f'<p class="draft">{paper["warning"]}</p>' in html
    assert HOW in html
    assert "@media print { .how { display: none; }" in html
    assert ".draft { display: none" not in html


def test_a_section_not_written_yet_is_shown_as_missing_not_left_out(paper):
    assert '<p class="missing">Abstract has not been written yet.</p>' in paper["html"]


def test_a_reference_cited_from_an_abstract_says_so():
    html = paper_html({"title": "T", "warning": "w", "blocks": [{"type": "references", "items": [
        {"n": 1, "text": "A. One. 2020.", "basis": "abstract"}, {"n": 2, "text": "B. Two. 2021.", "basis": "text"}]}]})
    assert html.count("(cited from its abstract only; not read)") == 1
    assert "[2] B. Two. 2021.</li>" in html
