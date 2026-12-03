"""Semantic Scholar as the fourth catalogue of the reference checker.

CrossRef does not hold most NeurIPS, ICML and ICLR papers, and OpenAlex's
allowance without a key is about a hundred searches a day. On the HALLMARK
dev split, after the earlier fixes, 83 valid references were still falsely
accused. Asked for each of them by title on 2026-12-03, Semantic Scholar
returned a record that agrees with the citation for 77, a record that
disagrees for 2, nothing for 2, and could not be reached for 2.

It is asked last, and only when no earlier catalogue returned a record that
agrees with the citation.
"""
from __future__ import annotations

import httpx
import pytest

from research_companion.refcheck import retrieval
from research_companion.refcheck.validate import Reference, validate_reference

_TITLE = "Imbalanced Label Distribution Learning"
_AUTHORS = ["Xingyu Zhao", "Yuexuan An", "Ning Xu"]
_REF = Reference(title=_TITLE, authors=list(_AUTHORS), year=2023,
                 raw=f"{', '.join(_AUTHORS)}. {_TITLE}. AAAI, 2023.")
_ITEM = {"paperId": "abc", "title": _TITLE, "year": 2023,
         "authors": [{"authorId": "1", "name": a} for a in _AUTHORS],
         "externalIds": {"DOI": "10.1609/AAAI.V37I9.26341", "ArXiv": "2301.00001"}}


