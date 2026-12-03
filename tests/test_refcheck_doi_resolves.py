"""A cited DOI that does not exist is flagged.

The checker compared a cited DOI with the matched record's DOI. When the
record carries none, which is the usual case for conference papers found in
Semantic Scholar, there was nothing to compare and an invented DOI passed. On
the HALLMARK dev split 6 of 37 checked `fabricated_doi` entries were accepted
this way.

doi.org says whether a DOI is registered. It is asked only when the matched
record cannot confirm the cited DOI, and only its definite "no such DOI" is
used. When it cannot be reached nothing is claimed either way.
"""
from __future__ import annotations

import httpx
import pytest

from research_companion.refcheck import retrieval
from research_companion.refcheck.validate import Reference, validate_reference

_TITLE = "Selective Frequency Network for Image Restoration"
_AUTHORS = ["Yuning Cui", "Yi Tao", "Zhenshan Bing"]
_RECORD = {"title": _TITLE, "authors": list(_AUTHORS), "year": 2023, "doi": None}


def _ref(doi):
    return Reference(title=_TITLE, authors=list(_AUTHORS), year=2023, doi=doi)


def _lookup(record, exists, asked=None):
    def lookup(ref):
        return record

    def doi_exists(doi):
        if asked is not None:
            asked.append(doi)
        return exists

    lookup.doi_exists = doi_exists
    return lookup


# -- the verdict -------------------------------------------------------------------

def test_a_doi_that_is_not_registered_is_flagged():
    verdict = validate_reference(_ref("10.8888/ngtbpa.458568"), _lookup(_RECORD, False))
    assert verdict.status == "suspect"
    assert verdict.reasons == ["Cited DOI 10.8888/ngtbpa.458568 is not registered at doi.org"]


def test_a_registered_doi_is_accepted():
    asked = []
    verdict = validate_reference(_ref("10.1/real"), _lookup(_RECORD, True, asked))
    assert verdict.status == "verified" and asked == ["10.1/real"]


def test_when_doi_org_cannot_be_reached_nothing_is_claimed():
    verdict = validate_reference(_ref("10.1/unknown"), _lookup(_RECORD, None))
    assert verdict.status == "verified" and verdict.reasons == []


def test_doi_org_is_not_asked_when_the_record_confirms_the_doi():
    asked = []
    record = {**_RECORD, "doi": "10.1/Real"}
    assert validate_reference(_ref("10.1/real"), _lookup(record, False, asked)).status == "verified"
    assert asked == []


def test_doi_org_is_not_asked_when_the_record_already_conflicts():
    asked = []
    record = {**_RECORD, "doi": "10.1/other"}
    verdict = validate_reference(_ref("10.1/cited"), _lookup(record, False, asked))
    assert verdict.reasons == ["Cited DOI conflicts with the authoritative record"]
    assert asked == []


def test_doi_org_is_not_asked_for_a_reference_without_a_doi():
    asked = []
    validate_reference(_ref(None), _lookup(_RECORD, False, asked))
    assert asked == []


def test_an_arxiv_doi_confirmed_by_the_records_arxiv_id_is_not_asked_about():
    asked = []
    record = {**_RECORD, "arxiv_id": "1706.03762"}
    verdict = validate_reference(_ref("10.48550/arXiv.1706.03762"), _lookup(record, False, asked))
    assert verdict.status == "verified" and asked == []


def test_not_found_also_names_a_doi_that_is_not_registered():
    verdict = validate_reference(_ref("10.8888/ngtbpa.458568"), _lookup(None, False))
    assert verdict.status == "unverified"
    assert verdict.reasons == ["No matching record found in authoritative sources",
                               "Cited DOI 10.8888/ngtbpa.458568 is not registered at doi.org"]


def test_a_lookup_that_offers_no_doi_check_changes_nothing():
    verdict = validate_reference(_ref("10.8888/ngtbpa.458568"), lambda ref: dict(_RECORD))
    assert verdict.status == "verified"


# -- asking doi.org ------------------------------------------------------------------

def _answering(monkeypatch, responder):
    real_client = httpx.Client
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return responder(request)

    def client(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    return seen


def test_a_registered_doi_is_true(monkeypatch):
    seen = _answering(monkeypatch, lambda r: httpx.Response(
        200, json={"responseCode": 1, "handle": "10.1/real"}))
    assert retrieval.doi_exists("10.1/real") is True
    assert seen[0].url.host == "doi.org"
    assert seen[0].url.path == "/api/handles/10.1/real"


def test_an_unregistered_doi_is_false(monkeypatch):
    _answering(monkeypatch, lambda r: httpx.Response(
        404, json={"responseCode": 100, "handle": "10.8888/x"}))
    assert retrieval.doi_exists("10.8888/x") is False


@pytest.mark.parametrize("response", [
    httpx.Response(503),
    httpx.Response(404, text="<html>not found</html>"),   # a 404 that is not doi.org's answer
    httpx.Response(200, json={"responseCode": 2}),         # doi.org's own "error" code
    httpx.Response(200, text="<html>busy</html>"),
])
def test_anything_else_is_unknown(monkeypatch, response):
    _answering(monkeypatch, lambda r: response)
    assert retrieval.doi_exists("10.1/x") is None


def test_the_standard_lookup_offers_the_doi_check():
    assert retrieval.default_lookup(connectors=[]).doi_exists is retrieval.doi_exists
