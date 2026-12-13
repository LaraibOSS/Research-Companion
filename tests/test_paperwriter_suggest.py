"""Charts suggested from the result tables by rule, with no model."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from research_companion.agents.bus import Bus
from research_companion.lab_api import create_lab_app
from research_companion.paperwriter import figures, outline, project


def _table(tid, columns, rows, *, include=True, caption="Accuracy by loops"):
    return {"id": tid, "caption": caption, "source": "acc.csv", "columns": columns, "rows": rows,
            "n_rows_total": len(rows), "rows_dropped": 0, "columns_dropped": 0, "include": include, "section": ""}


LOOPS = _table("tab-1", ["loops", "accuracy", "F1"],
               [["2", "71.20", "0.702"], ["4", "84.25", "0.812"], ["8", "88.10", "0.861"]])
MODELS = _table("tab-2", ["model", "accuracy", "notes"],
                [["baseline", "66.41", "untied"], ["looped", "84.25", "tied"]], caption="Models")


def test_a_rising_first_column_gives_lines_and_columns_of_unlike_size_get_a_chart_each():
    found = figures.suggest_charts({"tables": [LOOPS]})
    assert [(s["chart_kind"], s["x"], s["ys"]) for s in found] == [
        ("line", "loops", ["accuracy"]), ("line", "loops", ["F1"])]
    assert found[0]["why"] == "loops rises down the rows, so a line shows the trend."


def test_named_rows_give_bars_and_a_column_that_is_not_numbers_is_left_out():
    found = figures.suggest_charts({"tables": [MODELS]})
    assert [(s["chart_kind"], s["ys"]) for s in found] == [("bar", ["accuracy"])]
    assert found[0]["why"] == "model names the rows, so bars compare them."


def test_columns_of_like_size_share_one_chart():
    table = _table("tab-3", ["loops", "train", "test"], [["2", "90.1", "71.2"], ["4", "95.0", "84.2"], ["8", "97.3", "88.1"]])
    assert [s["ys"] for s in figures.suggest_charts({"tables": [table]})] == [["train", "test"]]


@pytest.mark.parametrize("table", [
    _table("t", ["loops", "accuracy"], [["2", "71.20"]]),                      # one row is not a chart
    _table("t", ["loops"], [["2"], ["4"]]),                                    # nothing to plot
    _table("t", ["loops", "accuracy"], [["2", "71.20"], ["4", "n/a"]]),        # not a number in every row
    {**LOOPS, "include": False},                                               # not in the paper
])
def test_nothing_is_suggested_from_a_table_that_cannot_make_a_chart(table):
    assert figures.suggest_charts({"tables": [table]}) == []


def test_a_chart_already_drawn_from_the_same_columns_is_not_suggested_again():
    drawn = {"kind": "chart", "table_id": "tab-1", "x": "loops", "ys": ["accuracy"]}
    assert [s["ys"] for s in figures.suggest_charts({"tables": [LOOPS], "figures": [drawn]})] == [["F1"]]


def test_every_suggestion_can_be_drawn_by_the_chart_code():
    for table in (LOOPS, MODELS):
        for s in figures.suggest_charts({"tables": [table]}):
            svg, meta = figures.chart_svg(table, s["x"], s["ys"], kind=s["chart_kind"])
            assert svg.startswith("<svg") and meta["rows_skipped"] == 0


@pytest.fixture
def proj(isolated_papergraph_dir):
    p = project.new_project("Depth", "An idea.")
    p["outline"] = outline.standard_outline()
    p["tables"] = [dict(LOOPS), dict(MODELS)]
    project.save_project(p)
    return p


def test_the_lab_lists_the_suggestions_draws_them_once_and_never_on_a_get(proj):
    client = TestClient(create_lab_app(Bus()))
    base = f"/api/paper-projects/{proj['id']}"
    assert len(client.get(base).json()["chart_suggestions"]) == 3
    assert client.get(f"{base}/figures/suggested").status_code == 405
    body = client.post(f"{base}/figures/suggested").json()
    assert (body["drawn"], body["failed"]) == (3, [])
    figs = body["project"]["figures"]
    assert [f["id"] for f in figs] == ["fig-1", "fig-2", "fig-3"] and all(f["suggested"] for f in figs)
    assert body["project"]["chart_suggestions"] == []
    assert client.post(f"{base}/figures/suggested").json()["drawn"] == 0
