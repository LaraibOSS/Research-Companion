"""Data models for the rebuttal pipeline. All JSON-safe via to_dict/asdict."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field


@dataclass
class Concern:
    concern_id: str
    reviewer: str
    text: str
    kind: str = ""


@dataclass
class Passage:
    location: str
    text: str
    score: float


@dataclass
class ResponseDraft:
    concern_id: str
    reply: str
    cited_passages: list[Passage] = field(default_factory=list)
    verified: bool = False
    unverified_spans: list[str] = field(default_factory=list)
    planned_revision: str = ""
    evidence_status: str = ""


@dataclass
class RebuttalReport:
    drafts: list[ResponseDraft] = field(default_factory=list)
    changelog: list[str] = field(default_factory=list)
    groups: list[list[str]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def concerns_to_json(concerns: list[Concern]) -> str:
    return json.dumps([asdict(c) for c in concerns], indent=2, ensure_ascii=False)


def concerns_from_json(blob: str) -> list[Concern]:
    return [Concern(**d) for d in json.loads(blob)]


#: Limits on a split a person edited by hand. Each concern costs model calls,
#: so the count is capped before anything is spent.
MAX_CONCERNS = 200
MAX_CONCERN_CHARS = 5000


def concerns_from_edited(items) -> list[Concern]:
    """Concerns from a split a person corrected: a list of ``{reviewer, text}``.

    Blank entries are dropped. Ids are assigned here, per reviewer and in
    order, so they are never taken from the caller. Raises ``ValueError``
    with a plain sentence when the list cannot be used.
    """
    if not isinstance(items, list):
        raise ValueError("The concerns must be a list.")
    concerns: list[Concern] = []
    counters: dict[str, int] = {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each concern must have a reviewer and a text.")
        text = " ".join(str(item.get("text") or "").split())
        if not text:
            continue
        if len(text) > MAX_CONCERN_CHARS:
            raise ValueError(
                f"One concern is longer than {MAX_CONCERN_CHARS:,} characters. Split it.")
        reviewer = " ".join(str(item.get("reviewer") or "").split())[:20] or "R1"
        counters[reviewer] = counters.get(reviewer, 0) + 1
        concerns.append(Concern(concern_id=f"{reviewer}.{counters[reviewer]}",
                                reviewer=reviewer, text=text))
    if len(concerns) > MAX_CONCERNS:
        raise ValueError(
            f"There are {len(concerns)} concerns; at most {MAX_CONCERNS} can be drafted in "
            "one run.")
    return concerns
