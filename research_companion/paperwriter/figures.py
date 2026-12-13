"""Figures drawn by code: charts from a table, diagrams from a line of text.

No model draws anything here. A chart plots the cells of a table exactly as
they are written; a diagram is the boxes and arrows the researcher (or a
model's suggestion they accepted) wrote as text. The output is plain SVG with
every label escaped.
"""
from __future__ import annotations

import math
import re
from xml.sax.saxutils import escape

CHART_KINDS = ("bar", "line")
MAX_NODES = 40
MAX_SERIES = 6
MAX_POINTS = 40
_PALETTE = ("#2a6fb0", "#d9822b", "#3a9e6b", "#b0477a", "#7a6bc4", "#8a8f98")
_INK, _MUTED, _GRID, _PAPER = "#1c1d21", "#5d6068", "#dedcd4", "#ffffff"
_FONT = 'font-family="Segoe UI, Helvetica, Arial, sans-serif"'


class FigureError(ValueError):
    """A figure could not be drawn, with a plain reason."""


def _number(cell: str) -> float | None:
    text = str(cell).strip().rstrip("%").replace(",", "")
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _ticks(lo: float, hi: float, n: int = 4) -> list[float]:
    if hi <= lo:
        hi = lo + 1.0
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw)
    start = math.floor(lo / step) * step
    ticks = []
    value = start
    while value < hi + step * 0.999:
        ticks.append(round(value, 10))
        value += step
    return ticks


def _fmt(value: float) -> str:
    return f"{value:g}"


def _short(text: str, n: int) -> str:
    text = str(text)
    return text if len(text) <= n else text[: n - 1] + "…"


