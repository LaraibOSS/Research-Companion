"""Building the paper's PDF with a LaTeX tool on the machine, or saying why not."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from research_companion.paperwriter import pdf


class _Tool:
    """Stands in for the LaTeX programs: records each run and writes what it is told to."""

    def __init__(self, *, code=0, writes=True, out="", raises=None):
        self.code, self.writes, self.out, self.raises, self.calls = code, writes, out, raises, []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if self.raises:
            raise self.raises
        if self.writes and Path(cmd[0]).stem != "bibtex":
            (Path(kw["cwd"]) / "paper.pdf").write_bytes(b"%PDF-1.5 " + str(len(self.calls)).encode())
        return subprocess.CompletedProcess(cmd, self.code, stdout=self.out, stderr="")


@pytest.fixture
def seams():
    pdf.SEAMS.clear()
    yield pdf.SEAMS
    pdf.SEAMS.clear()


def _folder(tmp_path, refs=True):
    (tmp_path / "paper.tex").write_text(
        "\\documentclass{article}\\begin{document}x" + ("\\bibliography{refs}" if refs else "")
        + "\\end{document}", encoding="utf-8")
    return tmp_path


def _have(*names):
    return lambda name: f"/bin/{name}" if name in names else None


def test_the_first_tool_found_is_used_and_none_is_said(seams):
    seams["which"] = _have("pdflatex", "tectonic")
    assert pdf.find_tool() == {"name": "pdflatex", "path": "/bin/pdflatex", "note": ""}
    seams["which"] = _have("tectonic")
    assert "downloads" in pdf.find_tool()["note"]
    seams["which"] = _have()
    assert pdf.find_tool() is None


def test_no_tool_means_not_built_with_the_way_out(seams, tmp_path):
    seams["which"] = _have()
    seams["runner"] = tool = _Tool()
    with pytest.raises(pdf.PdfError, match="print it to get a PDF"):
        pdf.build(_folder(tmp_path))
    assert tool.calls == [] and not (tmp_path / "paper.pdf").exists()


def test_pdflatex_runs_bibtex_between_and_never_with_shell_escape(seams, tmp_path):
    seams["which"] = _have("pdflatex", "bibtex")
    seams["runner"] = tool = _Tool()
    done = pdf.build(_folder(tmp_path))
    assert [Path(c[0]).stem for c, _ in tool.calls] == ["pdflatex", "bibtex", "pdflatex", "pdflatex"]
    assert all("-no-shell-escape" in c and "-halt-on-error" in c for c, _ in tool.calls if "pdflatex" in c[0])
    assert all(kw["cwd"] == str(tmp_path) and kw["timeout"] == pdf.TIMEOUT_SECONDS for _, kw in tool.calls)
    assert done["tool"] == "pdflatex" and done["bytes"] > 0 and done["pdf"].endswith("paper.pdf")


def test_without_references_bibtex_is_not_needed(seams, tmp_path):
    seams["which"] = _have("pdflatex")
    seams["runner"] = tool = _Tool()
    pdf.build(_folder(tmp_path, refs=False))
    assert [Path(c[0]).stem for c, _ in tool.calls] == ["pdflatex", "pdflatex"]
    # With references and no bibtex, nothing is run: a PDF with "?" for every citation is not a build.
    tool.calls.clear()
    with pytest.raises(pdf.PdfError, match="bibtex was not"):
        pdf.build(_folder(tmp_path, refs=True))
    assert tool.calls == []


def test_a_failed_run_is_an_error_with_the_end_of_the_output(seams, tmp_path):
    seams["which"] = _have("latexmk")
    seams["runner"] = _Tool(code=1, out="\n".join(f"line {i}" for i in range(60)) + "\n! Undefined control sequence.")
    with pytest.raises(pdf.PdfError) as err:
        pdf.build(_folder(tmp_path))
    text = str(err.value)
    assert "No PDF was built" in text and "! Undefined control sequence." in text
    assert "line 10\n" not in text and len(text.splitlines()) <= pdf.LOG_TAIL_LINES + 1


def test_a_clean_exit_without_a_new_pdf_is_not_a_build(seams, tmp_path):
    seams["which"] = _have("latexmk")
    folder = _folder(tmp_path)
    (folder / "paper.pdf").write_bytes(b"an old one")
    seams["runner"] = _Tool(writes=False)
    with pytest.raises(pdf.PdfError, match="wrote no new paper.pdf"):
        pdf.build(folder)


@pytest.mark.parametrize("raises, said", [
    (subprocess.TimeoutExpired("latexmk", 1), "did not finish"),
    (OSError("gone"), "could not be started"),
])
def test_a_tool_that_hangs_or_cannot_start_is_reported(seams, tmp_path, raises, said):
    seams["which"] = _have("latexmk")
    seams["runner"] = _Tool(raises=raises)
    with pytest.raises(pdf.PdfError, match=said):
        pdf.build(_folder(tmp_path))


def test_tectonic_gets_time_for_its_first_download_and_says_a_retry_carries_on(seams, tmp_path):
    # Its first real run here took over six minutes; the usual limit stopped it.
    seams["which"] = _have("tectonic")
    seams["runner"] = tool = _Tool()
    pdf.build(_folder(tmp_path))
    assert tool.calls[0][1]["timeout"] == 900 > pdf.TIMEOUT_SECONDS
    assert "several minutes" in pdf.find_tool()["note"]
    seams["runner"] = _Tool(raises=subprocess.TimeoutExpired("tectonic", 900))
    with pytest.raises(pdf.PdfError, match="did not finish in 900 seconds.*building again carries on"):
        pdf.build(_folder(tmp_path))
    seams["which"] = _have("latexmk")
    seams["runner"] = _Tool(raises=subprocess.TimeoutExpired("latexmk", 240))
    with pytest.raises(pdf.PdfError) as err:
        pdf.build(_folder(tmp_path))
    assert "downloading" not in str(err.value)


def test_a_named_style_must_be_beside_the_paper(seams, tmp_path):
    seams["which"] = _have("latexmk")
    seams["runner"] = tool = _Tool()
    with pytest.raises(pdf.PdfError, match="venue_2026.sty is not beside paper.tex"):
        pdf.build(_folder(tmp_path), style="venue_2026")
    assert tool.calls == []
    styles = tmp_path / "styles"
    styles.mkdir()
    for name in ("venue_2026.sty", "venue.bst", "notes.txt", "run.bat"):
        (styles / name).write_text("x", encoding="utf-8")
    (styles / "deeper").mkdir()
    assert pdf.copy_style_files(str(styles), tmp_path) == ["venue.bst", "venue_2026.sty"]
    assert not (tmp_path / "notes.txt").exists() and not (tmp_path / "run.bat").exists()
    assert pdf.build(tmp_path, style="venue_2026")["tool"] == "latexmk"
    with pytest.raises(pdf.PdfError, match="does not exist"):
        pdf.copy_style_files(str(tmp_path / "nowhere"), tmp_path)


def test_no_paper_tex_is_said(seams, tmp_path):
    with pytest.raises(pdf.PdfError, match="no paper.tex"):
        pdf.build(tmp_path)


# ---------------------------------------------------------------------------
# The Lab endpoint and the command line
# ---------------------------------------------------------------------------
from fastapi.testclient import TestClient  # noqa: E402

from research_companion import cli  # noqa: E402
from research_companion.agents.bus import Bus  # noqa: E402
from research_companion.lab_api import create_lab_app  # noqa: E402
from research_companion.paperwriter import project  # noqa: E402


@pytest.fixture
def client(isolated_papergraph_dir):
    return TestClient(create_lab_app(Bus(), llm=lambda prompt: "{}"))


def _project(client) -> str:
    pid = client.post("/api/paper-projects", json={"title": "Loops", "idea": "An idea."}).json()["id"]
    client.post(f"/api/paper-projects/{pid}/figures",
                json={"kind": "diagram", "text": "Input -> Loop -> Output", "caption": "The model"})
    return pid


def test_the_lab_says_which_tool_it_would_use_and_runs_nothing(seams, client):
    seams["runner"] = tool = _Tool()
    seams["which"] = _have()
    assert client.get("/api/paper-pdf-tool").json() == {"found": False, "reason": pdf.NO_TOOL}
    seams["which"] = _have("tectonic")
    assert client.get("/api/paper-pdf-tool").json() == {
        "found": True, "name": "tectonic", "note": pdf.TOOL_NOTES["tectonic"]}
    assert tool.calls == []


def test_the_lab_builds_the_pdf_from_the_same_files_and_leaves_the_project_alone(seams, client):
    pid = _project(client)
    saved = project.load_project(pid)["updated_at"]
    seen = {}

    def run(cmd, **kw):
        folder = Path(kw["cwd"])
        seen["files"] = sorted(str(p.relative_to(folder)).replace("\\", "/") for p in folder.rglob("*") if p.is_file())
        (folder / "paper.pdf").write_bytes(b"%PDF-1.5 built")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    seams["which"], seams["runner"] = _have("latexmk"), run
    assert client.get(f"/api/paper-projects/{pid}/pdf").status_code == 405
    r = client.post(f"/api/paper-projects/{pid}/pdf", json={})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content == b"%PDF-1.5 built" and r.headers["x-paper-pdf-tool"] == "latexmk"
    assert seen["files"] == ["README.txt", "figures/fig-1.svg", "figures/fig-1.tex", "paper.html",
                             "paper.md", "paper.tex", "refs.bib"]
    assert project.load_project(pid)["updated_at"] == saved


def test_the_lab_gives_the_reason_when_no_pdf_was_built(seams, client):
    pid = _project(client)
    seams["which"] = _have()
    r = client.post(f"/api/paper-projects/{pid}/pdf", json={})
    assert r.status_code == 409 and r.json()["detail"] == pdf.NO_TOOL
    seams["which"], seams["runner"] = _have("latexmk"), _Tool(code=1, out="! LaTeX Error: File `tikz.sty' not found.")
    r = client.post(f"/api/paper-projects/{pid}/pdf", json={})
    assert r.status_code == 422 and "tikz.sty" in r.json()["detail"] and "No PDF was built" in r.json()["detail"]
    r = client.post(f"/api/paper-projects/{pid}/pdf", json={"style_folder": "Z:/no/such/folder"})
    assert r.status_code == 422 and "does not exist" in r.json()["detail"]
    assert client.post("/api/paper-projects/pp-0123456789/pdf", json={}).status_code == 404


def test_the_command_line_builds_the_pdf_or_fails_saying_why(seams, client, capsys, tmp_path):
    pid = _project(client)
    out = tmp_path / "out"
    seams["which"] = _have()
    assert cli.main(["paper", "export", pid, "--out", str(out), "--pdf"]) == 1
    said = capsys.readouterr()
    # The folder is still written; only the PDF is missing, and that is an error.
    assert "7 files written" in said.out and "no PDF" in said.err and (out / "paper.tex").is_file()
    seams["which"], seams["runner"] = _have("tectonic"), _Tool()
    assert cli.main(["paper", "export", pid, "--out", str(out), "--pdf", "--force"]) == 0
    said = capsys.readouterr().out
    assert "Building paper.pdf with tectonic. Tectonic downloads" in said and "paper.pdf written (" in said
    assert (out / "paper.pdf").is_file()
    assert cli.main(["paper", "export", pid, "--out", str(out), "--force", "--style-dir", str(tmp_path)]) == 1
    assert "--style-dir is only used with --pdf" in capsys.readouterr().err
