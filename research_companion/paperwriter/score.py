"""A paper project in numbers, and beside a real paper. No model, no network.

Everything here is counted by code from what the checks already recorded.
It measures what can be counted (how much is written, how many citations
have a quote that was found, how many numbers are in the results, how many
of a real paper's references this draft also cites). It does not say how
good the paper is; no number here is a quality score.
"""
from __future__ import annotations

import re

from research_companion import store
from research_companion.paperwriter import literature

NOTE = ("These are counts, not a judgement of quality. A citation counts as verified when its "
        "quote was found in the cited passage; whether the sentence follows from it is for you to read.")
MIN_WORDS_TO_CONTAIN = 4


#: Marks a PDF leaves where a word was broken across lines. They sit inside a
#: word ("perfor\ufffemance"), so they are removed, not turned into a space.
_BREAKS_RE = re.compile("[\u00ad\ufffe\uffff]")
#: An entry whose "title" is really where it was published: the parser took
#: the wrong part. Seen on real reference lists ("arXiv preprint arXiv:...").
#: Also an entry that is only a serial number or a link ("ISSN 2835-8856.",
#: "URL https://github.com/..."): seen on a real list, it names no paper.
_VENUE_RE = re.compile(r"^(arxiv preprint|advances in neural|in proceedings|proceedings of|"
                       r"journal of|transactions on|international conference on|"
                       r"issn|isbn|url|https?|doi)\b")


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _BREAKS_RE.sub("", text or "").lower()).strip()


def _share(part: int, whole: int) -> float | None:
    """A share of a whole, or None when there was nothing to take a share of:
    0 of 0 is not 100% and it is not 0%."""
    return round(part / whole, 3) if whole else None


def _written(project: dict) -> list[tuple[dict, dict]]:
    sections = project.get("sections") or {}
    return [(item, sections[item["id"]]) for item in project.get("outline") or []
            if item.get("include", True) and (sections.get(item["id"]) or {}).get("text")]


def scorecard(project: dict) -> dict:
    """What is written and what the checks found, as counts with their totals."""
    included = [s for s in project.get("outline") or [] if s.get("include", True)]
    written = _written(project)
    words = citations = verified = abstract_only = numbers = not_found = wording = todos = 0
    cited: dict[str, str] = {}
    for _item, section in written:
        words += len(section["text"].split())
        check = section.get("check") or {}
        counts = check.get("counts") or {}
        citations += counts.get("citations", 0)
        verified += counts.get("citations_verified", 0)
        numbers += counts.get("numbers", 0)
        not_found += counts.get("numbers_not_found", 0)
        wording += counts.get("numbers_wording_to_check", 0)
        todos += check.get("todos", 0)
        for c in check.get("citations") or []:
            cited.setdefault(c["paper_id"], c.get("title", ""))
            abstract_only += c.get("basis") == "abstract"
    found_cited = sum(1 for pid in cited if pid.startswith(literature.FOUND_PREFIX))
    return {
        "sections": {"written": len(written), "included": len(included)},
        "words": words,
        "citations": {"total": citations, "verified": verified,
                      "verified_share": _share(verified, citations), "abstract_only": abstract_only},
        "references": {"total": len(cited), "from_library": len(cited) - found_cited,
                       "from_catalogue_abstracts": found_cited},
        "numbers": {"total": numbers, "found": numbers - not_found, "not_found": not_found,
                    "found_share": _share(numbers - not_found, numbers), "wording_to_check": wording},
        "todos": todos,
        "tables": sum(1 for t in project.get("tables") or [] if t.get("include", True)),
        "figures": sum(1 for f in project.get("figures") or [] if f.get("include", True)),
        "cited_titles": sorted(t for t in cited.values() if t),
        "note": NOTE,
    }


def _same(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    # A subtitle dropped by one side, or a title read with its authors still
    # in front ("Graves, A. Adaptive computation time for ..."): the shorter
    # title, if it is long enough to be distinctive, is in the longer one as
    # whole words. Both were seen on real reference lists.
    return len(short.split()) >= MIN_WORDS_TO_CONTAIN and f" {short} " in f" {long} "


def against(project: dict, paper_id: str) -> dict:
    """How this draft's references compare with a real paper's reference list.

    Titles are matched by their words. "Not assessed" with the reason when the
    real paper is not in the library, has no text, or its reference list
    could not be read: an unread list is never counted as no overlap.
    """
    from research_companion.refcheck import parse as refparse

    meta = store.PaperMetadata.load(paper_id)
    if meta is None:
        return {"checked": False, "reason": f"There is no paper {paper_id} in your library."}
    # A paper added by its id has a PDF but no stored text until something reads
    # it. Reading it is a parse on this machine, so do that before saying no text.
    from research_companion.extract import ensure_text

    text = ensure_text(paper_id)
    if not text:
        return {"checked": False, "reason": f"“{meta.title}” has no text in your library, "
                                            "so its reference list cannot be read."}
    refs, unparsed, _source = refparse.references_for_paper(text, None)
    folded = [_fold(refparse.cited_title(r)) for r in refs]
    # An entry with no title, or with a venue where the title should be,
    # cannot be matched to anything: it is counted as not read, not as not cited.
    no_title = sum(1 for t in folded if not t or _VENUE_RE.match(t))
    theirs = list(dict.fromkeys(t for t in folded if t and not _VENUE_RE.match(t)))
    if not theirs:
        return {"checked": False, "reason": f"No reference list could be read from “{meta.title}”."}
    shown = {_fold(refparse.cited_title(r)): _BREAKS_RE.sub("", refparse.cited_title(r)) for r in refs}
    card = scorecard(project)
    mine = [_fold(t) for t in card["cited_titles"]]
    library = [_fold(p.title) for p in store.list_papers() if p.paper_id != paper_id]
    cited_here = [t for t in theirs if any(_same(t, m) for m in mine)]
    in_library = [t for t in theirs if any(_same(t, m) for m in library)]
    in_use = [_fold(c["title"]) for c in literature.used(project)]
    from_catalogue = [t for t in theirs if t not in in_library and any(_same(t, m) for m in in_use)]
    return {
        "checked": True, "paper_id": paper_id, "title": meta.title,
        "their_references": len(theirs), "their_entries_not_read": len(unparsed) + no_title,
        "cited_here": len(cited_here), "cited_share": _share(len(cited_here), len(theirs)),
        # The writer cites from full text only what is in the library, so this
        # is the most of their list it could have cited that way.
        "their_references_in_library": len(in_library),
        # Found in a catalogue and ticked: citable too, from the abstract only.
        "their_references_in_use_from_catalogue": len(from_catalogue),
        "not_cited": [shown[t] for t in theirs if t not in cited_here],
        "cited_here_not_in_theirs": sum(1 for m in mine if not any(_same(t, m) for t in theirs)),
        "cites_the_paper_itself": any(_same(_fold(meta.title), m) for m in mine),
        "their_words": len(text.split()), "words_here": card["words"],
    }
