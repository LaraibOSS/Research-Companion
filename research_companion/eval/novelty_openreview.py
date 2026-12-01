"""Novelty-vs-OpenReview evaluation harness.

Runs the NoveltyAgent pipeline over a set of cases (papers already in the
store with a ``human_novelty`` score from OpenReview reviewers), computes a
per-paper model score, and reports Spearman-style rank correlation.

Usage
-----
    python -m research_companion.eval.novelty_openreview cases.jsonl
        [--limit N] [--checkpoint FILE] [--out DIR]
        [--provider P --model M] [--json]

One model call per paper plus one per claim. ``--limit`` runs the first N
cases; ``--checkpoint`` records each finished paper so an interrupted run
resumes without paying again; ``--out`` writes the result as JSON and as a
Markdown summary.

Each line of ``cases.jsonl`` must be a JSON object::

    {"paper_id": "arxiv:2401.00001", "human_novelty": 4}

The paper must already be in the store with its text saved (``research-companion add``
+ ``research-companion build`` + text ingested).  ``human_novelty`` is a 1-5 score
(average of OpenReview reviewer novelty/contribution ratings).

Verdict → score map
-------------------
    novel        → 5.0
    incremental  → 3.5
    overlaps     → 2.0
    anticipated  → 1.0

Paper score = confidence-weighted mean over the claims that received one of
those four verdicts. If their confidences sum to 0, a plain mean.

What gets no score
------------------
There is no neutral score. A claim whose verdict is anything else (the agent
writes "unassessed") is left out of its paper's score. A paper is *not
assessed* -- no score, a stated reason, outside the correlation -- when it has
no text in the store, its agent run failed, no claims were extracted, or no
claim received a verdict.

Rank correlation
----------------
Spearman rank correlation implemented inline (no scipy):
  rank both lists with average-rank for ties, then Pearson on the ranks.
Computed over assessed papers only, with a seeded two-sided permutation
p-value. With fewer than three assessed papers, or when either list of scores
does not vary, both are None and the result says why: an agreement that
cannot be computed is not an agreement of 0.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import os
import random
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from research_companion.eval._common import BenchFormatError, read_jsonl

# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

VERDICT_SCORES: dict[str, float] = {
    "novel": 5.0,
    "incremental": 3.5,
    "overlaps": 2.0,
    "anticipated": 1.0,
}

ASSESSED_VERDICTS: tuple[str, ...] = ("novel", "incremental", "overlaps", "anticipated")

REASON_NO_TEXT = "no text in the store for this paper"
REASON_NO_CLAIMS = "no claims were extracted"
REASON_NO_VERDICT = "no claim received a verdict"
REASON_RUN_FAILED = "agent run failed: "

# Below this many assessed papers a rank correlation says nothing; it is
# reported as not computed rather than as a number.
MIN_ASSESSED_FOR_CORRELATION = 3

N_PERMUTATIONS = 10_000
PERMUTATION_SEED = 42

# What the novelty agent cuts before the model sees it: the paper's text, and
# each prior-art abstract. Recorded with every run so a result says what was
# dropped. tests/test_eval_novelty_openreview.py fails if the agent's limits
# stop matching these.
FULLTEXT_CHAR_LIMIT = 20000
ABSTRACT_CHAR_LIMIT = 300


# ---------------------------------------------------------------------------
# rank_correlation: pure Spearman (no scipy)
# ---------------------------------------------------------------------------

def rank_correlation(a: list[float], b: list[float]) -> float:
    """Spearman rank correlation between *a* and *b*.

    Ties receive average ranks.  Returns Pearson correlation on the resulting
    rank lists.  Returns 0.0 for lists shorter than 2.

    Parameters
    ----------
    a, b:
        Sequences of the same length.

    Returns
    -------
    float in [-1.0, 1.0].
    """
    n = len(a)
    if n != len(b):
        raise ValueError("rank_correlation: lists must have equal length")
    if n < 2:
        return 0.0

    def _ranks(xs: list[float]) -> list[float]:
        # Build sorted index list; ties get the average of their positions.
        indexed = sorted(enumerate(xs), key=lambda t: t[1])
        ranks = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j < n - 1 and indexed[j + 1][1] == indexed[i][1]:
                j += 1
            avg_rank = (i + j) / 2 + 1  # 1-based average rank
            for k in range(i, j + 1):
                ranks[indexed[k][0]] = avg_rank
            i = j + 1
        return ranks

    ra = _ranks(a)
    rb = _ranks(b)

    mean_a = sum(ra) / n
    mean_b = sum(rb) / n
    num = sum((ra[i] - mean_a) * (rb[i] - mean_b) for i in range(n))
    denom_a = sum((ra[i] - mean_a) ** 2 for i in range(n)) ** 0.5
    denom_b = sum((rb[i] - mean_b) ** 2 for i in range(n)) ** 0.5
    if denom_a == 0 or denom_b == 0:
        return 0.0
    return num / (denom_a * denom_b)


def permutation_pvalue(a: list[float], b: list[float], *,
                       n_perm: int = N_PERMUTATIONS,
                       seed: int = PERMUTATION_SEED) -> float:
    """Two-sided permutation p-value for the rank correlation of *a* and *b*.

    How often does a random pairing of the two lists give a |Spearman rho| at
    least as large as the observed one? Seeded and dependency-free.
    """
    observed = abs(rank_correlation(a, b))
    rng = random.Random(seed)
    b_shuffled = list(b)
    hits = 0
    for _ in range(n_perm):
        rng.shuffle(b_shuffled)
        if abs(rank_correlation(a, b_shuffled)) >= observed:
            hits += 1
    # +1 correction avoids p == 0 from finite permutations
    return (hits + 1) / (n_perm + 1)


# ---------------------------------------------------------------------------
# load_cases
# ---------------------------------------------------------------------------

def _usable_score(value: object) -> float | None:
    """*value* as a reviewer score, or None when it is not a number from 1 to 5."""
    # bool is an int in Python; "true" is not a score.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    score = float(value)
    if not math.isfinite(score) or not 1.0 <= score <= 5.0:
        return None
    return score


def load_cases(path: str | Path) -> tuple[list[dict], list[dict]]:
    """Read a cases file: ``(usable cases, skipped rows)``.

    A usable case has a ``paper_id`` and a ``human_novelty`` from 1 to 5;
    other keys on the row are kept. A row that cannot be used -- not JSON, a
    missing field, a score that is not a number in range, a paper already
    listed -- comes back in the second list as ``{"line", "reason"}`` so the
    run can report it. It is never dropped silently and never stops the run.
    """
    cases: list[dict] = []
    skipped: list[dict] = []
    seen: set[str] = set()
    for line, obj, error in read_jsonl(path):
        if obj is None:
            reason = error
        elif not obj.get("paper_id") or not isinstance(obj["paper_id"], str):
            reason = "missing 'paper_id'"
        elif "human_novelty" not in obj:
            reason = "missing 'human_novelty'"
        elif _usable_score(obj["human_novelty"]) is None:
            reason = "'human_novelty' is not a number between 1 and 5"
        elif obj["paper_id"] in seen:
            reason = "duplicate paper_id"
        else:
            seen.add(obj["paper_id"])
            cases.append({**obj, "human_novelty": _usable_score(obj["human_novelty"])})
            continue
        skipped.append({"line": line, "reason": reason})
    return cases, skipped


# ---------------------------------------------------------------------------
# score_paper / paper_record
# ---------------------------------------------------------------------------

def _confidence(value: object) -> float:
    """*value* as a weight: 0.0 unless it is a finite number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    weight = float(value)
    return weight if math.isfinite(weight) else 0.0


