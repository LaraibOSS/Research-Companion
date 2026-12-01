"""Fetching one pinned HALLMARK split: the checksum decides, never the network."""

from __future__ import annotations

import hashlib
import json

import pytest

from research_companion.eval import hallmark_fetch as hf

GOOD = b'{"fields": {"title": "T"}, "label": "VALID"}\n'


@pytest.fixture
def pinned(monkeypatch):
    monkeypatch.setitem(
        hf.SPLITS,
        "dev_public",
        {
            "path": "data/v1.2/dev_public.jsonl",
            "sha256": hashlib.sha256(GOOD).hexdigest(),
            "bytes": len(GOOD),
        },
    )


def test_fetch_writes_the_file_and_its_source_record(tmp_path, pinned):
    urls = []
    rec = hf.fetch_split("dev_public", tmp_path, download=lambda u: urls.append(u) or GOOD)
    assert (tmp_path / "dev_public.jsonl").read_bytes() == GOOD
    assert urls == [
        f"https://raw.githubusercontent.com/rpatrik96/hallmark/{hf.COMMIT}/data/v1.2/dev_public.jsonl"
    ]
    saved = json.loads(hf.source_path(tmp_path / "dev_public.jsonl").read_text(encoding="utf-8"))
    assert saved == rec
    assert rec["commit"] == hf.COMMIT and rec["sha256"] == hashlib.sha256(GOOD).hexdigest()
    assert rec["bytes"] == len(GOOD) and rec["split"] == "dev_public"


def test_a_wrong_checksum_writes_nothing(tmp_path, pinned):
    # A subdirectory: the autouse conftest fixture already puts a folder in tmp_path.
    dest = tmp_path / "out"
    with pytest.raises(hf.ChecksumMismatch, match="expected .* got "):
        hf.fetch_split("dev_public", dest, download=lambda u: b"<html>error</html>")
    assert not dest.exists()


def test_a_wrong_checksum_leaves_an_earlier_file_alone(tmp_path, pinned):
    hf.fetch_split("dev_public", tmp_path, download=lambda u: GOOD)
    with pytest.raises(hf.ChecksumMismatch):
        hf.fetch_split("dev_public", tmp_path, download=lambda u: b"changed")
    assert (tmp_path / "dev_public.jsonl").read_bytes() == GOOD


def test_only_the_dev_split_is_offered(tmp_path):
    assert list(hf.SPLITS) == ["dev_public"]
    with pytest.raises(ValueError, match="test_public"):
        hf.fetch_split("test_public", tmp_path, download=lambda u: GOOD)


def test_the_pinned_values_are_the_ones_in_the_design():
    assert hf.COMMIT == "848b453eb37c5cabeaa5ed73c2865e0f95af52c6"
    assert (
        hf.SPLITS["dev_public"]["sha256"]
        == "7e7576ea26337a4075df9d4a3acad7c9a252583e659e235c355233a221286f7f"
    )
    assert hf.SPLITS["dev_public"]["bytes"] == 1031745


def test_main_reports_a_mismatch_and_exits_2(tmp_path, pinned, capsys):
    rc = hf.main(["--dest", str(tmp_path)], download=lambda u: b"nope")
    assert rc == 2 and "error: " in capsys.readouterr().err


def test_main_prints_what_it_fetched(tmp_path, pinned, capsys):
    assert hf.main(["--dest", str(tmp_path)], download=lambda u: GOOD) == 0
    out = capsys.readouterr().out
    assert hf.COMMIT in out and "dev_public.jsonl" in out
