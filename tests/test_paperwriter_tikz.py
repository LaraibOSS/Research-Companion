"""Figures written again as TikZ, so the LaTeX paper compiles with them in place."""
from __future__ import annotations

import re

import pytest

from research_companion.paperwriter import assemble as asm
from research_companion.paperwriter import figures, outline, project
from research_companion.paperwriter.api import figure_files, not_drawn_note
from research_companion.paperwriter.tikz import TikzError, svg_to_tikz

TABLE = {"id": "tab-1", "caption": "Accuracy by loops", "columns": ["loops", "acc", "f1"],
         "rows": [["1", "60.5", "58"], ["2", "62", "60"], ["4", "66.41", "61"]]}


def _balanced(text: str) -> bool:
    depth = 0
    for ch in re.sub(r"\\[{}]", "", text):
        depth += (ch == "{") - (ch == "}")
        if depth < 0:
            return False
    return depth == 0


@pytest.mark.parametrize("kind", ["bar", "line"])
def test_a_chart_is_written_shape_for_shape(kind):
    svg, _ = figures.chart_svg(TABLE, "loops", ["acc", "f1"], kind=kind)
    out = svg_to_tikz(svg, asm.tex)
    assert out.count("\\begin{tikzpicture}[x=1pt, y=-1pt]") == 1 and out.rstrip().endswith("\\end{tikzpicture}")
    # Every shape of the SVG has its line here: nothing is dropped quietly.
    shapes = sum(svg.count(f"<{tag} ") for tag in ("rect", "line", "polyline", "circle", "text"))
    assert len(re.findall(r"^\\(?:path|draw|fill|node)", out, flags=re.M)) == shapes
    assert _balanced(out)
    # Every colour used is defined, by a name of letters only.
    used = set(re.findall(r"\brc[A-Z]{2}\b", out.split("\\begin{tikzpicture}")[1]))
    assert used == set(re.findall(r"\\definecolor\{(rc[A-Z]{2})\}\{HTML\}\{[0-9A-F]{6}\}", out))
    # The axis labels are turned the same way on the page as in the SVG.
    assert "rotate=35" in out and "anchor=base east" in out


def test_a_diagram_keeps_its_arrows_and_its_text_is_escaped():
    svg = figures.diagram_svg(figures.parse_diagram(
        "Input -> Encoder: 50% of tokens\nEncoder -> Encoder: loop\nEncoder -> Output\nOutput -> Input: R&D_x"))
    out = svg_to_tikz(svg, asm.tex)
    assert out.count("->, >=stealth") == 4
    assert out.count(".. controls") == 4
    assert "{50\\% of tokens}" in out and "R\\&D\\_x" in out
    assert "rounded corners=8pt" in out
    assert _balanced(out)


@pytest.mark.parametrize("svg, reason", [
    ("<svg xmlns='http://www.w3.org/2000/svg'><script>x</script></svg>", "does not draw: script"),
    ("<svg xmlns='http://www.w3.org/2000/svg'><path d='M0,0 L4,4'/></svg>", "curve"),
    ("<svg xmlns='http://www.w3.org/2000/svg'><rect width='4' height='4' fill='red'/></svg>", "colour"),
    ("<svg xmlns='http://www.w3.org/2000/svg'></svg>", "empty"),
    ("not a figure", "could not be read"),
    ("<div/>", "not an SVG"),
])
def test_a_figure_that_is_not_ours_is_refused_not_half_drawn(svg, reason):
    with pytest.raises(TikzError, match=reason):
        svg_to_tikz(svg, asm.tex)


@pytest.fixture
def proj(isolated_papergraph_dir):
    p = project.new_project("Loops", "An idea.")
    p["outline"] = outline.standard_outline()
    svg, meta = figures.chart_svg(TABLE, "loops", ["acc"])
    p["tables"] = [{**TABLE, "include": True, "section": ""}]
    p["figures"] = [
        {"id": "fig-1", "kind": "chart", "svg": svg, "caption": "Accuracy", "include": True, "section": "", **meta},
        {"id": "fig-2", "kind": "diagram", "svg": "<svg xmlns='http://www.w3.org/2000/svg'><image/></svg>",
         "caption": "Pasted", "include": True, "section": ""},
        {"id": "fig-3", "kind": "chart", "svg": svg, "caption": "Left out", "include": False, "section": ""},
    ]
    return p


def test_the_paper_draws_our_figures_and_says_which_it_could_not(proj):
    paper = asm.assemble(proj)
    assert list(paper["figures_tikz"]) == ["fig-1"]
    latex = paper["latex"]
    assert latex.count("\\usepackage{tikz}") == 1 and latex.index("\\usepackage{tikz}") < latex.index("\\begin{document}")
    # A PDF the author made is used first; otherwise LaTeX draws the figure.
    assert ("\\IfFileExists{figures/fig-1.pdf}{\\includegraphics[width=\\linewidth]{figures/fig-1.pdf}}"
            "{\\resizebox{\\linewidth}{!}{\\input{figures/fig-1.tex}}}") in latex
    # The one that could not be written keeps its box and is counted, with the reason.
    assert "convert figures/fig-2.svg to figures/fig-2.pdf" in latex and "figures/fig-2.tex" not in latex
    assert paper["stats"]["figures_not_in_latex"] == [
        {"id": "fig-2", "reason": "a shape this package does not draw: image"}]
    assert "fig-3" not in latex
    assert sorted(figure_files(paper)) == ["figures/fig-1.svg", "figures/fig-1.tex", "figures/fig-2.svg"]
    assert "fig-2" in not_drawn_note(paper) and "fig-1" not in not_drawn_note(paper)


def test_a_paper_without_figures_does_not_ask_for_tikz(proj):
    proj["figures"] = []
    paper = asm.assemble(proj)
    assert "tikz" not in paper["latex"] and paper["figures_tikz"] == {} and not_drawn_note(paper) == ""