def _claim_view(claim: object) -> dict:
    """The two fields of a claim the harness scores, in a fixed vocabulary.

    Anything that is not one of the four verdicts is "unassessed", and a
    confidence that is not a finite number is 0.0. The agent already does
    both; the harness repeats it so that nothing it is handed -- by the agent
    or by a checkpoint file -- can turn into a score by another route.
    """
    if not isinstance(claim, dict):
        return {"verdict": "unassessed", "confidence": 0.0}
    verdict = claim.get("verdict")
    if not isinstance(verdict, str) or verdict not in ASSESSED_VERDICTS:
        verdict = "unassessed"
    return {"verdict": verdict, "confidence": _confidence(claim.get("confidence"))}


def score_paper(claims: list[dict]) -> float | None:
    """The 1-5 score of a paper, from the claims that received a verdict.

    Confidence-weighted mean of the per-claim scores; a plain mean when the
    confidences sum to 0. None when no claim received a verdict: a paper the
    check could not assess has no score, not a middling one.
    """
    assessed = [c for c in map(_claim_view, claims) if c["verdict"] in ASSESSED_VERDICTS]
    if not assessed:
        return None
    scores = [VERDICT_SCORES[c["verdict"]] for c in assessed]
    weights = [c["confidence"] for c in assessed]
    total = sum(weights)
    if total == 0.0:
        return sum(scores) / len(scores)
    return sum(s * w for s, w in zip(scores, weights, strict=True)) / total


