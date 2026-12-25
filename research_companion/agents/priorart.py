"""PriorArtAgent: find and map related work for the paper."""
from __future__ import annotations

import asyncio
import math
import re

from research_companion.agents import events
from research_companion.agents.base import Agent, AgentContext, AgentResult


def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())


def _arxiv_key(value: str | None) -> str:
    """An arXiv id without its prefix or version, or "" when it is not one."""
    m = re.fullmatch(r"(?:arxiv:)?(\d{4}\.\d{4,5})(?:v\d+)?", (value or "").strip().lower())
    return m.group(1) if m else ""


def split_prior_art(found: list, *, title: str, paper_id: str, year: int | None):
    """Sort search results into prior art, the paper itself, and later work.

    A published paper is in the catalogues it is searched in, so the search
    returns it; left in, it "anticipates" its own contributions. A result is
    the paper when it carries the paper's arXiv id, or when the two titles are
    the same once case and punctuation are removed. A longer or shorter title
    is a different paper.

    Work dated after the paper's year did not come before it. Work from the
    same year is kept, because the year alone cannot say which came first,
    and so is undated work. Without the paper's year nothing is cut.

    Returns ``(kept, n_self, n_later)``.
    """
    own_title, own_arxiv = _title_key(title), _arxiv_key(paper_id)
    kept, n_self, n_later = [], 0, 0
    for p in found:
        p_arxiv = _arxiv_key(getattr(p, "arxiv_id", None))
        same_id = bool(own_arxiv) and p_arxiv == own_arxiv
        same_title = bool(own_title) and _title_key(getattr(p, "title", "")) == own_title
        # Two different arXiv ids are two papers, even under one title.
        if same_id or (same_title and not (own_arxiv and p_arxiv)):
            n_self += 1
            continue
        p_year = getattr(p, "year", None)
        if year is not None and isinstance(p_year, int) and p_year > year:
            n_later += 1
            continue
        kept.append(p)
    return kept, n_self, n_later


#: How many related papers are handed on, and how many each search asks for.
KEEP = 15
PER_SEARCH = 25
#: The title with the main concepts, the title alone, then each main concept.
MAX_CONCEPT_SEARCHES = 2


def searches_for(title: str, concepts: list[str]) -> list[str]:
    """The searches to run for a paper, most specific first, without repeats.

    One long search of the title and three concepts returned what matched the
    commonest words: general surveys came first. A short search on one of
    the paper's own ideas finds the work on that idea.
    """
    named = [c.strip() for c in concepts if c and c.strip()]
    wanted = [" ".join([title] + named[:3]).strip(), title.strip()]
    wanted += [c for c in named[:MAX_CONCEPT_SEARCHES] if len(c.split()) >= 2]
    out, seen = [], set()
    for q in wanted:
        if q and _title_key(q) and _title_key(q) not in seen:
            seen.add(_title_key(q))
            out.append(q)
    return out


def _words(text: str) -> set[str]:
    from research_companion.rank import STOPWORDS

    return {w for w in re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split()
            if len(w) >= 3 and w not in STOPWORDS}


#: The title says what the paper is about; one concept is one idea in it.
TITLE_WEIGHT = 2.0


def rank_by_shared_terms(papers: list, title: str, concepts: list[str]) -> list[tuple[float, object]]:
    """Order search results by how much of the paper's own wording they share.

    The paper is its title and its main concepts, each taken as one idea. A
    result scores, for each idea, the share of that idea's words found in its
    title and abstract, and the ideas are averaged with the title counted
    twice. So a result that shares every word of one concept and nothing
    else ("entropy-regularized" work on graphs, for a paper on looped language
    models) ranks below one that touches several of the paper's ideas.

    A word counts for less the more of the results it is in: "language" and
    "model" are in nearly all of them and say nothing, "looped" is in a few
    and says a lot. Equal scores keep the order the catalogue gave. No result
    is read and no model is asked.
    """
    have = [_words(f"{getattr(p, 'title', '')} {getattr(p, 'abstract', '') or ''}") for p in papers]
    ideas = [(TITLE_WEIGHT, _words(title))] + [(1.0, _words(c)) for c in concepts]
    ideas = [(w, words) for w, words in ideas if words]
    n = len(papers)
    every = set().union(*(words for _w, words in ideas)) if ideas else set()
    rarity = {t: math.log((n + 1) / (sum(1 for h in have if t in h) + 1)) + 0.1 for t in every}
    whole = sum(w for w, _words_ in ideas)
    scored = []
    for i, (p, h) in enumerate(zip(papers, have, strict=True)):
        score = 0.0
        for w, words in ideas:
            score += w * sum(rarity[t] for t in words if t in h) / sum(rarity[t] for t in words)
        scored.append((round(score / whole, 3) if whole else 0.0, -i, p))
    scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
    return [(s, p) for s, _i, p in scored]


def what_is_shared(paper, title: str, concepts: list[str]) -> dict:
    """What one result has in common with the paper, so a reader can see why
    it is listed: the paper's ideas whose every word is in the result's title
    and abstract, and how many of the title's words are.

    Words only. A result that shares one idea and nothing else may be about
    something else entirely (a "recursive" network for medical images); it
    may also be the closest work there is. That is the reader's call, and
    this is what they need to make it.
    """
    have = _words(f"{getattr(paper, 'title', '')} {getattr(paper, 'abstract', '') or ''}")
    whole = [c.strip() for c in concepts if _words(c) and _words(c) <= have]
    wanted = _words(title)
    return {"concepts": list(dict.fromkeys(whole)), "title_words": len(wanted & have),
            "title_words_of": len(wanted), "has_abstract": bool(getattr(paper, "abstract", None))}


