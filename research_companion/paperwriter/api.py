"""The Lab's endpoints for the paper writer.

Every endpoint that changes a project or calls a model is a POST, so the
Lab's cross-origin check covers it. The ones that call a model say so in
their names here and are the only ones that ask for one: ``outline`` in
suggest mode, ``diagram-suggest``, ``write``, ``revise`` and ``reviewer``.
"""
from __future__ import annotations

import asyncio
import io
import tempfile
import zipfile
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from research_companion import store
from research_companion.paperwriter import (
    bench,
    figures,
    handoff,
    literature,
    outline,
    pdf,
    project,
    review,
    reviewer,
    score,
    tables,
    write,
)
from research_companion.paperwriter.assemble import assemble
from research_companion.prompts import PAPER_SECTION_KINDS, format_paper_diagram_prompt

#: Papers a researcher may choose for one section. Each gives one passage,
#: and a section is shown at most ``write.K_SOURCES`` passages.
MAX_PINNED = write.K_SOURCES

NO_MODEL = ("No model is set up. Add a key, or a local model, in Settings. "
            "Tables, figures, the standard outline, the preview and the check need none.")


class _NewBody(BaseModel):
    title: str = ""
    idea: str = ""
    venue: str = ""
    results_folder: str = ""


class _UpdateBody(BaseModel):
    title: str | None = None
    idea: str | None = None
    venue: str | None = None
    results_folder: str | None = None
    authors: str | None = None
    latex_style: str | None = None
    outline: list[dict] | None = None
    tables: list[dict] | None = None
    figures: list[dict] | None = None


class _FigureBody(BaseModel):
    kind: str = "chart"
    caption: str = ""
    table_id: str = ""
    x: str = ""
    ys: list[str] = []
    chart_kind: str = "bar"
    text: str = ""


class _OutlineBody(BaseModel):
    mode: str = "standard"


class _SectionBody(BaseModel):
    section_id: str = ""
    instruction: str = ""
    text: str = ""
    only_if_better: bool = False


class _SearchBody(BaseModel):
    queries: list[str] = Field(default_factory=list)
    #: Also look up, by title, the papers that several library papers cite.
    cited: bool = False


class _UseBody(BaseModel):
    keys: list[str] = Field(default_factory=list)


class _PdfBody(BaseModel):
    style_folder: str = Field(default="", max_length=1000)


class _BenchBody(BaseModel):
    paper_ids: list[str] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    find: int = Field(default=0, ge=0, le=40)


class _RemoveBody(BaseModel):
    figure_id: str = ""


BENCH_JOB = "paper-bench"


def public(p: dict) -> dict:
    """The project as the page needs it: without the full text of each passage."""
    out = dict(p)
    out["sections"] = {
        sid: {**s, "sources": [{k: v for k, v in src.items() if k != "text"}
                               for src in s.get("sources") or []]}
        for sid, s in (p.get("sections") or {}).items()}
    out["section_kinds"] = list(PAPER_SECTION_KINDS)
    out["to_fix"] = write.sections_to_fix(p)
    # The found papers come from their own endpoint; the project carries only the count.
    out.pop("literature", None)
    out["found_in_use"] = len(literature.used(p))
    out["to_address"] = reviewer.to_address(p)
    out["chart_suggestions"] = figures.suggest_charts(p)
    # None when the paper was never handed over; otherwise whether a model's
    # reading of the handed-over text is saved.
    handed = (p.get("handoff") or {}).get("paper_id")
    out["handoff_read"] = handoff.was_read(handed) if handed else None
    return out


def _clean_outline(items: list[dict]) -> list[dict]:
    """The outline as edited on the page, with only the fields an outline has."""
    out: list[dict] = []
    for raw in items[:outline.MAX_SECTIONS]:
        title = str(raw.get("title", "")).strip()
        if not title:
            raise HTTPException(status_code=400, detail="Every section needs a title.")
        kind = str(raw.get("kind", "other"))
        if kind not in PAPER_SECTION_KINDS:
            raise HTTPException(status_code=400, detail=f"Not a kind of section: {kind!r}.")
        sid = str(raw.get("id", ""))
        if not sid or any(o["id"] == sid for o in out):
            sid = project.next_id(out + [i for i in items if isinstance(i, dict)], "sec")
        points = [str(x).strip() for x in raw.get("points") or [] if str(x).strip()]
        papers = list(dict.fromkeys(str(x) for x in raw.get("papers") or [] if str(x).strip()))
        out.append({"id": sid, "kind": kind, "title": title,
                    "points": points[:outline.MAX_POINTS], "include": bool(raw.get("include", True)),
                    "papers": papers[:MAX_PINNED]})
    return out