def chart_svg(table: dict, x: str, ys: list[str], *, kind: str = "bar") -> tuple[str, dict]:
    """A bar or line chart of columns *ys* against column *x* of *table*.

    Returns the SVG and what was plotted: ``points`` and ``rows_skipped`` (rows
    where a chosen column is not a number). Raises FigureError when nothing
    can be plotted.
    """
    if kind not in CHART_KINDS:
        raise FigureError(f"A chart is one of: {', '.join(CHART_KINDS)}.")
    columns = list(table.get("columns") or [])
    if x not in columns:
        raise FigureError(f"The table has no column named {x!r}.")
    ys = [y for y in ys if y != x]
    missing = [y for y in ys if y not in columns]
    if missing:
        raise FigureError(f"The table has no column named {missing[0]!r}.")
    if not ys:
        raise FigureError("Choose at least one column of numbers to plot.")
    if len(ys) > MAX_SERIES:
        raise FigureError(f"A chart can show at most {MAX_SERIES} columns.")
    xi = columns.index(x)
    yi = [columns.index(y) for y in ys]
    labels: list[str] = []
    series: list[list[float]] = [[] for _ in ys]
    skipped = 0
    for row in table.get("rows") or []:
        values = [_number(row[i]) if i < len(row) else None for i in yi]
        if any(v is None for v in values):
            skipped += 1
            continue
        labels.append(str(row[xi]) if xi < len(row) else "")
        for s, v in zip(series, values, strict=True):
            s.append(v)
    if not labels:
        raise FigureError("None of the rows has a number in every chosen column.")
    dropped = max(0, len(labels) - MAX_POINTS)
    labels = labels[:MAX_POINTS]
    series = [s[:MAX_POINTS] for s in series]

    w, h, ml, mr, mt, mb = 640, 380, 64, 20, 24, 96
    pw, ph = w - ml - mr, h - mt - mb
    flat = [v for s in series for v in s]
    ticks = _ticks(min(0.0, min(flat)), max(flat))
    lo, hi = ticks[0], ticks[-1]

    def py(value: float) -> float:
        return mt + ph - (value - lo) / (hi - lo) * ph

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">',
           f'<rect width="{w}" height="{h}" fill="{_PAPER}"/>']
    for t in ticks:
        y = py(t)
        out.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{w - mr}" y2="{y:.1f}" stroke="{_GRID}"/>')
        out.append(f'<text x="{ml - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="12" '
                   f'fill="{_MUTED}" {_FONT}>{escape(_fmt(t))}</text>')
    n = len(labels)
    band = pw / n
    for i, label in enumerate(labels):
        cx = ml + band * (i + 0.5)
        out.append(f'<text x="{cx:.1f}" y="{mt + ph + 14}" font-size="11" fill="{_MUTED}" {_FONT} '
                   f'text-anchor="end" transform="rotate(-35 {cx:.1f} {mt + ph + 14})">'
                   f'{escape(_short(label, 22))}</text>')
    if kind == "bar":
        bw = band * 0.8 / len(series)
        for si, s in enumerate(series):
            for i, v in enumerate(s):
                x0 = ml + band * i + band * 0.1 + bw * si
                y0, y1 = py(max(v, 0.0)), py(min(v, 0.0))
                out.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(y1 - y0, 0.5):.1f}" '
                           f'fill="{_PALETTE[si]}"><title>{escape(ys[si])}: {escape(_fmt(v))}</title></rect>')
    else:
        for si, s in enumerate(series):
            pts = " ".join(f"{ml + band * (i + 0.5):.1f},{py(v):.1f}" for i, v in enumerate(s))
            out.append(f'<polyline points="{pts}" fill="none" stroke="{_PALETTE[si]}" stroke-width="2"/>')
            for i, v in enumerate(s):
                out.append(f'<circle cx="{ml + band * (i + 0.5):.1f}" cy="{py(v):.1f}" r="3" '
                           f'fill="{_PALETTE[si]}"><title>{escape(ys[si])}: {escape(_fmt(v))}</title></circle>')
    out.append(f'<line x1="{ml}" y1="{py(max(lo, 0.0)):.1f}" x2="{w - mr}" y2="{py(max(lo, 0.0)):.1f}" stroke="{_INK}"/>')
    lx = ml
    for si, name in enumerate(ys):
        out.append(f'<rect x="{lx}" y="{h - 20}" width="12" height="12" fill="{_PALETTE[si]}"/>')
        out.append(f'<text x="{lx + 16}" y="{h - 10}" font-size="12" fill="{_INK}" {_FONT}>'
                   f'{escape(_short(name, 18))}</text>')
        lx += 28 + 7 * len(_short(name, 18))
    out.append("</svg>")
    return "".join(out), {"points": len(labels), "rows_skipped": skipped, "rows_dropped": dropped}


# ---------------------------------------------------------------------------
# Diagrams
# ---------------------------------------------------------------------------

_ARROW_RE = re.compile(r"\s*-+>\s*")


def parse_diagram(text: str) -> dict:
    """Boxes and arrows from lines like ``Input -> Encoder -> Output``.

    A label after a colon names the last arrow of the line:
    ``Encoder -> Decoder: hidden state``. A line with no arrow adds one box.
    Lines starting with ``#`` are ignored.
    """
    nodes: list[str] = []
    edges: list[dict] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        label = ""
        if "->" in line and ":" in line.rsplit("->", 1)[1]:
            head, _, label = line.rpartition(":")
            line = head
        parts = [p.strip() for p in _ARROW_RE.split(line) if p.strip()]
        for part in parts:
            if part not in nodes:
                nodes.append(part)
        for i, (a, b) in enumerate(zip(parts, parts[1:], strict=False)):
            is_last = i == len(parts) - 2
            edges.append({"from": a, "to": b, "label": label.strip() if is_last else ""})
    if not nodes:
        raise FigureError("Write at least one box, for example: Input -> Model -> Output")
    if len(nodes) > MAX_NODES:
        raise FigureError(f"A diagram can have at most {MAX_NODES} boxes; this has {len(nodes)}.")
    return {"nodes": nodes, "edges": edges}


