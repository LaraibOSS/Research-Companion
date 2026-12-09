"""Import a BibTeX file into the library as details-only papers.

One function for the command line and the Lab, so both count the same way.
An imported entry has a title, authors and year but no text: nothing was
downloaded and nothing was read. It is stored with ``parse_source="bibtex"``
and ``full_text_available=False`` so the rest of the tool can say so.

Every entry ends in exactly one count: added (or would be added, in a
preview), already in the library, or skipped with a reason.
"""
from __future__ import annotations

from typing import Any

from research_companion.interop.bibtex import parse_bibtex

# A .bib file is text. 2 million characters is several thousand entries; a
# larger body is refused rather than parsed on the server's event loop.
MAX_BIB_CHARS = 2_000_000


def _entry_ids(entry: dict) -> set[str]:
    """Identifiers an entry carries, in the library's own namespaced form."""
    from research_companion.connectors.identity import alt_ids

    prefix = str(entry.get("archiveprefix") or entry.get("eprinttype") or "").lower()
    eprint = str(entry.get("eprint") or "").strip()
    rec = {
        "doi": str(entry.get("doi") or "").strip() or None,
        "arxiv_id": eprint if (eprint and prefix == "arxiv") else None,
        "pmid": str(entry.get("pmid") or "").strip() or None,
        "pmcid": None,
    }
    try:
        return alt_ids(rec)
    except Exception:  # noqa: BLE001 — a malformed identifier is not a reason to stop
        return set()


def _library_ids() -> tuple[set[str], set[str]]:
    """(paper ids, namespaced identifiers) for everything the library holds."""
    from research_companion import store
    from research_companion.connectors.identity import alt_ids

    paper_ids: set[str] = set()
    idents: set[str] = set()
    for meta in store.list_papers():
        pid = meta.paper_id
        paper_ids.add(pid)
        rec = {
            "doi": pid.removeprefix("doi:") if pid.startswith("doi:") else None,
            "arxiv_id": pid.removeprefix("arxiv:") if pid.startswith("arxiv:") else None,
            "pmid": meta.pmid, "pmcid": meta.pmcid,
        }
        try:
            idents |= alt_ids(rec)
        except Exception:  # noqa: BLE001, S112
            continue
    return paper_ids, idents


def import_bibtex(text: str | None, *, dry_run: bool = True) -> dict[str, Any]:
    """Add the entries of a BibTeX document to the library.

    With ``dry_run`` (the default) nothing is written and entries that would
    be added are counted under ``would_add``.

    Returns ``{dry_run, total, added, would_add, already_in_library, skipped,
    rows}``. ``rows`` has one item per entry, in file order:
    ``{key, title, outcome, paper_id, reason}`` where outcome is ``added``,
    ``would_add``, ``already_in_library`` or ``skipped``.
    """
    from research_companion.store import PaperMetadata

    entries = parse_bibtex(text or "")
    report: dict[str, Any] = {
        "dry_run": bool(dry_run), "total": len(entries), "added": 0, "would_add": 0,
        "already_in_library": 0, "skipped": 0, "rows": [],
    }
    if not entries:
        return report

    paper_ids, idents = _library_ids()
    seen_keys: set[str] = set()

    for entry in entries:
        key = str(entry.get("key") or "").strip()
        title = str(entry.get("title") or "").strip() or key
        row: dict[str, Any] = {"key": key, "title": title, "outcome": "",
                               "paper_id": None, "reason": None}
        report["rows"].append(row)

        if not key:
            row["outcome"], row["reason"] = "skipped", "This entry has no citation key."
            report["skipped"] += 1
            continue
        if key in seen_keys:
            row["outcome"] = "skipped"
            row["reason"] = "The same citation key appears earlier in this file."
            report["skipped"] += 1
            continue
        seen_keys.add(key)

        pid = f"bibtex:{key}"
        if pid in paper_ids or (_entry_ids(entry) & idents):
            row["outcome"] = "already_in_library"
            report["already_in_library"] += 1
            continue

        if dry_run:
            row["outcome"] = "would_add"
            report["would_add"] += 1
            continue

        doi = str(entry.get("doi") or "").strip()
        authors = entry.get("authors")
        year = entry.get("year")
        PaperMetadata(
            paper_id=pid,
            title=title,
            authors=list(authors) if isinstance(authors, list) else [],
            year=year if isinstance(year, int) else None,
            abstract=str(entry.get("abstract") or ""),
            source_url=str(entry.get("url") or "") or (f"https://doi.org/{doi}" if doi else ""),
            parse_source="bibtex",
        ).save()
        paper_ids.add(pid)
        row["outcome"], row["paper_id"] = "added", pid
        report["added"] += 1

    return report