def _blank_record(case: dict) -> dict:
    return {
        "paper_id": case["paper_id"],
        "human_novelty": float(case["human_novelty"]),
        "assessed": False,
        "model_score": None,
        "reason": "",
        "error": "",
        "claims_total": 0,
        "claims_assessed": 0,
        "verdict_counts": {},
        "claims": [],
        "prior_art_count": None,
    }


def _apply_claims(record: dict, raw_claims: list) -> dict:
    """Set everything in *record* that follows from the claims, and return it."""
    claims = [_claim_view(c) for c in raw_claims]
    counts: dict[str, int] = {}
    for c in claims:
        counts[c["verdict"]] = counts.get(c["verdict"], 0) + 1
    score = score_paper(claims)
    record["claims"] = claims
    record["claims_total"] = len(claims)
    record["claims_assessed"] = sum(1 for c in claims if c["verdict"] in ASSESSED_VERDICTS)
    record["verdict_counts"] = counts
    record["assessed"] = score is not None
    record["model_score"] = score
    if score is None:
        record["reason"] = REASON_NO_VERDICT if claims else REASON_NO_CLAIMS
    else:
        record["reason"] = ""
    return record


def paper_record(case: dict, results: dict | None, *, no_text: bool = False) -> dict:
    """One paper's row: its score, or why it has none.

    *results* is what ``run_agents`` returned for the paper (None when the
    agents were not run). ``error`` is set only when the run itself failed,
    which is what a resumed run retries; ``reason`` says why any not-assessed
    paper has no score.
    """
    results = results or {}
    novelty = results.get("novelty")
    priorart = results.get("priorart")
    record = _blank_record(case)
    if priorart is not None and priorart.ok:
        record["prior_art_count"] = priorart.data.get("count")
    if no_text:
        record["reason"] = REASON_NO_TEXT
        return record
    if novelty is None or not novelty.ok:
        # Report the first agent that actually failed. Everything after it is
        # "dependency failed: <name>", which says where the run stopped, not why.
        errors = [
            r.error for r in (results.get("ingest"), priorart, novelty)
            if r is not None and r.error
        ]
        error = next(
            (e for e in errors if not e.startswith("dependency failed:")),
            errors[0] if errors else "no novelty result",
        )
        record["error"] = error
        record["reason"] = REASON_RUN_FAILED + error
        return record

    claims = novelty.data.get("claims", [])
    return _apply_claims(record, claims if isinstance(claims, list) else [])


