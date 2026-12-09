"""tests/test_discover_rank.py — transparent ranking for discovery results.

Pure and offline: no network, no LLM.
"""
from __future__ import annotations

from research_companion.discover_rank import (
    DEFAULT_RANK,
    RANK_MODES,
    is_top_venue,
    rank_results,
    top_venue_name,
)


def _row(title, cites, year, venue=""):
    return {"title": title, "citation_count": cites, "year": year, "venue": venue}


def test_recognizes_venues_in_the_forms_sources_actually_report():
    assert top_venue_name("NeurIPS") == "NeurIPS"
    assert top_venue_name("Proc. of ACL 2024") == "ACL"
    assert top_venue_name("Conference on Empirical Methods (EMNLP)") == "EMNLP"
    assert is_top_venue("ICML")


def test_does_not_match_substrings_of_unrelated_words():
    # "acl" inside "Practical" must not make this a top venue
    assert top_venue_name("Practical Computing Weekly") is None
    assert top_venue_name("") is None
    assert top_venue_name(None) is None
    assert not is_top_venue("Some Random Workshop")


def test_citations_mode_orders_by_citation_count():
    rows = [_row("a", 10, 2020), _row("b", 5000, 2015), _row("c", 300, 2022)]
    assert [r["title"] for r in rank_results(rows, "citations")] == ["b", "c", "a"]


def test_venue_mode_puts_recognized_venues_first():
    rows = [_row("big-unknown", 5000, 2015, "Unknown Workshop"),
            _row("small-top", 12, 2025, "NeurIPS")]
    assert [r["title"] for r in rank_results(rows, "venue")] == ["small-top", "big-unknown"]


def test_balanced_surfaces_a_top_venue_without_burying_a_dominant_paper():
    rows = [_row("big-unknown", 5000, 2015, "Unknown Workshop"),
            _row("small-top", 12, 2025, "NeurIPS"),
            _row("mid", 300, 2022, "")]
    order = [r["title"] for r in rank_results(rows, "balanced")]
    # the dominant paper still wins, but the top-venue paper clears the mid-tier
    assert order[0] == "big-unknown"
    assert order.index("small-top") < order.index("mid")


def test_annotates_every_row_for_the_ui_badge():
    rows = [_row("a", 1, 2024, "ICLR"), _row("b", 1, 2024, "Nowhere")]
    out = rank_results(rows, "venue")
    by_title = {r["title"]: r for r in out}
    assert by_title["a"]["is_top_venue"] is True
    assert by_title["a"]["top_venue"] == "ICLR"
    assert by_title["b"]["is_top_venue"] is False
    assert by_title["b"]["top_venue"] is None


def test_ordering_is_deterministic_and_total():
    rows = [_row("b", 10, 2020), _row("a", 10, 2020), _row("c", 10, 2020)]
    first = [r["title"] for r in rank_results([dict(r) for r in rows], "balanced")]
    second = [r["title"] for r in rank_results([dict(r) for r in rows], "balanced")]
    assert first == second == ["a", "b", "c"]   # ties fall back to title


def test_unknown_mode_falls_back_and_never_raises():
    rows = [_row("a", 1, 2024)]
    assert rank_results(rows, "nonsense") == rank_results(rows, DEFAULT_RANK)
    assert rank_results(None, "citations") == []
    assert rank_results([{"title": "x"}, "junk", None], "venue")  # non-dicts dropped
    assert DEFAULT_RANK in RANK_MODES


# ---------------------------------------------------------------------------
# Rate-limit resilience (the 429 that killed a whole search)
# ---------------------------------------------------------------------------

def test_polite_params_uses_contact_email_when_set(monkeypatch):
    from research_companion import discover

    monkeypatch.setattr("research_companion.settings.get_settings",
                        lambda: {"contact_email": "me@example.org"})
    assert discover._polite_params() == {"mailto": "me@example.org"}

    # never invent an address
    monkeypatch.setattr("research_companion.settings.get_settings",
                        lambda: {"contact_email": "   "})
    assert discover._polite_params() == {}


def test_get_with_backoff_retries_429_then_succeeds():
    from research_companion import discover

    class _Resp:
        def __init__(self, status):
            self.status_code = status
            self.headers = {"Retry-After": "0.5"}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise AssertionError("should not be reached on success")

    class _Client:
        def __init__(self):
            self.calls = 0

        def get(self, url, params=None):
            self.calls += 1
            return _Resp(429 if self.calls == 1 else 200)

    c = _Client()
    resp = discover._get_with_backoff(c, "http://x", attempts=3)
    assert resp.status_code == 200
    assert c.calls == 2   # retried once rather than failing the search


def test_fallback_keeps_results_when_only_one_source_fails():
    from research_companion import discover

    def boom(*a, **kw):
        raise RuntimeError("429 Too Many Requests")

    def ok(*a, **kw):
        return [discover.DiscoveredPaper(
            title="From OpenAlex", authors=[], year=2024, citation_count=1,
            arxiv_id=None, doi=None, s2_id=None, url="", source="openalex")]

    out = discover.search_topic_with_fallback(
        "q", s2_search=boom, openalex_search=ok, connectors=[])
    assert [p.title for p in out] == ["From OpenAlex"]


