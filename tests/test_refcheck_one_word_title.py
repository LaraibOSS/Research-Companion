"""A title that differs from the record by one word is flagged.

A title was accepted when it was 90% similar to the record's. A citation
whose title has one word replaced ("Chain of Thought Inference" for "Chain of
Thought Reasoning") is far above that, so it verified. On the HALLMARK dev
split 12 of 43 checked `near_miss_title` entries were flagged, and those for
other reasons.

The reason is given only when the two titles have the same number of words
and exactly one differs, and the two words are different words: a plural, a
spelling variant ("modelling", "modeling") or a short symbol is not judged.
"""
from __future__ import annotations

import pytest

from research_companion.refcheck.validate import Reference, validate_reference

_AUTHORS = ["Xuezhi Wang", "Jason Wei", "Dale Schuurmans"]
_RECORD_TITLE = "Self-Consistency Improves Chain of Thought Reasoning in Language Models"


def _verdict(cited_title: str, record_title: str = _RECORD_TITLE):
    ref = Reference(title=cited_title, authors=list(_AUTHORS), year=2023,
                    raw=f"{', '.join(_AUTHORS)}. {cited_title}. ICLR, 2023.")
    record = {"title": record_title, "authors": list(_AUTHORS), "year": 2023}
    return validate_reference(ref, lambda r: dict(record))


def test_one_replaced_word_is_flagged():
    verdict = _verdict("Self-Consistency Improves Chain of Thought Inference in Language Models")
    assert verdict.status == "suspect"
    assert verdict.reasons == [
        'Cited title differs from the matched record by one word: '
        '"inference" where the record has "reasoning"']


def test_the_same_title_is_accepted():
    assert _verdict(_RECORD_TITLE).status == "verified"


@pytest.mark.parametrize("cited, record", [
    # case, punctuation and hyphens
    ("self-consistency improves chain-of-thought reasoning in language models", _RECORD_TITLE),
    # a plural
    ("Diffusion Model Beat GANs on Image Synthesis",
     "Diffusion Models Beat GANs on Image Synthesis"),
    # a spelling variant
    ("Language Modelling with Gated Convolutional Networks",
     "Language Modeling with Gated Convolutional Networks"),
    # a symbol the catalogue spells out
    ("Learning with e Greedy Exploration in Bandits",
     "Learning with varepsilon Greedy Exploration in Bandits"),
    # a subtitle the citation leaves out: a different number of words
    ("GreaseLM: Graph REASoning Enhanced Language Models",
     "GreaseLM: Graph REASoning Enhanced Language Models for Question Answering"),
])
def test_differences_that_are_not_another_word_are_not_judged(cited, record):
    assert _verdict(cited, record).status == "verified"


def test_two_replaced_words_are_left_to_the_similarity_threshold():
    # Not this check's business: it claims exactly one word.
    verdict = _verdict("Self-Consistency Improves Chain of Thought Inference in Vision Models")
    assert not any("by one word" in r for r in verdict.reasons)


def test_a_short_title_is_not_judged():
    # In three words, one replaced word is a different title, which the
    # similarity threshold already decides.
    verdict = _verdict("Deep Residual Training", "Deep Residual Learning")
    assert not any("by one word" in r for r in verdict.reasons)


def test_a_record_with_other_authors_gets_no_title_word_reason():
    ref = Reference(title="Self-Consistency Improves Chain of Thought Inference in Language Models",
                    authors=["Someone Else", "Another Person"], year=2023)
    record = {"title": _RECORD_TITLE, "authors": list(_AUTHORS), "year": 2023}
    verdict = validate_reference(ref, lambda r: dict(record))
    assert verdict.reasons == ["Fewer than 60% of cited authors match the record"]
