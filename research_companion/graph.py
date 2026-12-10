"""Cross-paper knowledge graph construction.

Reads each paper's cached extraction, normalises entity names, deduplicates
across papers, and emits a NetworkX graph + persists to graph.json.

Schema:
    Node types:
        paper    — one node per paper, attrs: title, authors, year, source_url
        concept  — one node per unique normalised concept name across all papers
        method   — one per unique normalised method
        dataset  — one per unique normalised dataset
        claim    — one per claim text (papers usually don't share claims; rarely merged)
        result   — one per (metric, value, dataset) tuple
    Edge relations:
        contains       paper -> concept/method/dataset/claim/result
        uses           method -> dataset (when a result links them)
        cites          paper -> paper (from related_work, only when title resolves to a known paper)
        evaluates_on   paper -> dataset (via results)
        co_mentioned   concept <-> concept (when both appear in same paper, weight = paper count)
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

import networkx as nx
from networkx.readwrite import json_graph

from research_companion.prompts import extraction_prompt_sha256
from research_companion.store import (
    PaperMetadata,
    atomic_write_text,
    graph_json_path,
    list_papers,
    load_citation_polarity,
    load_extraction,
    load_sections,
    load_strength,
)

# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

def _norm(name: str) -> str:
    """Normalise an entity name to a comparison key.

    'Graph RAG' / 'graphrag' / 'GraphRAG' -> 'graphrag'
    'BM25' / 'bm25' -> 'bm25'
    """
    s = name.lower().strip()
    # "HumanEval+" is a different benchmark from "HumanEval".
    s = s.replace("+", "plus")
    s = re.sub(r"[\s\-_]+", "", s)
    s = re.sub(r"[^a-z0-9]", "", s)
    return s


def _node_id(kind: str, norm_key: str) -> str:
    return f"{kind}::{norm_key}"


# ---------------------------------------------------------------------------
# Entity resolution: one node for one thing
# ---------------------------------------------------------------------------
#
# Papers write the same thing differently: "adaptive computation time (ACT)"
# and "ACT", "looped language model" and "looped language models", "ARC" and
# "arc dataset". Keyed on the raw name, each became its own node, so papers
# that share a method or dataset were not connected through it.
#
# The rules below only fold spellings of one name together. Two different
# names for related ideas ("adaptive computation" / "adaptive compute") are
# never merged: nothing here can tell that they mean the same thing.

#: Names a model writes when a field has no value. Not entities.
_PLACEHOLDER_KEYS = frozenset({
    "na", "none", "null", "nil", "unknown", "unspecified", "notspecified",
    "notapplicable", "notreported", "notmentioned", "notstated", "various", "tbd",
})

#: "long name (SHORT)" or "SHORT (long name)".
_PAREN_RE = re.compile(r"^(.*\S)\s*\(([^()]{1,80})\)\s*$")

#: Words that say what kind of thing a dataset is, not which one.
_DATASET_SUFFIXES = ("dataset", "datasets", "benchmark", "benchmarks")


def _is_short_form(s: str) -> bool:
    """An acronym or code name: one token, short ("ACT", "MoR", "bidaf")."""
    s = s.strip()
    return bool(s) and " " not in s and len(s) <= 12


def _word_count(s: str) -> int:
    """Words in a name; "mixture-of-recursions" is three."""
    return len([w for w in re.split(r"[\s\-]+", s) if w])


def _split_alias(name: str) -> tuple[str, str]:
    """Split "long name (SHORT)" into (long name, SHORT). No alias -> (name, "")."""
    m = _PAREN_RE.match(name.strip())
    if not m:
        return name.strip(), ""
    outside, inside = m.group(1).strip(), m.group(2).strip()
    if _is_short_form(inside) and _word_count(outside) >= 2:
        return outside, inside
    if _is_short_form(outside) and _word_count(inside) >= 2:
        return inside, outside
    return name.strip(), ""


def _singular(base: str) -> str:
    """Drop a plural "s" from the last word, when that word is plain lowercase.

    "looped language models" -> "looped language model". Code names and
    acronyms ("MAWPS", "ASDiv") are left alone: their last letter is part of
    the name.
    """
    words = base.split()
    if not words:
        return base
    last = words[-1]
    if (len(last) >= 5 and last.islower() and last.isalpha() and last.endswith("s")
            and not last.endswith(("ss", "us", "is"))):
        words[-1] = last[:-1]
    return " ".join(words)


def entity_key(kind: str, name: str) -> tuple[str, str]:
    """The key an entity name is merged on, and its short form if it gave one.

    Returns ``("", "")`` for a name that is not an entity (empty, or a
    placeholder such as "n/a").
    """
    base, alias = _split_alias(name)
    if kind == "dataset":
        words = base.split()
        if len(words) >= 2 and words[-1].lower() in _DATASET_SUFFIXES:
            base = " ".join(words[:-1])
    key = _norm(_singular(base))
    if not key or key in _PLACEHOLDER_KEYS:
        return "", ""
    alias_key = _norm(alias) if len(alias) >= 2 else ""
    return key, ("" if alias_key == key else alias_key)


def _short_form_index(extractions: list[dict]) -> dict[tuple[str, str], str]:
    """Map (kind, short form) to the long name it stands for.

    Only a short form that was written next to exactly one long name is
    listed. "ACT" introduced as "adaptive computation time (ACT)" in one paper
    then lets a bare "ACT" in another join the same node. A short form seen
    with two different long names is ambiguous and is left out.
    """
    seen: dict[tuple[str, str], set[str]] = defaultdict(set)
    for ext in extractions:
        for kind, field in (("concept", "concepts"), ("method", "methods"),
                            ("dataset", "datasets")):
            for item in ext.get(field, []) or []:
                if not isinstance(item, dict):
                    continue
                key, alias = entity_key(kind, _safe_str(item.get("name")))
                if key and alias:
                    seen[(kind, alias)].add(key)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def _safe_str(v: Any) -> str:
    return str(v) if v is not None else ""


# ---------------------------------------------------------------------------
# Graph construction
# ---------------------------------------------------------------------------

def build_graph(papers: list[PaperMetadata] | None = None) -> nx.Graph:
    """Build the cross-paper knowledge graph from cached extractions.

    If `papers` is None, loads all papers from the store.
    Papers without a cached extraction (matching the current prompt SHA) are skipped
    with a printed warning.
    """
    G: nx.Graph = nx.Graph()
    papers = papers if papers is not None else list_papers()
    prompt_sha = extraction_prompt_sha256()

    # Canonical display name per (kind, key): the first spelling seen.
    canonical: dict[tuple[str, str], str] = {}
    # Every spelling seen for a node, so the others can be shown as aliases.
    spellings: dict[str, set[str]] = defaultdict(set)

    # Track which papers mention which concept (for co_mentioned edges).
    concept_to_papers: dict[str, set[str]] = defaultdict(set)

    skipped: list[str] = []
    loaded: list[tuple[PaperMetadata, dict]] = []
    for meta in papers:
        ext = load_extraction(meta.paper_id, prompt_sha=prompt_sha)
        if ext is None:
            skipped.append(meta.paper_id)
        else:
            loaded.append((meta, ext))

    short_forms = _short_form_index([ext for _meta, ext in loaded])

    def resolve(kind: str, name: str) -> str | None:
        """The node id for an entity name, or None when it names nothing."""
        key, _alias = entity_key(kind, name)
        if not key:
            return None
        # A bare short form joins the long name it was introduced with.
        key = short_forms.get((kind, key), key)
        nid = _node_id(kind, key)
        canonical.setdefault((kind, key), name.strip())
        spellings[nid].add(name.strip())
        return nid

    for meta, ext in loaded:
        # Paper node.
        paper_attrs: dict[str, Any] = dict(
            kind="paper",
            label=meta.title,
            authors=meta.authors,
            year=meta.year,
            source_url=meta.source_url,
        )
        # Optional: sections enrichment.
        sections_payload = load_sections(meta.paper_id)
        if sections_payload is not None:
            paper_attrs["sections"] = [
                {"id": s["section_id"], "title": s["title"], "level": s["level"]}
                for s in sections_payload.get("sections", [])
            ]
        # Optional: strength enrichment.
        strength_payload = load_strength(meta.paper_id)
        if strength_payload is not None:
            paper_attrs["strength_band"] = strength_payload.get("band", "")
            paper_attrs["strength_color"] = strength_payload.get("color", "")
        G.add_node(meta.paper_id, **paper_attrs)

        # Concepts, methods, datasets: one node per thing, however it is spelled.
        for kind, field, text_attr in (("concept", "concepts", "definition"),
                                       ("method", "methods", "description"),
                                       ("dataset", "datasets", "description")):
            for item in ext.get(field, []):
                name = _safe_str(item.get("name"))
                nid = resolve(kind, name) if name else None
                if nid is None:
                    continue
                text = _safe_str(item.get(text_attr))
                if G.has_node(nid):
                    # Keep the first description that says something.
                    if text and not G.nodes[nid].get(text_attr):
                        G.nodes[nid][text_attr] = text
                else:
                    G.add_node(nid, kind=kind,
                               label=canonical[(kind, nid.split("::", 1)[1])],
                               **{text_attr: text})
                G.add_edge(meta.paper_id, nid, relation="contains",
                           section=item.get("section", None))
                if kind == "concept":
                    concept_to_papers[nid].add(meta.paper_id)

        # Claims (rarely shared across papers; we still merge by exact text).
        for cl in ext.get("claims", []):
            text = _safe_str(cl.get("text")).strip()
            if not text:
                continue
            key = _norm(text)[:64]  # hash-ish key on the text
            if not key:
                continue
            nid = _node_id("claim", key)
            G.add_node(nid, kind="claim", label=text[:120], full_text=text)
            G.add_edge(meta.paper_id, nid, relation="contains",
                       section=cl.get("section", None))

        # Results — link paper to dataset (evaluates_on) and method (uses) when possible.
        for r in ext.get("results", []):
            metric = _safe_str(r.get("metric"))
            value = _safe_str(r.get("value"))
            dataset = _safe_str(r.get("dataset"))
            if not (metric and value):
                continue
            # A result "on n/a" is a result with no dataset, not a dataset.
            ds_nid = resolve("dataset", dataset) if dataset else None
            if ds_nid is None:
                dataset = ""
            elif not G.has_node(ds_nid):
                # Result references a dataset not in the datasets list — add as a stub.
                G.add_node(ds_nid, kind="dataset",
                           label=canonical[("dataset", ds_nid.split("::", 1)[1])],
                           description="")
            result_nid = _node_id("result", _norm(f"{metric}-{value}-{dataset}"))
            G.add_node(
                result_nid,
                kind="result",
                label=f"{metric}={value}" + (f" on {dataset}" if dataset else ""),
                metric=metric,
                value=value,
                dataset=dataset,
            )
            G.add_edge(meta.paper_id, result_nid, relation="contains",
                       section=r.get("section", None))
            if ds_nid:
                if not G.has_edge(meta.paper_id, ds_nid):
                    G.add_edge(meta.paper_id, ds_nid, relation="evaluates_on")
                G.add_edge(result_nid, ds_nid, relation="on")

        # related_work -> cites edges (only when the cited title resolves to a known paper title).
        # In v0.1 we use a fuzzy check: lowercased substring match on existing paper titles.
        polarity_map = load_citation_polarity(meta.paper_id)
        for ref in ext.get("related_work", []):
            ref_str = _safe_str(ref).strip()
            if not ref_str:
                continue
            target = _resolve_citation(ref_str, papers)
            if target is not None and target != meta.paper_id:
                attrs = {"relation": "cites", "citing": meta.paper_id}
                pol = polarity_map.get(ref_str)
                if isinstance(pol, dict) and pol.get("polarity"):
                    attrs["polarity"] = pol["polarity"]
                    if pol.get("verified") and pol.get("evidence_quote"):
                        attrs["evidence"] = pol["evidence_quote"]
                G.add_edge(meta.paper_id, target, **attrs)

    # Entity provenance (additive): attach the sorted set of contributing
    # paper_ids + count to every entity node, derived from its contains-edges.
    # Node ids and existing attrs/edges are untouched.
    entity_papers: dict[str, set[str]] = defaultdict(set)
    for u, v, d in G.edges(data=True):
        # A dataset known only from a result has an evaluates_on edge and no
        # contains edge. It still came from that paper.
        if d.get("relation") not in ("contains", "evaluates_on"):
            continue
        # contains edges run paper -> entity; find the paper endpoint.
        if G.nodes[u].get("kind") == "paper":
            paper_node, entity_node = u, v
        elif G.nodes[v].get("kind") == "paper":
            paper_node, entity_node = v, u
        else:
            continue
        entity_papers[entity_node].add(paper_node)
    for nid, pids in entity_papers.items():
        G.nodes[nid]["papers"] = sorted(pids)
        G.nodes[nid]["paper_count"] = len(pids)

    # Other spellings folded into each node, so a merge is visible, not silent.
    for nid, names in spellings.items():
        if not G.has_node(nid):
            continue
        others = sorted(names - {G.nodes[nid].get("label")}, key=str.lower)
        if others:
            G.nodes[nid]["aliases"] = others

    _add_bibliography_citations(G, [meta for meta, _ext in loaded])
    _add_shared_entity_links(G)
    _add_similar_name_links(G)

    # co_mentioned edges: when 2 concepts share >= 2 papers.
    concept_ids = list(concept_to_papers.keys())
    for i, a in enumerate(concept_ids):
        for b in concept_ids[i + 1:]:
            shared = concept_to_papers[a] & concept_to_papers[b]
            if len(shared) >= 2:
                G.add_edge(a, b, relation="co_mentioned", weight=len(shared))

    if skipped:
        print(f"[research-companion] skipped {len(skipped)} papers without cached extraction "
              f"(run `research-companion build` after `research-companion add` to extract first)")

    return G


# ---------------------------------------------------------------------------
# Links between papers
# ---------------------------------------------------------------------------

_ENTITY_KINDS = ("concept", "method", "dataset")

#: Two papers are linked when they have at least this many entities in common.
#: One shared benchmark is too common to mean much.
_MIN_SHARED_ENTITIES = 2

#: How many shared names an edge carries for display.
_MAX_SHARED_SHOWN = 8


def _add_bibliography_citations(G: nx.Graph, papers: list[PaperMetadata]) -> None:
    """Add a ``cites`` edge wherever one library paper's reference list names another.

    The extraction's related-work strings are author-year labels ("Graves
    2016") that rarely resolve to a title, so a library whose papers cite each
    other heavily showed no paper-to-paper edge at all. The reference list in
    the paper's text has identifiers and full titles.

    A match needs an identifier (arXiv id, DOI) or the library paper's whole
    title inside the entry. Nothing looser: an edge here says "A cites B".
    """
    from research_companion.citations_coverage import _MIN_CONTAINMENT_TITLE
    from research_companion.refcheck.matching import normalize_title
    from research_companion.refcheck.parse import references_from_text
    from research_companion.store import load_text, make_arxiv_id

    by_id = {p.paper_id.lower(): p.paper_id for p in papers}
    titles = [(normalize_title(p.title or ""), p.paper_id) for p in papers]
    titles = [(t, pid) for t, pid in titles if len(t) >= _MIN_CONTAINMENT_TITLE]

    for meta in papers:
        try:
            refs, _unparsed = references_from_text(load_text(meta.paper_id) or "")
        except Exception:  # noqa: BLE001 - one unreadable paper must not stop the build
            continue
        for ref in refs:
            target, how = None, ""
            if ref.arxiv_id:
                target, how = by_id.get(make_arxiv_id(ref.arxiv_id).lower()), "arxiv_id"
            if target is None and ref.doi:
                target, how = by_id.get(f"doi:{ref.doi}".lower()), "doi"
            if target is None:
                raw = normalize_title(ref.raw or "")
                target, how = next(((pid, "title") for t, pid in titles if t in raw),
                                   (None, ""))
            if target is None or target == meta.paper_id or not G.has_node(target):
                continue
            G.add_edge(meta.paper_id, target, relation="cites",
                       citing=meta.paper_id, matched_by=how)


def _add_shared_entity_links(G: nx.Graph) -> None:
    """Link two papers that have several concepts, methods or datasets in common.

    The names they share are kept on the edge, so the link can say why it is
    there. Two papers that already have a ``cites`` edge keep it and gain the
    shared names.
    """
    shared: dict[tuple[str, str], list[str]] = defaultdict(list)
    for _nid, data in G.nodes(data=True):
        if data.get("kind") not in _ENTITY_KINDS:
            continue
        pids = data.get("papers") or []
        for i, a in enumerate(pids):
            for b in pids[i + 1:]:
                shared[(a, b)].append(_safe_str(data.get("label")))
    for (a, b), labels in shared.items():
        if len(labels) < _MIN_SHARED_ENTITIES:
            continue
        labels = sorted(labels, key=str.lower)
        attrs = {"shared": labels[:_MAX_SHARED_SHOWN], "shared_count": len(labels)}
        if G.has_edge(a, b):
            G.edges[a, b].update(attrs)
        else:
            G.add_edge(a, b, relation="shares", weight=len(labels), **attrs)


#: Words that carry no meaning when two names are compared.
_NAME_STOPWORDS = frozenset({
    "of", "the", "a", "an", "and", "for", "in", "on", "with", "to", "by",
    "based", "level", "wise",
})

#: Names are compared on the first letters of each word, so "recurrence" and
#: "recurrent", "computation" and "compute" count as the same word.
_STEM_LENGTH = 6

#: Share of words two names must have in common to be linked.
_SIMILAR_NAME_THRESHOLD = 0.6


def _name_stems(label: str) -> frozenset[str]:
    base, _alias = _split_alias(label)
    words = [w for w in re.split(r"[^a-z0-9]+", base.lower())
             if w and w not in _NAME_STOPWORDS]
    return frozenset(w[:_STEM_LENGTH] for w in words)


def _add_similar_name_links(G: nx.Graph) -> None:
    """Link entities whose names are nearly the same, without merging them.

    "adaptive computation" in one paper and "adaptive compute" in another are
    probably one idea, and a concept and a method can carry the same name.
    Nothing here can confirm that, so the two stay separate nodes and get a
    ``similar_name`` edge: a hint to look, not a claim that they are the same.
    """
    stems = {nid: _name_stems(_safe_str(d.get("label")))
             for nid, d in G.nodes(data=True) if d.get("kind") in _ENTITY_KINDS}
    by_stem: dict[str, list[str]] = defaultdict(list)
    for nid, st in stems.items():
        for s in st:
            by_stem[s].append(nid)
    seen: set[tuple[str, str]] = set()
    for nids in by_stem.values():
        for i, a in enumerate(nids):
            for b in nids[i + 1:]:
                pair = (a, b) if a < b else (b, a)
                if pair in seen:
                    continue
                seen.add(pair)
                sa, sb = stems[a], stems[b]
                common = len(sa & sb)
                score = common / len(sa | sb)
                same = sa == sb
                if not same and (common < 2 or score < _SIMILAR_NAME_THRESHOLD):
                    continue
                if not G.has_edge(a, b):
                    G.add_edge(a, b, relation="similar_name", weight=round(score, 2))


def _resolve_citation(ref: str, papers: list[PaperMetadata]) -> str | None:
    """Best-effort resolution of a related_work string to a paper_id in our store.

    v0.1 strategy: lowercased substring containment in either direction. Cheap and OK.
    Returns None if no match.
    """
    ref_l = ref.lower()
    for p in papers:
        title_l = (p.title or "").lower()
        if not title_l:
            continue
        if title_l in ref_l or ref_l in title_l:
            return p.paper_id
    return None


# ---------------------------------------------------------------------------
# Section subgraph helper
# ---------------------------------------------------------------------------

def serialize_graph(G: nx.Graph, *, seq: int = 0) -> dict:
    """Serialize a NetworkX graph to the canonical node/edge wire format.

    Returns::

        {
            "seq":   int,
            "nodes": [{"id", "kind", "label", "sections", "strength", "attrs"}, ...],
            "edges": [{"from", "to", "relation", "weight"}, ...],
        }

    This is the shared serializer used by GET /api/graph (lab_api) and
    views.view_graph (views.py).  Moving it to graph.py avoids import cycles
    (graph.py imports neither lab_api nor views; both can import graph freely).
    """
    from research_companion import store as _store

    nodes = []
    for nid, data in G.nodes(data=True):
        kind = data.get("kind", "")
        attrs = {k: v for k, v in data.items()
                 if k not in ("kind", "label", "strength_band", "strength_color")}

        # sections attr: paper nodes use the store; entity nodes derive from
        # contains-edges in G.
        if kind == "paper":
            sections_payload = _store.load_sections(nid)
            if sections_payload is not None:
                sec_ids = [s["section_id"] for s in sections_payload.get("sections", [])]
            else:
                sec_ids = []
        else:
            sec_ids_set: set[str] = set()
            for neighbor in G.neighbors(nid):
                edge_data = G.edges[neighbor, nid]
                if edge_data.get("relation") == "contains":
                    sec_val = edge_data.get("section")
                    if sec_val:
                        sec_ids_set.add(sec_val)
            sec_ids = sorted(sec_ids_set)

        # strength attr for paper nodes
        strength = None
        if kind == "paper":
            band = data.get("strength_band")
            color = data.get("strength_color")
            if band or color:
                strength = {"band": band or "", "color": color or ""}
            else:
                sp = _store.load_strength(nid)
                if sp is not None:
                    strength = {
                        "band": sp.get("band", ""),
                        "color": sp.get("color", ""),
                    }

        nodes.append({
            "id": nid,
            "kind": kind,
            "label": data.get("label", nid),
            "sections": sec_ids,
            "strength": strength,
            "attrs": attrs,
        })

    edges = []
    for u, v, edata in G.edges(data=True):
        edge = {
            "from": u,
            "to": v,
            "relation": edata.get("relation", ""),
            "weight": edata.get("weight", 1),
        }
        # Why two papers are linked: who cites whom, and what they share.
        for key in ("citing", "matched_by", "shared", "shared_count"):
            if edata.get(key):
                edge[key] = edata[key]
        if edata.get("polarity"):
            edge["polarity"] = edata["polarity"]
        if edata.get("evidence"):
            edge["evidence"] = edata["evidence"]
        edges.append(edge)

    return {"seq": seq, "nodes": nodes, "edges": edges}


def section_subgraph(G: nx.Graph, paper_id: str, section_id: str) -> nx.Graph:
    """Return a subgraph copy with the paper node + neighbours whose contains-edge
    from this paper carries section == section_id, plus all edges among included nodes.

    - Unknown paper_id -> empty graph.
    - Unknown / no-match section_id -> graph with just the paper node (if present).
    """
    if paper_id not in G.nodes:
        return nx.Graph()

    included = {paper_id}
    for nbr in G.neighbors(paper_id):
        edge_data = G.edges[paper_id, nbr]
        if edge_data.get("relation") == "contains" and edge_data.get("section") == section_id:
            included.add(nbr)

    return G.subgraph(included).copy()


# ---------------------------------------------------------------------------
# Graph delta helper
# ---------------------------------------------------------------------------

def graph_delta(old: nx.Graph, new: nx.Graph) -> dict:
    """Return nodes and edges present in *new* but not in *old*.

    Returns:
        {
            "nodes_added": [{"id", "kind", "label"}, ...],  # sorted by id
            "edges_added": [{"source", "target", "relation"}, ...],  # sorted by (source, target, relation)
        }

    Node identity: node id string.
    Edge identity: frozenset({u, v}) + relation attribute value.
    """
    old_node_ids: set[str] = set(old.nodes())
    new_node_ids: set[str] = set(new.nodes())

    added_node_ids = sorted(new_node_ids - old_node_ids)
    nodes_added = [
        {
            "id": nid,
            "kind": new.nodes[nid].get("kind", ""),
            "label": new.nodes[nid].get("label", ""),
        }
        for nid in added_node_ids
    ]

    # Build set of (frozenset, relation) for old edges.
    old_edge_keys: set[tuple[frozenset, str]] = {
        (frozenset((u, v)), d.get("relation", ""))
        for u, v, d in old.edges(data=True)
    }

    edges_added_raw = []
    for u, v, d in new.edges(data=True):
        relation = d.get("relation", "")
        key = (frozenset((u, v)), relation)
        if key not in old_edge_keys:
            edges_added_raw.append((u, v, relation))

    # Deterministic sort: by (source, target, relation).
    edges_added_raw.sort(key=lambda t: (t[0], t[1], t[2]))
    edges_added = [
        {"source": u, "target": v, "relation": rel}
        for u, v, rel in edges_added_raw
    ]

    return {"nodes_added": nodes_added, "edges_added": edges_added}


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

#: Raised when what build_graph produces changes, so a graph saved by an
#: older version is rebuilt on the next read. 2: merged spellings, citations
#: read from reference lists, shared-entity and similar-name links.
GRAPH_SCHEMA = 2


def save_graph(G: nx.Graph, path=None) -> None:
    p = path or graph_json_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    G.graph["schema"] = GRAPH_SCHEMA
    try:
        data = json_graph.node_link_data(G, edges="links")
    except TypeError:
        # Older networkx (<3.4) doesn't support the `edges` kwarg.
        data = json_graph.node_link_data(G)
    atomic_write_text(p, json.dumps(data, indent=2, ensure_ascii=False))


def load_graph(path=None) -> nx.Graph:
    p = path or graph_json_path()
    if p is None or not p.exists():
        return nx.Graph()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, ValueError):
        # Corrupt/legacy graph.json: degrade to an empty graph rather than raise.
        # The ingest graph stage uses this only as the delta baseline, so an
        # empty baseline is safe (the graph is rebuilt from extractions anyway).
        return nx.Graph()
    # networkx >= 3.6 writes an "edges" key by default; our writer pins "links",
    # but tolerate either so stores written by other tool versions still load.
    edges_key = "links" if "links" in data else "edges"
    try:
        G = json_graph.node_link_graph(data, edges=edges_key)
    except TypeError:
        G = json_graph.node_link_graph(data)
    if path is None and G.number_of_nodes() and G.graph.get("schema", 1) < GRAPH_SCHEMA:
        # Saved by an older version. Rebuilding reads only the cached
        # extractions and the papers' text: no model call, nothing leaves the
        # machine. Without this an existing library would keep its old graph
        # until the next paper was added.
        try:
            rebuilt = build_graph()
            save_graph(rebuilt)
            return rebuilt
        except Exception:  # noqa: BLE001 - an old graph is better than none
            return G
    return G


def graph_stats(G: nx.Graph) -> dict[str, int]:
    by_kind: dict[str, int] = defaultdict(int)
    for _, data in G.nodes(data=True):
        by_kind[data.get("kind", "unknown")] += 1
    by_relation: dict[str, int] = defaultdict(int)
    by_cites_polarity: dict[str, int] = defaultdict(int)
    for _, _, d in G.edges(data=True):
        rel = d.get("relation", "unknown")
        by_relation[rel] += 1
        if rel == "cites" and d.get("polarity"):
            by_cites_polarity[d["polarity"]] += 1
    return {
        "nodes_total": G.number_of_nodes(),
        "edges_total": G.number_of_edges(),
        **{f"node_{k}": v for k, v in by_kind.items()},
        **{f"edge_{k}": v for k, v in by_relation.items()},
        **{f"edge_cites_{k}": v for k, v in by_cites_polarity.items()},
    }