def test_fallback_raises_only_when_every_source_fails():
    import pytest

    from research_companion import discover

    def boom(*a, **kw):
        raise RuntimeError("429 Too Many Requests")

    with pytest.raises(RuntimeError):
        discover.search_topic_with_fallback(
            "q", s2_search=boom, openalex_search=boom, connectors=[])


# ---------------------------------------------------------------------------
# Semantic Scholar API key (free, much higher limits than the anonymous pool)
# ---------------------------------------------------------------------------

def test_s2_api_key_is_a_registered_secret():
    from research_companion.settings import SECRET_KEYS

    assert SECRET_KEYS.get("s2_api_key") == "S2_API_KEY"


def test_s2_headers_send_the_key_only_when_set(monkeypatch):
    from research_companion.discover import USER_AGENT, _s2_headers

    monkeypatch.delenv("S2_API_KEY", raising=False)
    anon = _s2_headers()
    assert "x-api-key" not in anon
    assert anon["User-Agent"] == USER_AGENT

    monkeypatch.setenv("S2_API_KEY", "  secret-key  ")
    keyed = _s2_headers()
    assert keyed["x-api-key"] == "secret-key"      # trimmed
    assert keyed["User-Agent"] == USER_AGENT       # UA preserved alongside


def test_s2_headers_ignore_a_blank_key(monkeypatch):
    from research_companion.discover import _s2_headers

    monkeypatch.setenv("S2_API_KEY", "   ")
    assert "x-api-key" not in _s2_headers()


# ---------------------------------------------------------------------------
# Topic match. Searching "LLM inference" with the topic expanded listed, in
# this order: a structural-equation-modelling paper, a single-cell biology
# paper and a protein-structure paper. Each matched one word of one query and
# had tens of thousands of citations, and citations were the only thing the
# ordering looked at. The titles below are the ones the live search returned.
# ---------------------------------------------------------------------------

_QUERIES = ["LLM inference", "large language model inference",
            "LLM performance optimization"]


def _paper(title, cites, abstract=""):
    return {"title": title, "citation_count": cites, "year": 2020,
            "venue": "", "abstract": abstract}


def test_topic_match_counts_whole_words_of_the_best_matching_query():
    from research_companion.discover_rank import topic_match

    assert topic_match(_paper("Efficient LLM Inference on a Budget", 1), _QUERIES) == "all"
    # plural and case do not matter; the abstract counts
    assert topic_match(
        _paper("Speculative decoding", 1, abstract="We speed up inference in LLMs."),
        _QUERIES) == "all"
    # one word of two
    assert topic_match(
        _paper("SCENIC: single-cell regulatory network inference and clustering", 1),
        _QUERIES) == "some"
    # "language model" out of "large language model inference" is half
    assert topic_match(
        _paper("Evolutionary-scale prediction of atomic-level protein structure "
               "with a language model", 1), _QUERIES) == "some"
    assert topic_match(
        _paper("A new criterion for assessing discriminant validity in "
               "variance-based structural equation modeling", 1), _QUERIES) == "none"
    # "inference" inside another word is not a match
    assert topic_match(_paper("Interferences in radio", 1), ["inference"]) == "none"


def test_on_topic_papers_come_before_heavily_cited_off_topic_ones():
    rows = [
        _paper("A new criterion for assessing discriminant validity in "
               "variance-based structural equation modeling", 35486),
        _paper("SCENIC: single-cell regulatory network inference and clustering", 7163),
        _paper("Evolutionary-scale prediction of atomic-level protein structure "
               "with a language model", 5305),
        _paper("Efficient LLM Inference on a Budget", 40),
    ]
    for mode in RANK_MODES:
        ranked = rank_results(rows, mode, queries=_QUERIES)
        assert ranked[0]["title"] == "Efficient LLM Inference on a Budget", mode
        assert ranked[-1]["title"].startswith("A new criterion"), mode
        assert [r["topic_match"] for r in ranked] == ["all", "some", "some", "none"]


def test_within_one_match_level_the_chosen_ordering_still_decides():
    rows = [_paper("LLM inference survey", 10), _paper("Fast LLM inference", 900)]
    ranked = rank_results(rows, "citations", queries=["LLM inference"])
    assert [r["title"] for r in ranked] == ["Fast LLM inference", "LLM inference survey"]


def test_without_a_query_nothing_is_reordered_and_no_match_is_claimed():
    """No query means the match was not assessed. It must not be reported as
    a match or a miss, and the old ordering must hold."""
    rows = [_row("a", 10, 2020), _row("b", 5000, 2015)]
    ranked = rank_results(rows, "citations")
    assert [r["title"] for r in ranked] == ["b", "a"]
    assert all(r["topic_match"] is None for r in ranked)
    # a query of only filler words cannot be assessed either
    ranked = rank_results(rows, "citations", queries=["of the", ""])
    assert all(r["topic_match"] is None for r in ranked)


def test_topic_match_never_raises_on_untyped_search_results():
    from research_companion.discover_rank import topic_match

    assert topic_match({"title": None, "abstract": 3}, ["x y"]) == "none"
    assert topic_match({}, None) is None
    assert rank_results([{"title": 1}], "balanced", queries=[None, 7, "llm"])
