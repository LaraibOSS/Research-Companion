"""Reported numbers checked against the logs and result files a researcher supplies.

A paper reports "92.3% accuracy". The researcher points the tool at the folder
their experiments wrote. The check looks for each reported number in those
files and says which it found and which it did not.

It is arithmetic, not judgement. "Not found" means the number is not in the
files that were read, which is not the same as the number being wrong: the
run may not be in the folder. "Found" means a number that rounds to the
reported one is there, which is not proof the paper describes that run. Both
limits are stated in the result.
"""
from __future__ import annotations

import json

import pytest

from research_companion import results_check as rc

# -- numbers the paper reports ---------------------------------------------------


def _values(text):
    return [r.text for r in rc.reported_numbers(text)]


def test_decimals_and_percentages_are_reported_numbers():
    text = "Our model reaches 92.3% accuracy and an F1 of 0.847, against 31.42 BLEU."
    assert _values(text) == ["92.3%", "0.847", "31.42"]


def test_each_reported_number_keeps_the_words_around_it():
    (r,) = rc.reported_numbers("Our model reaches 92.3% accuracy on the test set.")
    assert r.context == "Our model reaches 92.3% accuracy on the test set."
    assert r.percent is True and r.decimals == 1


def test_whole_numbers_years_and_section_numbers_are_left_out():
    # A whole number matches too much by chance to say anything.
    text = "In 2023 we trained 12 models for 300 epochs (Section 4.2, Table 3)."
    assert _values(text) == []


def test_a_number_with_fewer_than_three_digits_is_left_out():
    # "0.5" or "1.2" is in almost any log.
    assert _values("a dropout of 0.5 and a ratio of 1.2 give 0.91 accuracy") == []
    assert _values("gives 0.913 accuracy") == ["0.913"]


def test_a_whole_percentage_with_two_digits_is_left_out_but_three_digits_kept():
    assert _values("improves by 12% to 87.5%") == ["87.5%"]


def test_the_reference_list_is_not_scanned():
    text = ("We reach 92.31% accuracy.\n\nReferences\n"
            "[1] A. Author. A paper. Journal 12.345, 2020.\n")
    assert _values(text) == ["92.31%"]


def test_the_same_number_reported_twice_is_one_item_with_its_first_context():
    text = "We reach 92.31% accuracy. Table 2 repeats the 92.31% figure."
    (r,) = rc.reported_numbers(text)
    assert r.context.startswith("We reach 92.31%")


def test_citation_like_and_version_like_tokens_are_not_numbers():
    assert _values("Python 3.10.12 and arXiv:2301.12345 with lr 1e-4") == []


def test_a_doi_prefix_is_not_a_number():
    # Seen when the check was first run on this repository's own write-up.
    assert _values("cited by its DOI 10.48550/arXiv.1706.03762") == []


# -- reading the supplied files ----------------------------------------------------

@pytest.fixture
def runs(tmp_path):
    """A folder of its own: the test store lives directly under tmp_path."""
    folder = tmp_path / "runs"
    folder.mkdir()
    return folder


def _write(root, name, content):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_text_like_files_are_read_and_others_are_listed_as_skipped(runs):
    _write(runs, "run1/train.log", "epoch 10 acc=0.9231\n")
    _write(runs, "results.json", json.dumps({"f1": 0.8468}))
    (runs / "model.bin").write_bytes(b"\x00\x01\x02")
    _write(runs, "notes.docx", "not text we read")
    index = rc.read_supplied_files(runs)
    assert sorted(index.files_read) == ["results.json", "run1/train.log"]
    assert sorted(index.files_skipped) == [
        ("model.bin", "not a text log or result file"),
        ("notes.docx", "not a text log or result file")]


def test_a_file_over_the_size_limit_is_skipped_and_says_so(runs):
    _write(runs, "huge.log", "acc=0.9231\n" * 10)
    index = rc.read_supplied_files(runs, max_bytes=20)
    assert index.files_read == []
    assert index.files_skipped == [("huge.log", "larger than 20 bytes")]


def test_a_missing_folder_is_an_error_not_an_empty_result(runs):
    with pytest.raises(FileNotFoundError):
        rc.read_supplied_files(runs / "nope")


# -- matching ------------------------------------------------------------------------

def _check(paper, files, runs):
    for name, content in files.items():
        _write(runs, name, content)
    return rc.check_results(paper, runs)


