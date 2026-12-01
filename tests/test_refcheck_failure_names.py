"""A catalogue call that fails is recorded under the catalogue that failed.

A failed OpenAlex call used to be recorded as "crossref" and a failed arXiv
call as "openalex", so anything reading the record blamed the wrong service.
"""
from __future__ import annotations

import httpx

from research_companion.refcheck import retrieval


def _answering(monkeypatch, responder):
    real_client = httpx.Client

    def client(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(responder), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)


def _failures_from(monkeypatch, call) -> list[str]:
    _answering(monkeypatch, lambda request: httpx.Response(500))
    sink: list[str] = []
    token = retrieval._transport_failures.set(sink)
    try:
        call()
    finally:
        retrieval._transport_failures.reset(token)
    return sink


def test_a_failed_openalex_call_is_recorded_as_openalex(monkeypatch):
    (failure,) = _failures_from(monkeypatch, lambda: retrieval._openalex_search("t"))
    assert failure.startswith("openalex: ")


def test_a_failed_arxiv_call_is_recorded_as_arxiv(monkeypatch):
    (failure,) = _failures_from(monkeypatch, lambda: retrieval._arxiv_fetch("2101.00001"))
    assert failure.startswith("arxiv: ")


def test_a_failed_crossref_call_is_recorded_as_crossref(monkeypatch):
    (failure,) = _failures_from(monkeypatch, lambda: retrieval._crossref_search("t"))
    assert failure.startswith("crossref: ")
