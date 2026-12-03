"""A connector that could not be reached has not answered "nothing found".

The three domain connectors swallowed every network failure and returned an
empty result, without telling the lookup that anything had gone wrong. A
reference only that connector holds then came back "No matching record found
in authoritative sources": a statement about a catalogue that was never
consulted.

Found on 2026-12-03: DBLP answered every request with status 202 and an HTML
page ("Making sure you're not a bot!"). The connector read that as an empty
result for 83 references in a row.
"""
from __future__ import annotations

import httpx
import pytest

from research_companion.connectors import dblp, europepmc, pubmed
from research_companion.refcheck import retrieval
from research_companion.refcheck.validate import Reference, validate_reference

_REF = Reference(title="A Paper Only A Connector Would Have", authors=["Ada Lovelace"])


def _answering(monkeypatch, responder):
    real_client = httpx.Client

    def client(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(responder), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)


def _recorded(call):
    sink: list[str] = []
    token = retrieval._transport_failures.set(sink)
    try:
        value = call()
    finally:
        retrieval._transport_failures.reset(token)
    return value, sink


_BOT_PAGE = httpx.Response(202, text="<!doctype html><title>Making sure you're not a bot!</title>")


def test_dblp_answering_with_a_bot_check_page_is_a_failure(monkeypatch):
    _answering(monkeypatch, lambda request: _BOT_PAGE)
    hits, sink = _recorded(lambda: dblp._http_search("a title"))
    assert hits == []
    assert len(sink) == 1 and sink[0].startswith("dblp: ")


def test_dblp_answering_with_no_hits_is_not_a_failure(monkeypatch):
    _answering(monkeypatch, lambda request: httpx.Response(
        200, json={"result": {"hits": {"@total": "0"}}}))
    hits, sink = _recorded(lambda: dblp._http_search("a title"))
    assert hits == [] and sink == []


@pytest.mark.parametrize("name, call", [
    ("dblp", lambda: dblp._http_search("a title")),
    ("europepmc", lambda: europepmc._http_search("a title")),
    ("pubmed", lambda: pubmed._http_esearch("a title")),
    ("pubmed", lambda: pubmed._http_esummary(["123"])),
])
def test_a_server_error_is_recorded_under_the_connectors_name(monkeypatch, name, call):
    _answering(monkeypatch, lambda request: httpx.Response(503))
    value, sink = _recorded(call)
    assert not value
    assert len(sink) == 1 and sink[0].startswith(f"{name}: ")


@pytest.mark.parametrize("call", [
    lambda: europepmc._http_search("a title"),
    lambda: pubmed._http_esearch("a title"),
    lambda: pubmed._http_esummary(["123"]),
])
def test_an_answer_that_is_not_json_is_a_failure_not_a_crash(monkeypatch, call):
    _answering(monkeypatch, lambda request: httpx.Response(200, text="<html>busy</html>"))
    value, sink = _recorded(call)
    assert not value and len(sink) == 1


def test_outside_a_lookup_a_failure_is_still_swallowed(monkeypatch):
    _answering(monkeypatch, lambda request: httpx.Response(503))
    assert dblp._http_search("a title") == []


def test_a_reference_is_could_not_verify_when_the_connector_was_down(monkeypatch):
    # The general catalogues answer "nothing"; DBLP, which might hold the
    # paper, serves its bot check. That is not "not found".
    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.host == "dblp.org":
            return _BOT_PAGE
        if request.url.host == "api.openalex.org":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(200, json={"message": {"items": []}})

    _answering(monkeypatch, responder)
    monkeypatch.setattr(dblp, "DBLP_MIN_INTERVAL_S", 0.0)
    verdict = validate_reference(_REF, retrieval.default_lookup(connectors=["dblp"]))
    assert verdict.status == "unverified"
    assert verdict.reasons[0].startswith(
        "Could not verify — no bibliographic source could be reached.")
