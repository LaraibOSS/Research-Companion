"""Matching passages by meaning: what is ready, and making it ready.

Ask, the chat assistant and the paper writer rank passages by their words.
When a paper's passages have been embedded, they are ranked by meaning as
well, so a passage that says the same thing in other words is found.

This module reports how much of the library is embedded for the model named
in Settings, and embeds the rest. Vectors made by another model are counted
as not ready: vectors from two models cannot be compared.
"""
from __future__ import annotations

import os
from collections.abc import Callable

from research_companion import embed, store

#: Why matching by meaning cannot run, in the words shown to the owner.
REASON_OFF = ("Matching by meaning is switched off. Passages are matched by their words only.")
REASON_NO_PACKAGE = ("No embedding model can be loaded on this machine. Install the optional "
                     "package with: pip install \"research-companion[semantic]\"")
REASON_LOAD_FAILED = "The embedding model {model} could not be loaded on this machine. The loader said: {why}"


def _papers(paper_ids: list[str] | None) -> list[store.PaperMetadata]:
    metas = store.list_papers()
    if paper_ids is not None:
        wanted = set(paper_ids)
        metas = [m for m in metas if m.paper_id in wanted]
    return metas


def _has_text(paper_id: str) -> bool:
    try:
        return bool((store.load_text(paper_id) or "").strip())
    except Exception:
        return False


def backend() -> str:
    """Which embedder would be used: "local", "remote" or "none".

    Does not load a model: "local" means the owner switched it on, not that
    the model was seen to load.
    """
    if embed.local_enabled():
        return "local"
    if os.environ.get("HF_TOKEN"):
        return "remote"
    return "none"


def status(paper_ids: list[str] | None = None) -> dict:
    """How much of the library is embedded for the model named in Settings.

    Every paper falls in exactly one of: ready, not ready, no text. A paper
    with no text (details only) can never be matched and is counted apart,
    not as a failure.
    """
    model = embed.configured_model()
    ready, waiting, no_text = [], [], []
    for meta in _papers(paper_ids):
        if not _has_text(meta.paper_id):
            no_text.append(meta.paper_id)
        elif store.load_embeddings(meta.paper_id, embed_model=model) is not None:
            ready.append(meta.paper_id)
        else:
            waiting.append(meta.paper_id)
    which = backend()
    with_text = len(ready) + len(waiting)
    # Switching the setting on proves nothing about the model. Stored vectors
    # are used only if the question can be embedded too, so a model that
    # failed to load means words only, however many papers are "ready".
    model_state = embed.local_model_state(model) if which == "local" else ""
    reason = "" if which != "none" else REASON_OFF
    if model_state == "failed":
        why = " ".join(embed.local_load_error(model).split())[:400]
        reason = REASON_LOAD_FAILED.format(model=model, why=why)
    return {
        "model": model,
        "backend": which,
        "enabled": which != "none",
        "papers": with_text + len(no_text),
        "with_text": with_text,
        "ready": len(ready),
        "not_ready": len(waiting),
        "not_ready_ids": waiting,
        "no_text": len(no_text),
        # Meaning is used for a search only when the question can be embedded
        # too; ready vectors with no embedder are not used.
        "in_use": which != "none" and bool(ready) and model_state != "failed",
        # "" unless the model on this machine is the one in use.
        "model_state": model_state,
        "reason": reason,
    }


def prepare(paper_ids: list[str] | None = None,
            progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Embed every paper with text that has no vectors for the current model.

    A paper that fails is recorded with the reason and the rest go on. When
    no embedder can be had at all, nothing is attempted and the answer says
    why: a run that did nothing is not reported as a run.
    """
    before = status(paper_ids)
    model = before["model"]
    if before["backend"] == "none":
        return {**before, "ran": False, "embedded": 0, "failed": [], "reason": REASON_OFF}
    if before["backend"] == "local" and embed.local_embedder(model) is None:
        # The loader's own words when it gave any: "not installed" and "the
        # installed packages do not fit each other" need different fixes.
        why = " ".join(embed.local_load_error(model).split())[:400]
        if "No module named 'sentence_transformers'" in why:
            why = ""                      # plainly not installed: say how to install
        reason = (REASON_LOAD_FAILED.format(model=model, why=why) if why
                  else f"{REASON_NO_PACKAGE} The model asked for was {model}.")
        return {**before, "ran": False, "embedded": 0, "failed": [], "reason": reason}
    todo = before["not_ready_ids"]
    embedded, failed = 0, []
    for i, pid in enumerate(todo, start=1):
        if progress is not None:
            progress(i, len(todo), pid)
        try:
            payload = embed.embed_paper_sections(pid, model=model)
        except Exception as exc:
            failed.append({"paper_id": pid, "reason": str(exc) or type(exc).__name__})
            continue
        if payload is None:
            failed.append({"paper_id": pid, "reason": "It has no passages to embed."})
        else:
            embedded += 1
    after = status(paper_ids)
    return {**after, "ran": True, "asked": len(todo), "embedded": embedded, "failed": failed}
