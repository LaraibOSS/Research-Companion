"""Reference-checker benchmark harness.

The harness exists to put a number on the checker, so most of what is pinned
here is the arithmetic and the honesty of that number: an entry no catalogue
answered for is excluded from both rates, rates carry their denominators, and
malformed rows are reported rather than dropped. The smoke set's results are
pinned through the real parse -> lookup -> validate path.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from research_companion.eval import refcheck_bench as rb
from research_companion.eval._common import BenchFormatError, fmt_rate, rate

REPO = Path(__file__).resolve().parents[1]
SMOKE = REPO / "eval" / "cases" / "refcheck_smoke.jsonl"
CATALOGUE = REPO / "eval" / "cases" / "refcheck_smoke_catalogue.json"


def _row(label, status, checked=True, type_=None):
    return {"label": label, "status": status, "checked": checked,
            "type": type_ or label, "outcome": rb._outcome(label, status, checked)}


def _write(tmp_path, lines, name="bench.jsonl"):
    p = tmp_path / name
    p.write_text("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines) + "\n",
                 encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# metrics arithmetic
# ---------------------------------------------------------------------------

def test_rates_state_their_denominator_and_unreachable_is_excluded():
    rows = [
        _row("fabricated", "suspect"), _row("fabricated", "unverified"),
        _row("fabricated", "verified"),
        _row("fabricated", "unverified", checked=False),   # outage
        _row("real", "verified"), _row("real", "verified"), _row("real", "verified"),
        _row("real", "suspect"),
        _row("real", "unverified", checked=False), _row("real", "unverified", checked=False),
    ]
    m = rb.summarize(rows)
    assert m["fabricated"] == {
        "total": 4, "checked": 3, "detected": 2, "detected_as_suspect": 1,
        "detected_as_not_found": 1, "missed": 1, "detection_rate": 0.6667,
        "compared_types": {"total": 4, "checked": 3, "detected": 2,
                           "detection_rate": 0.6667}}
    assert m["real"] == {
        "total": 6, "checked": 4, "accepted": 3, "falsely_accused": 1,
        "accused_as_suspect": 1, "accused_as_not_found": 0,
        "false_accusation_rate": 0.25}
    # The three unreachable entries are neither passes nor failures.
    assert m["not_checked"] == {"total": 3, "real": 2, "fabricated": 1}
    assert m["confusion_matrix"]["real"] == {
        "verified": 3, "suspect": 1, "unverified": 0, "not_checked": 2}
    assert m["confusion_matrix"]["fabricated"]["not_checked"] == 1


def test_an_all_unreachable_run_reports_no_rate_rather_than_zero():
    m = rb.summarize([_row("real", "unverified", checked=False),
                      _row("fabricated", "unverified", checked=False)])
    assert m["real"]["false_accusation_rate"] is None
    assert m["fabricated"]["detection_rate"] is None
    assert rate(0, 0) is None
    assert fmt_rate(0, 0) == "n/a (0 checked)"
    assert fmt_rate(1, 3) == "33.3% (1 of 3 checked)"


def test_per_type_breakdown_keeps_each_label_and_its_own_rate():
    rows = [
        _row("fabricated", "verified", type_="wrong_year"),
        _row("fabricated", "suspect", type_="wrong_year"),
        _row("fabricated", "unverified", checked=False, type_="wrong_year"),
        _row("fabricated", "unverified", type_="invented_title"),
        _row("real", "verified", type_="valid"),
        _row("real", "unverified", type_="valid"),
    ]
    per = {(g["type"], g["label"]): g for g in rb.summarize(rows)["per_type"]}
    assert per[("wrong_year", "fabricated")] == {
        "type": "wrong_year", "label": "fabricated", "total": 3, "checked": 2,
        "not_checked": 1, "flagged": 1, "compared": True, "not_compared_reason": None,
        "rate_name": "detection_rate", "rate": 0.5}
    assert per[("invented_title", "fabricated")]["rate"] == 1.0
    assert per[("valid", "real")]["rate_name"] == "false_accusation_rate"
    assert per[("valid", "real")]["rate"] == 0.5


# ---------------------------------------------------------------------------
# input formats
# ---------------------------------------------------------------------------

def test_jsonl_malformed_rows_are_reported_with_line_numbers(tmp_path):
    p = _write(tmp_path, [
        {"entry": "A. Author. A real enough title for the parser. Venue, 2020.", "label": "real"},
        "{not json",
        "[1, 2]",
        {"entry": "", "label": "real"},
        {"entry": "Something", "label": "maybe"},
        {"entry": "@article{x, author={A}}", "label": "fabricated"},   # BibTeX with no title
        {"entry": "B. Writer. Another long title. Venue, 2021.", "label": "FABRICATED",
         "type": "invented_title"},
    ])
    loaded = rb.load_entries(p)
    assert loaded.format == "jsonl"
    assert [(e.line, e.label, e.type) for e in loaded.entries] == [
        (1, "real", "real"), (7, "fabricated", "invented_title")]
    errors = {s["line"]: s["error"] for s in loaded.skipped}
    assert set(errors) == {2, 3, 4, 5, 6}
    assert "not valid JSON" in errors[2]
    assert "not a JSON object" in errors[3]
    assert '"entry"' in errors[4]
    assert '"label"' in errors[5]
    assert "no title" in errors[6]


def test_a_file_in_neither_format_fails_naming_the_expected_fields(tmp_path):
    p = _write(tmp_path, [{"citation": "x", "truth": 1}])
    with pytest.raises(BenchFormatError) as exc:
        rb.load_entries(p)
    msg = str(exc.value)
    for field in ('"entry"', '"label"', '"bibtex"', '"fields"', '"is_hallucinated"',
                  '"hallucination_type"'):
        assert field in msg


def test_a_jsonl_file_with_no_usable_row_names_the_fields(tmp_path):
    p = _write(tmp_path, [{"entry": "x", "label": "nope"}])
    with pytest.raises(BenchFormatError, match='"label": "real" \\| "fabricated"'):
        rb.load_entries(p, "jsonl")


HALLMARK_ROWS = [
    {"bibtex": "@inproceedings{v17, title={Attention Is All You Need}, "
               "author={Vaswani, Ashish and Shazeer, Noam}, booktitle={NeurIPS}, year={2017}}",
     "label": "VALID"},
    {"fields": {"title": "Layer Normalization", "author": "Kowalczyk, Marta and Osei, Daniel",
                "journal": "arXiv preprint arXiv:1607.06450", "year": "2016"},
     "label": "HALLUCINATED", "hallucination_type": "author_mismatch"},
    {"bibtex_entry": "@article{k, title={Some Invented Title}, author={Doe, J}, year={2020}}",
     "is_hallucinated": True},
    {"bibtex": "@article{k, title={T}, year={2020}}", "label": "UNSURE"},
    {"label": "VALID"},
]


def test_hallmark_adapter_maps_entries_labels_and_types(tmp_path):
    p = _write(tmp_path, HALLMARK_ROWS)
    loaded = rb.load_entries(p)
    assert loaded.format == "hallmark"
    assert [(e.label, e.type) for e in loaded.entries] == [
        ("real", "valid"), ("fabricated", "author_mismatch"), ("fabricated", "untyped")]
    ref = loaded.entries[1].reference
    assert ref.title == "Layer Normalization"
    assert ref.authors == ["Marta Kowalczyk", "Daniel Osei"]
    assert ref.arxiv_id == "1607.06450"
    assert ref.year == 2016
    assert ref.raw.startswith("Marta Kowalczyk, Daniel Osei. Layer Normalization.")
    errors = {s["line"]: s["error"] for s in loaded.skipped}
    assert "UNSURE" in errors[4]
    assert '"bibtex"' in errors[5] and '"fields"' in errors[5]


def test_bibtex_entry_keeps_structured_authors_and_identifiers():
    ref = rb.reference_from_entry(
        "@article{a, title={{BERT}: Pre-training}, author={Devlin, Jacob and Ming-Wei Chang},"
        " doi={https://doi.org/10.18653/v1/N19-1423}, eprint={1810.04805v2}, year={2019}}")
    assert ref.title == "BERT: Pre-training"
    assert ref.authors == ["Jacob Devlin", "Ming-Wei Chang"]
    assert ref.doi == "10.18653/v1/N19-1423"
    assert ref.arxiv_id == "1810.04805"
    # A plain line goes through the production line parser instead.
    line = rb.reference_from_entry("Smith. A title. arXiv:1607.06450, 2016.")
    assert line.arxiv_id == "1607.06450" and line.authors == []


# ---------------------------------------------------------------------------
# the smoke set, through the real matcher
# ---------------------------------------------------------------------------

def test_the_smoke_set_has_the_promised_shape():
    loaded = rb.load_entries(SMOKE)
    assert loaded.skipped == []
    labels = [e.label for e in loaded.entries]
    assert len(labels) == 30
    assert labels.count("real") == 15 and labels.count("fabricated") == 15


def test_smoke_set_results_are_pinned():
    """The current matcher's numbers on the smoke set. Every miss below was
    investigated and is a real property of the checker, not of the harness:

    * wrong_year, invented_venue: neither year nor venue is compared.
    * short_title_prefix_real_authors: the containment rule asks for one
      author in common; a fabrication that reuses the real authors has one.

    Moved by the author-corroboration change: both freeform wrong_authors
    entries (lines 19, 20) are now caught, since a line naming people must
    name one of the record's authors; and real_short_title ("Deep learning",
    Nature 2015, line 11) is no longer falsely accused, since an exact short
    title cited by one of its own authors is accepted. The generic-phrase
    guard (test_the_floor_still_blocks_a_short_generic_phrase) still holds.

    If the matcher improves, update these numbers in the same change and say
    which entries moved.
    """
    result = rb.evaluate(SMOKE, rb.fixture_lookup(CATALOGUE))
    m = result["metrics"]
    assert m["not_checked"] == {"total": 0, "real": 0, "fabricated": 0}
    assert m["fabricated"] == {
        "total": 15, "checked": 15, "detected": 11, "detected_as_suspect": 4,
        "detected_as_not_found": 7, "missed": 4, "detection_rate": 0.7333,
        "compared_types": {"total": 15, "checked": 15, "detected": 11,
                           "detection_rate": 0.7333}}
    assert m["real"] == {
        "total": 15, "checked": 15, "accepted": 15, "falsely_accused": 0,
        "accused_as_suspect": 0, "accused_as_not_found": 0,
        "false_accusation_rate": 0.0}
    per = {(g["type"], g["label"]): (g["checked"], g["flagged"]) for g in m["per_type"]}
    assert per == {
        ("invented_title", "fabricated"): (3, 3),
        ("invented_venue", "fabricated"): (2, 1),
        ("short_title_prefix", "fabricated"): (3, 3),
        ("short_title_prefix_real_authors", "fabricated"): (1, 0),
        ("wrong_authors", "fabricated"): (2, 2),
        ("wrong_authors_bibtex", "fabricated"): (1, 1),
        ("wrong_identifier", "fabricated"): (1, 1),
        ("wrong_year", "fabricated"): (2, 0),
        ("real", "real"): (12, 0),
        ("real_bibtex", "real"): (2, 0),
        ("real_short_title", "real"): (1, 0),
    }
    errors = {(r["line"], r["outcome"]) for r in result["rows"]
              if r["outcome"] in ("missed", "falsely_accused")}
    assert errors == {(25, "missed"), (26, "missed"), (27, "missed"), (28, "missed")}


def test_the_containment_fix_holds_on_the_smoke_set():
    """The fix this harness was built to measure: a short real title inside a
    longer invented one, with no author in common, is not verified."""
    result = rb.evaluate(SMOKE, rb.fixture_lookup(CATALOGUE))
    prefix = [r for r in result["rows"] if r["type"] == "short_title_prefix"]
    assert len(prefix) == 3
    assert all(r["status"] != "verified" for r in prefix)


def test_an_unreachable_catalogue_is_not_checked_not_a_failure(tmp_path):
    """Through the real validator: a lookup that cannot reach anything yields
    "unverified", and the harness must not score that as a detection."""
    p = _write(tmp_path, [
        {"entry": "A. Person. An invented paper about nothing at all. Venue, 2020.",
         "label": "fabricated"},
        {"entry": "B. Person. A real paper title of reasonable length. Venue, 2020.",
         "label": "real"},
    ])

    def down(_ref):
        raise ConnectionError("catalogue unreachable")

    result = rb.evaluate(p, down)
    assert [r["outcome"] for r in result["rows"]] == ["not_checked", "not_checked"]
    assert all(r["status"] == "unverified" for r in result["rows"])
    m = result["metrics"]
    assert m["fabricated"]["detection_rate"] is None
    assert m["real"]["false_accusation_rate"] is None
    assert m["not_checked"]["total"] == 2


# ---------------------------------------------------------------------------
# live lookup: caching, rate limiting, --limit
# ---------------------------------------------------------------------------

def _fake_sources(calls, *, crossref_down=False):
    from research_companion.refcheck import retrieval as r

    item = {"title": ["Attention Is All You Need"],
            "author": [{"given": "Ashish", "family": "Vaswani"}],
            "issued": {"date-parts": [[2017]]}}

    def crossref(query, **_):
        calls.append(("crossref", query))
        if crossref_down:
            r._record_transport_failure("crossref", ConnectionError("down"))
            return []
        return [item] if "attention" in query.lower() else []

    def openalex(query, **_):
        calls.append(("openalex", query))
        return []

    def arxiv(arxiv_id):
        calls.append(("arxiv", arxiv_id))
        return None

    def s2(query, **_):
        calls.append(("semanticscholar", query))
        return []

    def doi(value):
        calls.append(("doi.org", value))
        return True

    return {"crossref_search": crossref, "openalex_search": openalex, "arxiv_fetch": arxiv,
            "s2_match": s2, "doi_exists": doi}


def _cases(tmp_path):
    return _write(tmp_path, [
        {"entry": "Ashish Vaswani. Attention is all you need. NeurIPS, 2017.", "label": "real"},
        {"entry": "Q. Nobody. Spectral frobnication of imaginary widgets. ICML, 2020.",
         "label": "fabricated"},
        {"entry": "Z. Third. A third entry that the limit should cut off. ACL, 2019.",
         "label": "fabricated"},
    ])


def test_cache_replays_responses_and_a_resumed_run_asks_nothing(tmp_path):
    cases, cache_file = _cases(tmp_path), tmp_path / "cache.jsonl"
    calls, sleeps = [], []
    first = rb.evaluate(cases, rb.build_live_lookup(
        cache=rb.CatalogueCache(cache_file), delay=0.5, sleep=sleeps.append,
        **_fake_sources(calls)), limit=2)
    assert first["metrics"]["entries_run"] == 2 and first["usable_rows"] == 3
    assert [r["status"] for r in first["rows"]] == ["verified", "unverified"]
    assert calls == [("crossref", "Attention is all you need"),
                     ("crossref", "Spectral frobnication of imaginary widgets"),
                     ("openalex", "Spectral frobnication of imaginary widgets"),
                     ("semanticscholar", "Spectral frobnication of imaginary widgets")]
    # Sequential and spaced: a pause before every network call but the first.
    assert sleeps == [0.5, 0.5, 0.5]

    calls2 = []
    cache = rb.CatalogueCache(cache_file)
    assert len(cache) == 4
    second = rb.evaluate(cases, rb.build_live_lookup(
        cache=cache, delay=0.5, sleep=lambda s: None, **_fake_sources(calls2)), limit=2)
    assert calls2 == []
    assert cache.hits == 4
    assert [r["status"] for r in second["rows"]] == ["verified", "unverified"]


def test_an_outage_is_never_cached(tmp_path):
    cases, cache_file = _cases(tmp_path), tmp_path / "cache.jsonl"
    calls = []
    result = rb.evaluate(cases, rb.build_live_lookup(
        cache=rb.CatalogueCache(cache_file), delay=0, **_fake_sources(calls, crossref_down=True)),
        limit=1)
    assert result["rows"][0]["outcome"] == "not_checked"
    # openalex and semanticscholar answered, crossref did not: only the
    # answers are recorded.
    recorded = [json.loads(x)["source"] for x in cache_file.read_text("utf-8").splitlines()]
    assert recorded == ["openalex", "semanticscholar"]


def test_a_truncated_cache_line_from_an_interrupted_run_is_ignored(tmp_path):
    cache_file = tmp_path / "cache.jsonl"
    good = json.dumps({"source": "crossref", "query": "q", "response": []})
    cache_file.write_text(good + "\n" + '{"source": "crossr', encoding="utf-8")
    cache = rb.CatalogueCache(cache_file)
    assert cache.unreadable_lines == 1
    assert cache.get("crossref", "q") == (True, [])
    cache.put("openalex", "q2", [])
    reloaded = rb.CatalogueCache(cache_file)
    assert reloaded.get("openalex", "q2") == (True, [])
    assert reloaded.unreadable_lines == 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def test_cli_human_summary_states_denominators(capsys):
    code = rb.main([str(SMOKE), "--catalogue", str(CATALOGUE)])
    out = capsys.readouterr().out
    assert code == 0
    assert "Detection rate:        73.3% (11 of 15 checked)" in out
    assert "False-accusation rate: 0.0% (0 of 15 checked)" in out
    assert "Not checked (no catalogue reachable): 0" in out
    assert "excluded from both rates" in out
    # The errors list names each entry the checker got wrong; line 11 (the real
    # "Deep learning") is no longer one of them since short exact titles cited
    # by their own authors are accepted.
    assert "line 26 [fabricated/wrong_year] -> verified" in out
    assert "line 11 [real/real_short_title]" not in out


def test_cli_json_output_and_limit(capsys):
    code = rb.main([str(SMOKE), "--catalogue", str(CATALOGUE), "--json", "--limit", "5"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0
    assert data["limit"] == 5 and data["usable_rows"] == 30
    assert data["metrics"]["entries_run"] == 5
    assert len(data["rows"]) == 5
    assert set(data["metrics"]["definitions"]) == {
        "detection_rate", "compared_types", "false_accusation_rate", "not_checked"}


def test_cli_rejects_a_mismatched_file_with_the_expected_fields(tmp_path, capsys):
    p = _write(tmp_path, [{"citation": "x"}])
    code = rb.main([str(p), "--catalogue", str(CATALOGUE)])
    err = capsys.readouterr().err
    assert code == 2
    assert '"entry"' in err and '"bibtex"' in err


def test_cli_live_mode_uses_the_cache_flag(tmp_path, capsys, monkeypatch):
    calls = []
    real_build = rb.build_live_lookup

    def offline_build(**kw):
        return real_build(**kw, **_fake_sources(calls))

    monkeypatch.setattr(rb, "build_live_lookup", offline_build)
    cache_file = tmp_path / "c.jsonl"
    code = rb.main([str(_cases(tmp_path)), "--cache", str(cache_file), "--delay", "0",
                    "--limit", "1"])
    captured = capsys.readouterr()
    assert code == 0
    assert "Live run" in captured.err
    assert "Cache c.jsonl: 0 responses replayed, 1 recorded" in captured.out


# ---------------------------------------------------------------------------
# the HALLMARK adapter on real rows
# ---------------------------------------------------------------------------

# 15 rows copied unchanged from HALLMARK dev_public (dataset HALLMARK,
# repository rpatrik96/hallmark, MIT licence, commit
# 848b453eb37c5cabeaa5ed73c2865e0f95af52c6) by
# scripts/generate_hallmark_fixture.py.
HALLMARK_SAMPLE = REPO / "tests" / "fixtures" / "hallmark_dev_sample.jsonl"


def test_real_hallmark_rows_all_load():
    loaded = rb.load_entries(HALLMARK_SAMPLE)
    assert loaded.format == "hallmark" and loaded.skipped == []
    assert len(loaded.entries) == 15
    assert sum(e.label == "real" for e in loaded.entries) == 1
    assert all(e.reference.title and e.reference.authors for e in loaded.entries)


def test_a_real_hallmark_doi_and_year_reach_the_reference():
    by_type = {e.type: e.reference for e in rb.load_entries(HALLMARK_SAMPLE).entries}
    assert by_type["future_date"].year == 2033
    assert by_type["fabricated_doi"].doi == "10.47281/bed.57189"


def _venue_and_year_row(year: str, type_: str) -> dict:
    ref = rb.reference_from_bibtex({"title": "Memory Efficient Online Meta Learning",
        "author": "Ada Alpha and Ben Beta", "booktitle": "Symposium That Does Not Exist",
        "year": year})
    record = {"title": "Memory Efficient Online Meta Learning",
              "authors": ["Ada Alpha", "Ben Beta"], "year": 2019, "venue": "ICML"}
    return rb.run_bench([rb.BenchEntry(1, ref.raw, "fabricated", type_, ref)],
                        lambda r: record)[0]


def test_the_validator_really_ignores_an_unknown_venue_and_a_year_unlike_the_record():
    # If this fails, the validator now compares one of them: move the type
    # out of HALLMARK_NOT_COMPARED in the same change. A known conference
    # that differs from the record's in the same year is flagged, which is
    # why wrong_venue and preprint_as_published are in HALLMARK_COMPARED
    # (tests/test_refcheck_venue_conflict.py).
    assert _venue_and_year_row("2021", "nonexistent_venue")["status"] == "verified"


def test_the_validator_flags_a_year_that_has_not_happened():
    # Why future_date is in HALLMARK_COMPARED. This test used to assert the
    # opposite: the year was not looked at, and a 2033 citation verified.
    row = _venue_and_year_row("2099", "future_date")
    assert row["status"] == "suspect"
    assert row["reasons"] == ["Cited year 2099 is in the future"]


# ---------------------------------------------------------------------------
# hallucination types the checker does not compare
# ---------------------------------------------------------------------------

def test_every_real_hallmark_type_is_classified():
    types = {e.type for e in rb.load_entries(HALLMARK_SAMPLE).entries if e.label == "fabricated"}
    assert len(types) == 14
    assert types == set(rb.HALLMARK_NOT_COMPARED) | set(rb.HALLMARK_COMPARED)
    assert not set(rb.HALLMARK_NOT_COMPARED) & set(rb.HALLMARK_COMPARED)


def test_not_compared_reasons_are_the_stated_ones():
    assert rb.HALLMARK_NOT_COMPARED == {
        "nonexistent_venue": "a venue name the checker does not know is not judged",
        "arxiv_version_mismatch": "the year is not compared, and the venue only when the years agree"}


def _five_rows():
    return [_row("fabricated", "verified", type_="nonexistent_venue"),
            _row("fabricated", "verified", type_="arxiv_version_mismatch"),
            _row("fabricated", "suspect", type_="swapped_authors"),
            _row("fabricated", "verified", type_="near_miss_title"),
            _row("real", "verified", type_="valid")]


def test_summary_marks_types_not_compared_and_keeps_them_in_the_headline():
    m = rb.summarize(_five_rows())
    assert (m["fabricated"]["detected"], m["fabricated"]["checked"]) == (1, 4)
    assert m["fabricated"]["compared_types"] == {
        "total": 2, "checked": 2, "detected": 1, "detection_rate": 0.5}
    assert "compared_types" in m["definitions"]
    g = {x["type"]: x for x in m["per_type"]}
    assert g["nonexistent_venue"]["compared"] is False
    assert g["nonexistent_venue"]["not_compared_reason"] == (
        "a venue name the checker does not know is not judged")
    assert g["swapped_authors"]["compared"] is True
    assert g["swapped_authors"]["not_compared_reason"] is None
    assert g["valid"]["compared"] is True


def test_compared_types_rate_is_none_when_there_are_none():
    m = rb.summarize([_row("fabricated", "verified", type_="nonexistent_venue")])
    assert m["fabricated"]["compared_types"] == {
        "total": 0, "checked": 0, "detected": 0, "detection_rate": None}


def test_an_unknown_type_counts_as_compared():
    m = rb.summarize([_row("fabricated", "suspect", type_="some_new_type")])
    assert m["fabricated"]["compared_types"]["checked"] == 1


def test_a_not_checked_row_never_enters_the_compared_types_denominator():
    m = rb.summarize([_row("fabricated", "unverified", checked=False, type_="swapped_authors"),
                      _row("fabricated", "suspect", type_="swapped_authors")])
    assert m["fabricated"]["compared_types"] == {
        "total": 2, "checked": 1, "detected": 1, "detection_rate": 1.0}


def test_format_summary_states_the_compared_types_rate_and_marks_the_rest():
    rows = [{"line": i, "entry": "e", "reasons": [], "matched_title": None, **r}
            for i, r in enumerate(_five_rows(), start=1)]
    result = {"file": "f", "format": "hallmark", "usable_rows": 5, "skipped": [],
              "limit": None, "metrics": rb.summarize(rows), "rows": rows}
    text = rb.format_summary(result)
    assert "  Among types the checker compares: 50.0% (1 of 2 checked)" in text
    assert ("(not compared: a venue name the checker does not know is not judged)"
            in text)
    assert ("(not compared: the year is not compared, and the venue only when the "
            "years agree)") in text
    assert "swapped_authors" in text and text.count("not compared:") == 2


# ---------------------------------------------------------------------------
# the run record
# ---------------------------------------------------------------------------

def _sample_copy(tmp_path, *, record=None, raw_record=None):
    import shutil

    from research_companion.eval.hallmark_fetch import source_path

    dest = tmp_path / "dev_public.jsonl"
    shutil.copyfile(HALLMARK_SAMPLE, dest)
    if raw_record is not None:
        source_path(dest).write_text(raw_record, encoding="utf-8")
    elif record is not None:
        source_path(dest).write_text(json.dumps(record), encoding="utf-8")
    return dest


def _source_record(dest, sha=None):
    import hashlib

    return {"repository": "rpatrik96/hallmark", "commit": "848b453eb37c5cabeaa5ed73c2865e0f95af52c6",
            "path": "data/v1.2/dev_public.jsonl", "split": "dev_public",
            "sha256": sha or hashlib.sha256(dest.read_bytes()).hexdigest(),
            "bytes": dest.stat().st_size, "url": "https://example.invalid/x"}


def test_an_offline_run_records_what_produced_it(capsys):
    import hashlib

    code = rb.main([str(SMOKE), "--catalogue", str(CATALOGUE), "--json"])
    run = json.loads(capsys.readouterr().out)["run"]
    assert code == 0
    assert set(run) == {"date", "file", "file_sha256", "file_bytes", "dataset", "format", "limit",
                        "delay", "catalogues", "openalex_key", "title_match_threshold",
                        "author_overlap_threshold"}
    assert run["dataset"] is None
    assert run["openalex_key"] is None  # a fixture run asks no catalogue
    assert run["catalogues"] == [f"fixture: {CATALOGUE}"]
    assert run["delay"] is None
    assert run["title_match_threshold"] == 0.9 and run["author_overlap_threshold"] == 0.6
    assert run["file_sha256"] == hashlib.sha256(SMOKE.read_bytes()).hexdigest()
    assert run["file_bytes"] == SMOKE.stat().st_size


def test_a_live_run_record_names_the_catalogues_and_delay():
    info = rb.run_info(SMOKE, fmt="auto", limit=3, delay=0.5, catalogue=None)
    assert info["catalogues"] == ["arxiv", "crossref", "openalex", "semanticscholar", "doi.org"]
    assert info["delay"] == 0.5 and info["limit"] == 3 and info["format"] == "auto"


def test_a_live_run_record_says_whether_an_openalex_key_was_sent(monkeypatch):
    """Without a key OpenAlex stops answering after about a hundred searches,
    so a result means something different with and without one."""
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    info = rb.run_info(SMOKE, fmt="auto", limit=None, delay=1.0, catalogue=None)
    assert info["openalex_key"] is False
    monkeypatch.setenv("OPENALEX_API_KEY", "k-123")
    info = rb.run_info(SMOKE, fmt="auto", limit=None, delay=1.0, catalogue=None)
    assert info["openalex_key"] is True
    assert "k-123" not in json.dumps(info)
    md = rb.render_markdown({"file": "f", "format": "native", "usable_rows": 0, "skipped": [],
                             "limit": None, "metrics": rb.summarize([]), "rows": [], "run": info})
    assert "- OpenAlex API key: sent" in md
    info["openalex_key"] = False
    md = rb.render_markdown({"file": "f", "format": "native", "usable_rows": 0, "skipped": [],
                             "limit": None, "metrics": rb.summarize([]), "rows": [], "run": info})
    assert "- OpenAlex API key: not sent" in md


def test_a_matching_source_record_is_carried_into_the_run(tmp_path, capsys):
    dest = _sample_copy(tmp_path)
    dest = _sample_copy(tmp_path, record=_source_record(dest))
    code = rb.main([str(dest), "--catalogue", str(CATALOGUE), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0
    assert data["run"]["dataset"]["commit"] == "848b453eb37c5cabeaa5ed73c2865e0f95af52c6"
    text = rb.format_summary(data)
    assert "Dataset: rpatrik96/hallmark@848b453eb37c data/v1.2/dev_public.jsonl" in text
    assert f"File sha256: {data['run']['file_sha256'][:12]}" in text


def test_a_source_record_that_disagrees_with_the_file_is_refused_before_any_lookup(
        tmp_path, capsys, monkeypatch):
    import hashlib

    dest = _sample_copy(tmp_path)
    dest = _sample_copy(tmp_path, record=_source_record(dest, sha="0" * 64))

    def boom(*_a, **_k):
        raise AssertionError("the lookup was built")

    monkeypatch.setattr(rb, "fixture_lookup", boom)
    code = rb.main([str(dest), "--catalogue", str(CATALOGUE)])
    err = capsys.readouterr().err
    assert code == 2
    assert "0" * 64 in err and hashlib.sha256(dest.read_bytes()).hexdigest() in err
    assert "fetch it again" in err


@pytest.mark.parametrize("raw", ["not json {", "[1, 2]", '{"commit": "abc"}', '{"sha256": 5}'])
def test_an_unreadable_source_record_is_refused_not_ignored(tmp_path, capsys, raw):
    dest = _sample_copy(tmp_path, raw_record=raw)
    code = rb.main([str(dest), "--catalogue", str(CATALOGUE)])
    err = capsys.readouterr().err
    assert code == 2
    assert "dev_public.jsonl.source.json" in err


def test_a_missing_input_file_is_still_a_clean_error(tmp_path, capsys):
    code = rb.main([str(tmp_path / "nope.jsonl"), "--catalogue", str(CATALOGUE)])
    assert code == 2
    assert "Cannot read" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# --out
# ---------------------------------------------------------------------------

def test_out_writes_json_and_markdown_and_the_json_is_the_result(tmp_path, capsys):
    out = tmp_path / "res"
    code = rb.main([str(SMOKE), "--catalogue", str(CATALOGUE), "--out", str(out)])
    captured = capsys.readouterr()
    assert code == 0
    assert f"Results written to {out}" in captured.err
    assert "Results written" not in captured.out
    saved = json.loads((out / "refcheck_bench.json").read_text(encoding="utf-8"))
    assert (out / "refcheck_bench.json").read_text(encoding="utf-8").endswith("}\n")

    rb.main([str(SMOKE), "--catalogue", str(CATALOGUE), "--json"])
    again = json.loads(capsys.readouterr().out)
    saved["run"].pop("date")
    again["run"].pop("date")
    assert saved == again

    md = (out / "refcheck_bench.md").read_text(encoding="utf-8")
    assert md.index("False-accusation rate") < md.index("Detection rate")
    assert "0.0% (0 of 15 checked)" in md
    assert "73.3% (11 of 15 checked)" in md
    assert hashlib_sha(SMOKE) in md
    assert "What this does not show" in md
    assert "line 26" not in md


def hashlib_sha(path):
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_out_at_an_existing_file_is_refused_before_any_lookup(tmp_path, capsys, monkeypatch):
    target = tmp_path / "afile"
    target.write_text("x", encoding="utf-8")

    def boom(*_a, **_k):
        raise AssertionError("the lookup was built")

    monkeypatch.setattr(rb, "fixture_lookup", boom)
    code = rb.main([str(SMOKE), "--catalogue", str(CATALOGUE), "--out", str(target)])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.err.startswith("error:")
    assert captured.out == ""


def test_a_failed_save_still_prints_the_result_and_exits_2(tmp_path, capsys, monkeypatch):
    from research_companion import store

    real = store.atomic_write_text

    def flaky(path, text):
        if Path(path).name.startswith("refcheck_bench."):
            raise OSError("disk full")
        return real(path, text)

    monkeypatch.setattr(store, "atomic_write_text", flaky)
    code = rb.main([str(SMOKE), "--catalogue", str(CATALOGUE), "--out", str(tmp_path / "o")])
    captured = capsys.readouterr()
    assert code == 2
    assert "could not write the result to" in captured.err and "disk full" in captured.err
    assert captured.out.startswith("Reference-checker benchmark:")


def test_json_with_out_leaves_stdout_parseable(tmp_path, capsys):
    code = rb.main([str(SMOKE), "--catalogue", str(CATALOGUE), "--json",
                    "--out", str(tmp_path / "o")])
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["metrics"]["entries_run"] == 30
    assert "Results written" in captured.err


def test_markdown_marks_types_the_checker_does_not_compare():
    rows = [{"line": i, "entry": "e", "reasons": [], "matched_title": None, **r}
            for i, r in enumerate(_five_rows(), start=1)]
    result = {"file": "f", "format": "hallmark", "usable_rows": 5, "skipped": [],
              "limit": None, "metrics": rb.summarize(rows), "rows": rows}
    md = rb.render_markdown(result)
    assert ("| nonexistent_venue | fabricated | 1 | 0 | 0.0% (0 of 1 checked) | "
            "no: a venue name the checker does not know is not judged |") in md
    assert "| swapped_authors | fabricated | 1 | 1 | 100.0% (1 of 1 checked) | yes |" in md
    assert "50.0% (1 of 2 checked)" in md


def test_markdown_shows_the_dataset_commit_when_there_is_one(tmp_path, capsys):
    dest = _sample_copy(tmp_path)
    dest = _sample_copy(tmp_path, record=_source_record(dest))
    rb.main([str(dest), "--catalogue", str(CATALOGUE), "--json"])
    data = json.loads(capsys.readouterr().out)
    md = rb.render_markdown(data)
    assert "rpatrik96/hallmark@848b453eb37c5cabeaa5ed73c2865e0f95af52c6" in md
    assert "data/v1.2/dev_public.jsonl" in md
    del data["run"]
    assert "False-accusation rate" in rb.render_markdown(data)


def test_the_result_names_the_cache_file_without_its_directory(tmp_path, capsys, monkeypatch):
    """A saved result is published; it must not carry a path from the machine
    it ran on."""
    real_build = rb.build_live_lookup
    monkeypatch.setattr(rb, "build_live_lookup",
                        lambda **kw: real_build(**kw, **_fake_sources([])))
    cache_file = tmp_path / "private" / "cache.jsonl"
    code = rb.main([str(_cases(tmp_path)), "--cache", str(cache_file), "--delay", "0",
                    "--limit", "1", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0
    assert data["cache"]["path"] == "cache.jsonl"
    assert "private" not in json.dumps(data["cache"])


def test_the_live_lookup_caches_a_doi_answer_but_not_could_not_tell(tmp_path):
    cache = rb.CatalogueCache(tmp_path / "cache.jsonl")
    answers = iter([None, False])
    asked = []

    def doi(value):
        asked.append(value)
        return next(answers)

    lookup = rb.build_live_lookup(cache=cache, delay=0, **{**_fake_sources([]), "doi_exists": doi})
    assert lookup.doi_exists("10.1/x") is None       # could not tell: not stored
    assert lookup.doi_exists("10.1/x") is False      # asked again, answered, stored
    assert lookup.doi_exists("10.1/x") is False      # replayed
    assert asked == ["10.1/x", "10.1/x"]
    assert rb.CatalogueCache(tmp_path / "cache.jsonl").get("doi.org", "10.1/x") == (True, False)
