"""Tests for data loading, normalization and formatting helpers."""

import pandas as pd
import pytest

from garmin_running_plot_designer_gui import (
    ACTIVITY_METRICS,
    BEST,
    YEARLY_METRICS,
    _activity_label,
    fmt_hm,
    fmt_hhmmss,
    fmt_number,
    fmt_pace,
    load_csv,
    normalize_garmin,
    parse_duration_minutes,
    top_results,
    yearly_summary,
)

CSV_HEADER = (
    "activity_id,date,activity_name,activity_type,distance_km,"
    "duration_minutes,pace_min_km,average_hr,max_hr,elevation_gain,"
    "average_cadence,max_cadence,vo2_max,calories,steps,"
    "aerobic_training_effect,anaerobic_training_effect,"
    "fastestSplit_5000,fastestSplit_10000,fastestSplit_21098,fastestSplit_42195"
)

CSV_ROWS = [
    # 10K run with a recorded 10K split (600 s = 10:00)
    "1,2026-01-05,Run A,RUN,10.0,00:50:00,5.00,150,170,50,170,180,55.0,600,9000,3.5,1.2,0,600,0,0",
    # 5K run with a recorded 5K split (1500 s = 25:00)
    "2,2026-01-12,Run B,RUN,5.2,00:26:00,5.00,148,165,20,172,175,54.0,300,4800,3.0,1.0,1500,0,0,0",
    # 21K run without splits -> estimated results only
    "3,2026-02-10,Run C,RUN,21.1,01:45:00,4.98,152,175,120,168,178,56.0,1400,19000,4.0,2.0,0,0,0,0",
    # non-running activity -> filtered out
    "4,2026-02-15,Ride B,Biking,20.0,01:00:00,3.00,130,150,80,80,90,40.0,400,0,0,0,0,0,0,0",
    # invalid date -> dropped
    "5,not-a-date,Bad,RUN,8.0,00:40:00,5.00,140,160,30,160,170,50.0,400,7000,2.5,1.0,0,0,0,0",
]


@pytest.fixture()
def runs(tmp_path):
    csv_path = tmp_path / "activities.csv"
    csv_path.write_text(
        CSV_HEADER + "\n" + "\n".join(CSV_ROWS) + "\n", encoding="utf-8"
    )
    return load_csv(str(csv_path))


# ---------------------------------------------------------------- duration
def test_parse_duration_minutes_hhmmss():
    series = pd.Series(["01:02:03", "00:30:00", "00:25:00"])
    result = parse_duration_minutes(series)
    assert result.iloc[0] == pytest.approx(62.05, abs=0.01)
    assert result.iloc[1] == pytest.approx(30.0)
    assert result.iloc[2] == pytest.approx(25.0)


def test_parse_duration_minutes_numeric_fallback():
    series = pd.Series(["45.5", "bad", None])
    result = parse_duration_minutes(series)
    assert result.iloc[0] == pytest.approx(45.5)


# ------------------------------------------------------------------ loading
def test_load_csv_filters_and_normalizes(runs):
    assert len(runs) == 3  # bike + invalid date removed
    assert runs["distance"].sum() == pytest.approx(36.3)
    assert runs["start"].isna().sum() == 0
    assert runs["start"].is_monotonic_increasing


def test_load_csv_split_seconds_become_minutes(runs):
    row_10k = runs[runs["distance"].round(1) == 10.0].iloc[0]
    assert row_10k["best_10k_split_min"] == pytest.approx(10.0)
    assert row_10k["best_5k_split_min"] != row_10k["best_5k_split_min"]  # NaN


def test_normalize_garmin_missing_optional_columns():
    df = pd.DataFrame({
        "date": ["2026-03-01"],
        "distance_km": [5.0],
        "duration_minutes": ["00:25:00"],
    })
    out = normalize_garmin(df)
    assert len(out) == 1
    assert pd.isna(out.loc[0, "vo2_max"])
    assert pd.isna(out.loc[0, "best_10k_split_min"])