def _layers(nodes: list[str], edges: list[dict]) -> dict[str, int]:
    """Column of each box: one more than its furthest predecessor."""
    # An arrow that closes a loop is left out of the layout (it is still
    # drawn, going back): taken in the order written, an arrow is kept only
    # if its target cannot already reach its source.
    after: dict[str, set[str]] = {n: set() for n in nodes}

    def reaches(start: str, goal: str) -> bool:
        seen, todo = set(), [start]
        while todo:
            node = todo.pop()
            if node == goal:
                return True
            if node not in seen:
                seen.add(node)
                todo.extend(after[node])
        return False

    forward = []
    for e in edges:
        a, b = e["from"], e["to"]
        if a != b and not reaches(b, a):
            after[a].add(b)
            forward.append((a, b))
    layer = {n: 0 for n in nodes}
    for _ in range(len(nodes)):
        changed = False
        for a, b in forward:
            if layer[b] < layer[a] + 1:
                layer[b] = layer[a] + 1
                changed = True
        if not changed:
            break
    return layer


def _wrap(label: str, width: int = 18, lines: int = 3) -> list[str]:
    out, current = [], ""
    for word in label.split():
        if current and len(current) + 1 + len(word) > width:
            out.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        out.append(current)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = _short(out[-1], width - 1) + "…"
    return [_short(line, width + 4) for line in out] or [""]


def diagram_svg(spec: dict) -> str:
    """The boxes and arrows of *spec* (from ``parse_diagram``), left to right."""
    nodes = list(spec.get("nodes") or [])
    edges = [e for e in spec.get("edges") or [] if e.get("from") in nodes and e.get("to") in nodes]
    if not nodes:
        raise FigureError("There is nothing to draw.")
    layer = _layers(nodes, edges)
    columns: dict[int, list[str]] = {}
    for n in nodes:
        columns.setdefault(layer[n], []).append(n)
    bw, bh, gx, gy, pad = 170, 64, 70, 28, 24
    # A named arrow between two columns needs room for its name: the boxes
    # are drawn over the arrows, so a name wider than the gap would be cut.
    named = [len(_short(e["label"], 26)) for e in edges
             if e.get("label") and layer[e["to"]] > layer[e["from"]]]
    if named:
        gx = max(gx, max(named) * 6 + 24)
    tallest = max(len(c) for c in columns.values())
    w = pad * 2 + len(columns) * bw + (len(columns) - 1) * gx
    h = pad * 2 + tallest * bh + (tallest - 1) * gy + 30
    pos: dict[str, tuple[float, float]] = {}
    for ci, col in enumerate(sorted(columns)):
        members = columns[col]
        block = len(members) * bh + (len(members) - 1) * gy
        top = pad + (h - 30 - pad * 2 - block) / 2
        for ri, n in enumerate(members):
            pos[n] = (pad + ci * (bw + gx), top + ri * (bh + gy))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" width="{w}" height="{h:.0f}" role="img">',
           '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
           f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{_INK}"/></marker></defs>',
           f'<rect width="{w}" height="{h:.0f}" fill="{_PAPER}"/>']
    for e in edges:
        (ax, ay), (bx, by) = pos[e["from"]], pos[e["to"]]
        if e["from"] == e["to"]:
            x, y = ax + bw / 2, ay
            d = f"M{x - 20:.1f},{y:.1f} C{x - 30:.1f},{y - 34:.1f} {x + 30:.1f},{y - 34:.1f} {x + 20:.1f},{y:.1f}"
            lx, ly = x, y - 30
        elif layer[e["to"]] > layer[e["from"]]:
            x1, y1, x2, y2 = ax + bw, ay + bh / 2, bx, by + bh / 2
            mid = (x1 + x2) / 2
            d = f"M{x1:.1f},{y1:.1f} C{mid:.1f},{y1:.1f} {mid:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
            lx, ly = mid, (y1 + y2) / 2 - 6
        else:
            # An arrow that goes back: drawn underneath, so it does not cross the boxes.
            x1, y1, x2, y2 = ax + bw / 2, ay + bh, bx + bw / 2, by + bh
            dip = max(y1, y2) + 26
            d = f"M{x1:.1f},{y1:.1f} C{x1:.1f},{dip:.1f} {x2:.1f},{dip:.1f} {x2:.1f},{y2:.1f}"
            lx, ly = (x1 + x2) / 2, dip - 8
        out.append(f'<path d="{d}" fill="none" stroke="{_INK}" stroke-width="1.5" marker-end="url(#arrow)"/>')
        if e.get("label"):
            out.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="11" '
                       f'fill="{_MUTED}" {_FONT}>{escape(_short(e["label"], 26))}</text>')
    for i, n in enumerate(nodes):
        x, y = pos[n]
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw}" height="{bh}" rx="8" fill="{_PAPER}" '
                   f'stroke="{_PALETTE[i % len(_PALETTE)]}" stroke-width="2"/>')
        lines = _wrap(n)
        first = y + bh / 2 - (len(lines) - 1) * 8 + 4
        for li, line in enumerate(lines):
            out.append(f'<text x="{x + bw / 2:.1f}" y="{first + li * 16:.1f}" text-anchor="middle" '
                       f'font-size="13" fill="{_INK}" {_FONT}>{escape(line)}</text>')
    out.append("</svg>")
    return "".join(out)