def record_from_checkpoint(case: dict, stored: dict) -> dict:
    """A paper's row rebuilt from its checkpoint line.

    Only the claims (and the prior-art count) are taken from the file. The
    score and everything else are computed again, so a reused paper is scored
    by the same rules as one run now, and a line cannot carry a score its
    claims do not support.
    """
    record = _blank_record(case)
    count = stored.get("prior_art_count")
    if isinstance(count, int) and not isinstance(count, bool):
        record["prior_art_count"] = count
    return _apply_claims(record, stored["claims"])


# ---------------------------------------------------------------------------
# summarise
# ---------------------------------------------------------------------------

def summarise(records: list[dict]) -> dict:
    """The run's result: agreement over assessed papers, and what was left out.

    Not-assessed papers are counted in ``n_not_assessed`` and stay in
    ``papers`` with their reasons; they take no part in ``rank_agreement`` or
    ``permutation_p``. When the agreement cannot be computed both are None and
    ``agreement_note`` says why.
    """
    assessed = [r for r in records if r["assessed"]]
    human = [r["human_novelty"] for r in assessed]
    model = [r["model_score"] for r in assessed]

    note = ""
    if len(assessed) < MIN_ASSESSED_FOR_CORRELATION:
        note = f"{len(assessed)} assessed, at least {MIN_ASSESSED_FOR_CORRELATION} needed"
    elif len(set(model)) < 2:
        note = "model scores do not vary"
    elif len(set(human)) < 2:
        note = "reviewer scores do not vary"

    by_verdict: dict[str, int] = {}
    for r in records:
        for verdict, n in r["verdict_counts"].items():
            by_verdict[verdict] = by_verdict.get(verdict, 0) + n

    return {
        "n_cases": len(records),
        "n_assessed": len(assessed),
        "n_not_assessed": len(records) - len(assessed),
        "rank_agreement": None if note else rank_correlation(human, model),
        "permutation_p": None if note else permutation_pvalue(human, model),
        "agreement_note": note,
        "claims": {
            "total": sum(r["claims_total"] for r in records),
            "assessed": sum(r["claims_assessed"] for r in records),
            "by_verdict": dict(sorted(by_verdict.items())),
        },
        "papers": records,
    }


# ---------------------------------------------------------------------------
# run_info
# ---------------------------------------------------------------------------

def run_info(*, provider: str | None, model: str | None, cases_file: str,
             limit: int | None) -> dict:
    """What a result must say about the run that produced it.

    Provider and model are resolved the way the model call resolves them
    (argument, then environment, then default), so the record names what was
    actually used.
    """
    from research_companion import llm
    from research_companion.prompts import novelty_prompt_sha256

    resolved_provider, resolved_model = llm.resolve_provider_and_model(provider, model)
    return {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provider": resolved_provider,
        "model": resolved_model,
        "prompt_sha256": novelty_prompt_sha256(),
        "cases_file": cases_file,
        "limit": limit,
        "fulltext_char_limit": FULLTEXT_CHAR_LIMIT,
        "abstract_char_limit": ABSTRACT_CHAR_LIMIT,
    }


# ---------------------------------------------------------------------------
# Checkpoint: one line per finished paper, so an interrupted run resumes
# ---------------------------------------------------------------------------

_HEADER_KEYS = ("prompt_sha256", "provider", "model")


def checkpoint_header(run: dict) -> dict:
    """What must match for a checkpoint to be reused: the prompt and the model."""
    return {key: run.get(key) for key in _HEADER_KEYS}


