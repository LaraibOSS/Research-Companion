"""The check-results command: a paper's reported numbers against a folder of logs."""
from __future__ import annotations

import json

import pytest

from research_companion import cli, store


@pytest.fixture
def paper():
    pid = "local:cli_check_results_001"
    store.PaperMetadata(paper_id=pid, title="Results Paper", authors=["Author"],
                        added_at="2024-01-01T00:00:00Z").save()
    store.save_text(pid, "We reach 92.31% accuracy and an F1 of 0.847.")
    return pid


@pytest.fixture
def runs(tmp_path):
    folder = tmp_path / "runs"
    folder.mkdir()
    (folder / "train.log").write_text("final acc=0.92308\n", encoding="utf-8")
    return folder


def test_it_lists_each_number_and_ends_with_the_summary_and_limits(paper, runs, capsys):
    assert cli.main(["check-results", paper, "--against", str(runs)]) == 0
    out = capsys.readouterr().out
    assert "OK [found] 92.31%  (train.log line 1: 0.92308)" in out
    assert "-- [not found] 0.847" in out
    assert "1 of 2 reported numbers appear in the supplied files; 1 does not." in out
    assert "It does not mean the number is wrong." in out


def test_a_number_that_is_not_found_is_shown_as_neutral_not_as_a_problem(paper, runs, capsys):
    cli.main(["check-results", paper, "--against", str(runs)])
    out = capsys.readouterr().out
    assert "XX" not in out and "!!" not in out


def test_json_output_is_the_result_with_the_paper_id(paper, runs, capsys):
    assert cli.main(["check-results", paper, "--against", str(runs), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["paper_id"] == paper
    assert data["counts"] == {"reported": 2, "found": 1, "not_found": 1}
    assert data["files_read"] == ["train.log"]


def test_a_folder_that_does_not_exist_is_an_error(paper, tmp_path, capsys):
    assert cli.main(["check-results", paper, "--against", str(tmp_path / "nope")]) == 1
    assert "is not a folder" in capsys.readouterr().err


def test_nothing_readable_says_not_checked(paper, tmp_path, capsys):
    folder = tmp_path / "empty"
    folder.mkdir()
    (folder / "weights.pt").write_bytes(b"\x00")
    assert cli.main(["check-results", paper, "--against", str(folder)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Not checked: none of the supplied files could be read")
    assert "weights.pt" in out