def _answering(monkeypatch, responder):
    real_client = httpx.Client
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return responder(request)

    def client(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    return seen


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    import time

    monkeypatch.setattr(time, "sleep", lambda s: None)


def _recorded(call):
    sink: list[str] = []
    token = retrieval._transport_failures.set(sink)
    try:
        return call(), sink
    finally:
        retrieval._transport_failures.reset(token)


# -- the record -----------------------------------------------------------------

def test_an_item_becomes_a_record():
    assert retrieval.parse_s2_item(_ITEM) == {
        "title": _TITLE, "authors": list(_AUTHORS), "year": 2023,
        "doi": "10.1609/aaai.v37i9.26341", "arxiv_id": "2301.00001", "dblp_key": None,
        "source": "semanticscholar", "notices": [], "retraction_checked": False}


def test_an_item_with_missing_parts_does_not_raise():
    assert retrieval.parse_s2_item({"title": None, "authors": None, "externalIds": None}) == {
        "title": "", "authors": [], "year": None, "doi": None, "arxiv_id": None, "dblp_key": None,
        "source": "semanticscholar", "notices": [], "retraction_checked": False}


# -- the request -----------------------------------------------------------------

def test_the_title_is_sent_to_the_title_match_endpoint(monkeypatch):
    monkeypatch.delenv("S2_API_KEY", raising=False)
    seen = _answering(monkeypatch, lambda r: httpx.Response(200, json={"data": [_ITEM]}))
    assert retrieval._s2_match(_TITLE) == [_ITEM]
    (request,) = seen
    assert request.url.host == "api.semanticscholar.org"
    assert request.url.path == "/graph/v1/paper/search/match"
    assert request.url.params["query"] == _TITLE
    assert "x-api-key" not in request.headers


def test_the_users_key_is_sent_when_set(monkeypatch):
    monkeypatch.setenv("S2_API_KEY", "k-123")
    seen = _answering(monkeypatch, lambda r: httpx.Response(200, json={"data": []}))
    retrieval._s2_match(_TITLE)
    assert seen[0].headers["x-api-key"] == "k-123"
    assert "k-123" not in str(seen[0].url)


def test_no_title_match_is_an_answer_not_a_failure(monkeypatch):
    # Semantic Scholar answers 404 when no title matches.
    _answering(monkeypatch, lambda r: httpx.Response(404, json={"error": "Title match not found"}))
    items, sink = _recorded(lambda: retrieval._s2_match(_TITLE))
    assert items == [] and sink == []


def test_a_refusal_is_retried_and_then_recorded_as_a_failure(monkeypatch):
    seen = _answering(monkeypatch, lambda r: httpx.Response(429, json={"code": "429"}))
    items, sink = _recorded(lambda: retrieval._s2_match(_TITLE))
    assert items == []
    assert len(seen) == retrieval.S2_ATTEMPTS
    assert len(sink) == 1 and sink[0].startswith("semanticscholar: ")


def test_a_refusal_followed_by_an_answer_is_an_answer(monkeypatch):
    answers = iter([httpx.Response(429), httpx.Response(200, json={"data": [_ITEM]})])
    _answering(monkeypatch, lambda r: next(answers))
    items, sink = _recorded(lambda: retrieval._s2_match(_TITLE))
    assert items == [_ITEM] and sink == []


def test_an_answer_that_is_not_json_is_a_failure(monkeypatch):
    _answering(monkeypatch, lambda r: httpx.Response(200, text="<html>busy</html>"))
    items, sink = _recorded(lambda: retrieval._s2_match(_TITLE))
    assert items == [] and len(sink) == 1


# -- the lookup --------------------------------------------------------------------

def test_the_lookup_searches_by_the_cited_title_and_returns_the_record():
    asked = []
    record = retrieval.semanticscholar_lookup(_REF, search=lambda q: asked.append(q) or [_ITEM])
    assert asked == [_TITLE]
    assert record["title"] == _TITLE and record["source"] == "semanticscholar"


def test_a_match_with_another_title_is_not_returned():
    other = {**_ITEM, "title": "A Completely Different Paper About Something Else"}
    assert retrieval.semanticscholar_lookup(_REF, search=lambda q: [other]) is None


def test_it_is_asked_last_and_only_when_nothing_earlier_agrees(monkeypatch):
    order = []
    other = {"title": "Decoupled Imbalanced Label Distribution Learning",
             "authors": ["Someone Else"], "year": 2024}

    def step(name, value):
        def lookup(ref):
            order.append(name)
            return value
        return lookup

    monkeypatch.setattr(retrieval, "arxiv_lookup", step("arxiv", None))
    monkeypatch.setattr(retrieval, "crossref_lookup", step("crossref", other))
    monkeypatch.setattr(retrieval, "openalex_lookup", step("openalex", None))
    monkeypatch.setattr(retrieval, "semanticscholar_lookup",
                        step("semanticscholar", retrieval.parse_s2_item(_ITEM)))
    lookup = retrieval.default_lookup(connectors=[])
    verdict = validate_reference(_REF, lookup)
    assert order == ["arxiv", "crossref", "openalex", "semanticscholar"]
    assert verdict.status == "verified"
    assert verdict.matched["source"] == "semanticscholar"


def test_it_is_not_asked_when_crossref_already_agrees(monkeypatch):
    order = []
    right = {"title": _TITLE, "authors": list(_AUTHORS), "year": 2023}
    monkeypatch.setattr(retrieval, "arxiv_lookup", lambda ref: None)
    monkeypatch.setattr(retrieval, "crossref_lookup", lambda ref: right)
    monkeypatch.setattr(retrieval, "openalex_lookup", lambda ref: order.append("openalex"))
    monkeypatch.setattr(retrieval, "semanticscholar_lookup",
                        lambda ref: order.append("semanticscholar"))
    assert retrieval.default_lookup(connectors=[])(_REF) == right
    assert order == []


def test_when_it_cannot_be_reached_and_nothing_else_matched_the_verdict_is_could_not_verify(
        monkeypatch):
    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.semanticscholar.org":
            return httpx.Response(429)
        if request.url.host == "api.openalex.org":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(200, json={"message": {"items": []}})

    _answering(monkeypatch, responder)
    verdict = validate_reference(_REF, retrieval.default_lookup(connectors=[]))
    assert verdict.status == "unverified"
    assert verdict.reasons[0].startswith(
        "Could not verify — no bibliographic source could be reached.")


# -- the setting ----------------------------------------------------------------

def test_the_settings_page_has_a_field_for_the_semantic_scholar_key():
    from pathlib import Path

    import research_companion

    js = (Path(research_companion.__file__).parent / "lab" / "static" / "js" / "views"
          / "settings.js").read_text(encoding="utf-8")
    assert 'type="password" class="settings-input" id="s-s2-key"' in js
    assert "s2_api_key: s2Key" in js
    assert "semanticscholar.org/product/api" in js
    assert "The key is sent only to Semantic Scholar." in js


def test_saving_the_semantic_scholar_key_makes_it_live_and_masks_it(tmp_path, monkeypatch):
    from research_companion import settings
    from research_companion.discover import _s2_headers

    monkeypatch.delenv("S2_API_KEY", raising=False)
    result = settings.update_settings({"keys": {"s2_api_key": "s2-secret-key-123"}},
                                      env_path=tmp_path / ".env")
    assert _s2_headers()["x-api-key"] == "s2-secret-key-123"
    assert result["keys"]["s2_api_key"]["set"] is True
    assert "s2-secret-key-123" not in str(result)
    monkeypatch.delenv("S2_API_KEY", raising=False)
