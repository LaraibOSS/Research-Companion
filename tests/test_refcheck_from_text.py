"""Parsing a bibliography straight from a paper's text, with no model call.

`references_from_extraction` needs an LLM `build` first, so verifying that a
paper's citations exist -- a deterministic, network-only check -- was gated
behind a paid step. This path is free.

The property that matters most is **honest coverage**: a checker that silently
drops half a bibliography reports a clean result over references it never
looked at. Anything not parsed is returned, never discarded.
"""
from __future__ import annotations

from research_companion.refcheck.parse import (
    bibliography_section,
    references_from_text,
    split_reference_entries,
)

NUMBERED = """Introduction
We build on prior references in the literature.

References
[1] A. Smith and B. Jones. Graph retrieval for QA.
    In Proc. NeurIPS, 2023. arXiv:2301.01234
[2] C. Lee. Dense passage retrieval. ACL 2020. doi:10.1234/acl.2020.55
[3] D. Patel. A study of recurrence. 2022.

Appendix A
Extra proofs that mention 2021.
"""


def test_a_numbered_bibliography_parses_with_identifiers():
    refs, unparsed = references_from_text(NUMBERED)
    assert len(refs) == 3
    assert unparsed == []
    assert refs[0].year == 2023 and refs[0].arxiv_id == "2301.01234"
    assert refs[1].doi == "10.1234/acl.2020.55"
    assert refs[2].year == 2022


def test_a_wrapped_entry_stays_one_reference():
    """Entry [1] spans two lines. Splitting on newlines would invent a
    reference out of the continuation and report a phantom missing citation."""
    refs, _ = references_from_text(NUMBERED)
    assert "NeurIPS" in refs[0].raw
    assert len(refs) == 3


def test_an_appendix_is_not_parsed_as_citations():
    section = bibliography_section(NUMBERED)
    assert "Extra proofs" not in section
    assert "D. Patel" in section


def test_prose_mentioning_references_does_not_start_a_bibliography():
    assert bibliography_section("We build on prior references in the literature.") == ""
    assert references_from_text("Just prose, no heading.") == ([], [])


def test_the_last_heading_wins():
    """Papers cite the word in prose and some carry per-section lists; the real
    bibliography is the final one."""
    text = "References\n[1] Early stray line.\n\nReferences\n[1] The real one, 2024.\n"
    assert "The real one" in bibliography_section(text)
    assert "Early stray" not in bibliography_section(text)


def test_blank_line_separated_entries_are_supported():
    text = ("Bibliography\n\n"
            "Smith, A. (2023). Graph retrieval for question answering. NeurIPS.\n\n"
            "Lee, C. (2020). Dense passage retrieval. ACL.\n")
    refs, unparsed = references_from_text(text)
    assert len(refs) == 2
    assert unparsed == []


def test_fragments_are_reported_not_silently_dropped():
    """A page number left in the text is not a reference — but it must show up
    in `unparsed` so coverage can be reported honestly."""
    text = "References\n\nSmith, A. (2023). A real reference title here. NeurIPS.\n\n12\n"
    refs, unparsed = references_from_text(text)
    assert len(refs) == 1
    assert unparsed == ["12"]


def test_alternative_headings_are_recognised():
    for heading in ("References", "REFERENCES", "Bibliography", "Works Cited",
                    "6. References", "References:"):
        text = f"{heading}\n[1] Smith, A. A sufficiently long reference title. 2020.\n"
        refs, _ = references_from_text(text)
        assert len(refs) == 1, f"{heading!r} not recognised as a bibliography heading"


def test_empty_and_malformed_input_never_raises():
    for bad in ("", None, "   ", "References\n"):
        refs, unparsed = references_from_text(bad)
        assert refs == [] and unparsed == []
    assert split_reference_entries(None) == ([], [])


# ---------------------------------------------------------------------------
# A bibliography line is not a title
#
# Feeding text-parsed references into a validator tuned for clean, LLM-extracted
# titles produced "suspect" verdicts on perfectly correct citations. At the base
# rate this tool targets, false accusations are the failure that makes people
# stop reading the warnings -- so the matcher has to tolerate the two ways real
# bibliographies deviate, without excusing a genuinely wrong citation.
# ---------------------------------------------------------------------------

