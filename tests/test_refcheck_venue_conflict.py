"""A paper cited at one conference when its record is at another is flagged.

The checker compared the title, the authors and the identifiers, never the
venue. A real paper cited as "ICML, 2023" when it was published at AAAI in
2023 verified. On the HALLMARK dev split that is the `wrong_venue` and
`preprint_as_published` types: 80 entries, 3 flagged before this change.

The comparison is narrow on purpose:

- Only conferences in a fixed table are compared. A venue name the table
  does not know is not judged, on either side.
- Only when the cited year is the record's year. The same work is honestly
  published twice in different years (a sister-conference track, a later
  extended version), and the record found may be the other publication.
- Not for a line that mentions a workshop: a workshop paper is often the
  early version of the conference paper the catalogue holds.

Measured by replay on HALLMARK dev: 51 hallucinated entries gained this
reason, and none of the 371 valid entries whose record names a known
conference.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from research_companion.refcheck import conferences, retrieval
from research_companion.refcheck.validate import Reference, validate_reference

# Catalogue answers as CrossRef, OpenAlex and Semantic Scholar returned them
# for the HALLMARK dev run, cut down to the keys the parsers read.
_REAL = json.loads((Path(__file__).parent / "fixtures" / "refcheck_venue_records.json")
                   .read_text(encoding="utf-8"))

_FEDNP = retrieval.parse_crossref_item(_REAL["crossref:FedNP"])
_FEDNP_AUTHORS = "Xueyang Wu, Hengguan Huang, Youlong Ding, Hao Wang, Ye Wang, Qian Xu"
_FEDNP_TITLE = "FedNP: Towards Non-IID Federated Learning via Federated Neural Propagation"


def _fednp(tail: str, year: int | None = 2023) -> Reference:
    return Reference(title=_FEDNP_TITLE, authors=_FEDNP_AUTHORS.split(", "), year=year,
                     raw=f"{_FEDNP_AUTHORS}. {_FEDNP_TITLE}. {tail}")


def _verdict(ref: Reference, record: dict = _FEDNP):
    return validate_reference(ref, lambda r: dict(record))


# -- what the catalogues say about the venue ---------------------------------------

def test_a_crossref_record_carries_its_proceedings_and_event_names():
    record = retrieval.parse_crossref_item(_REAL["crossref:On the Expressivity of Markov Reward"])
    assert record["venues"] == [
        "Proceedings of the Thirty-First International Joint Conference on Artificial Intelligence",
        "Thirty-First International Joint Conference on Artificial Intelligence {IJCAI-22}"]


def test_an_openalex_record_carries_its_source_name():
    record = retrieval.parse_openalex_item(_REAL["openalex"])
    assert record["venues"] == ["International Conference on Machine Learning"]


def test_a_semantic_scholar_record_carries_its_dblp_key():
    record = retrieval.parse_s2_item(_REAL["s2"])
    assert record["dblp_key"] == "conf/icml/AcarZS21"


@pytest.mark.parametrize("parser", [retrieval.parse_crossref_item,
                                    retrieval.parse_openalex_item])
def test_a_record_without_a_venue_has_an_empty_list(parser):
    assert parser({})["venues"] == []


def test_a_semantic_scholar_record_without_a_dblp_key_has_none():
    assert retrieval.parse_s2_item({})["dblp_key"] is None


# -- recognising a conference --------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("ICML, 2023.", {"ICML"}),
    ("In NIPS, 2016.", {"NeurIPS"}),
    ("Advances in Neural Information Processing Systems 35", {"NeurIPS"}),
    ("2023 IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR)", {"CVPR"}),
    ("Proceedings of the AAAI Conference on Artificial Intelligence", {"AAAI"}),
    ("NAACL, 2019.", {"NAACL"}),
    ("Proceedings of the 2019 Conference of the North American Chapter of the "
     "Association for Computational Linguistics", {"NAACL"}),
    ("Proceedings of the 58th Annual Meeting of the Association for Computational "
     "Linguistics", {"ACL"}),
    ("Symposium on Neural Scaling Laws, 2022.", set()),
    ("Journal of Machine Learning Research, 2021.", set()),
    # An abbreviation is matched in capitals and as a whole word only.
    ("the oracle will recall it", set()),
    ("MIRACLE, 2020.", set()),
    # A publisher or an archive is not the venue.
    ("Proc. Int. Joint Conf. on Artificial Intelligence. AAAI Press, 2019.", set()),
    ("ACL Anthology, 2020.", set()),
    ("IJCAI. AAAI Press, 2019.", {"IJCAI"}),
])
def test_conferences_named_in_a_text(text, expected):
    assert conferences.conferences_named(text) == expected


@pytest.mark.parametrize("record, expected", [
    ({"dblp_key": "conf/icml/AcarZS21"}, {"ICML"}),
    ({"dblp_key": "conf/nips/Someone22"}, {"NeurIPS"}),
    ({"dblp_key": "journals/corr/abs-1912-04136"}, set()),
    ({"venues": ["Proceedings of the AAAI Conference on Artificial Intelligence"]}, {"AAAI"}),
    ({"venues": ["Machine Learning"]}, set()),
    ({}, set()),
])
def test_the_conference_a_record_is_in(record, expected):
    assert conferences.record_conferences(record) == expected


# -- the verdict -----------------------------------------------------------------------

def test_a_different_conference_in_the_same_year_is_flagged():
    verdict = _verdict(_fednp("ICML, 2023."))
    assert verdict.status == "suspect"
    assert verdict.reasons == [
        "Cited venue ICML differs from the matched record, published at AAAI in the same year"]


def test_the_same_conference_is_accepted():
    assert _verdict(_fednp("AAAI, 2023.")).status == "verified"


def test_the_same_conference_under_its_full_name_is_accepted():
    tail = "In Proceedings of the AAAI Conference on Artificial Intelligence, 2023."
    assert _verdict(_fednp(tail)).status == "verified"


def test_a_different_year_is_not_judged():
    # A real case from the benchmark: a NeurIPS 2021 paper whose CrossRef
    # record is its extended abstract in the IJCAI 2022 sister-conference
    # track. Both publications exist.
    record = retrieval.parse_crossref_item(_REAL["crossref:On the Expressivity of Markov Reward"])
    title = "On the Expressivity of Markov Reward"
    authors = ["David Abel", "Will Dabney", "Anna Harutyunyan", "Mark K. Ho",
               "Michael L. Littman", "Doina Precup", "Satinder Singh"]
    ref = Reference(title=title, authors=authors, year=2021,
                    raw=f"{', '.join(authors)}. {title}. NeurIPS, 2021.")
    assert _verdict(ref, record).status == "verified"


def test_a_citation_without_a_year_is_not_judged():
    assert _verdict(_fednp("ICML.", year=None)).status == "verified"


def test_a_venue_the_table_does_not_know_is_not_judged():
    assert _verdict(_fednp("Symposium on Neural Scaling Laws, 2023.")).status == "verified"


def test_a_record_without_a_known_conference_is_not_judged():
    record = {**_FEDNP, "venues": ["Machine Learning"]}
    assert _verdict(_fednp("ICML, 2023."), record).status == "verified"


def test_a_preprint_record_is_not_judged():
    record = {**_FEDNP, "venues": [], "dblp_key": "journals/corr/abs-2301-00001"}
    assert _verdict(_fednp("ICML, 2023."), record).status == "verified"


def test_a_workshop_citation_is_not_judged():
    assert _verdict(_fednp("ICML Workshop on Federated Learning, 2023.")).status == "verified"


def test_a_conference_named_only_in_the_title_is_not_the_cited_venue():
    title = "What We Learned Reviewing for ICML"
    record = {**_FEDNP, "title": title}
    ref = Reference(title=title, authors=_FEDNP_AUTHORS.split(", "), year=2023,
                    raw=f"{_FEDNP_AUTHORS}. {title}. AAAI, 2023.")
    assert _verdict(ref, record).status == "verified"


def test_a_reference_with_no_cited_line_is_not_judged():
    ref = Reference(title=_FEDNP_TITLE, authors=_FEDNP_AUTHORS.split(", "), year=2023)
    assert _verdict(ref).status == "verified"


def test_a_record_that_is_not_the_cited_paper_gets_no_venue_reason():
    # The title does not match, so this is probably another paper, and its
    # venue says nothing about the citation.
    record = {**_FEDNP, "title": "A Completely Different Paper About Something Else"}
    verdict = _verdict(_fednp("ICML, 2023."), record)
    assert verdict.reasons == ["Title does not match the authoritative record"]


def test_a_record_in_two_known_conferences_agrees_with_either():
    record = {**_FEDNP, "venues": ["Findings of the Association for Computational "
                                   "Linguistics: EMNLP 2023", "ACL"]}
    assert _verdict(_fednp("EMNLP, 2023."), record).status == "verified"