README = """This folder was assembled by Research Companion. It is a draft for you to edit.

{warning}

paper.html   the paper as one page. Open it in a browser and print it to get a PDF.
             Tables and figures are in place; nothing else is needed.
paper.tex    the paper in LaTeX. It compiles as it is: pdflatex, bibtex, pdflatex, pdflatex.
             Figures are drawn by LaTeX from figures/*.tex, so keep that folder beside it.
{style}refs.bib     the references the paper cites.
paper.md     the same paper in Markdown.
figures/     each figure twice: as SVG, and as TikZ (.tex) that LaTeX draws itself.
             To use your own drawing instead, save it as a PDF of the same name
             (figures/fig-1.pdf); the paper uses that first.
{not_drawn}"""


def not_drawn_note(paper: dict) -> str:
    """Said in the README when a figure could not be written for LaTeX."""
    missing = (paper.get("stats") or {}).get("figures_not_in_latex") or []
    if not missing:
        return ""
    return ("             Not written for LaTeX, so the paper shows a box in its place: "
            + ", ".join(m["id"] for m in missing) + ".\n")


def figure_files(paper: dict) -> dict[str, str]:
    """Every figure file of the export, by its path in the folder."""
    files = {f"figures/{fid}.svg": svg for fid, svg in (paper.get("figures") or {}).items()}
    files.update({f"figures/{fid}.tex": text for fid, text in (paper.get("figures_tikz") or {}).items()})
    return files


def export_files(paper: dict) -> dict[str, str]:
    """Every file of the exported folder, by its path. The zip, the
    command-line export and the PDF build all write exactly these."""
    style = paper.get("latex_style", "")
    return {
        "README.txt": README.format(
            warning=paper.get("warning", ""), not_drawn=not_drawn_note(paper),
            style=(f"             It asks for the style {style}: put {style}.sty beside paper.tex first.\n"
                   "             That file comes from the venue; it is not in this folder.\n"
                   if style else "")),
        "paper.tex": paper.get("latex", ""), "paper.md": paper.get("markdown", ""),
        "paper.html": paper.get("html", ""), "refs.bib": paper.get("bibtex", ""),
        **figure_files(paper),
    }