from research_companion.refcheck.matching import title_is_cited  # noqa: E402

ATTENTION = "Attention Is All You Need"
BERT = ("BERT: Pre-training of Deep Bidirectional Transformers for Language "
        "Understanding")


def test_surrounding_authors_and_venue_do_not_break_the_match():
    assert title_is_cited("Vaswani et al. Attention is all you need. NeurIPS 2017",
                          ATTENTION)


def test_a_truncated_title_still_matches():
    """Bibliographies routinely shorten long titles; that is not a miscitation."""
    assert title_is_cited(
        "Devlin et al. BERT: pre-training of deep bidirectional transformers. 2018",
        BERT)
    assert title_is_cited("Lee. Dense passage retrieval. ACL",
                          "Dense Passage Retrieval for Open-Domain Question Answering")


def test_an_exact_title_still_matches():
    assert title_is_cited(ATTENTION, ATTENTION)


def test_a_different_paper_is_still_caught():
    assert not title_is_cited("Smith. A completely different paper about frogs. 2020",
                              ATTENTION)


def test_a_short_generic_overlap_is_not_a_match():
    """"Deep learning" appears in thousands of titles; matching on it would
    verify almost anything."""
    assert not title_is_cited("Jones. Deep learning. 2019",
                              "Deep Learning for Molecular Property Prediction")


def test_an_empty_authoritative_title_never_matches():
    assert not title_is_cited("Anything at all", "")


def test_the_validator_compares_against_the_whole_cited_line():
    """The fix only works if validate_reference passes ref.raw, not ref.title."""
    import pathlib

    src = pathlib.Path("research_companion/refcheck/validate.py").read_text(encoding="utf-8")
    assert "title_is_cited(" in src
    assert "ref.raw or ref.title" in src


def test_a_page_number_is_not_glued_onto_the_previous_citation():
    """Extracted text carries page artifacts. Treating a bare "9" as a
    continuation corrupts that reference's title AND hides it from the unparsed
    count, so coverage looks complete when it is not."""
    text = ("References\n"
            "[1] Vaswani et al. Attention is all you need. NeurIPS 2017.\n"
            "9\n"
            "[2] Lee. Dense passage retrieval for open-domain QA. ACL 2020.\n")
    refs, unparsed = references_from_text(text)
    assert len(refs) == 2
    assert unparsed == ["9"]
    assert "9" not in refs[0].raw.split()[-1:]


def test_page_artifact_shapes():
    from research_companion.refcheck.parse import _PAGE_ARTIFACT_RE

    for stray in ("9", " 12 ", "Page 7", "- 7 -", "  1234"):
        assert _PAGE_ARTIFACT_RE.match(stray), f"{stray!r} should be a page artifact"
    for real in ("2020. A paper.", "Smith, A.", "1706.03762"):
        assert not _PAGE_ARTIFACT_RE.match(real), f"{real!r} is not a page artifact"


# ---------------------------------------------------------------------------
# The format the parser ACTUALLY produces
#
# Every test above passed while the parser found no bibliography at all in a
# real paper. The fixtures were hand-written plain text; the default parser
# emits MARKDOWN. Tests written against an assumed input format verify the
# assumption, not the system. These use the real shape, taken verbatim from
# docling output for arXiv:1706.03762.
# ---------------------------------------------------------------------------

MARKDOWN_REAL = """## Acknowledgements

We are grateful for their fruitful comments.

## References

- [1] Jimmy Lei Ba, Jamie Ryan Kiros, and Geoffrey E Hinton. Layer normalization.
  arXiv preprint arXiv:1607.06450, 2016.
- [2] Dzmitry Bahdanau, Kyunghyun Cho, and Yoshua Bengio. Neural machine
  translation by jointly learning to align and translate. CoRR, abs/1409.0473, 2014.
- [3] Denny Britz, Anna Goldie, Minh-Thang Luong, and Quoc V. Le. Massive
  exploration of neural machine translation architectures. CoRR, abs/1703.03906, 2017.

## Attention Visualizations
"""


def test_a_markdown_heading_starts_the_bibliography():
    """"## References" is what the default parser emits. Matching only a bare
    "References" finds nothing on the most common real input."""
    section = bibliography_section(MARKDOWN_REAL)
    assert section, "no bibliography found in real parser output"
    assert "Jimmy Lei Ba" in section