def test_load_csv_missing_required_column_raises(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("foo,bar\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing required column"):
        load_csv(str(bad))


# ------------------------------------------------------------ top results
def test_top_results_prefers_recorded_split(runs):
    result = top_results(runs, "best_10k", 5)
    assert len(result) == 1
    row = result.iloc[0]
    assert row["time"] == pytest.approx(10.0)
    assert row["estimated"] is False or row["estimated"] == False  # noqa: E712


def test_top_results_estimates_without_split(runs):
    result = top_results(runs, "best_21k", 5)
    assert len(result) == 1
    row = result.iloc[0]
    assert row["estimated"] == True or row["estimated"]  # noqa: E712
    # 105 min over 21.1 km -> ~4.976 min/km * 21.0975
    assert row["time"] == pytest.approx(105 / 21.1 * 21.0975, rel=0.01)


def test_top_results_empty_selection(runs):
    empty = runs.iloc[0:0]
    result = top_results(empty, "best_5k", 5)
    assert result.empty
    assert "time" in result.columns and "pace" in result.columns


def test_best_keys_cover_expected_distances():
    assert set(BEST) == {"best_5k", "best_10k", "best_21k", "best_42k"}


# ---------------------------------------------------------------- summaries
def test_yearly_summary_totals(runs):
    table = yearly_summary(runs, 2026, 2026)
    assert len(table) == 1
    row = table.iloc[0]
    assert row["distance"] == pytest.approx(36.3)
    assert row["duration_min"] == pytest.approx(50 + 26 + 105)
    assert row["runs"] == 3


def test_yearly_summary_missing_year_is_zero(runs):
    table = yearly_summary(runs, 2024, 2026)
    assert len(table) == 3
    assert table.iloc[0]["distance"] == 0
    assert table.iloc[2]["distance"] == pytest.approx(36.3)


# ----------------------------------------------------------------- formatters
def test_fmt_hhmmss():
    assert fmt_hhmmss(65.5) == "1:05:30"
    assert fmt_hhmmss(0) == "0:00:00"
    assert fmt_hhmmss(float("nan")) == "0:00:00"


def test_fmt_hm():
    assert fmt_hm(65.4) == "1:05"
    assert fmt_hm(0) == "0:00"


def test_fmt_pace():
    assert fmt_pace(5.25) == "5:15"
    assert fmt_pace(0) == "-"
    assert fmt_pace(float("nan")) == "-"


def test_fmt_number_kinds():
    assert fmt_number(1234.5, "integer") == "1,234"  # banker's rounding
    assert fmt_number(1.09, "hours") == "1:05"  # value is in hours
    assert fmt_number(5.25, "pace") == "5:15"
    assert fmt_number(12.345, "decimal") == "12.35"  # rounded
    assert fmt_number(12.34, "distance1") == "12.3"
    assert fmt_number(float("nan"), "number") == "-"


# ------------------------------------------------------------- activity label
def test_activity_label_distance_has_all_fields():
    label = _activity_label("distance", 12.34, 65.4, 5.25)
    lines = label.split("\n")
    assert len(lines) == 3
    assert "km" in lines[0]
    assert lines[1] == "1:05:24"  # hh:mm:ss duration (65.4 min)
    assert "min/km" in lines[2]


def test_activity_label_duration_shows_hhmmss_and_pace():
    label = _activity_label("duration", 1.09, 65.4, 5.25)
    lines = label.split("\n")
    assert lines[0].count(":") == 2  # hh:mm:ss
    assert "min/km" in lines[1]


def test_activity_label_pace_metric_has_unit():
    label = _activity_label("pace", 5.25, 65.4, 5.25)
    assert label == "5:15 min/km"


def test_activity_label_runs_has_no_unit_suffix():
    label = _activity_label("runs", 4.0, 65.4, 5.25)
    assert label == "4"


def test_activity_label_without_pace_data():
    label = _activity_label("distance", 12.0, 60.0, float("nan"))
    assert len(label.split("\n")) == 2  # no pace line


def test_all_activity_metrics_have_label_support():
    for key in ACTIVITY_METRICS:
        label = _activity_label(key, 10.0, 60.0, 6.0)
        assert label


def test_yearly_metrics_keys():
    assert set(YEARLY_METRICS) >= {"distance", "calories", "duration", "speed"}