def load_checkpoint(path: str | Path, header: dict) -> dict[str, dict]:
    """The paper records already in *path*, by paper id.

    A missing or empty file is an empty checkpoint. A file written under a
    different prompt, provider or model is refused: mixing its records into
    this run would report one result for two different checks. A last line
    that is not complete JSON is a write that was cut off, and is ignored; a
    damaged line anywhere else is an error.
    """
    p = Path(path)
    if not p.exists():
        return {}
    lines = [
        (no, line) for no, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if line.strip()
    ]
    if not lines:
        return {}

    records: dict[str, dict] = {}
    for index, (no, line) in enumerate(lines):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            if index == len(lines) - 1:
                break
            raise BenchFormatError(
                f"Checkpoint {p} is damaged at line {no}: not valid JSON."
            ) from exc
        if index == 0:
            found = obj.get("header") if isinstance(obj, dict) else None
            if not isinstance(found, dict):
                raise BenchFormatError(
                    f"Checkpoint {p} does not start with a header line; "
                    "it was not written by this harness."
                )
            differing = [
                f"{key} is {found.get(key)!r} there and {header.get(key)!r} now"
                for key in _HEADER_KEYS if found.get(key) != header.get(key)
            ]
            if differing:
                raise BenchFormatError(
                    f"Checkpoint {p} was written by a different run: "
                    + "; ".join(differing)
                    + ". Use a new checkpoint file for this run."
                )
            continue
        if (
            not isinstance(obj, dict)
            or not isinstance(obj.get("paper_id"), str)
            or not isinstance(obj.get("claims"), list)
        ):
            raise BenchFormatError(
                f"Checkpoint {p} is damaged at line {no}: not a paper record."
            )
        records[obj["paper_id"]] = obj
    return records