def test_markdown_list_bullets_do_not_hide_entry_markers():
    """Entries arrive as "- [1] ..." not "[1] ...". Missing the bullet collapses
    the whole bibliography into one giant reference."""
    refs, unparsed = references_from_text(MARKDOWN_REAL)
    assert len(refs) == 3, f"expected 3 entries, got {len(refs)}"
    assert unparsed == []


def test_identifiers_survive_the_real_format():
    refs, _ = references_from_text(MARKDOWN_REAL)
    assert refs[0].arxiv_id == "1607.06450"
    assert refs[0].year == 2016
    assert refs[1].year == 2014


def test_a_markdown_section_after_the_bibliography_ends_it():
    section = bibliography_section(MARKDOWN_REAL)
    assert "Attention Visualizations" not in section


def test_bold_and_numbered_heading_variants():
    for heading in ("## References", "### REFERENCES", "**References**",
                    "## 6. References", "# Bibliography"):
        text = f"{heading}\n- [1] Smith, A. A sufficiently long reference title here. 2020.\n"
        refs, _ = references_from_text(text)
        assert len(refs) == 1, f"{heading!r} not recognised"


def test_a_short_real_title_is_not_rejected_by_the_length_floor():
    """"Layer Normalization" normalises to 19 chars and matched its record
    100%, but a 20-char floor rejected it -- an arbitrary threshold turning a
    perfect match into a "suspect" verdict on a real paper."""
    assert title_is_cited(
        "Jimmy Lei Ba, Jamie Ryan Kiros, and Geoffrey E Hinton. Layer normalization",
        "Layer Normalization")


def test_the_floor_still_blocks_a_short_generic_phrase():
    assert not title_is_cited("Jones. Deep learning. 2019", "Deep Learning")
    assert not title_is_cited("Jones. Deep learning. 2019",
                              "Deep Learning for Molecular Property Prediction")


# ---------------------------------------------------------------------------
# probable_title: the lookup query
# ---------------------------------------------------------------------------

from research_companion.refcheck.parse import probable_title  # noqa: E402

REAL_ENTRIES = [
    ("Kaiming He, Xiangyu Zhang, Shaoqing Ren, and Jian Sun. Deep residual "
     "learning for image recognition. In Proceedings of the IEEE Conference, 2016",
     "Deep residual learning for image recognition"),
    ("Sepp Hochreiter and Jurgen Schmidhuber. Long short-term memory. Neural "
     "computation, 9(8):1735-1780, 1997",
     "Long short-term memory"),
    ("Jimmy Lei Ba, Jamie Ryan Kiros, and Geoffrey E Hinton. Layer normalization",
     "Layer normalization"),
    ("Dzmitry Bahdanau, Kyunghyun Cho, and Yoshua Bengio. Neural machine "
     "translation by jointly learning to align and translate. CoRR, 2014",
     "Neural machine translation by jointly learning to align and translate"),
]


def test_probable_title_extracts_the_title_from_real_entries():
    """Searching a catalogue with the whole line found nothing: on a real
    40-reference paper that alone put 18 well-known papers in "not found"."""
    for raw, expected in REAL_ENTRIES:
        assert probable_title(raw) == expected, raw[:60]


def test_a_three_word_title_beats_a_longer_author_list():
    """Scoring by length prefers the authors here; scoring by lowercase ratio
    does not."""
    assert probable_title(
        "Sepp Hochreiter and Jurgen Schmidhuber. Long short-term memory. "
        "Neural computation, 9(8):1735-1780, 1997") == "Long short-term memory"


def test_a_bare_title_survives_unchanged():
    assert probable_title("Attention Is All You Need") == "Attention Is All You Need"
    assert probable_title("") == ""


def test_the_lookup_queries_the_extracted_title():
    """The fix only works if retrieval searches with the title inside the
    line. It now goes through parse.cited_title, which guesses with
    probable_title for a line and uses a title supplied as its own field."""
    import pathlib

    src = pathlib.Path("research_companion/refcheck/retrieval.py").read_text(encoding="utf-8")
    assert src.count("items = search(cited_title(ref))") == 2
    assert "items = search(ref.title)" not in src
    # and candidate acceptance must use the whole-line comparison too
    assert "title_is_cited(cited" in src