def test_a_reported_number_is_found_when_a_logged_value_rounds_to_it(runs):
    result = _check("We reach an F1 of 0.847.", {"eval.log": "step 900 f1: 0.84683\n"}, runs)
    (item,) = result["items"]
    assert item["status"] == "found"
    assert item["where"] == {"file": "eval.log", "line": 1, "value": "0.84683"}
    assert result["counts"] == {"reported": 1, "found": 1, "not_found": 0}


def test_a_percentage_is_found_as_a_fraction_too(runs):
    result = _check("We reach 92.3% accuracy.", {"train.log": "final acc=0.92314\n"}, runs)
    assert result["items"][0]["status"] == "found"
    assert result["items"][0]["where"]["value"] == "0.92314"


def test_a_percentage_is_found_written_as_a_percentage(runs):
    result = _check("We reach 92.3% accuracy.", {"train.log": "final acc 92.31\n"}, runs)
    assert result["items"][0]["status"] == "found"


def test_a_value_that_rounds_to_something_else_is_not_found(runs):
    result = _check("We reach an F1 of 0.847.", {"eval.log": "f1: 0.8459\nf1: 0.8476\n"}, runs)
    (item,) = result["items"]
    assert item["status"] == "not_found" and item["where"] is None
    assert result["counts"] == {"reported": 1, "found": 0, "not_found": 1}


def test_a_logged_value_with_fewer_decimals_than_reported_does_not_match(runs):
    # 0.85 in a log cannot confirm a reported 0.847.
    result = _check("We reach an F1 of 0.847.", {"eval.log": "f1: 0.85\n"}, runs)
    assert result["items"][0]["status"] == "not_found"


def test_a_fraction_is_not_matched_against_a_plain_decimal_that_is_not_a_percentage(runs):
    # Reported 31.42 BLEU; a log line 0.3142 is a different quantity.
    result = _check("We get 31.42 BLEU.", {"eval.log": "ratio 0.3142\n"}, runs)
    assert result["items"][0]["status"] == "not_found"


def test_the_result_states_what_was_read_and_what_it_does_not_show(runs):
    (runs / "weights.pt").write_bytes(b"\x00")
    result = _check("We reach 92.31% accuracy and 0.847 F1.",
                    {"a.log": "acc 0.92308\n"}, runs)
    assert result["files_read"] == ["a.log"]
    assert result["files_skipped"] == [{"file": "weights.pt",
                                        "reason": "not a text log or result file"}]
    assert result["counts"] == {"reported": 2, "found": 1, "not_found": 1}
    assert result["summary"] == (
        "1 of 2 reported numbers appear in the supplied files; 1 does not. "
        "Read 1 file, skipped 1.")
    assert result["limits"] == [
        "Not found means the number is not in the files that were read. "
        "It does not mean the number is wrong.",
        "Found means a logged value rounds to the reported one. "
        "It does not show the paper describes that run.",
        "Only numbers with a decimal point or a percent sign, and at least "
        "three digits, are checked.",
    ]


def test_no_readable_file_means_not_checked_never_all_missing(runs):
    (runs / "weights.pt").write_bytes(b"\x00")
    result = rc.check_results("We reach 92.31% accuracy.", runs)
    assert result["checked"] is False
    assert result["items"] == []
    assert result["counts"] == {"reported": 1, "found": 0, "not_found": 0}
    assert result["summary"] == (
        "Not checked: none of the supplied files could be read as a text log "
        "or result file. Skipped 1.")


def test_a_paper_with_no_checkable_number_says_so(runs):
    result = _check("We propose a new method.", {"a.log": "acc 0.92308\n"}, runs)
    assert result["checked"] is True
    assert result["counts"] == {"reported": 0, "found": 0, "not_found": 0}
    assert result["summary"] == "The paper reports no number this check looks for. Read 1 file, skipped 0."


def test_numbers_inside_json_and_csv_are_matched(runs):
    result = _check("We reach 0.847 F1 and 71.25% recall.",
                    {"metrics.json": json.dumps({"f1": 0.84712, "nested": {"recall": 0.712499}}),
                     "table.csv": "model,recall\nours,71.25\n"}, runs)
    assert [i["status"] for i in result["items"]] == ["found", "found"]


def test_scientific_notation_in_a_log_is_read_as_its_value(runs):
    result = _check("The loss falls to 0.00123.", {"a.log": "loss 1.2296e-03\n"}, runs)
    assert result["items"][0]["status"] == "found"
