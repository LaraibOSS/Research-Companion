"""Two ways the reference checker accused a correct reference, found on the
HALLMARK dev run (eval/README.md, section 3).

1. A surname written without its accents ("Erdogmus") did not match the
   catalogue's spelling ("Erdoğmuş"), so a correct author list fell under the
   overlap threshold.
2. A reference cited by its arXiv DOI (10.48550/arXiv.<id>) was never looked
   up in arXiv, and when the matched record carried the published version's
   DOI the two were reported as a conflict.
"""
from __future__ import annotations

import pytest

from research_companion.refcheck import matching, retrieval
from research_companion.refcheck.validate import Reference, validate_reference

# -- surnames and accents ------------------------------------------------------


@pytest.mark.parametrize("cited, catalogue", [
    ("Deniz Erdogmus", "Deniz Erdoğmuş"),
    ("Michal Jamroz", "Michał Jamroż"),
    ("Deniz Erdoğmuş", "Deniz Erdogmus"),
    ("Soren Ostergaard", "Søren Østergaard"),
    ("Jose Hernandez-Lobato", "José Miguel Hernández-Lobato"),
    ("Strasse, Hans", "Straße, Hans"),
])
def test_a_surname_matches_its_spelling_without_accents(cited, catalogue):
    assert matching.author_overlap([cited], [catalogue]) == 1.0


def test_different_surnames_still_do_not_match():
    assert matching.author_overlap(["Jane Smith"], ["Jane Smyth"]) == 0.0
    assert matching.author_overlap(["Deniz Erdogan"], ["Deniz Erdoğmuş"]) == 0.0


def test_a_correct_author_list_cited_without_accents_verifies():
    ref = Reference(title="Circular-symmetric correlation layer",
                    authors=["Bahar Azari", "Deniz Erdogmus"])
    record = {"title": "Circular-symmetric correlation layer",
              "authors": ["Bahar Azari", "Deniz Erdoğmuş"]}
    verdict = validate_reference(ref, lambda _ref: record)
    assert verdict.status == "verified", verdict.reasons


# -- arXiv DOIs ----------------------------------------------------------------


@pytest.mark.parametrize("doi, arxiv_id", [
    ("10.48550/arXiv.2205.14135", "2205.14135"),
    ("10.48550/ARXIV.2205.14135", "2205.14135"),
    ("https://doi.org/10.48550/arXiv.2112.08633", "2112.08633"),
    ("10.48550/arXiv.hep-th/9901001", "hep-th/9901001"),
    ("  10.48550/arxiv.2203.02155 ", "2203.02155"),
])
def test_an_arxiv_doi_names_its_arxiv_id(doi, arxiv_id):
    assert matching.arxiv_id_from_doi(doi) == arxiv_id


@pytest.mark.parametrize("doi", [None, "", "10.1609/aaai.v37i7.25966", "10.48550/something-else",
                                 "10.48550/arXiv.", "10.1000/arXiv.2205.14135"])
def test_other_dois_name_no_arxiv_id(doi):
    assert matching.arxiv_id_from_doi(doi) is None


def test_a_reference_cited_by_arxiv_doi_is_looked_up_in_arxiv():
    asked = []

    def fetch(arxiv_id):
        asked.append(arxiv_id)
        return {"title": "FlashAttention", "authors": ["Tri Dao"], "year": 2022}

    record = retrieval.arxiv_lookup(
        Reference(title="FlashAttention", doi="10.48550/arXiv.2205.14135"), fetch=fetch)
    assert asked == ["2205.14135"]
    assert record["arxiv_id"] == "2205.14135"


def test_an_explicit_arxiv_id_is_used_before_one_read_from_the_doi():
    asked = []
    retrieval.arxiv_lookup(
        Reference(title="t", arxiv_id="2301.00001", doi="10.48550/arXiv.2205.14135"),
        fetch=lambda i: asked.append(i))
    assert asked == ["2301.00001"]


def test_a_reference_with_a_publisher_doi_is_not_sent_to_arxiv():
    asked = []
    assert retrieval.arxiv_lookup(Reference(title="t", doi="10.1609/aaai.v37i7.25966"),
                                  fetch=lambda i: asked.append(i)) is None
    assert asked == []


_PAPER = {"title": "FlashAttention: Fast and Memory-Efficient Exact Attention",
          "authors": ["Tri Dao", "Daniel Fu"]}


def _cited(doi):
    return Reference(title=_PAPER["title"], authors=list(_PAPER["authors"]), doi=doi)


def test_an_arxiv_doi_does_not_conflict_with_the_published_doi_of_the_same_arxiv_paper():
    record = {**_PAPER, "arxiv_id": "2205.14135", "doi": "10.5555/3600270.3601459"}
    verdict = validate_reference(_cited("10.48550/arXiv.2205.14135"), lambda _ref: record)
    assert verdict.status == "verified", verdict.reasons


def test_an_arxiv_doi_for_a_different_arxiv_paper_is_a_conflict():
    record = {**_PAPER, "arxiv_id": "2301.00001", "doi": "10.5555/3600270.3601459"}
    verdict = validate_reference(_cited("10.48550/arXiv.2205.14135"), lambda _ref: record)
    assert verdict.status == "suspect"
    assert "Cited DOI conflicts with the authoritative record" in verdict.reasons


def test_an_arxiv_doi_against_a_record_with_no_arxiv_id_is_still_a_conflict():
    """Nothing confirms the arXiv DOI here, so the old behaviour stands: a
    made-up arXiv DOI on a real paper must not start verifying."""
    record = {**_PAPER, "doi": "10.5555/3600270.3601459"}
    verdict = validate_reference(_cited("10.48550/arXiv.2205.14135"), lambda _ref: record)
    assert "Cited DOI conflicts with the authoritative record" in verdict.reasons


def test_two_different_publisher_dois_are_still_a_conflict():
    record = {**_PAPER, "arxiv_id": "2205.14135", "doi": "10.5555/3600270.3601459"}
    verdict = validate_reference(_cited("10.1000/not-this-paper"), lambda _ref: record)
    assert "Cited DOI conflicts with the authoritative record" in verdict.reasons
