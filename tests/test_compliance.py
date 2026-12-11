from dataclasses import dataclass

from research_companion.compliance import DISCLAIMER, check_compliance
from research_companion.refcheck.validate import Reference
from research_companion.venues import Venue


def _v(**kw):
    base = dict(slug="v", name="V", kind="conference", scope="")
    base.update(kw)
    return Venue(**base)

def _find(res, name):
    return next(c for c in res["checks"] if c["check"] == name)

def test_page_over_limit_is_warning():
    # A whole-PDF page count can't isolate main-text length (unlimited appendices),
    # so an over-count is a warning to verify, not a definitive desk-reject.
    res = check_compliance(_v(page_limit=8), fulltext="body", page_count=14)
    c = _find(res, "page_limit")
    assert c["status"] == "finding" and c["severity"] == "warning"
    assert res["counts"]["warning"] == 1
    assert res["counts"]["desk_reject"] == 0
    assert res["disclaimer"] == DISCLAIMER

def test_page_within_slack_is_ok():
    # limit 8, slack 4 -> up to 12 pages passes
    res = check_compliance(_v(page_limit=8), fulltext="body", page_count=11)
    assert _find(res, "page_limit")["status"] == "ok"

def test_page_skipped_without_pdf():
    res = check_compliance(_v(page_limit=8), fulltext="body", page_count=None)
    c = _find(res, "page_limit")
    assert c["status"] == "skipped" and "no PDF" in c["message"]

def test_page_skipped_when_venue_has_no_limit():
    res = check_compliance(_v(), fulltext="body", page_count=20)
    assert _find(res, "page_limit")["status"] == "skipped"

def test_abstract_over_limit_is_warning():
    res = check_compliance(_v(abstract_word_limit=5), fulltext="b",
                           abstract="one two three four five six seven")
    c = _find(res, "abstract_word_limit")
    assert c["status"] == "finding" and c["severity"] == "warning"

@dataclass
class _S:  # minimal stand-in for sections.Section
    title: str

def test_required_section_present_via_tree():
    v = _v(required_sections=(("limitations",),))
    res = check_compliance(v, fulltext="x", sections=[_S("5. Limitations"), _S("Introduction")])
    assert _find(res, "section:limitations")["status"] == "ok"

def test_required_section_missing_is_desk_reject():
    v = _v(required_sections=(("limitations",),))
    res = check_compliance(v, fulltext="Intro\nResults\n", sections=[_S("Introduction")])
    c = _find(res, "section:limitations")
    assert c["status"] == "finding" and c["severity"] == "desk_reject"

def test_required_section_synonym_group_any_match():
    v = _v(required_sections=(("broader impact", "ethics statement"),))
    res = check_compliance(v, fulltext="x", sections=[_S("Ethics Statement")])
    assert _find(res, "section:broader impact")["status"] == "ok"

def test_required_section_fulltext_fallback():
    # section missed by the tree but present as a heading-like line in fulltext
    v = _v(required_sections=(("limitations",),))
    res = check_compliance(v, fulltext="Intro text\nLimitations\nWe discuss...\n", sections=[])
    assert _find(res, "section:limitations")["status"] == "ok"

def test_required_section_fulltext_fallback_rejects_prose():
    v = _v(required_sections=(("limitations",),))
    res = check_compliance(v, fulltext="Limitations of this dataset are notable in practice.\n", sections=[])
    c = _find(res, "section:limitations")
    assert c["status"] == "finding" and c["severity"] == "desk_reject"

def test_required_section_fulltext_fallback_accepts_heading_with_colon():
    v = _v(required_sections=(("limitations",),))
    res = check_compliance(v, fulltext="Body\nLimitations:\nWe note...\n", sections=[])
    assert _find(res, "section:limitations")["status"] == "ok"

def test_required_sections_skipped_when_venue_has_none():
    res = check_compliance(_v(), fulltext="x", sections=[])
    assert _find(res, "required_sections")["status"] == "skipped"

