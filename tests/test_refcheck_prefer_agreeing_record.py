"""A catalogue's answer that disagrees with the citation is not the last word.

The lookup chain returned the first record any catalogue offered. CrossRef
does not hold most NeurIPS, ICML and ICLR papers; asked for one, it returns
its closest title, which is a different paper. That record was accepted,
OpenAlex was never asked, and the reference was flagged because the authors
of the other paper differ. On the HALLMARK dev split this was 81 of the 85
false accusations left after the search-by-title fix.

Now a record that disagrees with the citation on title or authors is kept
aside and the next catalogue is asked. The first record that agrees wins. If
none agrees, the first one offered is returned, exactly as before, so a
citation that is wrong is still shown against the record it was closest to.
"""
from __future__ import annotations

from research_companion.refcheck import retrieval
from research_companion.refcheck.validate import (
    Reference,
    record_agrees,
    record_settles_lookup,
    validate_reference,
)

_TITLE = "Imbalanced Label Distribution Learning"
_AUTHORS = ["Xingyu Zhao", "Yuexuan An", "Ning Xu"]
_REF = Reference(title=_TITLE, authors=list(_AUTHORS), year=2023,
                 raw=f"{', '.join(_AUTHORS)}. {_TITLE}. AAAI, 2023.")
_RIGHT = {"title": _TITLE, "authors": list(_AUTHORS), "year": 2023, "source": "openalex"}
_OTHER = {"title": "Decoupled Imbalanced Label Distribution Learning",
          "authors": ["Someone Else", "Another Person"], "year": 2024, "source": "crossref"}


def _chain(*records, asked=None):
    def make(i, rec):
        def retriever(ref):
            if asked is not None:
                asked.append(i)
            return rec
        return retriever
    return retrieval.chained_lookup(*(make(i, r) for i, r in enumerate(records)),
                                    agrees=record_agrees)


# -- what "agrees" means ---------------------------------------------------------

def test_the_right_record_agrees():
    assert record_agrees(_REF, _RIGHT) is True


def test_a_different_paper_does_not_agree():
    assert record_agrees(_REF, _OTHER) is False


def test_the_right_title_with_other_authors_does_not_agree():
    assert record_agrees(_REF, {**_RIGHT, "authors": ["Someone Else", "Another Person"]}) is False


def test_identifiers_are_not_part_of_agreeing():
    # A conflicting DOI on the right paper is a finding to report, not a
    # reason to go looking for a different record.
    ref = Reference(title=_TITLE, authors=list(_AUTHORS), doi="10.1/cited", raw=_REF.raw)
    assert record_agrees(ref, {**_RIGHT, "doi": "10.1/other"}) is True


# -- the chain --------------------------------------------------------------------

def test_a_later_catalogue_with_the_right_record_wins():
    asked = []
    record = _chain(None, _OTHER, _RIGHT, asked=asked)(_REF)
    assert record == _RIGHT
    assert asked == [0, 1, 2]
    assert validate_reference(_REF, lambda r: record).status == "verified"


def test_the_first_agreeing_record_stops_the_chain():
    asked = []
    assert _chain(_RIGHT, _OTHER, asked=asked)(_REF) == _RIGHT
    assert asked == [0]


def test_when_none_agrees_the_first_record_offered_is_returned():
    second = {**_OTHER, "title": "Yet Another Paper", "source": "openalex"}
    record = _chain(None, _OTHER, second)(_REF)
    assert record == _OTHER
    assert validate_reference(_REF, lambda r: record).status == "suspect"


def test_when_no_catalogue_has_anything_the_answer_is_still_none():
    assert _chain(None, None)(_REF) is None


def test_without_a_test_for_agreement_the_first_record_wins_as_before():
    lookup = retrieval.chained_lookup(lambda r: _OTHER, lambda r: _RIGHT)
    assert lookup(_REF) == _OTHER


def test_the_standard_lookup_prefers_an_agreeing_record(monkeypatch):
    monkeypatch.setattr(retrieval, "arxiv_lookup", lambda ref: None)
    monkeypatch.setattr(retrieval, "crossref_lookup", lambda ref: _OTHER)
    monkeypatch.setattr(retrieval, "openalex_lookup", lambda ref: _RIGHT)
    assert retrieval.default_lookup(connectors=[])(_REF) == _RIGHT


def test_a_record_found_by_the_cited_arxiv_id_is_final_even_when_its_title_differs():
    # Adam cited under the arXiv id of another paper. The id resolves to that
    # other paper; a later catalogue has Adam by title. Preferring the title
    # match would verify the citation and hide the wrong identifier.
    ref = Reference(title="Adam: A method for stochastic optimization",
                    authors=["Diederik P. Kingma", "Jimmy Ba"], arxiv_id="1312.6114")
    by_id = {"title": "Auto-Encoding Variational Bayes",
             "authors": ["Diederik P. Kingma", "Max Welling"], "arxiv_id": "1312.6114"}
    by_title = {"title": "Adam: A Method for Stochastic Optimization",
                "authors": ["Diederik P. Kingma", "Jimmy Ba"]}
    assert record_agrees(ref, by_id) is False
    assert record_settles_lookup(ref, by_id) is True
    lookup = retrieval.chained_lookup(lambda r: by_id, lambda r: by_title,
                                      agrees=record_settles_lookup)
    assert lookup(ref) == by_id
    assert validate_reference(ref, lookup).status == "suspect"


def test_a_record_carrying_the_cited_doi_is_final():
    ref = Reference(title=_TITLE, authors=list(_AUTHORS), doi="10.1/Cited", raw=_REF.raw)
    assert record_settles_lookup(ref, {**_OTHER, "doi": "10.1/cited"}) is True
    assert record_settles_lookup(ref, {**_OTHER, "doi": "10.1/else"}) is False


def test_a_later_catalogue_that_cannot_be_reached_does_not_hide_the_first_record():
    def unreachable(ref):
        retrieval._record_transport_failure("openalex", RuntimeError("down"))
        return None

    lookup = retrieval.chained_lookup(lambda r: _OTHER, unreachable, agrees=record_agrees)
    outcome = retrieval.lookup_with_outcome(_REF, lookup=lookup)
    assert outcome.record == _OTHER and outcome.any_reachable is True