def append_checkpoint(path: str | Path, header: dict, record: dict) -> None:
    """Add one finished paper to the checkpoint, writing the header if it is new."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    existing = p.read_bytes() if p.exists() else b""
    if existing and not existing.endswith(b"\n"):
        tail = existing[existing.rfind(b"\n") + 1:]
        try:
            json.loads(tail.decode("utf-8"))
        except ValueError:
            # A write that was cut off left half a line. Drop it, or the next
            # record would be glued onto it and both would be unreadable.
            existing = existing[: len(existing) - len(tail)]
        else:
            # A whole record that only lacks its newline: keep it.
            existing += b"\n"
        p.write_bytes(existing)
    with p.open("a", encoding="utf-8", newline="\n") as fh:
        if not existing:
            fh.write(json.dumps({"header": header}, ensure_ascii=False) + "\n")
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        fh.flush()


# ---------------------------------------------------------------------------
# run_cases
# ---------------------------------------------------------------------------

def run_cases(
    cases: list[dict],
    *,
    llm: Callable[[str], str] | None = None,
    search: Callable[[str], list] | None = None,
    limit: int | None = None,
    run: dict | None = None,
    skipped_rows: list[dict] | None = None,
    checkpoint: str | Path | None = None,
) -> dict:
    """Run the NoveltyAgent pipeline over *cases* and return evaluation results.

    Parameters
    ----------
    cases:
        List of dicts with ``paper_id`` and ``human_novelty``.
    llm:
        Optional LLM callable seam (prompt -> raw text).  When *None*, the
        real LLM is used (requires an API key + network): the provider and
        model named in *run* when given, else the configured default.
    search:
        Optional search callable seam (query -> list[DiscoveredPaper]).
        When *None*, the real ``search_topic`` is used.
    limit:
        Run only the first *limit* cases.
    run:
        The run record (see ``run_info``), carried into the result.
    skipped_rows:
        Rows of the cases file that could not be used (see ``load_cases``),
        carried into the result so they are reported beside it.
    checkpoint:
        A file to record each finished paper in (needs *run*). Papers already
        in it are reused without a model call: their claims are read from the
        file and scored again, and the reviewer score is taken from the
        current case. A paper whose run failed, or that has no text,
        is not recorded, so the next run tries it again.

    Returns
    -------
    The run's result (see ``summarise``); ``papers`` has one record per case
    (see ``paper_record``).
    """
    from research_companion.agents.base import AgentContext
    from research_companion.agents.bus import Bus
    from research_companion.agents.ingest import IngestAgent
    from research_companion.agents.novelty import NoveltyAgent
    from research_companion.agents.orchestrator import run_agents
    from research_companion.agents.priorart import PriorArtAgent
    from research_companion.store import load_text

    if limit is not None:
        if limit < 1:
            # cases[:-1] would quietly run all but the last case.
            raise ValueError("run_cases: limit must be at least 1")
        cases = cases[:limit]
    done: dict[str, dict] = {}
    header: dict = {}
    if checkpoint is not None:
        if not run:
            raise ValueError("run_cases: a checkpoint needs the run record (run=...)")
        header = checkpoint_header(run)
        # Read before anything is run: a checkpoint from another model or
        # prompt must stop the run before it spends anything.
        done = load_checkpoint(checkpoint, header)
    if llm is None and run and run.get("provider"):
        from research_companion import llm as llm_module

        llm = llm_module.text_callable(run["provider"], run.get("model"))

    overrides: dict = {}
    if llm is not None:
        overrides["_llm"] = llm
    if search is not None:
        overrides["_search"] = search

    records: list[dict] = []
    for case in cases:
        paper_id = case["paper_id"]
        if paper_id in done:
            records.append(record_from_checkpoint(case, done[paper_id]))
            continue
        # No text means nothing to assess. Checked here so the model is never
        # paid to read an empty paper.
        if not (load_text(paper_id) or "").strip():
            records.append(paper_record(case, None, no_text=True))
            continue
        ctx = AgentContext(paper_id=paper_id, bus=Bus(), data=dict(overrides))
        agents = [IngestAgent(), PriorArtAgent(), NoveltyAgent()]
        # The agents print progress to stdout (the graph build does). Send it
        # to stderr, so stdout carries only what this harness prints.
        with contextlib.redirect_stdout(sys.stderr):
            results = asyncio.run(run_agents(agents, ctx))
        record = paper_record(case, results)
        records.append(record)
        # A failed run is not recorded: an outage must not become a permanent
        # "not assessed". A run that completed and found nothing to assess is.
        if checkpoint is not None and not record["error"]:
            append_checkpoint(checkpoint, header, record)

    result = summarise(records)
    papers = result.pop("papers")
    skipped = list(skipped_rows or [])
    return {
        "run": dict(run or {}),
        **result,
        "n_skipped_rows": len(skipped),
        "skipped_rows": skipped,
        "papers": papers,
    }


# ---------------------------------------------------------------------------
# What a person reads
# ---------------------------------------------------------------------------

def summary_lines(result: dict) -> list[str]:
    """The result in a few lines, every count beside its denominator."""
    claims = result["claims"]
    lines = [
        f"papers: {result['n_assessed']} assessed of {result['n_cases']} "
        f"({result['n_not_assessed']} not assessed)",
        f"claims: {claims['assessed']} assessed of {claims['total']}",
    ]
    if result["rank_agreement"] is None:
        lines.append(f"rank agreement (Spearman): n/a ({result['agreement_note']})")
    else:
        lines.append(
            f"rank agreement (Spearman): {result['rank_agreement']:.3f}   "
            f"permutation p = {result['permutation_p']:.3f} "
            f"({N_PERMUTATIONS:,} permutations, seed {PERMUTATION_SEED})"
        )
    if result.get("n_skipped_rows"):
        where = ", ".join(str(row["line"]) for row in result["skipped_rows"])
        lines.append(f"rows skipped: {result['n_skipped_rows']} (lines {where})")
    return lines


def _system_score(record: dict) -> str:
    return "n/a" if record["model_score"] is None else f"{record['model_score']:.2f}"


def _cell(text: str) -> str:
    """*text* made safe for one Markdown table cell."""
    return " ".join(str(text).split()).replace("|", "\\|")


def render_markdown(result: dict) -> str:
    """The committed summary of a run, generated from its result."""
    run = result.get("run") or {}
    lines = [f"# Novelty vs. OpenReview ({run.get('date') or 'date not recorded'})", ""]
    if run:
        prompt = str(run.get("prompt_sha256") or "")[:12] or "not recorded"
        lines.append(
            f"- provider {run.get('provider') or 'not recorded'}, "
            f"model {run.get('model') or 'not recorded'}, prompt {prompt}"
        )
        if run.get("cases_file"):
            limit = f", first {run['limit']} only" if run.get("limit") else ""
            lines.append(f"- cases: {run['cases_file']}{limit}")
    lines += [f"- {line}" for line in summary_lines(result)]
    lines += ["", "| paper_id | system | human | assessed | reason |", "|---|---|---|---|---|"]
    for record in result["papers"]:
        lines.append(
            f"| {_cell(record['paper_id'])} | {_system_score(record)} "
            f"| {record['human_novelty']} | {'yes' if record['assessed'] else 'no'} "
            f"| {_cell(record['reason'])} |"
        )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def _at_least_one(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def _prepare_paths(out: str | None, checkpoint: str | None) -> None:
    """Make sure the result and the checkpoint can be written, before the run.

    Raises OSError otherwise. Finding out after the last paper that the
    output directory is a file would cost the whole run.
    """
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
    if checkpoint:
        cp = Path(checkpoint)
        cp.parent.mkdir(parents=True, exist_ok=True)
        with cp.open("a", encoding="utf-8"):
            pass

def main(
    argv: list[str] | None = None,
    *,
    llm: Callable[[str], str] | None = None,
    search: Callable[[str], list] | None = None,
) -> int:
    """Run the harness. *llm* and *search* are test seams, as in ``run_cases``."""
    parser = argparse.ArgumentParser(
        prog="python -m research_companion.eval.novelty_openreview",
        description="Novelty-vs-OpenReview evaluation harness.",
    )
    parser.add_argument(
        "cases",
        help="Path to a JSONL file with evaluation cases "
             '(each line: {"paper_id": "...", "human_novelty": 1-5})',
    )
    parser.add_argument("--limit", type=_at_least_one, default=None, metavar="N",
                        help="run only the first N usable cases")
    parser.add_argument("--checkpoint", metavar="FILE", default=None,
                        help="record each finished paper here; a later run with the same "
                             "file reuses them instead of calling the model again")
    parser.add_argument("--out", metavar="DIR", default=None,
                        help="directory to write novelty_openreview.json and .md")
    parser.add_argument("--provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = parser.parse_args(argv)

    run = run_info(provider=args.provider, model=args.model,
                   cases_file=args.cases, limit=args.limit)

    # Honest banner when the default providers have no key set
    if (
        llm is None
        and run["provider"] in ("anthropic", "openai")
        and not os.environ.get("ANTHROPIC_API_KEY")
        and not os.environ.get("OPENAI_API_KEY")
    ):
        print(
            "\n"
            "NOTE: Neither ANTHROPIC_API_KEY nor OPENAI_API_KEY is set.\n"
            "Live runs require a valid API key and network access.\n"
            "See eval/README.md for instructions on assembling cases and\n"
            "setting up credentials before running this harness.\n",
            file=sys.stderr,
        )

    try:
        _prepare_paths(args.out, args.checkpoint)
        cases, skipped = load_cases(args.cases)
        result = run_cases(cases, llm=llm, search=search, limit=args.limit, run=run,
                           skipped_rows=skipped, checkpoint=args.checkpoint)
    except (BenchFormatError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    exit_code = 0
    if args.out:
        from research_companion import store

        out_dir = Path(args.out)
        try:
            store.atomic_write_text(out_dir / "novelty_openreview.json",
                                    json.dumps(result, indent=2, ensure_ascii=False) + "\n")
            store.atomic_write_text(out_dir / "novelty_openreview.md", render_markdown(result))
        except OSError as exc:
            # The run is already paid for: say so, and still print the result.
            print(f"error: could not write the result to {out_dir}: {exc}", file=sys.stderr)
            exit_code = 2
        else:
            # stderr, so --json leaves stdout as nothing but the result
            print(f"Results written to {out_dir}", file=sys.stderr)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        for line in summary_lines(result):
            print(line)
        for row in result["papers"]:
            why = "" if row["assessed"] else f"  not assessed: {row['reason']}"
            print(f"  {row['paper_id']}  human={row['human_novelty']}"
                  f"  system={_system_score(row)}{why}")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
