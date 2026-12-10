"""Tests for the deterministic ethics-declaration detector."""
from __future__ import annotations

from research_companion.ethics import detect_declarations


def test_detects_funding_and_coi():
    t = ("This work was supported by grant number 123. "
         "The authors declare no conflict of interest.")
    r = detect_declarations(t)
    assert r["declarations"]["funding"] is True
    assert r["declarations"]["conflict_of_interest"] is True
    assert "funding" in r["present"] and "conflict_of_interest" in r["present"]


def test_detects_ethics_and_consent():
    t = ("The study was approved by the Institutional Review Board. "
         "Informed consent was obtained from all participants.")
    r = detect_declarations(t)
    assert r["declarations"]["ethics_approval"] is True
    assert r["declarations"]["informed_consent"] is True


def test_author_contributions():
    r = detect_declarations("Author Contributions: A and B contributed equally.")
    assert r["declarations"]["author_contributions"] is True


def test_missing_expected_lists_only_default_expected():
    # A paper with no declarations at all.
    r = detect_declarations("A purely technical paper body.")
    assert set(r["present"]) == set()
    # Expected-by-default: funding, conflict_of_interest, author_contributions.
    assert set(r["missing_expected"]) == {
        "funding", "conflict_of_interest", "author_contributions"}
    # ethics/consent are absent but NOT flagged as missing_expected.
    assert "ethics_approval" in r["absent"]
    assert "ethics_approval" not in r["missing_expected"]


def test_fully_declared_paper_has_no_missing():
    t = ("Funding: grant 1. The authors declare no competing interest. "
         "Author contributions: equal. Approved by the ethics committee. "
         "Informed consent obtained.")
    r = detect_declarations(t)
    assert r["missing_expected"] == []
    assert set(r["absent"]) == set()


def test_empty_input():
    r = detect_declarations("")
    assert r["present"] == []
    assert len(r["absent"]) == 5


# -- a paper anonymised for double-blind review --------------------------------------
#
# A draft headed "Anonymous submission" was told that funding and
# conflict-of-interest statements were "expected but missing". Adding them
# would have broken the anonymity the venue requires.

from research_companion.ethics import detect_declarations as _detect  # noqa: E402
from research_companion.ethics import is_anonymous_submission  # noqa: E402

_ANON = "# A Paper Title\n\n## Anonymous submission\n\n## Abstract\n\nWe study recurrence.\n"


def test_an_anonymised_paper_is_not_told_its_author_statements_are_missing():
    result = _detect(_ANON)
    assert result["anonymous"] is True
    assert result["missing_expected"] == []
    assert result["withheld_for_review"] == [
        "funding", "conflict_of_interest", "author_contributions"]
    assert set(result["withheld_for_review"]) <= set(result["absent"])


def test_a_signed_paper_is_still_told_what_is_missing():
    result = _detect("# A Paper Title\n\nJane Doe, University of X\n\nWe study recurrence.\n")
    assert result["anonymous"] is False and result["withheld_for_review"] == []
    assert result["missing_expected"] == [
        "funding", "conflict_of_interest", "author_contributions"]


def test_a_statement_that_is_present_is_reported_as_present_either_way():
    result = _detect(_ANON + "\nThe authors declare no competing interests.\n")
    assert "conflict_of_interest" in result["present"]
    assert "conflict_of_interest" not in result["withheld_for_review"]


def test_the_word_anonymous_deep_in_the_paper_is_not_an_anonymised_submission():
    text = "# Title\n\nJane Doe\n\n" + ("Body text. " * 400) + "Responses were anonymous submissions."
    assert is_anonymous_submission(text) is False


def test_other_ways_of_saying_it_are_recognised():
    for line in ("Anonymous Authors", "Under review as a conference paper at ICLR 2027",
                 "Anonymized for review", "Paper under double-blind review"):
        assert is_anonymous_submission(f"# Title\n{line}\n\nAbstract"), line