# ---------------------------------------------------------------------------
# A short catalogue title inside a longer cited title is not the same work.
#
# title_is_cited measures the shared run against the RECORD's title only, so
# "Deep Reinforcement Learning" sits at 100% inside a line citing a paper that
# merely starts with those words. That verified a reference nobody wrote.
# ---------------------------------------------------------------------------

from research_companion.refcheck import matching as _m  # noqa: E402
from research_companion.refcheck.parse import probable_title as _pt  # noqa: E402
from research_companion.refcheck.validate import Reference as _Ref  # noqa: E402
from research_companion.refcheck.validate import validate_reference as _validate  # noqa: E402

_FAKE = ("J. Doe and A. Nobody. Deep reinforcement learning for protein folding "
         "dynamics in zero gravity. NeurIPS 2023.")
_SHORT_RECORD = {"title": "Deep Reinforcement Learning", "authors": ["Yuxi Li"], "year": 2018}


def test_the_title_test_alone_cannot_tell_them_apart():
    # Pins WHY the second check exists: this still passes on title alone.
    assert title_is_cited(_FAKE, _SHORT_RECORD["title"])
    assert _m.title_matched_by_containment(_FAKE, _SHORT_RECORD["title"], _pt(_FAKE))


def test_a_fabricated_reference_is_not_verified_by_a_shorter_real_title():
    ref = _Ref(title=_FAKE, raw=_FAKE)
    verdict = _validate(ref, lambda r: _SHORT_RECORD)
    assert verdict.status != "verified"
    assert any("authors" in r for r in verdict.reasons)


def test_best_match_does_not_accept_a_contained_title_with_no_author_in_common():
    from research_companion.refcheck.retrieval import _best_match
    ref = _Ref(title=_FAKE, raw=_FAKE)
    assert _best_match(ref, [_SHORT_RECORD], lambda item: item, floor=0.6) is None


def test_a_real_citation_with_surrounding_text_still_verifies():
    line = "Vaswani et al. Attention is all you need. NeurIPS 2017"
    record = {"title": "Attention Is All You Need",
              "authors": ["Ashish Vaswani", "Noam Shazeer"], "year": 2017}
    assert _validate(_Ref(title=line, raw=line), lambda r: record).status == "verified"


def test_a_truncated_real_citation_still_verifies():
    line = "Devlin, Chang, Lee. BERT: pre-training of deep bidirectional transformers. NAACL"
    record = {"title": "BERT: Pre-training of Deep Bidirectional Transformers for "
                       "Language Understanding",
              "authors": ["Jacob Devlin", "Ming-Wei Chang"], "year": 2019}
    assert _validate(_Ref(title=line, raw=line), lambda r: record).status == "verified"


def test_a_title_plus_identifier_needs_no_author():
    # LLM-extracted references are often "Title. arXiv:id" with no authors.
    line = "Attention Is All You Need. arXiv:1706.03762"
    assert not _m.title_matched_by_containment(line, "Attention Is All You Need", _pt(line))


def test_author_agreement_survives_accents_particles_and_missing_authors():
    assert _m.authors_corroborate("K. Müller. A title.", ["Klaus Muller"]) is True
    assert _m.authors_corroborate("L. van der Maaten and G. Hinton. t-SNE.",
                                  ["Laurens van der Maaten"]) is True
    # No authors on the record is "nothing to compare", not a disagreement.
    assert _m.authors_corroborate("Anyone. Anything.", []) is None
    assert _m.authors_corroborate("Anyone. Anything.", ["Somebody Else"]) is False


# ---------------------------------------------------------------------------
# Bibliographies with no numeric markers and no blank lines between entries.
#
# These used to come back as ONE reference with nothing unparsed -- a single
# lookup reported as full coverage of a list that was never split.
# ---------------------------------------------------------------------------

from research_companion.refcheck.parse import split_reference_entries as _split  # noqa: E402

_APA = """Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention is all you need. NeurIPS.
Devlin, J., Chang, M.-W., & Lee, K. (2019). BERT: Pre-training of deep bidirectional transformers. NAACL.
He, K., Zhang, X., Ren, S., & Sun, J. (2016). Deep residual learning for image recognition. CVPR.
Kingma, D. P., & Ba, J. (2015). Adam: A method for stochastic optimization. ICLR."""


