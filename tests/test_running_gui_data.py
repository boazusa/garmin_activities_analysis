"""Tests for garmin_running_gui.py data helpers (the older analysis GUI)."""

import pandas as pd
import pytest

import garmin_running_gui as gui

CSV_HEADER = (
    "activity_id,date,activity_name,activity_type,distance_km,"
    "duration_minutes,pace_min_km,average_hr,max_hr,elevation_gain,"
    "average_cadence,max_cadence,vo2_max,calories,steps,"
    "aerobic_training_effect,anaerobic_training_effect,"
    "fastestSplit_5000,fastestSplit_10000,fastestSplit_21098,fastestSplit_42195"
)

CSV_ROWS = [
    "1,2026-01-05,Run A,RUN,10.0,00:50:00,5.00,150,170,50,170,180,55.0,600,9000,3.5,1.2,0,600,0,0",
    "2,2026-01-12,Run B,RUN,5.2,00:26:00,5.00,148,165,20,172,175,54.0,300,4800,3.0,1.0,1500,0,0,0",
    "3,2026-02-10,Run C,RUN,21.1,01:45:00,4.98,152,175,120,168,178,56.0,1400,19000,4.0,2.0,0,0,0,0",
    "4,2026-02-15,Ride B,Biking,20.0,01:00:00,3.00,130,150,80,80,90,40.0,400,0,0,0,0,0,0,0",
]


@pytest.fixture()
def runs(tmp_path):
    csv_path = tmp_path / "activities.csv"
    csv_path.write_text(CSV_HEADER + "\n" + "\n".join(CSV_ROWS) + "\n",
                        encoding="utf-8")
    return gui.load_csv(str(csv_path))


def test_load_csv_filters_non_running(runs):
    assert len(runs) == 3
    assert runs["distance"].sum() == pytest.approx(36.3)


def test_parse_duration_minutes(runs):
    result = gui.parse_duration_minutes(pd.Series(["01:00:00", "00:30:00"]))
    assert result.iloc[0] == pytest.approx(60.0)
    assert result.iloc[1] == pytest.approx(30.0)


def test_aggregate_all_years(runs):
    table, labels, x_title, selected = gui.aggregate(runs, "all")
    assert x_title == "Year"
    assert labels == ["2026"]
    assert table.loc["2026", "distance"] == pytest.approx(36.3) \
        if "2026" in table.index else table["distance"].sum() == pytest.approx(36.3)
    assert len(selected) == 3


def test_aggregate_month(runs):
    table, labels, x_title, _ = gui.aggregate(runs, "month", year=2026, month=1)
    assert x_title == "Day of January 2026"
    assert len(labels) == 31
    total_distance = table["distance"].sum()
    assert total_distance == pytest.approx(15.2)


def test_summarize(runs):
    summary = gui.summarize(runs)
    assert summary["distance"] == pytest.approx(36.3)
    assert summary["runs"] == 3
    assert summary["duration"] == pytest.approx(181 / 60)
    assert "speed" in summary and "pace" in summary


def test_top_results_shape(runs):
    result = gui.top_results(runs, "best_10k", 5)
    assert "time" in result.columns and "pace" in result.columns
    if not result.empty:
        assert result.iloc[0]["time"] <= result.iloc[-1]["time"]