def paper_zip(paper: dict) -> bytes:
    """The assembled *paper* as the bytes of a zip file."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in export_files(paper).items():
            z.writestr(name, text)
    return buf.getvalue()


def build_pdf(paper: dict, style_folder: str = "") -> tuple[bytes, dict]:
    """Compile the paper in a throwaway folder. Returns the PDF and what was
    done; raises ``pdf.PdfError`` with the reason when no PDF was built."""
    with tempfile.TemporaryDirectory(prefix="rc-paper-") as tmp:
        out = Path(tmp)
        pdf.write_files(export_files(paper), out)
        copied = pdf.copy_style_files(style_folder, out) if style_folder.strip() else []
        done = pdf.build(out, style=paper.get("latex_style", ""))
        return Path(done["pdf"]).read_bytes(), {**done, "style_files": copied}


def register(app: FastAPI, *, resolve_llm: Callable[[], Callable[[str], str]],
             model_ready: Callable[[], bool], require_workspace: Callable[[], None],
             apply_draft: Callable[[str], Awaitable[None]] | None = None,
             read_paper: Callable[[str], dict] | None = None) -> None:
    needs_workspace = [Depends(require_workspace)]

    def load(pid: str) -> dict:
        try:
            p = project.load_project(pid)
        except project.ProjectError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if p is None:
            raise HTTPException(status_code=404, detail="There is no paper project with that id.")
        return p

    def model() -> Callable[[str], str]:
        if app.state.llm is not None:
            return app.state.llm
        if not model_ready():
            raise HTTPException(status_code=409, detail=NO_MODEL)
        return resolve_llm()

    async def call(fn, *args):
        """Run a step that calls a model. An unusable answer and a failed call
        both come back as a plain reason; the project is not saved."""
        try:
            return await asyncio.to_thread(fn, *args)
        except (write.WriteError, outline.OutlineError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - a provider error must reach the page
            raise HTTPException(status_code=502,
                                detail=f"The model call failed ({type(exc).__name__}: {exc}). "
                                       "Nothing was changed.") from exc

    @app.get("/api/paper-projects")
    async def list_paper_projects() -> dict:
        return {"projects": await asyncio.to_thread(project.list_projects)}

    @app.post("/api/paper-projects", dependencies=needs_workspace)
    async def new_paper_project(body: _NewBody) -> dict:
        try:
            p = project.new_project(body.title, body.idea, venue=body.venue,
                                    results_folder=body.results_folder)
        except project.ProjectError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        p["outline"] = outline.standard_outline()
        project.save_project(p)
        return public(p)

    @app.get("/api/paper-projects/{pid}")
    async def get_paper_project(pid: str) -> dict:
        return public(load(pid))

    @app.post("/api/paper-projects/{pid}/update", dependencies=needs_workspace)
    async def update_paper_project(pid: str, body: _UpdateBody) -> dict:
        p = load(pid)
        for field in project.EDITABLE:
            value = getattr(body, field)
            if value is not None:
                p[field] = value.strip()
        if not p["title"]:
            raise HTTPException(status_code=400, detail="A paper project needs a title.")
        if p.get("latex_style") and not project.LATEX_STYLE_RE.match(p["latex_style"]):
            raise HTTPException(
                status_code=400,
                detail="Give the style's name only, without .sty or a folder: for example neurips_2026.")
        if body.outline is not None:
            p["outline"] = _clean_outline(body.outline)
        section_ids = {s["id"] for s in p["outline"]}
        for name, patches in (("tables", body.tables), ("figures", body.figures)):
            for patch in patches or []:
                item = next((i for i in p[name] if i["id"] == patch.get("id")), None)
                if item is None:
                    continue
                if "caption" in patch:
                    item["caption"] = str(patch["caption"]).strip()
                if "include" in patch:
                    item["include"] = bool(patch["include"])
                if "section" in patch:
                    item["section"] = patch["section"] if patch["section"] in section_ids else ""
        project.save_project(p)
        return public(p)

    @app.post("/api/paper-projects/{pid}/tables", dependencies=needs_workspace)
    async def find_paper_tables(pid: str) -> dict:
        """Read the tables in the project's results folder. No model, no network."""
        p = load(pid)
        folder = (p.get("results_folder") or "").strip()
        if not folder:
            raise HTTPException(status_code=400, detail="Set the results folder first.")
        try:
            found = await asyncio.to_thread(tables.find_tables, folder)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400,
                                detail=f"That results folder does not exist: {folder}") from exc
        p["tables"] = tables.merge_found(p.get("tables") or [], found["tables"])
        p["tables_skipped"] = found["files_skipped"]
        p["tables_files_read"] = len(found["files_read"])
        project.save_project(p)
        return public(p)

    @app.post("/api/paper-projects/{pid}/figures", dependencies=needs_workspace)
    async def add_paper_figure(pid: str, body: _FigureBody) -> dict:
        """Draw a chart from a table, or a diagram from text. No model."""
        p = load(pid)
        try:
            if body.kind == "diagram":
                spec = figures.parse_diagram(body.text)
                figure = {"kind": "diagram", "svg": figures.diagram_svg(spec), "text": body.text,
                          "caption": body.caption.strip() or "Overview of the method"}
            elif body.kind == "chart":
                table = next((t for t in p.get("tables") or [] if t["id"] == body.table_id), None)
                if table is None:
                    raise figures.FigureError("Choose a table to draw the chart from.")
                svg, meta = figures.chart_svg(table, body.x, body.ys, kind=body.chart_kind)
                figure = {"kind": "chart", "svg": svg, "table_id": table["id"], "x": body.x,
                          "ys": body.ys, "chart_kind": body.chart_kind, **meta,
                          "caption": body.caption.strip()
                          or f"{', '.join(body.ys)} by {body.x} ({table.get('caption', '')})"}
            else:
                raise figures.FigureError("A figure is a chart or a diagram.")
        except figures.FigureError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        figure.update({"id": project.next_id(p.get("figures") or [], "fig"),
                       "include": True, "section": ""})
        p.setdefault("figures", []).append(figure)
        project.save_project(p)
        return public(p)

    @app.post("/api/paper-projects/{pid}/figures/suggested", dependencies=needs_workspace)
    async def draw_suggested_figures(pid: str) -> dict:
        """Draw every chart the rules suggest from the ticked tables. No model.
        A suggestion that cannot be drawn is reported, not skipped quietly."""
        p = load(pid)
        tables_by_id = {t["id"]: t for t in p.get("tables") or []}
        drawn, failed = 0, []
        for s in figures.suggest_charts(p):
            try:
                svg, meta = figures.chart_svg(tables_by_id[s["table_id"]], s["x"], s["ys"], kind=s["chart_kind"])
            except figures.FigureError as exc:
                failed.append({"caption": s["caption"], "reason": str(exc)})
                continue
            p.setdefault("figures", []).append({
                "kind": "chart", "svg": svg, "table_id": s["table_id"], "x": s["x"], "ys": s["ys"],
                "chart_kind": s["chart_kind"], **meta, "caption": s["caption"], "suggested": True,
                "id": project.next_id(p.get("figures") or [], "fig"), "include": True, "section": ""})
            drawn += 1
        project.save_project(p)
        return {"drawn": drawn, "failed": failed, "project": public(p)}

    @app.post("/api/paper-projects/{pid}/figures/remove", dependencies=needs_workspace)
    async def remove_paper_figure(pid: str, body: _RemoveBody) -> dict:
        p = load(pid)
        p["figures"] = [f for f in p.get("figures") or [] if f["id"] != body.figure_id]
        project.save_project(p)
        return public(p)

    @app.post("/api/paper-projects/{pid}/outline", dependencies=needs_workspace)
    async def set_paper_outline(pid: str, body: _OutlineBody) -> dict:
        """The standard outline (free), or one suggested by ONE model call."""
        p = load(pid)
        if body.mode == "standard":
            p["outline"] = outline.standard_outline()
        elif body.mode == "suggest":
            p["outline"] = await call(outline.suggest_outline, p, model())
        else:
            raise HTTPException(status_code=400, detail="mode must be standard or suggest")
        project.save_project(p)
        return public(p)

    @app.post("/api/paper-projects/{pid}/diagram-suggest", dependencies=needs_workspace)
    async def suggest_paper_diagram(pid: str) -> dict:
        """Boxes and arrows suggested by ONE model call, as text to review.

        Nothing is drawn or saved: the researcher reads the lines, corrects
        them, and adds the diagram themselves.
        """
        p = load(pid)
        if not (p.get("idea") or "").strip():
            raise HTTPException(status_code=400,
                                detail="Describe the idea first; the diagram is drawn from it.")

        def run(llm):
            data = outline.parse_json_object(
                llm(format_paper_diagram_prompt(title=p["title"], idea=p["idea"])))
            lines = [str(x) for x in (data or {}).get("lines") or [] if str(x).strip()]
            try:
                figures.parse_diagram("\n".join(lines))
            except figures.FigureError as exc:
                raise write.WriteError("The model's answer could not be read as a diagram. "
                                       "Nothing was changed.") from exc
            return "\n".join(lines)

        return {"text": await call(run, model())}

    @app.post("/api/paper-projects/{pid}/write", dependencies=needs_workspace)
    async def write_paper_section(pid: str, body: _SectionBody) -> dict:
        """Write one section with ONE model call, then check it."""
        p = load(pid)
        await call(write.write_section, p, body.section_id, model())
        project.save_project(p)
        return public(p)

    @app.post("/api/paper-projects/{pid}/revise", dependencies=needs_workspace)
    async def revise_paper_section(pid: str, body: _SectionBody) -> dict:
        """Revise one section with ONE model call, then check it."""
        p = load(pid)

        def run(llm):
            return write.revise_section(p, body.section_id, body.instruction, llm,
                                        only_if_better=body.only_if_better)

        await call(run, model())
        project.save_project(p)
        return public(p)

    @app.post("/api/paper-projects/{pid}/address", dependencies=needs_workspace)
    async def address_reviewer_concerns(pid: str, body: _SectionBody) -> dict:
        """Revise one section to answer the reviewer's concerns about it, with
        ONE model call. Kept only when the check finds no more problems in it."""
        p = load(pid)
        await call(lambda llm: reviewer.address(p, body.section_id, llm), model())
        project.save_project(p)
        return public(p)

    @app.get("/api/paper-projects/{pid}/library")
    async def get_paper_library(pid: str) -> dict:
        """The library papers a section of this paper may draw on. Read-only."""
        load(pid)

        def run() -> dict:
            papers = [{"paper_id": m.paper_id, "title": m.title, "year": m.year,
                       "has_text": bool(store.load_text(m.paper_id))}
                      for m in write.citable_papers()]
            # Said, not hidden: the page tells the researcher these are left out.
            return {"papers": papers,
                    "earlier_draft_copies": [m.title for m in write.earlier_draft_copies()]}

        return await asyncio.to_thread(run)

    @app.get("/api/paper-projects/{pid}/literature")
    async def get_paper_literature(pid: str) -> dict:
        """The found papers and the searches that would be run. Read-only; sends nothing."""
        return literature.public(load(pid))

    @app.post("/api/paper-projects/{pid}/literature/search", dependencies=needs_workspace)
    async def search_paper_literature(pid: str, body: _SearchBody) -> dict:
        """Run the searches against the public catalogues. Free; only the
        words of each search are sent. A search that failed is listed as failed."""
        p = load(pid)
        cited = literature.cited_by_library(p.get("withheld") or [])["titles"] if body.cited else []
        try:
            await asyncio.to_thread(lambda: literature.search(p, body.queries, cited=cited))
        except literature.LiteratureError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        project.save_project(p)
        return {"literature": literature.public(p), "project": public(p)}

    @app.post("/api/paper-projects/{pid}/literature/use", dependencies=needs_workspace)
    async def use_paper_literature(pid: str, body: _UseBody) -> dict:
        """Choose which found papers the writer may cite from their abstracts."""
        p = load(pid)
        try:
            literature.set_used(p, body.keys)
        except literature.LiteratureError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        project.save_project(p)
        return {"literature": literature.public(p), "project": public(p)}

    @app.post("/api/paper-projects/{pid}/make-draft", dependencies=needs_workspace)
    async def make_paper_draft(pid: str) -> dict:
        """Save the assembled paper to the library and make it the draft, so
        the Agents page can check it. No model, no network."""
        p = load(pid)
        if apply_draft is None:
            raise HTTPException(status_code=501, detail="Setting a draft is not available here.")
        before = store.get_draft_paper_id()
        try:
            saved = await asyncio.to_thread(handoff.save_as_draft, p)
        except handoff.HandoffError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        replaced = None
        if before and before != saved["paper_id"]:
            meta = store.PaperMetadata.load(before)
            replaced = {"paper_id": before, "title": meta.title if meta else before}
        await apply_draft(saved["paper_id"])
        p["handoff"] = {**saved, "at": write._now(), "replaced": replaced}
        project.save_project(p)
        return {**saved, "replaced": replaced, "project": public(p)}

    @app.post("/api/paper-projects/{pid}/read-draft", dependencies=needs_workspace)
    async def read_paper_draft(pid: str) -> dict:
        """Have a model read the handed-over paper: ONE model call.

        Paid, and only on this click. Without it the checks that search by
        the paper's ideas use its title only. Already read: nothing is called.
        """
        p = load(pid)
        paper_id = (p.get("handoff") or {}).get("paper_id")
        if not paper_id or store.PaperMetadata.load(paper_id) is None:
            raise HTTPException(status_code=400,
                                detail="Hand the paper to the Agents page first; there is nothing to read yet.")
        if handoff.was_read(paper_id):
            return {"read": True, "model_calls": 0, "project": public(p)}
        if read_paper is None:
            raise HTTPException(status_code=501, detail="A model reading is not available here.")
        if getattr(app.state, "read_paper_override", None) is None and not model_ready():
            raise HTTPException(status_code=409, detail=NO_MODEL)
        try:
            reading = await asyncio.to_thread(read_paper, paper_id)
        except Exception as exc:  # noqa: BLE001 - a provider error must reach the page
            raise HTTPException(status_code=502,
                                detail=f"The model did not give a reading ({type(exc).__name__}: {exc}). "
                                       "Nothing was changed.") from exc
        if not handoff.was_read(paper_id):
            raise HTTPException(status_code=502,
                                detail="The model answered but no reading was saved. Nothing was changed.")
        return {"read": True, "model_calls": 1,
                "concepts": len((reading or {}).get("concepts") or []),
                "claims": len((reading or {}).get("claims") or []),
                "project": public(p)}

    @app.post("/api/paper-projects/{pid}/section-text", dependencies=needs_workspace)
    async def set_paper_section_text(pid: str, body: _SectionBody) -> dict:
        """Store the author's own edit and check it again. No model."""
        p = load(pid)
        try:
            write.set_section_text(p, body.section_id, body.text)
        except write.WriteError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        project.save_project(p)
        return public(p)

    @app.post("/api/paper-projects/{pid}/undo", dependencies=needs_workspace)
    async def undo_paper_section(pid: str, body: _SectionBody) -> dict:
        p = load(pid)
        try:
            write.undo_section(p, body.section_id)
        except write.WriteError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        project.save_project(p)
        return public(p)

    @app.post("/api/paper-projects/{pid}/check", dependencies=needs_workspace)
    async def check_paper_project(pid: str) -> dict:
        """What could not be verified. No model, no network.

        Each written section is checked again first, against the results
        folder as it is now, and those fresh checks are saved; the text is
        not changed. The project comes back too, so the page shows the same
        checks the report is built from.
        """
        p = load(pid)

        def run() -> dict:
            write.recheck_sections(p)
            project.save_project(p)
            return review.check_paper(p)

        found = await asyncio.to_thread(run)
        return {**found, "project": public(p)}

    @app.get("/api/paper-projects/{pid}/score")
    async def get_paper_score(pid: str, against: str = "") -> dict:
        """The paper in counts, and beside a library paper's reference list when
        *against* names one. Read-only: no model, no network, nothing saved."""
        p = load(pid)

        def run() -> dict:
            return {**score.scorecard(p),
                    "against": score.against(p, against.strip()) if against.strip() else None}

        return await asyncio.to_thread(run)

    @app.post("/api/paper-projects/{pid}/reviewer", dependencies=needs_workspace)
    async def reviewer_read_paper(pid: str) -> dict:
        """A reviewer's concerns from ONE model call, each quote checked."""
        p = load(pid)
        if not any((s or {}).get("text") for s in (p.get("sections") or {}).values()):
            raise HTTPException(status_code=400,
                                detail="No section is written yet, so there is nothing to review.")
        await call(reviewer.reviewer_read, p, model())
        project.save_project(p)
        return public(p)

    @app.get("/api/paper-projects/{pid}/paper")
    async def get_assembled_paper(pid: str) -> dict:
        """The paper built from what is ticked. Read-only."""
        return await asyncio.to_thread(assemble, load(pid))

    @app.get("/api/paper-bench/cases")
    async def get_paper_bench_cases() -> dict:
        """Which library papers can be written again, and why not. Free."""
        cases = await asyncio.to_thread(bench.library_cases)
        return {"cases": cases, "sections": bench.kinds(),
                "default_sections": list(bench.DEFAULT_KINDS), "max_cases": bench.MAX_CASES,
                "note": bench.NOTE}

    @app.get("/api/paper-bench/last")
    async def get_paper_bench_last() -> dict:
        last = await asyncio.to_thread(bench.load_last)
        return {"ran": last is not None, **(last or {})}

    @app.post("/api/paper-bench/run", dependencies=needs_workspace)
    async def run_paper_bench(body: _BenchBody) -> dict:
        """Write the ticked papers again: ONE model call per paper per section.

        Paid. The page states the number of calls before the click. With
        `find`, the public catalogues are searched by each paper's title
        first (free; only the words of the title are sent).
        """
        llm = model()

        def go() -> dict:
            return bench.run(body.paper_ids, llm, find=body.find,
                             section_kinds=tuple(body.sections) or bench.DEFAULT_KINDS)

        try:
            result = await asyncio.to_thread(go)
        except bench.BenchError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ran": True, **result}

    def bench_job() -> tuple[str, dict] | tuple[None, None]:
        """The newest benchmark job of this Lab, running or finished."""
        for jid in reversed(list(app.state.jobs)):
            if app.state.jobs[jid].get("kind") == BENCH_JOB:
                return jid, app.state.jobs[jid]
        return None, None

    @app.get("/api/paper-bench/status")
    async def get_paper_bench_status() -> dict:
        """How far the benchmark run is. Free; reads this Lab's memory only,
        so a run that ended with the Lab is not listed here: what it saved
        is in /api/paper-bench/last, marked unfinished."""
        jid, job = bench_job()
        return {"status": "none"} if job is None else {"job_id": jid, **job}

    @app.post("/api/paper-bench/start", status_code=202, dependencies=needs_workspace)
    async def start_paper_bench(body: _BenchBody) -> dict:
        """Start writing the ticked papers again and answer at once: ONE model
        call per paper per section, made in the background.

        Paid. The page states the number of calls before the click. The run
        goes on when the page is closed, for as long as the Lab is running;
        what is done is saved after every paper. One run at a time, and the
        research cannot be switched under it.
        """
        llm = model()
        try:
            ids, asked = bench.validate(body.paper_ids, tuple(body.sections) or bench.DEFAULT_KINDS)
        except bench.BenchError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        _jid, running = bench_job()
        if running is not None and running.get("status") == "running":
            raise HTTPException(status_code=409,
                                detail="A benchmark run is already running. Wait for it to finish.")
        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        job = {"status": "running", "detail": None, "kind": BENCH_JOB,
               "label": "Running the paper benchmark",
               "target": f"{len(ids)} paper{'' if len(ids) == 1 else 's'}",
               "done": 0, "total": len(ids), "current": "",
               "model_calls": len(ids) * len(asked)}
        app.state.jobs[job_id] = job

        def progress(done: int, total: int, title: str) -> None:
            job["done"], job["total"], job["current"] = done, total, title

        async def go() -> None:
            try:
                await asyncio.to_thread(bench.run, ids, llm, section_kinds=tuple(asked),
                                        find=body.find, on_progress=progress)
                job["status"] = "done"
            except Exception as exc:  # noqa: BLE001 - the reason must reach the page
                job["detail"] = str(exc) if isinstance(exc, bench.BenchError) else (
                    f"The run stopped ({type(exc).__name__}: {exc}).")
                job["status"] = "failed"
            finally:
                job["current"] = ""

        # Held on the app: a task with no reference can be collected mid-run.
        app.state.paper_bench_task = asyncio.create_task(go())
        return {"job_id": job_id, **job}

    @app.get("/api/paper-pdf-tool")
    async def get_paper_pdf_tool() -> dict:
        """Which LaTeX tool on this machine would build the PDF. Read-only; runs nothing."""
        tool = pdf.find_tool()
        if tool is None:
            return {"found": False, "reason": pdf.NO_TOOL}
        return {"found": True, "name": tool["name"], "note": tool["note"]}

    @app.post("/api/paper-projects/{pid}/pdf", dependencies=needs_workspace)
    async def build_paper_pdf(pid: str, body: _PdfBody) -> Response:
        """Compile the paper with the LaTeX tool on this machine and return the
        PDF. No model. The project is not changed. Not built means an error
        with the reason, never an empty or stale file."""
        paper = await asyncio.to_thread(assemble, load(pid))
        try:
            data, done = await asyncio.to_thread(build_pdf, paper, body.style_folder)
        except pdf.PdfError as exc:
            raise HTTPException(status_code=409 if str(exc) == pdf.NO_TOOL else 422,
                                detail=str(exc)) from exc
        return Response(content=data, media_type="application/pdf",
                        headers={"Content-Disposition": 'attachment; filename="paper.pdf"',
                                 "X-Paper-Pdf-Tool": done["tool"]})

    @app.get("/api/paper-projects/{pid}/paper.zip")
    async def get_paper_zip(pid: str) -> Response:
        """The same paper as one folder: paper.html, paper.tex, paper.md, refs.bib and
        figures/. Read-only; nothing is saved and no model is called."""
        paper = await asyncio.to_thread(assemble, load(pid))
        return Response(content=paper_zip(paper), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="paper.zip"'})
