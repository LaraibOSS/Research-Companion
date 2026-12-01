"""Ways the reference checker accused a correct reference, found on the
HALLMARK dev run (eval/README.md, section 3).

A surname written without its accents ("Erdogmus") did not match the
catalogue's spelling ("Erdoğmuş"), so a correct author list fell under the
overlap threshold.
"""
from __future__ import annotations

import pytest

from research_companion.refcheck import matching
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
