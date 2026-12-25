"""The LaTeX citation check behind the Lab's dialog: counts with denominators,
and never a pass for keys that were not looked up."""
from fastapi.testclient import TestClient

from research_companion.agents.bus import Bus
from research_companion.interop.latex import MAX_TEX_CHARS, check_tex
from research_companion.lab_api import create_lab_app

TEX = r"""
\documentclass{article}
\begin{document}
Loops help \citep{graves2016, dehghani2019}. % \cite{commented}
See also \citet[p.~3]{bai2019} and \cite{missing2024}.
\nocite{extra2020}
\end{document}
"""
BIB = """
@article{graves2016, title={Adaptive computation time}, author={Graves, Alex}, year={2016}}
@inproceedings{dehghani2019, title={Universal transformers}, author={Dehghani, M.}, year={2019}}
@article{bai2019, title={Deep equilibrium models}, author={Bai, S.}, year={2019}}
@article{extra2020, title={Extra}, author={X, Y.}, year={2020}}
@article{unused2021, title={Never cited}, author={Z, Q.}, year={2021}}
@article{bai2019, title={Deep equilibrium models again}, author={Bai, S.}, year={2019}}
"""


def test_counts_cited_missing_unused_and_duplicates():
    res = check_tex(TEX, BIB)
    assert res["checked"] is True
    assert res["cited_keys"] == ["graves2016", "dehghani2019", "bai2019", "missing2024", "extra2020"]
    assert (res["cited"], res["resolved"]) == (5, 4)
    assert res["missing"] == ["missing2024"]
    assert res["unused"] == ["unused2021"]
    assert res["duplicates"] == ["bai2019"]
    assert res["bib_entries"] == 6


def test_a_commented_out_citation_is_not_counted():
    assert "commented" not in check_tex(TEX, BIB)["cited_keys"]


def test_without_a_bib_the_keys_are_listed_and_not_looked_up():
    res = check_tex(TEX, "")
    assert res["checked"] is False and res["cited"] == 5
    assert res["missing"] == [] and res["resolved"] == 0
    assert "not looked up" in res["reason"]


def test_a_bib_with_no_readable_entry_is_not_a_check():
    res = check_tex(TEX, "this is not bibtex")
    assert res["checked"] is False
    assert "No entry could be read" in res["reason"]


def test_nocite_star_means_no_entry_is_unused():
    res = check_tex(TEX + r"\nocite{*}", BIB)
    assert res["nocite_all"] is True and res["unused"] == []
    assert "*" not in res["cited_keys"]


def test_endpoint(isolated_papergraph_dir):
    c = TestClient(create_lab_app(Bus()))
    assert c.get("/api/cite-tex").status_code == 405
    assert c.post("/api/cite-tex", json={"tex": "  ", "bib": BIB}).status_code == 400
    res = c.post("/api/cite-tex", json={"tex": TEX, "bib": BIB}).json()
    assert res["missing"] == ["missing2024"]
    big = c.post("/api/cite-tex", json={"tex": "x" * (MAX_TEX_CHARS + 1), "bib": ""})
    assert big.status_code == 413 and "command line" in big.json()["detail"]