def test_author_year_entries_one_per_line_are_split():
    entries, unparsed = _split(_APA)
    assert len(entries) == 4 and unparsed == []
    assert entries[1].startswith("Devlin, J.")


def test_a_wrapped_tail_stays_with_its_own_entry():
    text = ("Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention is all you need.\n"
            "In Advances in Neural Information Processing Systems, pp. 5998-6008.\n"
            "Devlin, J., Chang, M.-W., & Lee, K. (2019). BERT: Pre-training of deep\n"
            "bidirectional transformers for language understanding. NAACL.")
    entries, unparsed = _split(text)
    assert len(entries) == 2 and unparsed == []
    assert entries[0].endswith("pp. 5998-6008.")
    assert entries[1].startswith("Devlin, J.") and entries[1].endswith("NAACL.")


def test_alpha_labelled_entries_are_split_and_labels_removed():
    text = ("[Vas17] A. Vaswani, N. Shazeer. Attention is all you need. NeurIPS, 2017.\n"
            "[DCLT19] J. Devlin, M. Chang. BERT: Pre-training of deep bidirectional\n"
            "  transformers. NAACL, 2019.\n"
            "[He16] K. He, X. Zhang. Deep residual learning for image recognition. CVPR, 2016.")
    entries, unparsed = _split(text)
    assert len(entries) == 3 and unparsed == []
    assert not any(e.startswith("[") for e in entries)
    assert "transformers. NAACL, 2019." in entries[1]


def test_bulleted_entries_are_split_and_a_page_number_is_reported_not_glued():
    text = ("- A. Vaswani, N. Shazeer. Attention is all you need. NeurIPS, 2017.\n"
            "- J. Devlin, M. Chang. BERT: Pre-training of deep bidirectional transformers. 2019.\n"
            "7\n"
            "- K. He, X. Zhang. Deep residual learning for image recognition. CVPR, 2016.")
    entries, unparsed = _split(text)
    assert len(entries) == 3
    assert unparsed == ["7"]
    assert not any(e.endswith(" 7") for e in entries)


def test_a_single_wrapped_entry_is_still_one_entry():
    text = ("Vaswani, A., Shazeer, N., Parmar, N., Uszkoreit, J., Jones, L. (2017). Attention\n"
            "is all you need. In Advances in Neural Information Processing Systems.")
    entries, unparsed = _split(text)
    assert len(entries) == 1 and unparsed == []


# ---------------------------------------------------------------------------
# Authors as a second opinion, measured on eval/cases/refcheck_smoke.jsonl:
# detection 60% -> 73%, false accusations 6.7% -> 0%.
# ---------------------------------------------------------------------------

_DL = {"title": "Deep learning", "authors": ["Yann LeCun", "Yoshua Bengio", "Geoffrey Hinton"],
       "year": 2015}


def test_a_real_short_title_cited_by_its_authors_verifies():
    line = "Yann LeCun, Yoshua Bengio, and Geoffrey Hinton. Deep learning. Nature, 521:436-444, 2015."
    assert _validate(_Ref(title=line, raw=line), lambda r: _DL).status == "verified"


def test_the_generic_phrase_guard_still_holds_for_a_different_work():
    # Same short phrase, authors who did not write the record: still refused.
    line = "Jones. Deep learning. 2019"
    assert not _m.short_title_matches_exactly(line, _DL["title"], _pt(line), _DL["authors"])
    assert _validate(_Ref(title=line, raw=line), lambda r: _DL).status != "verified"


def test_invented_authors_on_a_real_title_are_flagged():
    record = {"title": "Attention Is All You Need",
              "authors": ["Ashish Vaswani", "Noam Shazeer"], "year": 2017}
    line = "Daniel Okoro and Sarah Whitfield. Attention is all you need. In NeurIPS, 2017."
    verdict = _validate(_Ref(title=line, raw=line), lambda r: record)
    assert verdict.status == "suspect"
    assert any("authors appear" in r for r in verdict.reasons)


