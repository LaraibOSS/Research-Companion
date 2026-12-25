"""Matching passages by meaning on this machine: status, prepare, and use.

No real model is loaded: `embed._load_local_model` is replaced by a stand-in
whose vectors depend on which topic word a text contains.
"""
import json

import pytest

import research_companion.embed as embed_mod
from research_companion import meaning, settings, store
from research_companion.cli import main as cli_main

LOOP = ("Looped transformers reuse one block many times. We find that looped models keep "
        "their accuracy when the number of loops is doubled at test time.")
HALT = ("Adaptive computation time lets a recurrent network learn how many steps to take. "
        "A ponder cost penalises long computation.")


class _Model:
    """Stands in for a loaded model. "loop" and "repeat" mean the same to it."""
    def __init__(self):
        self.calls = 0

    def encode(self, texts):
        self.calls += 1
        out = []
        for t in texts:
            low = t.lower()
            out.append([1.0, 0.0] if ("loop" in low or "repeat" in low) else [0.0, 1.0])
        return out


def _paper(pid, title, text):
    store.PaperMetadata(paper_id=pid, title=title, authors=["A. Author"], year=2024,
                        added_at="2024-01-01T00:00:00Z").save()
    if text:
        store.save_text(pid, text)


@pytest.fixture
def lib(isolated_papergraph_dir, monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    embed_mod._LOCAL_MODELS.clear()
    model = _Model()
    monkeypatch.setattr(embed_mod, "_load_local_model", lambda name: model)
    _paper("p:loop", "Looped transformers", LOOP)
    _paper("p:halt", "Adaptive computation time", HALT)
    _paper("p:bare", "Details only", "")
    yield model
    embed_mod._LOCAL_MODELS.clear()


def test_off_by_default_and_says_words_only(lib):
    st = meaning.status()
    assert st["enabled"] is False and st["backend"] == "none"
    assert st["reason"] == meaning.REASON_OFF
    assert (st["with_text"], st["ready"], st["not_ready"], st["no_text"]) == (2, 0, 2, 1)
    assert st["in_use"] is False


def test_prepare_does_nothing_when_off_and_is_not_reported_as_a_run(lib):
    res = meaning.prepare()
    assert res["ran"] is False and res["embedded"] == 0
    assert res["reason"] == meaning.REASON_OFF
    assert lib.calls == 0
    assert store.load_embeddings("p:loop") is None


def test_prepare_embeds_every_paper_with_text_and_states_the_denominator(lib):
    settings.update_settings({"local_embeddings": True})
    seen = []
    res = meaning.prepare(progress=lambda i, n, pid: seen.append((i, n)))
    assert res["ran"] is True
    assert (res["asked"], res["embedded"], res["failed"]) == (2, 2, [])
    assert seen == [(1, 2), (2, 2)]
    assert (res["ready"], res["with_text"], res["not_ready"], res["no_text"]) == (2, 2, 0, 1)
    assert res["backend"] == "local" and res["in_use"] is True
    # A second run has nothing to do and embeds nothing again.
    calls = lib.calls
    again = meaning.prepare()
    assert again["asked"] == 0 and lib.calls == calls


def test_vectors_of_another_model_are_not_ready(lib):
    settings.update_settings({"local_embeddings": True})
    meaning.prepare()
    settings.update_settings({"embed_model": "other/model"})
    st = meaning.status()
    assert st["model"] == "other/model"
    assert (st["ready"], st["not_ready"]) == (0, 2)


def test_prepare_says_why_when_no_model_loads(lib, monkeypatch):
    settings.update_settings({"local_embeddings": True})
    monkeypatch.setattr(embed_mod, "_load_local_model", lambda name: None)
    res = meaning.prepare()
    assert res["ran"] is False and res["embedded"] == 0
    assert "pip install" in res["reason"]
    assert meaning.status()["ready"] == 0


def test_a_paper_that_fails_is_counted_with_its_reason_and_the_rest_go_on(lib, monkeypatch):
    settings.update_settings({"local_embeddings": True})
    real = embed_mod.embed_paper_sections

    def flaky(pid, **kw):
        if pid == "p:halt":
            raise RuntimeError("out of memory")
        return real(pid, **kw)

    monkeypatch.setattr(embed_mod, "embed_paper_sections", flaky)
    res = meaning.prepare()
    assert res["embedded"] == 1
    assert res["failed"] == [{"paper_id": "p:halt", "reason": "out of memory"}]
    assert (res["ready"], res["not_ready"]) == (1, 1)


def test_local_model_is_not_used_unless_switched_on(lib):
    assert embed_mod.query_embedder("m") is None
    assert embed_mod.embed_paper_sections("p:loop") is None
    assert lib.calls == 0


def test_the_model_is_loaded_once_per_name(lib, monkeypatch):
    loads = []
    monkeypatch.setattr(embed_mod, "_load_local_model", lambda name: loads.append(name) or lib)
    embed_mod.local_embedder("m")
    embed_mod.local_embedder("m")
    embed_mod.local_embedder("n")
    assert loads == ["m", "n"]


def test_a_search_finds_a_passage_that_uses_other_words(lib):
    """"repeat" shares no word with the looped-transformer paper."""
    from research_companion.qa import build_section_index
    from research_companion.rank import tokenize
    from research_companion.retrieve import rank_units

    units = build_section_index(["p:loop", "p:halt"])
    q = "repeat"
    assert rank_units(q, tokenize(q), units, k=3) == []          # words only: nothing
    settings.update_settings({"local_embeddings": True})
    meaning.prepare()
    ranked = rank_units(q, tokenize(q), units, k=3)
    assert ranked and ranked[0]["mode"] == "hybrid"
    assert ranked[0]["unit"]["paper_id"] == "p:loop"


def test_command_status_and_prepare(lib, capsys):
    assert cli_main(["embed", "--status"]) == 0
    out = capsys.readouterr().out
    assert "switched off" in out and "embed --enable" in out
    assert cli_main(["embed"]) == 1                       # off: nothing prepared
    assert "Nothing was prepared" in capsys.readouterr().err
    assert cli_main(["embed", "--enable", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["embedded"] == 2 and res["ready"] == 2
    assert cli_main(["embed", "--status"]) == 0
    assert "2 of 2 papers with text are ready." in capsys.readouterr().out


def test_lab_endpoints(lib):
    from fastapi.testclient import TestClient

    from research_companion.agents.bus import Bus
    from research_companion.lab_api import create_lab_app

    c = TestClient(create_lab_app(Bus()))
    assert c.get("/api/meaning/status").json()["enabled"] is False
    assert c.get("/api/meaning/prepare").status_code == 405        # never on a bare GET
    assert c.post("/api/meaning/prepare", json={}).json()["ran"] is False
    assert c.put("/api/settings", json={"local_embeddings": True}).status_code == 200
    res = c.post("/api/meaning/prepare", json={}).json()
    assert res["ran"] is True and res["embedded"] == 2
    assert c.get("/api/meaning/status").json()["ready"] == 2


def test_setting_must_be_a_boolean(lib):
    with pytest.raises(settings.SettingsError):
        settings.update_settings({"local_embeddings": "yes"})


def test_a_newly_added_paper_is_embedded_with_the_model_named_in_settings(lib):
    from research_companion.lab import _default_embedder

    settings.update_settings({"local_embeddings": True, "embed_model": "other/model"})
    payload = _default_embedder()("p:loop")
    assert payload["embed_model"] == "other/model"
    assert store.load_embeddings("p:loop", embed_model="other/model") is not None


def test_prepare_gives_the_loaders_own_reason_when_the_packages_do_not_fit(lib, monkeypatch):
    """Seen for real: the package was installed but one of its dependencies
    was the wrong version, and the message said to install the package."""
    settings.update_settings({"local_embeddings": True})

    def broken(name):
        raise ImportError("huggingface-hub>=0.34.0,<1.0 is required, but found huggingface-hub==2.2.0.")

    monkeypatch.setattr(embed_mod, "_load_local_model", broken)
    res = meaning.prepare()
    assert res["ran"] is False
    assert "could not be loaded" in res["reason"]
    assert "huggingface-hub==2.2.0" in res["reason"]
    assert "pip install \"research-companion" not in res["reason"]


def test_a_later_successful_load_clears_the_old_reason(lib, monkeypatch):
    def broken(name):
        raise RuntimeError("corrupt weights")

    monkeypatch.setattr(embed_mod, "_load_local_model", broken)
    assert embed_mod.local_embedder("m") is None
    assert embed_mod.local_load_error("m") == "RuntimeError: corrupt weights"
    monkeypatch.setattr(embed_mod, "_load_local_model", lambda name: lib)
    assert embed_mod.local_embedder("m") is not None
    assert embed_mod.local_load_error("m") == ""


def test_switching_it_on_is_not_reported_as_a_model_that_works(lib, monkeypatch):
    """Seen on a real machine: every paper "ready", the model unable to load,
    and the status said meaning was in use."""
    monkeypatch.setattr(embed_mod, "_LOCAL_MODELS", {})
    monkeypatch.setattr(embed_mod, "_LOAD_ERRORS", {})
    settings.update_settings({"local_embeddings": True})
    assert meaning.status()["model_state"] == "not_tried"

    def broken(model):
        raise ImportError("huggingface-hub>=0.34.0,<1.0 is required, found 2.2.0")

    monkeypatch.setattr(embed_mod, "_load_local_model", broken)
    assert embed_mod.query_embedder(embed_mod.configured_model()) is None
    st = meaning.status()
    assert st["model_state"] == "failed" and st["in_use"] is False
    assert "could not be loaded" in st["reason"] and "found 2.2.0" in st["reason"]

    monkeypatch.setattr(embed_mod, "_load_local_model", lambda model: _Model())
    assert embed_mod.local_embedder(embed_mod.configured_model()) is not None
    st = meaning.status()
    assert st["model_state"] == "loaded" and st["reason"] == ""


def test_model_state_is_empty_when_the_model_on_this_machine_is_not_the_one_in_use(lib):
    assert meaning.status()["model_state"] == ""
