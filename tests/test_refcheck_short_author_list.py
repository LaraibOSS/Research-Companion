"""A citation that lists far fewer authors than the record is flagged.

The author check asked what share of the CITED authors are in the record. A
citation naming two of a paper's seven authors scores 100%, so it verified.
On the HALLMARK dev split 1 of 32 `partial_author_list` entries was flagged.

The reason is given only when the citation lists fewer than four fifths of
the record's authors and does not say the list is cut short ("et al.",
"and others"). A smaller shortfall is not judged: catalogue author lists are
themselves off by one now and then (a duplicated name, an extra author on
another version).
"""
from __future__ import annotations

import pytest

from research_companion.refcheck.validate import Reference, validate_reference

_TITLE = "Federated Optimization in Heterogeneous Networks"
_RECORD_AUTHORS = ["Tian Li", "Anit Kumar Sahu", "Manzil Zaheer", "Maziar Sanjabi",
                   "Ameet Talwalkar", "Virginia Smith"]


def _verdict(cited: list[str], record_authors: list[str] = _RECORD_AUTHORS,
             raw: str | None = None):
    ref = Reference(title=_TITLE, authors=cited, year=2020,
                    raw=raw if raw is not None else f"{', '.join(cited)}. {_TITLE}. MLSys, 2020.")
    record = {"title": _TITLE, "authors": list(record_authors), "year": 2020}
    return validate_reference(ref, lambda r: dict(record))


def test_a_list_missing_most_authors_is_flagged():
    verdict = _verdict(["Tian Li", "Virginia Smith"])
    assert verdict.status == "suspect"
    assert verdict.reasons == ["Citation lists 2 authors; the matched record has 6"]


def test_one_author_of_two_is_flagged_in_the_singular():
    verdict = _verdict(["Tian Li"], ["Tian Li", "Virginia Smith"])
    assert verdict.reasons == ["Citation lists 1 author; the matched record has 2"]


def test_the_full_list_is_accepted():
    assert _verdict(list(_RECORD_AUTHORS)).status == "verified"


def test_a_small_shortfall_is_not_judged():
    # Five of six: catalogue lists are off by one often enough.
    assert _verdict(_RECORD_AUTHORS[:5]).status == "verified"


@pytest.mark.parametrize("raw", [
    f"Tian Li, Virginia Smith, et al. {_TITLE}. MLSys, 2020.",
    f"Tian Li, Virginia Smith et al. {_TITLE}. MLSys, 2020.",
    f"Tian Li, Virginia Smith, and others. {_TITLE}. MLSys, 2020.",
    f"Tian Li, Virginia Smith, ... {_TITLE}. MLSys, 2020.",
])
def test_a_list_that_says_it_is_cut_short_is_not_judged(raw):
    assert _verdict(["Tian Li", "Virginia Smith"], raw=raw).status == "verified"


def test_others_as_a_bibtex_author_is_not_judged():
    assert _verdict(["Tian Li", "Virginia Smith", "others"], raw="").status == "verified"


def test_a_citation_with_no_parsed_authors_is_not_judged():
    raw = f"Tian Li, Virginia Smith. {_TITLE}. MLSys, 2020."
    assert _verdict([], raw=raw).status == "verified"


def test_a_citation_with_more_authors_than_the_record_is_not_judged():
    assert _verdict(_RECORD_AUTHORS[:5], _RECORD_AUTHORS[:4]).status == "verified"


def test_cited_authors_who_are_not_the_records_keep_the_existing_reason():
    verdict = _verdict(["Ada Lovelace", "Alan Turing"])
    assert verdict.reasons == ["Fewer than 60% of cited authors match the record"]