def test_a_title_only_line_is_not_asked_for_authors():
    # Model-extracted references are often the title alone; asking them for
    # an author in common would accuse every one.
    record = {"title": "Attention Is All You Need", "authors": ["Ashish Vaswani"], "year": 2017}
    for line in ("Attention Is All You Need. arXiv:1706.03762", "Attention is all you need"):
        assert not _m.names_people(line, _pt(line))
        assert _validate(_Ref(title=line, raw=line), lambda r: record).status == "verified"


# -- text read from a PDF with no headings and a blank line after every line ----
#
# The lines below are how the default PDF reader returns the bibliography of
# arXiv:2502.05171: one blank line after each physical line, the paper's title
# as a running header on each page, a bare page number, and then the appendix
# with no heading. The checker made 812 "references" of about 60.

_DOUBLE_SPACED = "\n\n".join([
    "References",
    "Samira Abnar, Omid Saremi, Laurent Dinh, Shantel Wilson,",
    "Miguel Angel Bautista, Chen Huang, Vimal Thilak, Etai Littwin, Jiatao Gu, "
    "Josh Susskind, and Samy Bengio. 2023. Adaptivity and Modularity for "
    "Efficient Generalization Over Task",
    "Complexity. arxiv:2310.08866[cs].",
    "AI2. 2024. OLMo 1.7-7B: A 24 point improvement on MMLU.",
    "Zeyuan Allen-Zhu and Yuanzhi Li. 2024. Physics of language",
    "models: Part 3.1, knowledge storage and extraction. In Proceedings of the "
    "41st International Conference on Machine Learning,",
    "volume 235 of ICML'24, pages 1067-1077, Vienna, Austria.",
    "JMLR.org.",
    "S.-I. Amari. 1972. Learning Patterns and Pattern Sequences by",
    "Self-Organizing Nets of Threshold Elements. IEEE Transactions on Computers, "
    "C-21(11):1197-1206.",
    "14",
    "Scaling up Test-Time Compute with Latent Reasoning: A Recurrent Depth Approach",
    "Jean Kaddour, Ming Xu, Zhihan Zhang, and 14 others. 2024.",
    "BigCodeBench: Benchmarking Code Generation with Diverse",
    "Function Calls and Complex Instructions.",
    "21",
    "Scaling up Test-Time Compute with Latent Reasoning: A Recurrent Depth Approach",
    *[f"{i * 10} {i * 10 + 10} plotted value on the axis of a figure" for i in range(40)],
    "22",
    "Scaling up Test-Time Compute with Latent Reasoning: A Recurrent Depth Approach",
    "We trained the model in 2024 on a single node.",
])


def test_a_blank_line_after_every_line_does_not_make_each_line_a_reference():
    refs, _unparsed = references_from_text(_DOUBLE_SPACED)
    starts = [r.raw.split(".")[0][:20] for r in refs]
    assert len(refs) == 5, starts
    assert refs[0].raw.startswith("Samira Abnar") and refs[0].arxiv_id == "2310.08866"
    assert refs[2].raw.startswith("Zeyuan Allen-Zhu") and refs[2].raw.endswith("JMLR.org.")
    assert refs[4].raw.endswith("Function Calls and Complex Instructions.")


def test_an_appendix_with_no_heading_is_not_parsed_as_citations():
    section = bibliography_section(_DOUBLE_SPACED)
    assert "plotted value" not in section
    assert "single node" not in section
    assert "Function Calls and Complex Instructions." in section


def test_a_running_header_is_not_part_of_an_entry():
    assert "A Recurrent Depth Approach" not in bibliography_section(_DOUBLE_SPACED)


def test_page_numbers_are_still_reported_not_dropped():
    _refs, unparsed = references_from_text(_DOUBLE_SPACED)
    assert "14" in unparsed


def test_a_bibliography_with_no_years_is_left_whole():
    lines = [f"Author Number{i}, A. A title about topic number {i} with enough words."
             for i in range(60)]
    section = bibliography_section("References\n" + "\n".join(lines))
    assert len(section.splitlines()) == 60


def test_a_table_caption_after_the_references_ends_them():
    text = ("References\n"
            "A. Graves. Adaptive Computation Time for Recurrent Neural Networks. "
            "arXiv:1603.08983 , 2016.\n"
            "C. Clark et al. BoolQ: Exploring the Surprising Difficulty of Natural Yes/No "
            "Questions. NAACL , 2019.\n"
            "Table 5: Per-seed accuracy (%) for every configuration.\n"
            "| Seed | Bench | A | B |\n"
            "|---|---|---|---|\n")
    refs, unparsed = references_from_text(text)
    assert len(refs) == 2 and unparsed == []


