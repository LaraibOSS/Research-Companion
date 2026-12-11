"""The paper's outline: a standard one (free) or one suggested by a model."""
from __future__ import annotations

import json
from collections.abc import Callable

from research_companion import store
from research_companion.prompts import PAPER_SECTION_KINDS, format_paper_outline_prompt

MAX_SECTIONS = 14
MAX_POINTS = 6
MAX_LIBRARY_TITLES = 60

_STANDARD = (
    ("abstract", "Abstract", ["The problem, what was done, the main result, and why it matters."]),
    ("introduction", "Introduction", ["The problem and why it is open.",
                                      "What this paper does about it.",
                                      "The contributions, stated plainly."]),
    ("related_work", "Related Work", ["The closest prior work and how this paper differs."]),
    ("method", "Method", ["The approach, in enough detail to reproduce it."]),
    ("experiments", "Experiments", ["Datasets, models, baselines and the evaluation protocol."]),
    ("results", "Results", ["The main results, with the tables and figures.",
                            "What the results show and what they do not."]),
    ("discussion", "Discussion", ["What explains the results.", "Where the findings apply."]),
    ("limitations", "Limitations", ["What was not tested and what could change the conclusions."]),
    ("conclusion", "Conclusion", ["The finding in two or three sentences, and what comes next."]),
)


class OutlineError(ValueError):
    """The model's outline could not be used, with a plain reason."""


def _with_ids(sections: list[dict]) -> list[dict]:
    return [{"id": f"sec-{i}", "include": True, **s} for i, s in enumerate(sections, start=1)]


def standard_outline() -> list[dict]:
    """The usual sections of an empirical paper. No model is called."""
    return _with_ids([{"kind": k, "title": t, "points": list(p)} for k, t, p in _STANDARD])


def parse_json_object(raw: str) -> dict | None:
    """The first JSON object in *raw*, or None."""
    start = (raw or "").find("{")
    end = (raw or "").rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def suggest_outline(project: dict, llm: Callable[[str], str]) -> list[dict]:
    """An outline for this paper from one model call.

    Raises OutlineError when the answer cannot be read or uses a section kind
    outside the fixed list. There is no fallback to the standard outline: the
    caller asked for a suggestion, and a silent substitute would look like one.
    """
    draft_id = store.get_draft_paper_id()
    titles = [p.title for p in store.list_papers() if p.paper_id != draft_id and p.title]
    library = "\n".join(f"- {t}" for t in titles[:MAX_LIBRARY_TITLES])
    tables = "\n".join(f"- {t.get('caption', '')} (columns: {', '.join(t.get('columns', []))})"
                       for t in project.get("tables") or [])
    raw = llm(format_paper_outline_prompt(title=project.get("title", ""), idea=project.get("idea", ""),
                                          venue=project.get("venue", ""), tables=tables, library=library))
    data = parse_json_object(raw)
    if data is None or not isinstance(data.get("sections"), list) or not data["sections"]:
        raise OutlineError("The model's answer could not be read as an outline. Nothing was changed.")
    out: list[dict] = []
    for item in data["sections"][:MAX_SECTIONS]:
        if not isinstance(item, dict):
            raise OutlineError("The model's answer could not be read as an outline. Nothing was changed.")
        kind = str(item.get("kind", "")).strip()
        title = str(item.get("title", "")).strip()
        if kind not in PAPER_SECTION_KINDS:
            raise OutlineError(f"The model used a section kind that is not allowed ({kind!r}). "
                               "Nothing was changed.")
        if not title:
            raise OutlineError("The model left a section without a title. Nothing was changed.")
        points = [str(p).strip() for p in item.get("points") or [] if str(p).strip()][:MAX_POINTS]
        out.append({"kind": kind, "title": title, "points": points})
    return _with_ids(out)