def test_anonymization_skipped_when_not_blind():
    res = check_compliance(_v(anonymized=False), fulltext="a@b.com")
    assert _find(res, "anonymization")["status"] == "skipped"

def test_anonymization_flags_email_in_header():
    res = check_compliance(_v(anonymized=True), fulltext="Title\njane@univ.edu\nBody")
    hits = [c for c in res["checks"] if c["check"] == "anonymization" and c["status"] == "finding"]
    assert hits and all(c["severity"] == "warning" for c in hits)

def test_anonymization_flags_self_reference():
    res = check_compliance(_v(anonymized=True),
                           fulltext="In our previous work [3] we showed X.")
    assert any(c["check"] == "anonymization" and c["status"] == "finding" for c in res["checks"])

def test_anonymization_clean_is_ok():
    res = check_compliance(_v(anonymized=True), fulltext="A fully blind body with no leaks.")
    assert _find(res, "anonymization")["status"] == "ok"

def test_citation_skipped_without_references():
    res = check_compliance(_v(), fulltext="x", references=None)
    assert _find(res, "citation_completeness")["status"] == "skipped"

def test_citation_flags_mostly_incomplete():
    refs = [Reference(title="A"), Reference(title="B"),
            Reference(title="C", year=2020, doi="10.1/x")]
    res = check_compliance(_v(), fulltext="x", references=refs)
    c = _find(res, "citation_completeness")
    assert c["status"] == "finding" and c["severity"] == "warning"

def test_citation_ok_when_mostly_complete():
    refs = [Reference(title="A", year=2019, doi="10.1/a"),
            Reference(title="B", year=2020, arxiv_id="2001.1")]
    res = check_compliance(_v(), fulltext="x", references=refs)
    assert _find(res, "citation_completeness")["status"] == "ok"


# -- a required section given as a paragraph with a run-in heading -------------------
#
# A real draft ends its discussion with "Limitations. Our conclusions rest on
# three public checkpoints ...". The check reported "no limitations section
# detected" as a likely desk rejection.

def test_a_paragraph_opening_with_the_heading_counts_and_is_said_to_be_a_paragraph():
    v = _v(required_sections=(("limitations",),))
    text = ("Discussion text ends here.\n\n"
            "Limitations. Our conclusions rest on three public checkpoints.\n")
    c = _find(check_compliance(v, fulltext=text, sections=[_S("Discussion")]),
              "section:limitations")
    assert c["status"] == "ok"
    assert c["message"] == ("'limitations' given as a paragraph with that heading, "
                            "not as a section of its own")


def test_a_bold_or_colon_run_in_heading_counts_too():
    v = _v(required_sections=(("limitations",), ("broader impact", "ethics statement")))
    text = "**Limitations.** We study one model.\nEthics Statement: this work uses public data.\n"
    res = check_compliance(v, fulltext=text, sections=[])
    assert _find(res, "section:limitations")["status"] == "ok"
    assert _find(res, "section:broader impact")["status"] == "ok"


def test_the_word_in_running_prose_is_still_not_a_section():
    v = _v(required_sections=(("limitations",),))
    for prose in ("limitations. of this kind are common in the field.\n",
                  "The limitations. are discussed elsewhere in the text.\n",
                  "Limitations of prior work are many. We address them.\n"):
        c = _find(check_compliance(v, fulltext=prose, sections=[]), "section:limitations")
        assert c["status"] == "finding" and c["severity"] == "desk_reject", prose


def test_a_run_in_heading_that_continues_with_and_counts():
    v = _v(required_sections=(("limitations",),))
    c = _find(check_compliance(v, fulltext="Limitations and future work. We leave this open.\n",
                               sections=[]), "section:limitations")
    assert c["status"] == "ok"


def test_a_real_section_is_still_reported_as_a_section():
    v = _v(required_sections=(("limitations",),))
    c = _find(check_compliance(v, fulltext="x", sections=[_S("6 Limitations")]),
              "section:limitations")
    assert c["message"] == "'limitations' section present"
