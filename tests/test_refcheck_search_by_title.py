"""A reference whose title is known is searched by that title.

The checker searched the catalogues with ``probable_title(raw)``: a guess at
which part of a bibliography line is the title. That guess is needed for a
line read from a PDF. It was also applied to references whose title had been
given as its own field (BibTeX, the benchmark, an API call), and there it
could discard the known title and search with the author list instead. On the
HALLMARK dev split 405 of 1,119 entries were searched with something other
than their title.
"""
from __future__ import annotations

from research_companion.refcheck import retrieval
from research_companion.refcheck.parse import cited_title, parse_reference_string
from research_companion.refcheck.validate import Reference, validate_reference

_TITLE = "Enabling Fast and Universal Audio Adversarial Attack Using Generative Model"
_AUTHORS = ["Yi Xie", "Zhuohang Li", "Cong Shi", "Jian Liu", "Yingying Chen", "Bo Yuan"]
_LINE = f"{', '.join(_AUTHORS)}. {_TITLE}. AAAI, 2021."


def _structured():
    return Reference(title=_TITLE, authors=list(_AUTHORS), year=2021, raw=_LINE)


def test_a_title_given_as_its_own_field_is_used_as_it_is():
    assert cited_title(_structured()) == _TITLE


def test_a_title_with_no_line_around_it_is_used_whole():
    # A full stop inside a title must not split it.
    ref = Reference(title="Vision-language models. A survey of recent progress", raw="")
    assert cited_title(ref) == "Vision-language models. A survey of recent progress"


def test_a_line_read_from_a_bibliography_is_still_guessed_at():
    line = "K. He, X. Zhang, S. Ren, and J. Sun. Deep residual learning for image recognition. In CVPR, 2016."
    ref = parse_reference_string(line)
    assert cited_title(ref) == "Deep residual learning for image recognition"


def test_a_reference_whose_title_is_the_whole_line_is_guessed_at_too():
    line = "Yann LeCun, Yoshua Bengio, and Geoffrey Hinton. Deep learning. Nature, 521:436-444, 2015."
    assert cited_title(Reference(title=line, raw=line)) == "Deep learning"


def test_crossref_is_searched_with_the_known_title():
    asked = []
    retrieval.crossref_lookup(_structured(), search=lambda q: asked.append(q) or [])
    assert asked == [_TITLE]


def test_openalex_is_searched_with_the_known_title():
    asked = []
    retrieval.openalex_lookup(_structured(), search=lambda q: asked.append(q) or [])
    assert asked == [_TITLE]


def test_a_known_title_verifies_against_its_record():
    record = {"title": _TITLE, "authors": list(_AUTHORS), "year": 2021}
    item = {"title": [_TITLE],
            "author": [{"given": a.split()[0], "family": a.split()[-1]} for a in _AUTHORS]}
    found = retrieval.crossref_lookup(_structured(), search=lambda q: [item])
    assert found is not None and found["title"] == _TITLE
    assert validate_reference(_structured(), lambda r: record).status == "verified"
