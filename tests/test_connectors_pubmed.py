from research_companion.connectors.pubmed import PubMedConnector, parse_esummary_doc
from research_companion.refcheck.validate import Reference

_DOC = {
    "uid": "30449619",
    "title": "Genome-wide CRISPR screens in primary human T cells.",
    "authors": [{"name": "Shifrut E"}, {"name": "Carnevale J"}],
    "pubdate": "2018 Dec 13",
    "articleids": [{"idtype": "doi", "value": "10.1016/j.cell.2018.10.024"},
                   {"idtype": "pmcid", "value": "PMC6289601"}],
}


def test_parse_esummary_doc_maps_record():
    rec = parse_esummary_doc(_DOC)
    assert rec["pmid"] == "30449619"
    assert rec["year"] == 2018
    assert rec["doi"] == "10.1016/j.cell.2018.10.024"
    assert rec["pmcid"] == "PMC6289601"
    assert rec["authors"] == ["Shifrut E", "Carnevale J"]


def test_resolve_by_pmid_skips_search():
    def _boom_search(q, **kw):
        raise AssertionError("search must not run when the ref already has a PMID")
    conn = PubMedConnector(esearch=_boom_search, esummary=lambda ids: {"30449619": _DOC})
    rec = conn.resolve(Reference(title="whatever", pmid="30449619"))
    assert rec["pmid"] == "30449619"


def test_resolve_by_title_search_when_no_pmid():
    conn = PubMedConnector(esearch=lambda q, **kw: ["30449619"],
                           esummary=lambda ids: {"30449619": _DOC})
    rec = conn.resolve(Reference(title="Genome-wide CRISPR screens in primary human T cells"))
    assert rec["pmid"] == "30449619"


def test_resolve_none_when_search_empty():
    conn = PubMedConnector(esearch=lambda q, **kw: [], esummary=lambda ids: {})
    assert conn.resolve(Reference(title="nothing here")) is None


def test_saving_the_ncbi_key_in_settings_makes_it_live_and_masks_it(tmp_path, monkeypatch):
    """The key could only be set as an environment variable. Saved from the
    Settings page it must reach the PubMed request and never be echoed back."""
    from research_companion import settings
    from research_companion.connectors import pubmed

    monkeypatch.delenv("NCBI_API_KEY", raising=False)
    assert "api_key" not in pubmed._api_params()
    result = settings.update_settings({"keys": {"ncbi_api_key": "ncbi-secret-key-123"}},
                                      env_path=tmp_path / ".env")
    assert pubmed._api_params()["api_key"] == "ncbi-secret-key-123"
    assert result["keys"]["ncbi_api_key"]["set"] is True
    assert "ncbi-secret-key-123" not in str(result)
    monkeypatch.delenv("NCBI_API_KEY", raising=False)


def test_the_settings_page_has_a_field_for_the_ncbi_key():
    from pathlib import Path

    import research_companion

    js = (Path(research_companion.__file__).parent / "lab" / "static" / "js" / "views"
          / "settings.js").read_text(encoding="utf-8")
    assert 'type="password" class="settings-input" id="s-ncbi-key"' in js
    assert "ncbi_api_key: ncbiKey" in js
    assert "The key is sent only to NCBI." in js
