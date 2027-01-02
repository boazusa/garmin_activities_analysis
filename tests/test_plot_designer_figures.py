"""Smoke tests: every FigureFactory output must build and save as an image."""

import matplotlib.pyplot as plt
import pytest
from matplotlib.figure import Figure

import garmin_running_plot_designer_gui as designer
from garmin_running_plot_designer_gui import (
    ACTIVITY_METRICS,
    BEST,
    DEFAULT_CSV,
    FigureFactory,
    load_csv,
)

# Headless backend is forced by the session fixture in conftest.py
# (the modules default to TkAgg, which would spawn real Tk windows).


@pytest.fixture(scope="module")
def runs():
    return load_csv(DEFAULT_CSV)


@pytest.fixture(scope="module")
def factory(runs):
    return FigureFactory(runs)


def _assert_spec(spec, tmp_path, name):
    assert spec is not None
    base, title, fig = spec
    assert base and title
    assert isinstance(fig, Figure)
    path = tmp_path / f"{name}_{base}.png"
    fig.savefig(path, dpi=80, bbox_inches="tight")
    plt.close(fig)
    assert path.exists() and path.stat().st_size > 1000


# ------------------------------------------------------------ yearly mode
def test_yearly_single_all_metrics(factory, runs, tmp_path):
    from garmin_running_plot_designer_gui import YEARLY_METRICS
    for i, key in enumerate(YEARLY_METRICS):
        spec = factory.yearly_single(key, 2021, 2026)
        _assert_spec(spec, tmp_path, f"yearly_{i}")


def test_yearly_multi(factory, tmp_path):
    spec = factory.yearly_multi(
        ["distance", "calories", "duration", "speed", "pace"], 2021, 2026)
    _assert_spec(spec, tmp_path, "yearly_multi")


# ---------------------------------------------------------- distance mode
def test_best_single_all_distances(factory, tmp_path):
    for i, key in enumerate(BEST):
        for scope in ("all", "year"):
            spec = factory.best_single(key, scope, 2021, 2026, 10)
            if spec is not None:
                _assert_spec(spec, tmp_path, f"best_{i}_{scope}")


def test_best_multi_stacked(factory, tmp_path):
    spec = factory.best_multi(
        ["best_10k", "best_21k", "best_42k"], "both" if False else "year",
        2021, 2026, 10, 3)
    _assert_spec(spec, tmp_path, "best_multi")
    # stacked histograms -> multiple axes, no line chart
    _base, _title, fig = spec
    assert len(fig.axes) == 3


def test_best_multi_all_scope(factory, tmp_path):
    spec = factory.best_multi(["best_5k", "best_10k"], "all", 2021, 2026, 10, 3)
    _assert_spec(spec, tmp_path, "best_multi_all")


# ---------------------------------------------------------- activity mode
def test_activity_single_all_metrics(factory, tmp_path):
    for i, key in enumerate(ACTIVITY_METRICS):
        spec = factory.activity_single(key, 2026, None)
        _assert_spec(spec, tmp_path, f"act_y_{i}")
        spec_d = factory.activity_single(key, 2026, 3)
        _assert_spec(spec_d, tmp_path, f"act_d_{i}")


def test_activity_multi(factory, tmp_path):
    spec = factory.activity_multi(
        ["distance", "duration", "calories", "pace"], 2026, None)
    _assert_spec(spec, tmp_path, "act_multi_y")
    spec_d = factory.activity_multi(["distance", "pace"], 2026, 3)
    _assert_spec(spec_d, tmp_path, "act_multi_d")


# ------------------------------------------------------------- heatmap
def test_activity_heatmap(factory, tmp_path):
    for granularity in ("day", "month"):
        for key in ("distance", "duration", "calories", "runs"):
            spec = factory.activity_heatmap(key, granularity, 2021, 2026)
            _assert_spec(spec, tmp_path, f"heat_{granularity}_{key}")


# ---------------------------------------------------------- correlations
def test_correlation_plots(factory, tmp_path):
    spec = factory.correlation_plots(["pace_hr", "pace_cadence"], 2021, 2026)
    _assert_spec(spec, tmp_path, "corr")
    spec_all = factory.correlation_plots(
        ["pace_hr", "pace_cadence", "pace_vo2", "hr_cadence"], 2021, 2026)
    _assert_spec(spec_all, tmp_path, "corr_all")


# ------------------------------------------------------------- longest
def test_longest_period(factory, tmp_path):
    _assert_spec(factory.longest_period(2026, None, 5), tmp_path, "long_y")
    _assert_spec(factory.longest_period(2026, 3, 5), tmp_path, "long_m")


# ------------------------------------------------- empty / edge periods
def test_activity_empty_period(factory, tmp_path):
    # A month with no activities still renders a figure
    spec = factory.activity_single("distance", 2021, 1)
    _assert_spec(spec, tmp_path, "act_empty")


def test_best_empty_scope(factory, tmp_path):
    spec = factory.best_single("best_42k", "year", 2021, 2021, 3)
    # marathon splits are rare; may be None or a figure - both acceptable
    if spec is not None:
        _assert_spec(spec, tmp_path, "best_empty")
