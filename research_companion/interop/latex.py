"""LaTeX citation reading — deterministic, no dependencies.

Extracts ``\\cite``-family keys from a ``.tex`` source and resolves them against a
parsed ``.bib`` file, so a LaTeX-native draft gets the same citation-coverage
signal the Lab gives a PDF draft — which of the works you cite you actually have
bibliography entries for — without needing a compiled PDF.
"""
from __future__ import annotations

import re

from research_companion.interop.bibtex import parse_bibtex

# \cite, \citep, \citet, \citealp, \citeauthor, \parencite, \textcite, \footcite,
# \autocite, \Cite, ... with optional [pre][post] options and a * variant.
_CITE_RE = re.compile(
    r"\\(?:cite|citep|citet|citealp|citealt|citeauthor|citeyear|parencite|"
    r"textcite|autocite|footcite|smartcite|Cite|Citep|Citet)\*?"
    r"(?:\[[^\]]*\])*"
    r"\{([^}]*)\}",
    re.IGNORECASE,
)

# Strip LaTeX comments (unescaped %) so commented-out citations are ignored.
_COMMENT_RE = re.compile(r"(?<!\\)%.*")


def extract_cite_keys(tex: str) -> list[str]:
    """Return the ordered, de-duplicated list of cite keys used in *tex*."""
    tex = tex or ""
    tex = _COMMENT_RE.sub("", tex)
    keys: list[str] = []
    seen: set[str] = set()
    for m in _CITE_RE.finditer(tex):
        for raw in m.group(1).split(","):
            key = raw.strip()
            if key and key not in seen:
                seen.add(key)
                keys.append(key)
    return keys


#: Above this a pasted file is refused rather than parsed: the Lab holds the
#: whole text in one request.
MAX_TEX_CHARS = 2_000_000

_NOCITE_ALL_RE = re.compile(r"\\nocite\s*\{\s*\*\s*\}")

#: \nocite{key}: the entry is printed without a mark in the text. It needs a
#: .bib entry as much as a \cite does.
_NOCITE_RE = re.compile(r"\\nocite\s*\{([^}]*)\}")


def check_tex(tex: str, bib_text: str = "") -> dict:
    """What a draft's ``\\cite`` keys resolve to, with every denominator.

    With no ``.bib`` text only the keys are listed and nothing is said about
    whether they resolve: a check that could not be made is not a pass.
    ``\\nocite{*}`` prints every entry of the ``.bib``, so with it present no
    entry is reported as unused.
    """
    tex = tex or ""
    bib_given = bool((bib_text or "").strip())
    plain = _COMMENT_RE.sub("", tex)
    nocite_all = bool(_NOCITE_ALL_RE.search(plain))
    listed = [k.strip() for m in _NOCITE_RE.finditer(plain) for k in m.group(1).split(",")]
    cited = [k for k in dict.fromkeys(extract_cite_keys(tex) + listed) if k and k != "*"]
    out = {"cited": len(cited), "cited_keys": cited, "bib_given": bib_given,
           "nocite_all": nocite_all, "checked": False,
           "resolved": 0, "missing": [], "bib_entries": 0, "unused": [], "duplicates": []}
    if not bib_given:
        out["reason"] = "No .bib text was given, so the keys were listed but not looked up."
        return out
    entries = parse_bibtex(bib_text)
    if not entries:
        out["reason"] = "No entry could be read from the .bib text, so the keys were not looked up."
        return out
    keys = [e["key"] for e in entries]
    known = set(keys)
    seen: set[str] = set()
    duplicates = [k for k in keys if k in seen or seen.add(k)]
    used = set(cited)
    return {**out, "checked": True,
            "resolved": sum(1 for k in cited if k in known),
            "missing": [k for k in cited if k not in known],
            "bib_entries": len(entries),
            "unused": [] if nocite_all else [k for k in dict.fromkeys(keys) if k not in used],
            "duplicates": list(dict.fromkeys(duplicates))}


def resolve_tex_citations(tex: str, bib_text: str) -> dict:
    """Resolve a draft's cite keys against a ``.bib`` file.

    Returns a JSON-safe dict:
      {cited_keys, resolved (keys with a bib entry), missing (keys without one),
       unused (bib keys never cited), coverage ("R of C cited keys resolved")}.
    """
    cited = extract_cite_keys(tex)
    entries = parse_bibtex(bib_text or "")
    by_key = {e["key"]: e for e in entries}

    resolved = [k for k in cited if k in by_key]
    missing = [k for k in cited if k not in by_key]
    unused = [e["key"] for e in entries if e["key"] not in set(cited)]

    return {
        "cited_keys": cited,
        "resolved": resolved,
        "missing": missing,
        "unused": unused,
        "coverage": f"{len(resolved)} of {len(cited)} cited keys resolved",
    }
