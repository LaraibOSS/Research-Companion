"""A figure drawn by this package, written again as TikZ for LaTeX.

LaTeX cannot read SVG, so a figure used to appear in the compiled paper as a
box asking the author to convert it. The figures here are drawn by our own
code from a small set of shapes, so the same shapes can be written as TikZ:
the paper then compiles with its figures in place and no other tool.

Only the shapes ``figures.py`` draws are understood. Anything else raises
``TikzError`` and the caller keeps the box, saying the figure was not
converted: a figure with a part silently missing would be worse.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable

_SVG = "{http://www.w3.org/2000/svg}"
_HEX_RE = re.compile(r"^#([0-9a-fA-F]{6})$")
_ROTATE_RE = re.compile(r"^rotate\(\s*(-?[\d.]+)[\s,]+(-?[\d.]+)[\s,]+(-?[\d.]+)\s*\)$")
_PATH_RE = re.compile(
    r"^M\s*(-?[\d.]+),(-?[\d.]+)\s*C\s*(-?[\d.]+),(-?[\d.]+)\s+(-?[\d.]+),(-?[\d.]+)\s+(-?[\d.]+),(-?[\d.]+)$")
_ANCHORS = {"start": "base west", "middle": "base", "end": "base east"}


class TikzError(ValueError):
    """The figure holds something that cannot be written as TikZ."""


def _n(value: str | None, default: float | None = None) -> float:
    if value is None:
        if default is None:
            raise TikzError("a shape has no position")
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise TikzError(f"not a number: {value!r}") from exc


def _f(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".") or "0"


class _Colours:
    def __init__(self) -> None:
        self.names: dict[str, str] = {}

    def name(self, value: str | None) -> str | None:
        if value is None or value == "none":
            return None
        m = _HEX_RE.match(value)
        if not m:
            raise TikzError(f"a colour that is not #rrggbb: {value!r}")
        code = m.group(1).upper()
        if code not in self.names:
            # Letters only: a digit in a colour name ends a TeX control word.
            self.names[code] = "rc" + "".join(chr(ord("A") + i) for i in divmod(len(self.names), 26))
        return self.names[code]

    def lines(self) -> list[str]:
        return [f"\\definecolor{{{name}}}{{HTML}}{{{code}}}" for code, name in self.names.items()]


def svg_to_tikz(svg: str, escape: Callable[[str], str]) -> str:
    """The TikZ picture for one of our SVG figures. *escape* makes text safe for LaTeX."""
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as exc:
        raise TikzError("the figure could not be read") from exc
    if root.tag != f"{_SVG}svg":
        raise TikzError("not an SVG figure")
    colours = _Colours()
    body: list[str] = []
    for el in root:
        tag = el.tag.removeprefix(_SVG)
        a = el.attrib
        if tag == "defs":
            continue
        if tag == "rect":
            x, y = _n(a.get("x"), 0.0), _n(a.get("y"), 0.0)
            w, h = _n(a.get("width")), _n(a.get("height"))
            opts = []
            fill, stroke = colours.name(a.get("fill")), colours.name(a.get("stroke"))
            if fill:
                opts.append(f"fill={fill}")
            if stroke:
                opts.append(f"draw={stroke}")
                opts.append(f"line width={_f(_n(a.get('stroke-width'), 1.0))}pt")
            if a.get("rx"):
                opts.append(f"rounded corners={_f(_n(a.get('rx')))}pt")
            if not fill and not stroke:
                continue
            body.append(f"\\path[{', '.join(opts)}] ({_f(x)},{_f(y)}) rectangle ({_f(x + w)},{_f(y + h)});")
        elif tag == "line":
            stroke = colours.name(a.get("stroke")) or "black"
            body.append(f"\\draw[draw={stroke}, line width={_f(_n(a.get('stroke-width'), 1.0))}pt] "
                        f"({_f(_n(a.get('x1')))},{_f(_n(a.get('y1')))}) -- "
                        f"({_f(_n(a.get('x2')))},{_f(_n(a.get('y2')))});")
        elif tag == "polyline":
            points = []
            for pair in (a.get("points") or "").split():
                px, _, py = pair.partition(",")
                points.append(f"({_f(_n(px))},{_f(_n(py))})")
            if len(points) < 2:
                continue
            stroke = colours.name(a.get("stroke")) or "black"
            body.append(f"\\draw[draw={stroke}, line width={_f(_n(a.get('stroke-width'), 1.0))}pt] "
                        + " -- ".join(points) + ";")
        elif tag == "circle":
            fill = colours.name(a.get("fill")) or "black"
            body.append(f"\\fill[{fill}] ({_f(_n(a.get('cx')))},{_f(_n(a.get('cy')))}) "
                        f"circle[radius={_f(_n(a.get('r')))}pt];")
        elif tag == "path":
            m = _PATH_RE.match((a.get("d") or "").strip())
            if not m:
                raise TikzError("a curve of a kind this package does not draw")
            p = [_f(float(v)) for v in m.groups()]
            stroke = colours.name(a.get("stroke")) or "black"
            arrow = ", ->, >=stealth" if a.get("marker-end") else ""
            body.append(f"\\draw[draw={stroke}, line width={_f(_n(a.get('stroke-width'), 1.0))}pt{arrow}] "
                        f"({p[0]},{p[1]}) .. controls ({p[2]},{p[3]}) and ({p[4]},{p[5]}) .. ({p[6]},{p[7]});")
        elif tag == "text":
            anchor = _ANCHORS.get(a.get("text-anchor", "start"))
            if anchor is None:
                raise TikzError("text placed in a way this package does not use")
            size = _n(a.get("font-size"), 12.0)
            opts = [f"anchor={anchor}", "inner sep=0pt",
                    f"font=\\fontsize{{{_f(size)}}}{{{_f(size * 1.2)}}}\\selectfont\\sffamily"]
            colour = colours.name(a.get("fill"))
            if colour:
                opts.append(f"text={colour}")
            if a.get("transform"):
                m = _ROTATE_RE.match(a["transform"].strip())
                if not m:
                    raise TikzError("text turned in a way this package does not use")
                # SVG turns clockwise on the page; TikZ turns the other way.
                opts.append(f"rotate={_f(-float(m.group(1)))}")
            body.append(f"\\node[{', '.join(opts)}] at ({_f(_n(a.get('x')))},{_f(_n(a.get('y')))}) "
                        f"{{{escape(''.join(el.itertext()))}}};")
        else:
            raise TikzError(f"a shape this package does not draw: {tag}")
    if not body:
        raise TikzError("the figure is empty")
    # y=-1pt: an SVG's y grows down the page, TikZ's grows up.
    return ("% Drawn by Research Companion from the same data as the SVG of the same name.\n"
            + "\n".join(colours.lines()) + "\n\\begin{tikzpicture}[x=1pt, y=-1pt]\n"
            + "\n".join(body) + "\n\\end{tikzpicture}\n")
