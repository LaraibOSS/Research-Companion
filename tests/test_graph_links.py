"""One node per thing, and links between papers.

Measured on a real 16-paper library before this change: 303 entity nodes of
which 12 were shared between papers, no edge from one paper to another, and
the graph drawn as 16 separate stars. After: every paper is reachable from
every other, through 52 citations read from the papers' reference lists and
5 shared-entity links.
"""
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


# -- similar names are linked, not merged --------------------------------------------

def _relation(G, a: str, b: str) -> str | None:
    return G.edges[a, b].get("relation") if G.has_edge(a, b) else None


def test_nearly_the_same_name_gets_a_link():
    _seed("arxiv:1", "Paper One", concepts=_named("adaptive computation"))
    _seed("arxiv:2", "Paper Two", concepts=_named("adaptive compute"))
    G = graph.build_graph()
    assert _relation(G, "concept::adaptivecomputation", "concept::adaptivecompute") == "similar_name"


def test_a_concept_and_a_method_with_one_name_are_linked():
    _seed("arxiv:1", "Paper One", concepts=_named("CoTFormer"), methods=_named("cotformer"))
    G = graph.build_graph()
    assert _relation(G, "concept::cotformer", "method::cotformer") == "similar_name"


def test_one_word_in_common_is_not_enough():
    _seed("arxiv:1", "Paper One", methods=_named("expert-choice routing", "token-choice routing"),
          datasets=_named("ARC-AGI-1", "ARC-AGI-2"))
    G = graph.build_graph()
    assert not [1 for *_e, d in G.edges(data=True) if d.get("relation") == "similar_name"]


# -- links between papers ------------------------------------------------------------

_BIB = """Introduction
Some text.

References
A. Graves. Adaptive Computation Time for Recurrent Neural Networks. arXiv:1603.08983 , 2016.
M. Dehghani, S. Gouws, O. Vinyals. Universal Transformers. ICLR , 2019.
K. Cobbe et al. Training Verifiers to Solve Math Word Problems. NeurIPS , 2021.
"""


def test_a_reference_with_an_identifier_becomes_a_citation_edge():
    _seed("local:draft", "My Draft", text=_BIB)
    _seed("arxiv:1603.08983", "Adaptive Computation Time for Recurrent Neural Networks")
    G = graph.build_graph()
    edge = G.edges["local:draft", "arxiv:1603.08983"]
    assert edge["relation"] == "cites"
    assert edge["citing"] == "local:draft" and edge["matched_by"] == "arxiv_id"


def test_a_reference_carrying_the_whole_title_becomes_a_citation_edge():
    _seed("local:draft", "My Draft", text=_BIB)
    _seed("doi:10.1/x", "Training Verifiers to Solve Math Word Problems")
    edge = graph.build_graph().edges["local:draft", "doi:10.1/x"]
    assert edge["relation"] == "cites" and edge["matched_by"] == "title"


def test_a_short_title_inside_a_reference_is_not_a_citation():
    _seed("local:draft", "My Draft", text=_BIB)
    _seed("doi:10.1/y", "Transformers")
    assert not graph.build_graph().has_edge("local:draft", "doi:10.1/y")


def test_a_paper_does_not_cite_itself():
    _seed("arxiv:1603.08983", "Adaptive Computation Time for Recurrent Neural Networks",
          text=_BIB)
    G = graph.build_graph()
    assert not G.has_edge("arxiv:1603.08983", "arxiv:1603.08983")


def test_papers_with_two_entities_in_common_are_linked_and_the_edge_says_which():
    _seed("arxiv:1", "Paper One", datasets=_named("GSM8K", "MMLU", "SVAMP"))
    _seed("arxiv:2", "Paper Two", datasets=_named("gsm8k", "MMLU"))
    edge = graph.build_graph().edges["arxiv:1", "arxiv:2"]
    assert edge["relation"] == "shares" and edge["weight"] == 2
    assert edge["shared"] == ["GSM8K", "MMLU"] and edge["shared_count"] == 2


def test_one_entity_in_common_is_not_a_link():
    _seed("arxiv:1", "Paper One", datasets=_named("GSM8K"))
    _seed("arxiv:2", "Paper Two", datasets=_named("GSM8K"))
    assert not graph.build_graph().has_edge("arxiv:1", "arxiv:2")


def test_a_citation_edge_also_carries_what_the_two_papers_share():
    _seed("local:draft", "My Draft", text=_BIB, datasets=_named("GSM8K", "MMLU"))
    _seed("arxiv:1603.08983", "Adaptive Computation Time for Recurrent Neural Networks",
          datasets=_named("GSM8K", "MMLU"))
    edge = graph.build_graph().edges["local:draft", "arxiv:1603.08983"]
    assert edge["relation"] == "cites" and edge["shared_count"] == 2


def test_the_reason_for_a_paper_link_reaches_the_browser():
    _seed("local:draft", "My Draft", text=_BIB, datasets=_named("GSM8K", "MMLU"))
    _seed("arxiv:1603.08983", "Adaptive Computation Time for Recurrent Neural Networks",
          datasets=_named("GSM8K", "MMLU"))
    wire = graph.serialize_graph(graph.build_graph())
    edge = next(e for e in wire["edges"] if e["relation"] == "cites")
    assert edge["citing"] == "local:draft" and edge["matched_by"] == "arxiv_id"
    assert edge["shared"] == ["GSM8K", "MMLU"]
    node = next(n for n in wire["nodes"] if n["id"] == "dataset::gsm8k")
    assert node["attrs"]["papers"] == ["arxiv:1603.08983", "local:draft"]


# -- a graph saved by an older version ------------------------------------------------

def test_a_graph_saved_by_an_older_version_is_rebuilt_on_read():
    import json

    _seed("local:draft", "My Draft", text=_BIB)
    _seed("arxiv:1603.08983", "Adaptive Computation Time for Recurrent Neural Networks")
    old = {"directed": False, "multigraph": False, "graph": {},
           "nodes": [{"id": "local:draft", "kind": "paper", "label": "My Draft"}], "links": []}
    store.graph_json_path().write_text(json.dumps(old), encoding="utf-8")

    G = graph.load_graph()
    assert G.has_edge("local:draft", "arxiv:1603.08983")
    saved = json.loads(store.graph_json_path().read_text(encoding="utf-8"))
    assert saved["graph"]["schema"] == graph.GRAPH_SCHEMA


def test_a_current_graph_is_read_as_saved():
    import networkx as nx

    _seed("arxiv:1", "Paper One")
    G = nx.Graph()
    G.add_node("only:this", kind="paper", label="Saved by hand")
    graph.save_graph(G)
    assert list(graph.load_graph().nodes) == ["only:this"]


def test_a_graph_at_another_path_is_never_rebuilt(tmp_path):
    import json

    _seed("arxiv:1", "Paper One")
    path = tmp_path / "other.json"
    path.write_text(json.dumps({"directed": False, "multigraph": False, "graph": {},
                                "nodes": [{"id": "x", "kind": "paper"}], "links": []}),
                    encoding="utf-8")
    assert list(graph.load_graph(path).nodes) == ["x"]