def rank_by_meaning(papers: list, about: str, embed_fn) -> list[tuple[float, object]]:
    """Order results by how close each title and abstract is to *about*.

    *embed_fn* turns texts into vectors on this machine. One call embeds the
    paper's own description and every result. Equal scores keep the order
    the catalogue gave. No result is read and no model provider is asked.
    """
    from research_companion.retrieve import cosine

    texts = [about] + [f"{getattr(p, 'title', '')}. {getattr(p, 'abstract', '') or ''}".strip()
                       for p in papers]
    vectors = embed_fn(texts)
    if len(vectors) != len(texts):
        raise ValueError(f"asked for {len(texts)} vectors, got {len(vectors)}")
    scored = [(round(cosine(vectors[0], v), 3), -i, p)
              for i, (p, v) in enumerate(zip(papers, vectors[1:], strict=True))]
    scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
    return [(s, p) for s, _i, p in scored]


def _local_embedder():
    """The embedder on this machine when the owner switched it on, else None."""
    from research_companion import embed

    if not embed.local_enabled():
        return None
    return embed.local_embedder(embed.configured_model())


def _same_paper_key(p) -> str:
    return _arxiv_key(getattr(p, "arxiv_id", None)) or (getattr(p, "doi", None) or "").lower() \
        or _title_key(getattr(p, "title", ""))


class PriorArtAgent(Agent):
    name = "priorart"
    role = "Searches scholarly databases for related work relevant to the paper."
    depends_on = ("ingest",)

    async def run(self, ctx: AgentContext) -> AgentResult:
        from research_companion.discover import search_topic_with_fallback
        from research_companion.store import PaperMetadata

        meta = PaperMetadata.load(ctx.paper_id)
        title = meta.title if meta else ""
        concepts = [c.get("name", "") for c in ctx.data["_extraction"].get("concepts", [])]
        queries = searches_for(title, concepts)
        query = queries[0] if queries else ""
        year = meta.year if meta else None

        # Asking the catalogue only for work up to the paper's year: asking
        # for everything returned mostly later work, which was then set aside,
        # and a paper from 2025 was left with 1 related paper out of 15.
        search = ctx.data.get("_search") or (
            lambda q: search_topic_with_fallback(q, limit=PER_SEARCH, year_max=year))

        def run_all() -> tuple[list, list[str], Exception | None]:
            merged, seen, failed, last = [], set(), [], None
            for q in queries:
                try:
                    got = search(q)
                except Exception as exc:  # noqa: BLE001 - reported, and raised if all fail
                    failed.append(q)
                    last = exc
                    continue
                for p in got:
                    key = _same_paper_key(p)
                    if key and key in seen:
                        continue
                    seen.add(key)
                    merged.append(p)
            return merged, failed, last

        results, failed, last_error = await asyncio.to_thread(run_all)
        if queries and len(failed) == len(queries) and last_error is not None:
            # No search answered: that is a failed search, not an empty one.
            raise last_error
        candidates, n_self, n_later = split_prior_art(
            results, title=title, paper_id=ctx.paper_id, year=year)
        # By meaning when the owner switched that on and the model loads:
        # words alone cannot tell "recursive transformers" from a "recursive"
        # network for medical images. Otherwise, and if that fails, by words.
        ranked, ranked_by, meaning_failed = None, "shared_terms", ""
        embed_fn = await asyncio.to_thread(_local_embedder) if candidates else None
        if embed_fn is not None:
            about = ". ".join(x for x in [title, (meta.abstract if meta else "") or "",
                                          ", ".join(c for c in concepts if c)] if x)
            try:
                ranked = await asyncio.to_thread(rank_by_meaning, candidates, about, embed_fn)
                ranked_by = "meaning"
            except Exception as exc:  # noqa: BLE001 - said in the result; words are used
                meaning_failed = f"{type(exc).__name__}: {exc}"
        if ranked is None:
            ranked = rank_by_shared_terms(candidates, title, concepts)
        found = [p for _s, p in ranked[:KEEP]]
        ctx.data["_priorart_papers"] = found
        papers = [
            {"title": p.title, "year": p.year,
             "id": p.arxiv_id or p.doi or p.s2_id or "",
             "shares": what_is_shared(p, title, concepts)}
            for p in found
        ]
        await ctx.bus.publish(events.Finding(
            agent=self.name, kind="prior_art",
            summary=f"{len(papers)} related papers found",
            data={"count": len(papers)},
        ))
        return AgentResult(agent=self.name, ok=True, data={
            "count": len(papers), "papers": papers,
            # The words that were searched for, so an off-topic list can be traced.
            "query": query, "queries": queries,
            # Searches that did not answer: their results are missing, not empty.
            "searches_failed": len(failed),
            # What the searches returned, and what was set aside from it.
            "found": len(results), "excluded_self": n_self,
            "excluded_later": n_later, "cutoff_year": year,
            # Left out only because the list is kept short.
            "not_shown": max(0, len(candidates) - len(found)),
            "ranked_by": ranked_by,
            # Ranking by meaning was tried and failed; the list is by words.
            "meaning_failed": meaning_failed})
