"""Compile the exported paper to a PDF with a LaTeX tool already on this machine.

Nothing is installed and nothing is bundled. If no LaTeX tool is found the
answer is "not built", with the reason: the print page (paper.html) is the
way to a PDF then. A build counts as done only when the tool exited cleanly
AND a new paper.pdf is there; anything else is a failure with the end of
the tool's own output.
"""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from research_companion import store

TIMEOUT_SECONDS = 240
#: Tectonic fetches every package and font it needs on its first run. Measured
#: on a small paper with three figures: 6 minutes 15 seconds the first time,
#: 12 seconds the second. The usual limit stopped that first run.
TIMEOUTS = {"tectonic": 900}
LOG_TAIL_LINES = 25
STYLE_SUFFIXES = (".sty", ".cls", ".bst", ".bbx", ".cbx", ".def", ".clo")
#: In order of preference. Shell escape stays off: the paper's text came from a model.
TOOLS = ("latexmk", "pdflatex", "tectonic")
TOOL_NOTES = {
    "latexmk": "",
    "pdflatex": "",
    "tectonic": ("Tectonic downloads the LaTeX packages it needs the first time it runs; "
                 "that first build can take several minutes."),
}
NO_TOOL = ("No LaTeX tool (latexmk, pdflatex or tectonic) was found on this computer, so no PDF "
           "was built. Open paper.html and print it to get a PDF instead.")


#: Test seam: ``{"which": callable, "runner": callable}`` replace the real lookups and runs.
SEAMS: dict = {}


class PdfError(RuntimeError):
    """The PDF was not built. The message says why."""


def _which(name: str) -> str | None:
    return SEAMS.get("which", shutil.which)(name)


def find_tool() -> dict | None:
    """The LaTeX tool that would be used, or None when there is none."""
    which = _which
    for name in TOOLS:
        path = which(name)
        if path:
            return {"name": name, "path": path, "note": TOOL_NOTES[name]}
    return None


def _steps(tool: dict, has_refs: bool) -> list[list[str]]:
    exe = tool["path"]
    if tool["name"] == "latexmk":
        return [[exe, "-pdf", "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "paper.tex"]]
    if tool["name"] == "tectonic":
        return [[exe, "--keep-logs", "paper.tex"]]
    run = [exe, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "paper.tex"]
    if not has_refs:
        return [run, run]
    bibtex = _which("bibtex")
    if not bibtex:
        raise PdfError("pdflatex was found but bibtex was not, so the references cannot be built. "
                       "No PDF was built.")
    return [run, [bibtex, "paper"], run, run]


def copy_style_files(style_folder: str, out: Path) -> list[str]:
    """Copy the venue's style files beside paper.tex. Only style files, only
    from the top of the folder; returns the names copied."""
    folder = Path(style_folder).expanduser()
    if not folder.is_dir():
        raise PdfError(f"The style folder does not exist: {style_folder}")
    copied = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() in STYLE_SUFFIXES:
            shutil.copyfile(path, out / path.name)
            copied.append(path.name)
    return copied


def write_files(files: dict[str, str], out: Path) -> None:
    for name, text in files.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        store.atomic_write_text(path, text)


def _tail(text: str) -> str:
    lines = [line for line in (text or "").splitlines() if line.strip()]
    return "\n".join(lines[-LOG_TAIL_LINES:])


def build(folder: Path, *, tool: dict | None = None, style: str = "") -> dict:
    """Compile ``paper.tex`` in *folder*. Returns what was done; raises PdfError otherwise."""
    folder = Path(folder)
    tex_path = folder / "paper.tex"
    if not tex_path.is_file():
        raise PdfError(f"There is no paper.tex in {folder}.")
    tool = tool or find_tool()
    if tool is None:
        raise PdfError(NO_TOOL)
    if style and not (folder / f"{style}.sty").is_file():
        raise PdfError(f"The paper asks for the style {style}, and {style}.sty is not beside paper.tex. "
                       "Give the folder that holds the venue's style files. No PDF was built.")
    has_refs = "\\bibliography{" in tex_path.read_text(encoding="utf-8", errors="replace")
    pdf_path = folder / "paper.pdf"
    before = pdf_path.stat().st_mtime_ns if pdf_path.exists() else None
    started = time.monotonic()
    runner = SEAMS.get("runner", subprocess.run)
    limit = TIMEOUTS.get(tool["name"], TIMEOUT_SECONDS)
    for step in _steps(tool, has_refs):
        name = Path(step[0]).stem
        try:
            done = runner(step, cwd=str(folder), capture_output=True, text=True, errors="replace",
                          timeout=limit, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:
            more = (" It may still have been downloading its packages; what it fetched is kept, "
                    "so building again carries on from there." if tool["name"] == "tectonic" else "")
            raise PdfError(f"{name} did not finish in {limit} seconds. No PDF was built.{more}") from exc
        except OSError as exc:
            raise PdfError(f"{name} could not be started ({exc}). No PDF was built.") from exc
        if done.returncode != 0:
            raise PdfError(f"{name} stopped with an error. No PDF was built. The end of its output:\n"
                           + _tail((done.stdout or "") + "\n" + (done.stderr or "")))
    after = pdf_path.stat().st_mtime_ns if pdf_path.exists() else None
    if after is None or after == before:
        raise PdfError(f"{tool['name']} finished without an error but wrote no new paper.pdf. "
                       "No PDF was built.")
    return {"pdf": str(pdf_path), "tool": tool["name"], "bytes": pdf_path.stat().st_size,
            "seconds": round(time.monotonic() - started, 1)}
