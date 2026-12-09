"""The results checker as an agent: reported numbers against a folder of logs.

Arithmetic only, no model, nothing leaves the machine. The honesty rules it
must keep: a number that is not in the folder is "not found", never wrong;
and when the check could not run, it says so instead of listing every number
as missing.
"""
from __future__ import annotations

import pytest

from research_companion import store
from research_companion.agents import events
from research_companion.agents.base import AgentContext
from research_companion.agents.bus import Bus
from research_companion.agents.catalog import card_for
from research_companion.agents.findings import lane_detail, result_tone
from research_companion.agents.results import ResultsCheckAgent
from research_companion.agents.runner import context_data, plan_run, runnable_here

PAPER = ("Our model reaches 92.3% accuracy on the test set and an F1 of 0.871. "
         "The baseline reaches 88.4% accuracy.")


def _seed(pid="local:results01", text=PAPER):
    store.PaperMetadata(paper_id=pid, title="T", authors=[]).save()
    if text is not None:
        store.save_text(pid, text)
    return pid


def _logs(tmp_path):
    folder = tmp_path / "runs"
    folder.mkdir()
    (folder / "eval.log").write_text("epoch 9 accuracy=92.31 f1=0.8712\n", encoding="utf-8")
    (folder / "weights.bin").write_bytes(b"\x00\x01")
    return folder


async def _run(pid, folder):
    data = {"_results_folder": str(folder)} if folder is not None else {}
    ctx = AgentContext(paper_id=pid, bus=Bus(), data=data)
    return ctx, await ResultsCheckAgent().run(ctx)


@pytest.mark.asyncio
async def test_numbers_are_looked_up_in_the_folder(tmp_path):
    ctx, result = await _run(_seed(), _logs(tmp_path))
    assert result.ok and result.data["checked"] is True
    assert result.data["counts"] == {"reported": 3, "found": 2, "not_found": 1}
    by = {i["number"]: i["status"] for i in result.data["items"]}
    assert by == {"92.3%": "found", "0.871": "found", "88.4%": "not_found"}
    # the binary file is listed as skipped, with the reason
    assert [s["file"] for s in result.data["files_skipped"]] == ["weights.bin"]
    findings = [e for e in ctx.bus.history if isinstance(e, events.Finding)]
    assert [f.kind for f in findings] == ["results"]
    assert findings[0].summary.startswith("2 of 3 reported numbers appear")


@pytest.mark.asyncio
async def test_no_folder_is_not_checked_rather_than_all_missing():
    _, result = await _run(_seed(), None)
    assert result.ok
    assert result.data["checked"] is False and result.data["items"] == []
    assert result.data["summary"] == "Not checked: no results folder was given."


@pytest.mark.asyncio
async def test_a_folder_that_does_not_exist_is_not_checked(tmp_path):
    _, result = await _run(_seed(), tmp_path / "nope")
    assert result.data["checked"] is False
    assert "is not a folder" in result.data["summary"]
    assert result.data["items"] == []


@pytest.mark.asyncio
async def test_a_paper_with_no_text_is_not_checked(tmp_path):
    _, result = await _run(_seed("local:results02", text=None), _logs(tmp_path))
    assert result.data["checked"] is False
    assert result.data["summary"] == "Not checked: this paper has no text to read."


@pytest.mark.asyncio
async def test_a_folder_with_nothing_readable_is_not_checked(tmp_path):
    folder = tmp_path / "empty"
    folder.mkdir()
    (folder / "model.bin").write_bytes(b"\x00")
    _, result = await _run(_seed(), folder)
    assert result.data["checked"] is False
    assert result.data["summary"].startswith("Not checked: none of the supplied files")


# -- how the result is shown ------------------------------------------------------

@pytest.mark.asyncio
async def test_not_found_is_shown_neutral_never_as_a_failure(tmp_path):
    _, result = await _run(_seed(), _logs(tmp_path))
    lane = {"ok": True, "data": result.data}
    detail = lane_detail("results", lane)
    assert detail["total"] == {"label": "reported numbers", "n": 3}
    assert detail["counts"] == [{"label": "found in your files", "n": 2},
                                {"label": "not found", "n": 1}]
    tones = {g["key"]: g["tone"] for g in detail["groups"]}
    assert tones["not_found"] == "muted" and tones["found"] == "ok"
    assert "bad" not in tones.values() and "warn" not in tones.values()
    # something was not found, so the result is not coloured as a pass
    assert result_tone("results", lane) == "info"
    assert any("does not mean the number is wrong" in n for n in detail["notes"])
    found = next(g for g in detail["groups"] if g["key"] == "found")
    assert any("eval.log line 1" in line for item in found["items"] for line in item["lines"])
    skipped = next(g for g in detail["groups"] if g["key"] == "files_skipped")
    assert skipped["items"][0]["title"] == "weights.bin"


@pytest.mark.asyncio
async def test_every_number_found_is_the_only_green_result(tmp_path):
    folder = tmp_path / "runs"
    folder.mkdir()
    (folder / "eval.log").write_text("acc 92.3 f1 0.871 base 88.4\n", encoding="utf-8")
    _, result = await _run(_seed(), folder)
    assert result.data["counts"]["not_found"] == 0
    assert result_tone("results", {"ok": True, "data": result.data}) == "ok"


@pytest.mark.asyncio
async def test_a_check_that_did_not_run_is_never_green():
    _, result = await _run(_seed(), None)
    lane = {"ok": True, "data": result.data}
    assert result_tone("results", lane) == "info"
    detail = lane_detail("results", lane)
    assert detail["headline"] == "Not checked: no results folder was given."
    assert detail["notes"][0].startswith("Nothing was checked")


# -- catalogue and run plan -------------------------------------------------------

def test_the_card_states_the_cost_and_what_it_needs():
    card = card_for("results")
    assert card.cost == "free" and card.stage == "check"
    assert card.needs == ("results folder",)
    assert card.reads == ("_results_folder",)
    assert runnable_here("results")


def test_the_run_is_refused_without_a_folder_and_allowed_with_one(tmp_path):
    plan = plan_run(["results"])
    assert "Results checker needs a results folder." in plan.problems
    inputs = {"results_folder": str(tmp_path)}
    plan = plan_run(["results"], inputs=inputs)
    assert plan.ok and plan.agents == ["ingest", "results"]
    assert not plan.uses_model and not plan.uses_network
    assert context_data(plan, inputs=inputs)["_results_folder"] == str(tmp_path)
    assert "_results_folder" not in context_data(plan, inputs={})
