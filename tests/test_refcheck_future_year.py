"""A reference dated later than next year cannot have been published.

The checker used not to look at the cited year at all, so a real paper cited
with the year 2033 verified. The year is checked against the calendar, not
against the catalogue record: a preprint and its published version
legitimately differ by a year or two, so a mismatch with the record proves
nothing, while a year that has not happened yet needs no record to be wrong.
"""
from __future__ import annotations

import datetime

import pytest

from research_companion.refcheck import validate
from research_companion.refcheck.parse import parse_reference_string as parse_reference
from research_companion.refcheck.validate import Reference, validate_reference

_RECORD = {"title": "Memory Efficient Online Meta Learning",
           "authors": ["Ada Alpha", "Ben Beta"], "year": 2019}


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(validate, "_today", lambda: datetime.date(2026, 12, 2))


def _ref(year, raw=""):
    return Reference(title=_RECORD["title"], authors=list(_RECORD["authors"]),
                     year=year, raw=raw)


def _found(ref):
    return validate_reference(ref, lambda r: dict(_RECORD))


def test_a_year_well_in_the_future_is_flagged_on_a_matched_record():
    verdict = _found(_ref(2033))
    assert verdict.status == "suspect"
    assert verdict.reasons == ["Cited year 2033 is in the future"]
    assert verdict.matched == _RECORD


def test_this_year_and_next_year_are_accepted():
    # Next year is allowed: proceedings and journal issues are routinely
    # dated ahead of the calendar.
    assert _found(_ref(2026)).status == "verified"
    assert _found(_ref(2027)).status == "verified"
    assert _found(_ref(2028)).status == "suspect"


def test_a_year_that_differs_from_the_record_is_not_flagged():
    assert _found(_ref(2021)).status == "verified"


def test_no_year_is_not_flagged():
    assert _found(_ref(None)).status == "verified"


def test_a_future_number_beside_a_plausible_year_is_not_flagged():
    # The first year-shaped number in a bibliography line can be a page
    # range. When the line also holds a year that could be the real one,
    # nothing is established.
    raw = "A. Alpha and B. Beta. Memory Efficient Online Meta Learning. JMLR 34:2031-2045, 2020."
    ref = parse_reference(raw)
    assert ref.year == 2031
    assert "in the future" not in " ".join(_found(ref).reasons)


def test_a_parsed_line_whose_only_year_is_in_the_future_is_flagged():
    ref = parse_reference("A. Alpha and B. Beta. Memory Efficient Online Meta Learning. ICML, 2033.")
    assert "Cited year 2033 is in the future" in _found(ref).reasons


def test_not_found_stays_unverified_and_also_names_the_year():
    # "suspect" means a record was found and a detail disagrees with it. With
    # no record that would be untrue, so the status stays "unverified".
    verdict = validate_reference(_ref(2033), lambda r: None)
    assert verdict.status == "unverified"
    assert verdict.reasons == ["No matching record found in authoritative sources",
                               "Cited year 2033 is in the future"]


def test_an_unreachable_catalogue_is_still_reported_as_not_checked():
    from research_companion.eval import refcheck_bench as rb
    from research_companion.refcheck import retrieval

    def lookup(ref):
        retrieval._record_transport_failure("crossref", RuntimeError("down"))
        return None

    ref = _ref(2033)
    verdict = validate_reference(ref, lookup)
    assert verdict.status == "unverified"
    assert verdict.reasons[0].startswith("Could not verify — no bibliographic source could be reached.")
    assert verdict.reasons[1] == "Cited year 2033 is in the future"
    assert rb._was_checked(ref, verdict) is False
