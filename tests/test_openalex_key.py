"""The optional OpenAlex API key.

OpenAlex answers a small number of searches a day for requests that carry no
key, and about ten times as many with a free one. When the allowance runs out
it refuses with 429, and a reference only OpenAlex would have matched comes
back "could not verify". These tests pin that the key is a registered secret,
that it is sent to OpenAlex and to no other host, and that a refusal for an
exhausted allowance is named as such instead of looking like an outage.
"""
from __future__ import annotations

import httpx
import pytest

from research_companion import openalex
from research_companion.refcheck import retrieval
from research_companion.refcheck.parse import Reference
from research_companion.refcheck.validate import validate_reference


@pytest.fixture
def requests_seen(monkeypatch):
    """Route every httpx.Client in the process to a recorder that answers
    with an empty JSON object, and return the list of requests made."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    real_client = httpx.Client

    def client(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    return seen


def _answering(monkeypatch, responder):
    real_client = httpx.Client

    def client(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(responder), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)


def test_the_openalex_key_is_a_registered_secret():
    from research_companion.settings import SECRET_KEYS

    assert SECRET_KEYS.get("openalex_api_key") == "OPENALEX_API_KEY"


def test_no_key_means_no_authorization_header(monkeypatch):
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    assert openalex.auth_headers() == {}
    assert openalex.has_key() is False


def test_a_blank_key_is_treated_as_no_key(monkeypatch):
    monkeypatch.setenv("OPENALEX_API_KEY", "   ")
    assert openalex.auth_headers() == {}
    assert openalex.has_key() is False


def test_a_key_is_sent_as_a_bearer_token_with_whitespace_removed(monkeypatch):
    monkeypatch.setenv("OPENALEX_API_KEY", "  k-123  ")
    assert openalex.auth_headers() == {"Authorization": "Bearer k-123"}
    assert openalex.has_key() is True


def test_the_reference_checker_sends_the_key_to_openalex(monkeypatch, requests_seen):
    monkeypatch.setenv("OPENALEX_API_KEY", "k-123")
    retrieval._openalex_search("a title")
    (request,) = requests_seen
    assert request.url.host == "api.openalex.org"
    assert request.headers["Authorization"] == "Bearer k-123"
    assert "k-123" not in str(request.url)


def test_the_reference_checker_sends_no_key_when_none_is_set(monkeypatch, requests_seen):
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    retrieval._openalex_search("a title")
    (request,) = requests_seen
    assert "Authorization" not in request.headers


def test_the_key_is_not_sent_to_crossref(monkeypatch, requests_seen):
    monkeypatch.setenv("OPENALEX_API_KEY", "k-123")
    retrieval._crossref_search("a title")
    (request,) = requests_seen
    assert request.url.host == "api.crossref.org"
    assert "Authorization" not in request.headers


def test_the_open_access_finder_sends_the_key_to_openalex_only(monkeypatch, requests_seen):
    from research_companion.acquire import sources

    monkeypatch.setenv("OPENALEX_API_KEY", "k-123")
    sources._fetch_openalex({"doi": "10.1/x"}, "")
    sources._fetch_openalex({}, "a title")
    sources._fetch_s2({"doi": "10.1/x"}, "")
    sources._fetch_unpaywall("10.1/x", "me@example.org")
    by_host = {r.url.host: r for r in requests_seen}
    openalex_requests = [r for r in requests_seen if r.url.host == "api.openalex.org"]
    assert len(openalex_requests) == 2
    assert all(r.headers["Authorization"] == "Bearer k-123" for r in openalex_requests)
    others = [r for r in requests_seen if r.url.host != "api.openalex.org"]
    assert len(others) == 2, sorted(by_host)
    assert all("Authorization" not in r.headers for r in others)


def test_paper_search_sends_the_key_to_openalex(monkeypatch, requests_seen):
    from research_companion import discover

    monkeypatch.setenv("OPENALEX_API_KEY", "k-123")
    discover.search_topic_openalex("a topic", limit=3)
    (request,) = requests_seen
    assert request.url.host == "api.openalex.org"
    assert request.headers["Authorization"] == "Bearer k-123"


# -- an exhausted allowance is named, not reported as an outage ---------------

_REF = Reference(raw="", title="A Paper Only OpenAlex Would Have", authors=["Ada Lovelace"])


def _crossref_empty_openalex(status: int):
    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.openalex.org":
            return httpx.Response(status, json={"error": "Rate limit exceeded"})
        return httpx.Response(200, json={"message": {"items": []}})
    return responder


def _verdict(monkeypatch, status: int):
    _answering(monkeypatch, _crossref_empty_openalex(status))
    return validate_reference(_REF, retrieval.default_lookup(connectors=[]))


def test_a_refusal_for_a_spent_allowance_says_so_and_points_at_the_key(monkeypatch):
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    verdict = _verdict(monkeypatch, 429)
    assert verdict.status == "unverified"
    (reason,) = verdict.reasons
    # Still the could-not-check wording: never "not found".
    assert reason.startswith("Could not verify — no bibliographic source could be reached.")
    assert "not evidence the reference is missing" in reason
    assert ("OpenAlex refused the request because today's allowance for requests "
            "without an API key is used up. Add a free OpenAlex key in Settings "
            "to raise it.") in reason


def test_with_a_key_the_refusal_says_when_the_allowance_resets(monkeypatch):
    monkeypatch.setenv("OPENALEX_API_KEY", "k-123")
    (reason,) = _verdict(monkeypatch, 429).reasons
    assert "OpenAlex refused the request because today's allowance for this API key is used up." in reason
    assert "It resets at midnight UTC." in reason
    assert "Add a free OpenAlex key" not in reason
    assert "k-123" not in reason


def test_an_ordinary_outage_keeps_the_original_wording(monkeypatch):
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    (reason,) = _verdict(monkeypatch, 503).reasons
    assert reason == ("Could not verify — no bibliographic source could be reached. "
                      "This is not evidence the reference is missing; try again shortly.")


def test_an_openalex_match_is_unaffected_by_the_key_wording(monkeypatch):
    """A 429 from OpenAlex matters only when nothing matched."""
    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.openalex.org":
            return httpx.Response(429)
        return httpx.Response(200, json={"message": {"items": [{
            "title": [_REF.title], "author": [{"given": "Ada", "family": "Lovelace"}]}]}})
    _answering(monkeypatch, responder)
    verdict = validate_reference(_REF, retrieval.default_lookup(connectors=[]))
    assert verdict.status == "verified"


# -- the setting ---------------------------------------------------------------

def test_saving_the_key_makes_it_live_and_reading_settings_masks_it(tmp_path, monkeypatch):
    from research_companion import settings

    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    result = settings.update_settings({"keys": {"openalex_api_key": "oa-secret-key-123"}},
                                      env_path=env_file)
    assert openalex.auth_headers() == {"Authorization": "Bearer oa-secret-key-123"}
    shown = result["keys"]["openalex_api_key"]
    assert shown["set"] is True
    assert "oa-secret-key-123" not in str(result)
    assert "OPENALEX_API_KEY" in env_file.read_text(encoding="utf-8")
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)


def test_the_settings_page_has_a_field_for_the_key_and_says_what_it_is_for():
    from pathlib import Path

    import research_companion

    js = (Path(research_companion.__file__).parent / "lab" / "static" / "js" / "views"
          / "settings.js").read_text(encoding="utf-8")
    assert 'id="s-openalex-key"' in js
    assert 'type="password" class="settings-input" id="s-openalex-key"' in js
    assert "openalex_api_key: openalexKey" in js
    assert "could not verify" in js
    assert "openalex.org/settings/api-key" in js