# A review copy prints a line number in the margin of every line. Where the
# reference list ends before the page does, the numbers of the empty lines
# are all that is left: "843", "844", "845", ... Each was counted as an entry
# that could not be read: 55 of them on a real draft, next to 34 references.
def test_margin_line_numbers_are_not_counted_as_unread_entries():
    numbers = "\n\n".join(str(n) for n in range(843, 853))
    text = ("References\n\n"
            "- A. Graves. 2016. Adaptive computation time for recurrent neural networks.\n"
            "- S. Bai, J. Z. Kolter, and V. Koltun. 2019. Deep equilibrium models.\n"
            "- A. Banino, J. Balaguer, and C. Blundell. 2021. PonderNet: Learning to ponder.\n\n"
            + numbers + "\n")
    refs, unparsed = references_from_text(text)
    assert len(refs) == 3
    assert unparsed == []


def test_a_lone_number_or_a_run_that_does_not_count_up_is_still_reported():
    # Not a margin: these may be page numbers that swallowed part of an entry.
    text = ("References\n\n"
            "Smith, A. (2023). A real reference title here. NeurIPS.\n\n12\n\n"
            "Jones, B. (2022). Another real reference title. ICML.\n\n14\n\n"
            "Brown, C. (2021). A third real reference title. ACL.\n\n19\n")
    refs, unparsed = references_from_text(text)
    assert len(refs) == 3
    assert unparsed == ["12", "14", "19"]


def test_two_numbers_in_a_row_are_not_yet_a_margin():
    text = ("References\n\n"
            "Smith, A. (2023). A real reference title here. NeurIPS.\n\n12\n\n13\n")
    _, unparsed = references_from_text(text)
    assert unparsed == ["12", "13"]


# A PDF marks a word hyphenated across a line with an invisible character.
# Left in the entry, the title was sent to the catalogues with the mark in the
# middle of a word, and a real paper came back not found.
def test_a_word_broken_across_a_line_is_one_word_again():
    text = ("References\n\n"
            "Bai, S., Kolter, J. Z., and Koltun, V. Deep equilibrium mod\ufffe\n"
            "els. Advances in neural information processing systems, 32, 2019.\n\n"
            "Bai, S., Koltun, V., and Kolter, J. Z. Stabilizing equilib\u00adrium models by "
            "jacobian regularization. arXiv preprint arXiv:2106.14342, 2021.\n\n"
            "Graves, A. Adaptive computation time for recurrent neural networks. 2016.\n")
    refs, _ = references_from_text(text)
    assert len(refs) == 3
    assert "Deep equilibrium models." in refs[0].raw
    assert "Stabilizing equilibrium models" in refs[1].raw
    assert not any(mark in r.raw for r in refs for mark in "\u00ad\ufffe\uffff")


# ---------------------------------------------------------------------------
# A list with no numbers whose authors are written in full, given name first.
# The lines below are a published paper's reference list as the PDF reader
# gave it: one blank line after every physical line.
# ---------------------------------------------------------------------------

