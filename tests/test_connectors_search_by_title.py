"""A connector searches for a reference by its title, not by the whole line.

A reference read from a PDF's bibliography has the whole line as its title
("Authors. Title. Venue, Year."). The three connectors searched with it and
compared it with the record's title, so a connector that held the paper did
not find it or rejected it.
"""
from __future__ import annotations

from research_companion.connectors.base import RateLimiter
from research_companion.connectors.dblp import DBLPConnector
from research_companion.connectors.europepmc import EuropePMCConnector
from research_companion.connectors.pubmed import PubMedConnector
from research_companion.refcheck.parse import parse_reference_string

_TITLE = "Deep residual learning for image recognition"
_LINE = f"K. He, X. Zhang, S. Ren, and J. Sun. {_TITLE}. In CVPR, 2016."
_NO_WAIT = RateLimiter(0.0, sleep=lambda s: None)


def test_dblp_searches_with_the_title_and_accepts_the_record():
    asked = []

    def search(query, **kw):
        asked.append(query)
        return [{"info": {"title": _TITLE + ".", "year": "2016",
                          "authors": {"author": [{"text": "Kaiming He"}]}}}]

    record = DBLPConnector(search=search, limiter=_NO_WAIT).resolve(parse_reference_string(_LINE))
    assert asked == [_TITLE]
    assert record is not None and record["title"].startswith(_TITLE)


def test_europe_pmc_searches_with_the_title_and_accepts_the_record():
    asked = []

    def search(query, **kw):
        asked.append(query)
        return [{"title": _TITLE + ".", "pubYear": "2016", "authorString": "He K."}]

    record = EuropePMCConnector(search=search).resolve(parse_reference_string(_LINE))
    assert asked == [_TITLE]
    assert record is not None and record["title"].startswith(_TITLE)


def test_pubmed_searches_with_the_title_and_accepts_the_record():
    asked = []

    def esearch(query, **kw):
        asked.append(query)
        return ["123"]

    def esummary(pmids):
        return {"123": {"uid": "123", "title": _TITLE + ".", "pubdate": "2016",
                        "authors": [{"name": "He K"}]}}

    record = PubMedConnector(esearch=esearch, esummary=esummary,
                             limiter=_NO_WAIT).resolve(parse_reference_string(_LINE))
    assert asked == [_TITLE]
    assert record is not None and record["title"].startswith(_TITLE)