#: Columns on one chart must be of like size, or the small one is a flat line.
SAME_SCALE = 10.0
MIN_ROWS_TO_SUGGEST = 2
MAX_SUGGESTED_PER_TABLE = 2


def suggest_charts(project: dict) -> list[dict]:
    """Charts worth drawing from the ticked tables, worked out by rule.

    No model looks at the tables. For each table the first column is taken as
    what the rows vary across, and the columns that are numbers in every row
    are plotted against it. Columns of very different size get a chart each,
    because on one axis the smaller would be a flat line. Lines are suggested
    only when the first column is itself a rising number; otherwise bars.
    A chart already drawn from the same columns is not suggested again.
    """
    drawn = {(f.get("table_id"), f.get("x"), tuple(f.get("ys") or []))
             for f in project.get("figures") or [] if f.get("kind") == "chart"}
    out: list[dict] = []
    for table in project.get("tables") or []:
        columns = [str(c) for c in table.get("columns") or []]
        rows = table.get("rows") or []
        if not table.get("include", True) or len(columns) < 2 or len(rows) < MIN_ROWS_TO_SUGGEST:
            continue
        x = columns[0]
        numeric: list[tuple[str, float]] = []
        for i, name in enumerate(columns[1:], start=1):
            values = [_number(row[i]) if i < len(row) else None for row in rows]
            if all(v is not None for v in values):
                numeric.append((name, max(abs(v) for v in values)))
        groups: list[list[tuple[str, float]]] = []
        for name, size in numeric:
            home = next((g for g in groups if len(g) < MAX_SERIES and g[0][1] and size
                         and max(size, g[0][1]) / min(size, g[0][1]) <= SAME_SCALE), None)
            if home is None:
                groups.append([(name, size)])
            else:
                home.append((name, size))
        xs = [_number(row[0]) if row else None for row in rows]
        rising = (len(rows) >= 3 and all(v is not None for v in xs)
                  and all(b > a for a, b in zip(xs, xs[1:], strict=False)))
        for group in groups[:MAX_SUGGESTED_PER_TABLE]:
            ys = [name for name, _ in group]
            if (table["id"], x, tuple(ys)) in drawn:
                continue
            out.append({
                "table_id": table["id"], "x": x, "ys": ys, "chart_kind": "line" if rising else "bar",
                "caption": f"{', '.join(ys)} by {x} ({table.get('caption', '')})",
                "why": (f"{x} rises down the rows, so a line shows the trend." if rising
                        else f"{x} names the rows, so bars compare them."),
            })
    return out
