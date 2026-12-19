"""How a paper reports its results: numbers, and the signs of spread found.

The sentences are crafted; the patterns were also read against sixteen real
papers, where a ± inside "mean ± s.d. over seeds 42-44" and "means over
three seeds" were found, and an arXiv id was not counted as a result.
"""
from __future__ import annotations

from research_companion import cli, store
from research_companion.agents.findings import lane_detail
from research_companion.statcheck import check_stats
from research_companion.statcheck.spread import MIN_NUMBERS, note, reporting

RESULTS = ("Accuracy rose from 61.2% to 66.41 on GSM8K, and from 40% to 52.5% on ARC. "
           "The loss fell to 0.213 and exact match reached 71.25.")


def _signs(text: str) -> dict:
    return {s["sign"]: s["found"] for s in reporting(text)["signs"] if s["found"]}


def test_result_numbers_are_percentages_and_numbers_with_two_decimals():
    found = reporting(RESULTS)
    assert (found["percentages"], found["decimals"], found["result_numbers"]) == (3, 3, 6)
    # A section number, a version and a whole number are not results.
    assert reporting("See Section 3.1, with PyTorch 2.1 and 8 layers.")["result_numbers"] == 0


def test_identifiers_and_the_reference_list_are_not_results():
    text = RESULTS + "\n\nReferences\n[1] A. Graves. Adaptive computation time. arXiv:1603.08983, 99.99% cited.\n"
    found = reporting(text)
    assert found["result_numbers"] == 6 and found["reference_list_left_out"] is True
    assert reporting("As in arXiv:2502.05171 and doi 10.18653/v1/p19-1472.")["result_numbers"] == 0


def test_each_sign_of_spread_is_found_by_name():
    assert _signs("mean ± s.d. over seeds 42-44") == {"±": 1, "standard deviation": 1}
    assert _signs("66.4 +/- 0.3 and 12.1 +- 0.2") == {"±": 2}
    assert _signs("We report the standard error and 95% CI.") == {"standard error": 1, "confidence interval": 1}
    assert _signs("means over three seeds; error bars show 5 independent runs") == {
        "error bars": 1, "number of seeds or runs": 2}
    assert _signs("paired bootstrap, p < .01, a t-test") == {"significance test": 3}
    assert _signs("The model runs fast and the seed is fixed.") == {}


def test_the_note_says_what_was_looked_for_when_nothing_was_found():
    said = note(reporting(RESULTS))
    assert said.startswith("6 result numbers were read (3 percentages and 3 numbers with two or more decimals), "
                           "and no sign of spread was found in the text. Looked for: ±, standard deviation,")
    assert "number of seeds or runs, significance test." in said
    # Not found is not absent: the limit of the check is said with it.
    assert "a spread shown only in a figure, or lost when the PDF was read, is not seen" in said


def test_the_note_lists_what_was_found_and_does_not_say_it_belongs_to_a_result():
    said = note(reporting(RESULTS + " All numbers are means over three seeds, ± one standard deviation."))
    assert "Signs of spread found in the text: ±" in said and "number of seeds or runs (1)" in said
    assert "whether each belongs to a result is for you to read" in said


def test_too_few_numbers_gives_no_note():
    assert MIN_NUMBERS == 5 and note(reporting("Accuracy was 61.2% and 66.41.")) == ""
    assert note({}) == ""


def test_the_statistics_result_carries_the_count_and_its_numbers_do_not_change():
    report = check_stats(RESULTS)
    assert report["reporting"]["result_numbers"] == 6
    assert report["summary"]["n_tests"] == 0 and report["summary"]["text"] == "no parseable statistics found"
    detail = lane_detail("statsoundness", {"state": "done", "ok": True, "data": report})
    # Still not a pass, and the count of results is said beside it.
    assert any("not a pass" in n for n in detail["notes"])
    assert any(n.startswith("6 result numbers were read") for n in detail["notes"])
    assert detail["total"]["n"] == 0


def test_the_command_line_prints_the_note(isolated_papergraph_dir, capsys):
    store.PaperMetadata(paper_id="local:s1", title="Sample", authors=[], year=2026,
                        added_at="2026-01-01T00:00:00Z").save()
    store.save_text("local:s1", RESULTS)
    assert cli.main(["check-stats", "local:s1"]) == 0
    out = capsys.readouterr().out
    assert "no parseable statistics found" in out and "6 result numbers were read" in out
