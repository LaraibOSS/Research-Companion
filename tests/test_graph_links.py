"""One node per thing: spellings of one name are folded together."""
from __future__ import annotations

from research_companion import graph, prompts, store


def _seed(paper_id: str, title: str, *, text: str = "", **fields) -> None:
    store.PaperMetadata(paper_id=paper_id, title=title, authors=["A. Author"], year=2024,
                        added_at="2026-01-01T00:00:00").save()
    ext = {"concepts": [], "methods": [], "datasets": [], "claims": [], "results": [],
           "related_work": []}
    ext.update(fields)
    store.save_extraction(paper_id, ext, prompt_sha=prompts.extraction_prompt_sha256())
    if text:
        store.save_text(paper_id, text)


def _named(*names: str) -> list[dict]:
    return [{"name": n} for n in names]


def _kind(G, kind: str) -> dict[str, dict]:
    return {d["label"]: d for _n, d in G.nodes(data=True) if d.get("kind") == kind}


# -- one node per thing --------------------------------------------------------------

def test_a_short_form_in_brackets_does_not_make_a_second_node():
    _seed("arxiv:1", "Paper One", methods=_named("adaptive computation time (ACT)"))
    _seed("arxiv:2", "Paper Two", methods=_named("Adaptive Computation Time"))
    methods = _kind(graph.build_graph(), "method")
    assert list(methods) == ["adaptive computation time (ACT)"]
    assert methods["adaptive computation time (ACT)"]["paper_count"] == 2


def test_a_bare_short_form_joins_the_long_name_it_was_introduced_with():
    _seed("arxiv:1", "Paper One", methods=_named("mixture-of-recursions (MoR)"))
    _seed("arxiv:2", "Paper Two", methods=_named("MoR"))
    methods = _kind(graph.build_graph(), "method")
    assert len(methods) == 1
    assert next(iter(methods.values()))["papers"] == ["arxiv:1", "arxiv:2"]


def test_a_short_form_that_stands_for_two_long_names_is_not_merged():
    _seed("arxiv:1", "Paper One", datasets=_named("AI2 Reasoning Challenge (ARC)"))
    _seed("arxiv:2", "Paper Two", datasets=_named("Abstraction and Reasoning Corpus (ARC)"))
    _seed("arxiv:3", "Paper Three", datasets=_named("ARC"))
    assert len(_kind(graph.build_graph(), "dataset")) == 3


def test_the_long_form_inside_the_brackets_is_handled_too():
    _seed("arxiv:1", "Paper One", methods=_named("DGEM (decomposed graph entailment model)"))
    _seed("arxiv:2", "Paper Two", methods=_named("decomposed graph entailment model"))
    assert len(_kind(graph.build_graph(), "method")) == 1


def test_a_plural_is_the_same_thing():
    _seed("arxiv:1", "Paper One", concepts=_named("looped language model"))
    _seed("arxiv:2", "Paper Two", concepts=_named("looped language models"))
    concepts = _kind(graph.build_graph(), "concept")
    assert list(concepts) == ["looped language model"]
    assert concepts["looped language model"]["aliases"] == ["looped language models"]


def test_a_code_name_ending_in_s_is_not_treated_as_a_plural():
    assert graph.entity_key("dataset", "MAWPS")[0] != graph.entity_key("dataset", "MAWP")[0]
    assert graph.entity_key("concept", "analysis")[0] == "analysis"


def test_the_word_dataset_after_a_name_is_dropped():
    _seed("arxiv:1", "Paper One", datasets=_named("GSM8K"))
    _seed("arxiv:2", "Paper Two", datasets=_named("GSM8K dataset"))
    assert len(_kind(graph.build_graph(), "dataset")) == 1


def test_a_plus_sign_is_part_of_the_name():
    _seed("arxiv:1", "Paper One", datasets=_named("HumanEval", "HumanEval+"))
    assert len(_kind(graph.build_graph(), "dataset")) == 2


def test_a_placeholder_is_not_an_entity():
    _seed("arxiv:1", "Paper One", datasets=_named("n/a", "None", "GSM8K"),
          results=[{"metric": "accuracy", "value": "91", "dataset": "N/A"}])
    G = graph.build_graph()
    assert list(_kind(G, "dataset")) == ["GSM8K"]
    assert [d["label"] for d in _kind(G, "result").values()] == ["accuracy=91"]


def test_two_different_names_are_never_merged():
    _seed("arxiv:1", "Paper One", concepts=_named("adaptive computation"))
    _seed("arxiv:2", "Paper Two", concepts=_named("adaptive compute"))
    assert len(_kind(graph.build_graph(), "concept")) == 2


def test_a_dataset_known_only_from_a_result_still_names_its_paper():
    _seed("arxiv:1", "Paper One",
          results=[{"metric": "accuracy", "value": "50", "dataset": "AIME24"}])
    data = _kind(graph.build_graph(), "dataset")["AIME24"]
    assert data["papers"] == ["arxiv:1"] and data["paper_count"] == 1