_FULL_NAME_LIST = "\n\n".join([
    "Joshua Ainslie, James Lee-Thorp, Michiel de Jong, Yury Zemlyanskiy, Federico Lebrón, and Sumit Sanghai.",
    "GQA: training generalized multi-query transformer models from multi-head checkpoints. In Proceedings of",
    "the 2023 Conference on Empirical Methods in Natural Language Processing, EMNLP 2023, Singapore, December",
    "6-10, 2023, pages 4895–4901, 2023a. doi: 10.18653/V1/2023.EMNLP-MAIN.298.",
    "Joshua Ainslie, James Lee-Thorp, Michiel De Jong, Yury Zemlyanskiy, Federico Lebrón, and Sumit Sanghai.",
    "Gqa: Training generalized multi-query transformer models from multi-head checkpoints. arXiv preprint",
    "arXiv:2305.13245, 2023b.",
    "Loubna Ben Allal, Anton Lozhkov, Elie Bakouch, Leandro von Werra, and Thomas Wolf. Smollm - blazingly fast",
    "and remarkably powerful, 2024.",
    "Sangmin Bae, Jongwoo Ko, Hwanjun Song, and Se-Young Yun. Fast and robust early-exiting framework for",
    "autoregressive language models with synchronized parallel decoding. In Houda Bouamor, Juan Pino, and",
    "Kalika Bali, editors, Proceedings of the 2023 Conference on Empirical Methods in Natural Language Processing,",
    "pages 5910–5924, Singapore, dec 2023. Association for Computational Linguistics. doi: 10.18653/v1/2023.",
    "emnlp-main.362. URL https://aclanthology.org/2023.emnlp-main.362.",
    "Muzhi Dai, Chenxu Yang, and Qingyi Si. S-grpo: Early exit via reinforcement learning in reasoning models.",
    "arXiv preprint arXiv:2505.07686, 2025.",
    "Tri Dao. Flashattention-2: Faster attention with better parallelism and work partitioning. arXiv preprint",
    "arXiv:2307.08691, 2023.",
    "Tri Dao, Dan Fu, Stefano Ermon, Atri Rudra, and Christopher Ré. Flashattention: Fast and memory-efficient",
    "exact attention with io-awareness. Advances in neural information processing systems, 35:16344–16359, 2022.",
    "DeepSeek-AI. Deepseek-v3 technical report. arXiv preprint arXiv: 2412.19437, 2024.",
])


def test_a_list_of_full_names_is_split_one_entry_per_reference():
    """An author line such as "Joshua Ainslie, James Lee-Thorp, ..." read as
    the wrapped tail of the entry above, so two references came out glued
    together: 89 of 106 entries of this list did not start with an author."""
    from research_companion.refcheck.parse import split_reference_entries

    entries, unparsed = split_reference_entries(_FULL_NAME_LIST)
    assert unparsed == []
    assert [e.split(",")[0].split(".")[0] for e in entries] == [
        "Joshua Ainslie", "Joshua Ainslie", "Loubna Ben Allal", "Sangmin Bae",
        "Muzhi Dai", "Tri Dao", "Tri Dao", "DeepSeek-AI"]
    assert entries[1].endswith("arXiv:2305.13245, 2023b.")
    assert entries[5].startswith("Tri Dao. Flashattention-2")          # one author


def test_a_link_broken_across_a_line_stays_with_its_entry():
    """"emnlp-main.362. URL https://..." carries a year, so it used to start
    an entry of its own. No entry opens in lower case."""
    from research_companion.refcheck.parse import split_reference_entries

    entries, _ = split_reference_entries(_FULL_NAME_LIST)
    bae = next(e for e in entries if e.startswith("Sangmin Bae"))
    assert bae.endswith("emnlp-main.362. URL https://aclanthology.org/2023.emnlp-main.362.")
    assert not any(e.startswith("emnlp-main") for e in entries)


def test_a_surname_particle_in_lower_case_still_opens_an_entry():
    from research_companion.refcheck.parse import split_reference_entries

    section = "\n".join([
        "Hinton, G. Distilling the knowledge in a neural network. arXiv preprint, 2015.",
        "van der Maaten, L. and Hinton, G. Visualizing data using t-SNE. JMLR, 2008.",
        "Vaswani, A. Attention is all you need. NeurIPS, 2017.",
    ])
    entries, _ = split_reference_entries(section)
    assert len(entries) == 3 and entries[1].startswith("van der Maaten")


def test_a_publisher_line_is_not_an_author_in_a_list_written_surname_first():
    """"Morgan Kaufmann. San Francisco" has the shape of "Tri Dao. Flash...".
    It is trusted as an author only in a list seen to write names in full."""
    from research_companion.refcheck.parse import split_reference_entries

    section = "\n".join([
        "Pearl, J. Probabilistic reasoning in intelligent systems, 1988.",
        "Morgan Kaufmann. San Francisco",
        "Quinlan, J. R. C4.5: programs for machine learning, 1993.",
        "Vaswani, A. Attention is all you need. NeurIPS, 2017.",
    ])
    entries, _ = split_reference_entries(section)
    assert len(entries) == 3
    assert entries[0].endswith("Morgan Kaufmann. San Francisco")
