"""
Garmin plot designer GUI.

Lets you choose a plot mode, select one or more parameters, preview exactly
what will be generated, and then save the previewed figures as image files.

Modes:
  * Yearly attribute plots  -> yearly totals by year
  * Distance result plots   -> Garmin fastestSplit / estimated best results
  * Activity plots          -> monthly or daily activity totals

Rule implemented here:
  * one selected parameter  -> histogram/bar style plot (like the report plots)
  * multiple parameters     -> line-chart figure(s), not histograms

Run with:
    python garmin_running_plot_designer_gui.py
"""

import calendar
import os
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV = os.path.join(
    PROJECT_DIR, "garmin_reports", "garmin_all_running_activities.csv"
)

SURFACE = "#ffffff"
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#e6e6e6"

# GUI theme palette
BG = "#f3f5f9"
INK = "#17202b"
MUTED = "#64748b"
BORDER = "#dbe2ea"
ACCENT = "#2563eb"
ACCENT_HOVER = "#1d4ed8"
ACCENT_SOFT = "#e8effd"
ACCENT_DARK = "#1e40af"

DIST_FILE_NAMES = {
    "best_5k": "5K",
    "best_10k": "10Km",
    "best_21k": "21.1Km",
    "best_42k": "42.2Km",
}

# metric_key: (title, ylabel, unit, table column, colour, value formatter kind)
YEARLY_METRICS = {
    "distance": ("Distance", "Distance", "km", "distance", "#2563eb", "distance1"),
    "calories": ("Calories", "Calories", "kcal", "calories", "#16a34a", "number"),
    "duration": ("Duration", "Duration", "h", "duration_h", "#f97316", "hours"),
    "speed": ("Average speed", "Speed", "km/h", "speed", "#ec4899", "decimal"),
    "pace": ("Average pace", "Pace", "min/km", "pace", "#7c3aed", "pace"),
    "runs": ("Runs", "Runs", "count", "runs", "#f59e0b", "integer"),
    "steps": ("Steps", "Steps", "count", "steps", "#64748b", "number"),
    "elevation": ("Elevation gain", "Elevation", "m", "elevation", "#0ea5e9", "number"),
}

# Best-results view. Garmin records fastestSplit_* in seconds inside the CSV.
# The tolerance is only used for estimated results when a recorded split is
# unavailable for an activity.
BEST = {
    "best_5k": ("5K", 5.0, "#257de0", "fastestSplit_5000", 0.20),
    "best_10k": ("10K", 10.0, "#f47230", "fastestSplit_10000", 0.30),
    "best_21k": ("Half marathon (21.1 km)", 21.0975,
                 "#00a878", "fastestSplit_21098", 0.50),
    "best_42k": ("Marathon (42.2 km)", 42.195,
                 "#805ad5", "fastestSplit_42195", 1.00),
}


def fmt_hhmmss(minutes):
    if pd.isna(minutes) or minutes <= 0:
        return "0:00:00"
    total_seconds = int(round(float(minutes) * 60))
    hours, rem = divmod(total_seconds, 3600)
    mins, secs = divmod(rem, 60)
    return f"{hours}:{mins:02d}:{secs:02d}"


def fmt_hm(minutes):
    if pd.isna(minutes) or minutes <= 0:
        return "0:00"
    total_minutes = int(round(float(minutes)))
    return f"{total_minutes // 60}:{total_minutes % 60:02d}"


def fmt_pace(min_per_km):
    if pd.isna(min_per_km) or min_per_km <= 0:
        return "-"
    total_seconds = int(round(float(min_per_km) * 60))
    return f"{total_seconds // 60}:{total_seconds % 60:02d}"


def fmt_number(value, kind):
    if pd.isna(value):
        return "-"
    if kind == "integer":
        return f"{int(round(value)):,}"
    if kind == "hours":
        return fmt_hm(value * 60)
    if kind == "pace":
        return fmt_pace(value)
    if kind == "decimal":
        return f"{value:.2f}"
    if kind == "distance1":
        return f"{value:,.1f}"
    return f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.1f}"


def _activity_label(metric_key, value, duration_min, pace):
    """Multi-line label for activity plots: value+unit, duration, pace."""
    _title, _ylabel, unit, _color, _kind, _column, fmt_kind = ACTIVITY_METRICS[metric_key]
    if metric_key == "duration":
        first = fmt_hhmmss(value * 60)  # value is hours -> minutes
    else:
        suffix = "" if unit == "count" else f" {unit}"
        first = f"{fmt_number(value, fmt_kind)}{suffix}"
    lines = [first]
    if metric_key in ("distance", "calories"):
        lines.append(fmt_hhmmss(duration_min))
    if metric_key in ("distance", "duration") and pd.notna(pace):
        lines.append(f"{fmt_pace(pace)} min/km")
    return "\n".join(lines)


def style_ax(ax):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _bar_gradient(color, count):
    """`count` colours from a light tint to a deep shade of `color`."""
    if count <= 1:
        return [color]
    base = np.array(to_rgb(color))
    light = base * 0.30 + 0.70
    dark = base * 0.72
    t = np.linspace(0.0, 1.0, count)[:, None]
    return [tuple(light + (dark - light) * ti) for ti in t]


def _rank_gradient(color, values):
    """Colours by ascending value: best (lowest) gets the lightest shade.

    Equal values share a colour; a single distinct value yields one colour.
    """
    values = np.asarray(values, dtype=float)
    values = np.where(np.isnan(values), np.inf, values)
    unique = np.unique(values)
    if len(unique) <= 1:
        return [color] * len(values)
    stops = _bar_gradient(color, len(unique))
    rank_of = {value: i for i, value in enumerate(unique)}
    return [stops[rank_of[value]] for value in values]


def yearly_summary(runs, start_year, end_year):
    rows = []
    for year in range(start_year, end_year + 1):
        sub = runs[runs["start"].dt.year == year]
        distance = float(sub["distance"].sum())
        duration_min = float(sub["duration_min"].sum())
        duration_h = duration_min / 60.0
        rows.append({
            "year": year,
            "distance": distance,
            "duration_min": duration_min,
            "duration_h": duration_h,
            "calories": float(sub["calories"].sum()),
            "runs": int(len(sub)),
            "steps": float(sub["steps"].sum()),
            "elevation": float(sub["elevation_gain"].sum()),
            "speed": distance / duration_h if duration_h else np.nan,
            "pace": duration_min / distance if distance else np.nan,
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- data
def parse_duration_minutes(series):
    """Parse Garmin's HH:MM:SS duration text; also accept numeric minutes."""
    values = series.astype(str).str.strip()
    parsed = pd.to_timedelta(values, errors="coerce").dt.total_seconds() / 60.0
    numeric = pd.to_numeric(series, errors="coerce")
    return parsed.where(parsed.notna(), numeric)


def _first_existing_column(df, candidates, required=False):
    for name in candidates:
        if name in df.columns:
            return name
    if required:
        raise ValueError(
            "Missing required column. Expected one of: " + ", ".join(candidates)
        )
    return None


def normalize_garmin(df):
    """Normalize a Garmin activities CSV into the columns used by the plots."""
    date_col = _first_existing_column(
        df, ["date", "start_time", "startTimeLocal"], required=True
    )
    distance_col = _first_existing_column(
        df, ["distance_km", "distance"], required=True
    )
    duration_col = _first_existing_column(
        df, ["duration_minutes", "duration_min", "duration_decimal"], required=True
    )

    out = pd.DataFrame()
    out["start"] = pd.to_datetime(df[date_col], errors="coerce")
    out["distance"] = pd.to_numeric(df[distance_col], errors="coerce").fillna(0.0)
    out["duration_min"] = parse_duration_minutes(df[duration_col]).fillna(0.0)

    def numeric_column(candidates):
        col = _first_existing_column(df, candidates)
        if col is None:
            return pd.Series(np.nan, index=df.index, dtype=float)
        return pd.to_numeric(df[col], errors="coerce")

    out["calories"] = numeric_column(["calories"])
    out["steps"] = numeric_column(["steps"])
    out["heart_rate"] = numeric_column(
        ["average_hr", "ave_heart_rate", "averageHR"]
    )
    out["heart_rate"] = out["heart_rate"].where(out["heart_rate"] > 0)
    out["elevation_gain"] = numeric_column(
        ["elevation_gain", "elevationGain", "total_elevation_gain"]
    )
    out["cadence"] = numeric_column(
        ["average_cadence", "averageRunningCadenceInStepsPerMinute", "avg_cadence"]
    )
    out["cadence"] = out["cadence"].where(out["cadence"] > 0)
    out["vo2_max"] = numeric_column(["vo2_max", "vO2MaxValue", "vo2max"])
    out["vo2_max"] = out["vo2_max"].where(out["vo2_max"] > 0)

    activity_col = _first_existing_column(df, ["activity_name", "name", "activityName"])
    out["activity"] = df[activity_col].fillna("").astype(str) if activity_col else ""
    id_col = _first_existing_column(df, ["activity_id", "activityId", "id"])
    out["activity_id"] = (
        df[id_col].astype("string").fillna("") if id_col else ""
    )
    out["activity_id"] = out["activity_id"].astype(str)
    missing_ids = out["activity_id"].isin(["", "<NA>", "nan", "None"])
    out.loc[missing_ids, "activity_id"] = [
        f"row_{index}" for index in out.index[missing_ids]
    ]

    # Garmin fastestSplit_* values are seconds. Store them as minutes for the
    # same time units used by duration_min throughout the GUI.
    for key, (_label, _distance, _color, split_col, _tol) in BEST.items():
        split_seconds = numeric_column([split_col])
        split_minutes = split_seconds / 60.0
        out[f"{key}_split_min"] = split_minutes.where(split_minutes > 0)

    type_col = _first_existing_column(df, ["activity_type", "activityType"])
    if type_col:
        type_values = df[type_col].astype(str).str.lower()
        running_mask = type_values.str.contains("run", na=False)
        if running_mask.any():
            out = out.loc[running_mask].copy()

    out = out.dropna(subset=["start"])
    out = out[out["distance"] > 0]
    return out.sort_values("start").reset_index(drop=True)


def load_csv(path):
    """Load a Garmin running-activities CSV."""
    df = pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    return normalize_garmin(df)


def top_results(selected, key, count):
    """
    Return the fastest `count` results for one distance category.

    Garmin's fastestSplit_* fields are preferred because they represent the
    fastest segment inside a run. When no split was recorded, a nearby
    completed activity is converted to an estimated target-distance time from
    its average pace and marked as an estimate.
    """
    label, target_km, _color, _split_col, tolerance_km = BEST[key]
    split_col = f"{key}_split_min"
    empty_columns = [
        "rank", "start", "time", "pace", "distance", "activity",
        "activity_id", "activity_distance", "activity_duration",
        "activity_pace", "source", "estimated",
    ]
    if selected.empty:
        return pd.DataFrame(columns=empty_columns)

    records = []

    exact_mask = selected[split_col].notna() & (selected[split_col] > 0)
    exact_ids = set(selected.loc[exact_mask, "activity_id"].astype(str))
    for _, row in selected.loc[exact_mask].iterrows():
        split_minutes = float(row[split_col])
        records.append({
            "start": row["start"],
            "time": split_minutes,
            "pace": split_minutes / target_km,
            "distance": target_km,
            "activity": row.get("activity", ""),
            "activity_id": row.get("activity_id", ""),
            "activity_distance": float(row["distance"]),
            "activity_duration": float(row["duration_min"]),
            "activity_pace": (
                float(row["duration_min"]) / float(row["distance"])
                if float(row["distance"]) > 0 else np.nan
            ),
            "source": f"Garmin {label} split",
            "estimated": False,
        })

    candidates = selected[
        ~selected["activity_id"].astype(str).isin(exact_ids)
        & selected["distance"].between(
            target_km - tolerance_km, target_km + tolerance_km
        )
        & (selected["duration_min"] > 0)
    ].copy()
    for _, row in candidates.iterrows():
        activity_distance = float(row["distance"])
        activity_duration = float(row["duration_min"])
        activity_pace = activity_duration / activity_distance
        estimated_time = activity_pace * target_km
        records.append({
            "start": row["start"],
            "time": estimated_time,
            "pace": activity_pace,
            "distance": target_km,
            "activity": row.get("activity", ""),
            "activity_id": row.get("activity_id", ""),
            "activity_distance": activity_distance,
            "activity_duration": activity_duration,
            "activity_pace": activity_pace,
            "source": "Estimated from full run",
            "estimated": True,
        })

    if not records:
        return pd.DataFrame(columns=empty_columns)

    result = pd.DataFrame(records)
    result = result.sort_values(["time", "start"], kind="mergesort")
    result = result.head(count).reset_index(drop=True)
    result.insert(0, "rank", np.arange(1, len(result) + 1))
    return result[empty_columns]


MAX_TOP_N = 50
DEFAULT_OUTPUT_DIR = os.path.join(
    PROJECT_DIR, "garmin_reports", "plots", datetime.now().strftime("%Y-%m-%d")
)

# key: (title, ylabel, unit, colour, aggregation kind, table column, value formatter)
ACTIVITY_METRICS = {
    "distance": ("Distance", "Distance", "km", "#2563eb", "sum", "distance", "distance1"),
    "duration": ("Duration", "Duration", "h", "#f97316", "sum", "duration_h", "hours"),
    "calories": ("Calories", "Calories", "kcal", "#16a34a", "sum", "calories", "number"),
    "runs": ("Runs", "Runs", "count", "#f59e0b", "sum", "runs", "integer"),
    "steps": ("Steps", "Steps", "count", "#64748b", "sum", "steps", "number"),
    "elevation": ("Elevation gain", "Elevation", "m", "#0ea5e9", "sum", "elevation", "number"),
    "speed": ("Avg speed", "Avg speed", "km/h", "#ec4899", "rate", "speed", "decimal"),
    "pace": ("Avg pace", "Avg pace", "min/km", "#7c3aed", "rate", "pace", "pace"),
    "heart_rate": ("Avg heart rate", "Avg heart rate", "bpm", "#6a4ce2", "rate", "heart_rate", "integer"),
    "cadence": ("Avg cadence", "Avg cadence", "spm", "#d97706", "rate", "cadence", "decimal"),
    "vo2_max": ("Avg VO2 max", "Avg VO2 max", "ml/kg/min", "#0891b2", "rate", "vo2_max", "decimal"),
}
DEFAULT_ACTIVITY_METRICS = {"distance"}
MONTH_NAMES = [calendar.month_abbr[m] for m in range(1, 13)]
WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# key: (title, unit, runs column or None for row count)
HEATMAP_METRICS = {
    "distance": ("Distance", "km", "distance"),
    "duration": ("Duration", "h", "duration_min"),
    "calories": ("Calories", "kcal", "calories"),
    "runs": ("Runs", "count", None),
}

# key: (title, x column, y column, x unit, y unit)
CORR_PAIRS = {
    "pace_hr": ("Pace vs heart rate", "pace", "heart_rate", "min/km", "bpm"),
    "pace_cadence": ("Pace vs cadence", "pace", "cadence", "min/km", "spm"),
    "pace_vo2": ("Pace vs VO2 max", "pace", "vo2_max", "min/km", "ml/kg/min"),
    "hr_cadence": ("Heart rate vs cadence", "heart_rate", "cadence",
                   "bpm", "spm"),
}


def new_figure(width=13, height=7.5):
    fig, ax = plt.subplots(figsize=(width, height), facecolor=SURFACE)
    style_ax(ax)
    return fig, ax


def yearly_total_text(metric_key, table):
    if metric_key == "distance":
        return f"{table['distance'].sum():,.1f} km"
    if metric_key == "calories":
        return f"{table['calories'].sum():,.0f} kcal"
    if metric_key == "duration":
        return fmt_hhmmss(table["duration_min"].sum())
    if metric_key == "speed":
        return f"{table['distance'].sum() / (table['duration_min'].sum() / 60):.2f} km/h"
    if metric_key == "pace":
        return fmt_pace(table["duration_min"].sum() / table["distance"].sum())
    if metric_key == "runs":
        return f"{int(table['runs'].sum()):,} runs"
    if metric_key == "steps":
        return f"{table['steps'].sum():,.0f} steps"
    return f"{table['elevation'].sum():,.0f} m"


class FigureFactory:
    """Build matplotlib Figures for preview; saving is handled by the GUI."""

    def __init__(self, runs):
        self.runs = runs
        self._pr_cache = {}

    # ------------------------------------------------------------- yearly mode
    def _pr_activity_ids(self, key):
        """Activity ids whose segment time beat every earlier activity."""
        if key in self._pr_cache:
            return self._pr_cache[key]
        _label, target_km, _color, _split_col, tolerance_km = BEST[key]
        split_col = f"{key}_split_min"
        runs = self.runs.sort_values("start", kind="mergesort")
        split = runs[split_col]
        has_split = split.notna() & (split > 0)
        in_range = runs["distance"].between(
            target_km - tolerance_km, target_km + tolerance_km
        ) & (runs["duration_min"] > 0)
        time = pd.Series(np.nan, index=runs.index, dtype=float)
        time[has_split] = split[has_split]
        estimated = in_range & ~has_split
        time[estimated] = (runs.loc[estimated, "duration_min"]
                           / runs.loc[estimated, "distance"] * target_km)
        df = pd.DataFrame({
            "start": runs["start"].to_numpy(),
            "time": time.to_numpy(),
            "activity_id": runs["activity_id"].astype(str).to_numpy(),
        }).dropna(subset=["time"]).sort_values("start", kind="mergesort")
        prev_min = df["time"].cummin().shift(1)
        pr_ids = set(df.loc[df["time"] <= prev_min.fillna(np.inf),
                            "activity_id"])
        self._pr_cache[key] = pr_ids
        return pr_ids

    def yearly_single(self, metric_key, start_year, end_year):
        title, ylabel, unit, column, color, kind = YEARLY_METRICS[metric_key]
        table = yearly_summary(self.runs, start_year, end_year)
        fig, ax = new_figure(13 if metric_key == "duration" else 12, 7.5)
        years = table["year"].astype(str).tolist()
        values = table[column].astype(float)
        x = np.arange(len(table))

        if kind == "pace":
            ax.plot(x, values, color=color, linewidth=2.4, marker="o",
                    markersize=6, markeredgecolor=SURFACE, markeredgewidth=1.2)
            for xi, value in zip(x, values):
                if pd.notna(value):
                    ax.text(xi, value, fmt_pace(value), ha="center", va="bottom",
                            fontsize=8, color=TEXT_PRIMARY,
                            bbox=dict(boxstyle="round,pad=0.15", fc=SURFACE,
                                      ec=GRID, alpha=0.85))
            ax.invert_yaxis()
            ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _p: fmt_pace(v)))
        else:
            bars = ax.bar(x, values, width=0.62, color=color,
                          edgecolor=SURFACE, linewidth=1.1, alpha=0.92)
            pad = max((values.max() - values.min()) * 0.04 if len(values) else 1,
                      values.max() * 0.015 if values.max() else 1)
            for bar, value in zip(bars, values):
                if pd.isna(value) or value == 0:
                    continue
                ax.text(bar.get_x() + bar.get_width() / 2, value + pad,
                        fmt_number(value, kind), ha="center", va="bottom",
                        fontsize=8.5, color=TEXT_PRIMARY, fontweight="bold")
            if metric_key == "speed":
                mean_speed = table["speed"].mean()
                if pd.notna(mean_speed):
                    ax.axhline(mean_speed, color="#f59e0b", linestyle="--",
                               linewidth=1.4,
                               label=f"Average {fmt_number(mean_speed, 'decimal')} km/h")
                    ax.legend(loc="upper left", frameon=False,
                              labelcolor=TEXT_PRIMARY, fontsize=9)

        ax.set_xticks(x)
        ax.set_xticklabels(years)
        ax.set_xlim(-0.6, len(table) - 0.4)
        if kind != "pace":
            ax.set_ylim(0, values.max() * 1.22 if values.max() else 1)
        ax.set_xlabel("Year", color=TEXT_SECONDARY)
        ax.set_ylabel(f"{ylabel} [{unit}]", color=TEXT_SECONDARY)
        ax.set_title(f"{title} per year ({start_year}–{end_year})\n"
                     f"Total: {yearly_total_text(metric_key, table)}", loc="left",
                     color=TEXT_PRIMARY, fontsize=13, fontweight="bold")
        fig.subplots_adjust(left=0.08, right=0.98, top=0.86, bottom=0.12)
        return f"yearly_{metric_key}_histogram_plot", f"{title} per year", fig

    def yearly_multi(self, metric_keys, start_year, end_year):
        table = yearly_summary(self.runs, start_year, end_year)
        n = len(metric_keys)
        fig, axes = plt.subplots(n, 1, sharex=True, figsize=(13, 1.9 * n + 1.6),
                                 facecolor=SURFACE, squeeze=False)
        axes = axes[:, 0]
        x = np.arange(len(table))
        years = table["year"].astype(str).tolist()

        for ax, key in zip(axes, metric_keys):
            _title, _ylabel, unit, column, color, kind = YEARLY_METRICS[key]
            style_ax(ax)
            values = table[column].astype(float)
            ax.plot(x, values, color=color, linewidth=2.1, marker="o",
                    markersize=4.5, markeredgecolor=SURFACE, markeredgewidth=1.0)
            for xi, value in zip(x, values):
                if pd.isna(value):
                    continue
                ax.text(xi, value, fmt_number(value, kind), ha="center",
                        va="bottom", fontsize=7, color=TEXT_PRIMARY)
            ax.set_ylabel(f"{_ylabel}\n[{unit}]", color=TEXT_PRIMARY, fontsize=8,
                          rotation=0, ha="right", va="center", labelpad=8)
            ax.set_title(_title, loc="left", color=TEXT_PRIMARY, fontsize=10)
            if kind == "pace":
                ax.invert_yaxis()
                ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _p: fmt_pace(v)))
            elif column == "duration_h":
                ax.yaxis.set_major_formatter(
                    plt.FuncFormatter(lambda v, _p: fmt_hm(v * 60)))
        axes[-1].set_xticks(x)
        axes[-1].set_xticklabels(years)
        axes[-1].set_xlabel("Year", color=TEXT_SECONDARY)
        fig.suptitle(f"Yearly metrics ({start_year}–{end_year}) — line charts",
                     color=TEXT_PRIMARY, fontsize=14, fontweight="bold")
        fig.subplots_adjust(left=0.13, right=0.98, top=0.90, bottom=0.07,
                            hspace=0.32)
        return "yearly_metrics_chart", "Yearly metrics (multi)", fig

    # ------------------------------------------------------------- distance mode
    def _best_frame(self, key, scope, start_year, end_year, count):
        if scope == "all":
            selected = self.runs[
                (self.runs["start"].dt.year >= start_year)
                & (self.runs["start"].dt.year <= end_year)
            ]
            frame = top_results(selected, key, count)
            if frame.empty:
                return frame, False
            return frame.sort_values("time"), False
        parts = []
        for year in range(start_year, end_year + 1):
            sub = self.runs[self.runs["start"].dt.year == year]
            result = top_results(sub, key, count)
            if not result.empty:
                parts.append(result)
        if not parts:
            return pd.DataFrame(), True
        return pd.concat(parts).sort_values("start").reset_index(drop=True), True

    def best_single(self, key, scope, start_year, end_year, count):
        frame, per_year = self._best_frame(key, scope, start_year, end_year, count)
        if frame.empty:
            return None
        label = BEST[key][0]
        distance_name = DIST_FILE_NAMES[key]
        fig, ax = new_figure(max(13, len(frame) * 0.38 + 7), 8)
        x = np.arange(len(frame))
        times = frame["time"].astype(float).to_numpy()
        pr_ids = self._pr_activity_ids(key)
        is_pr = frame["activity_id"].isin(pr_ids).to_numpy()
        ax.bar(x, times, width=0.66,
               color=_rank_gradient(BEST[key][2], times), edgecolor=SURFACE,
               linewidth=1.0, alpha=0.92)
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _p: fmt_hhmmss(v)))
        ax.set_ylim(0, times.max() * 1.38 if times.max() else 1)
        annotate_all = len(frame) <= 24
        step = max(1, int(np.ceil(len(frame) / 24)))
        for i, (_, row) in enumerate(frame.iterrows()):
            if annotate_all or i % step == 0 or i == len(frame) - 1:
                marker = ("★" if is_pr[i] else "") + \
                         ("~" if row["estimated"] else "")
                ax.text(i, row["time"] + times.max() * 0.025,
                        f"{marker}{fmt_hhmmss(row['time'])}\n"
                        f"{fmt_pace(row['pace'])}",
                        ha="center", va="bottom", fontsize=7, color=TEXT_PRIMARY)
        ax.text(0.99, 0.96, "★ personal record · ~ estimated",
                transform=ax.transAxes, ha="right", va="top", fontsize=7.5,
                color=TEXT_SECONDARY)
        date_labels = frame["start"].dt.strftime("%Y-%m-%d").tolist()
        ax.set_xticks(x)
        ax.set_xticklabels(date_labels,
                           rotation=45 if len(date_labels) > 10 else 30,
                           ha="right" if len(date_labels) > 10 else "center")
        ax.set_xlim(-0.6, len(frame) - 0.4)
        ax.set_xlabel("Activity date" if per_year else "Activity date (fastest first)",
                      color=TEXT_SECONDARY)
        ax.set_ylabel("Segment time", color=TEXT_SECONDARY)
        if per_year:
            title = f"Fastest {label} results per year ({start_year}–{end_year})"
            base = f"Fastest_{distance_name}_histogram_plot"
        else:
            title = f"Fastest {label} segments — top {count} ({start_year}–{end_year})"
            base = f"top_{distance_name}_histogram_plot"
        ax.set_title(title, loc="left", color=TEXT_PRIMARY, fontsize=13,
                     fontweight="bold")
        fig.subplots_adjust(left=0.08, right=0.98, top=0.88, bottom=0.15)
        return base, title, fig

    def best_multi(self, keys, scope, start_year, end_year, n_all, n_year):
        frames = []
        for key in keys:
            count = n_all if scope == "all" else n_year
            frame, _per_year = self._best_frame(key, scope, start_year, end_year, count)
            frames.append((key, frame))
        if all(frame.empty for _key, frame in frames):
            return None
        n = len(keys)
        fig, axes = plt.subplots(n, 1, figsize=(13, 1.9 * n + 1.6),
                                 facecolor=SURFACE, squeeze=False)
        axes = axes[:, 0]
        for ax, (key, frame) in zip(axes, frames):
            style_ax(ax)
            label = BEST[key][0]
            ax.set_title(f"{label} — top results", loc="left",
                         color=TEXT_PRIMARY, fontsize=11)
            if frame.empty:
                ax.text(0.5, 0.5, "No results in this period", ha="center",
                        va="center", fontsize=12, color=TEXT_SECONDARY)
                ax.set_xticks([])
                ax.set_yticks([])
                continue
            if scope == "year":
                frame = frame.sort_values("start")
            else:
                frame = frame.sort_values("time")
            x = np.arange(len(frame))
            times = frame["time"].astype(float).to_numpy()
            pr_ids = self._pr_activity_ids(key)
            is_pr = frame["activity_id"].isin(pr_ids).to_numpy()
            ax.bar(x, times, width=0.66,
                   color=_rank_gradient(BEST[key][2], times),
                   edgecolor=SURFACE, linewidth=1.0, alpha=0.92)
            ax.yaxis.set_major_formatter(
                plt.FuncFormatter(lambda v, _p: fmt_hhmmss(v)))
            ax.set_ylim(0, times.max() * 1.38 if times.max() else 1)
            annotate_all = len(frame) <= 24
            step = max(1, int(np.ceil(len(frame) / 24)))
            for i, (_, row) in enumerate(frame.iterrows()):
                if annotate_all or i % step == 0 or i == len(frame) - 1:
                    marker = ("★" if is_pr[i] else "") + \
                             ("~" if row["estimated"] else "")
                    ax.text(i, row["time"] + times.max() * 0.025,
                            f"{marker}{fmt_hhmmss(row['time'])}\n"
                            f"{fmt_pace(row['pace'])}",
                            ha="center", va="bottom", fontsize=6.5,
                            color=TEXT_PRIMARY)
            ax.text(0.99, 0.96, "★ personal record · ~ estimated",
                    transform=ax.transAxes, ha="right", va="top", fontsize=7,
                    color=TEXT_SECONDARY)
            date_labels = frame["start"].dt.strftime("%Y-%m-%d").tolist()
            ax.set_xticks(x)
            ax.set_xticklabels(
                date_labels,
                rotation=45 if len(date_labels) > 10 else 30,
                ha="right" if len(date_labels) > 10 else "center",
                fontsize=7)
            ax.set_xlim(-0.6, len(frame) - 0.4)
            ax.set_xlabel("Date", color=TEXT_SECONDARY)
            ax.set_ylabel("Time", color=TEXT_SECONDARY)
        names = " / ".join(BEST[k][0] for k in keys)
        fig.suptitle(f"Best results — {names} — {scope} ({start_year}–{end_year})",
                     color=TEXT_PRIMARY, fontsize=14, fontweight="bold")
        fig.subplots_adjust(left=0.08, right=0.98, top=0.90, bottom=0.08,
                            hspace=0.45)
        return f"best_results_{scope}_histograms", f"Best results ({scope})", fig

    # ------------------------------------------------------------- activity mode
    def activity_table(self, year, month=None):
        if month is None:
            sub = self.runs[self.runs["start"].dt.year == year]
            key = sub["start"].dt.month
            periods = list(range(1, 13))
            labels = MONTH_NAMES[:]
            x_title = f"Month of {year}"
        else:
            sub = self.runs[(self.runs["start"].dt.year == year)
                            & (self.runs["start"].dt.month == month)]
            key = sub["start"].dt.day
            day_count = calendar.monthrange(year, month)[1]
            periods = list(range(1, day_count + 1))
            labels = [pd.Timestamp(year, month, d).strftime("%Y-%m-%d")
                      for d in periods]
            x_title = "Date"
        if sub.empty:
            return pd.DataFrame(), labels, x_title
        grouped = sub.groupby(key)
        table = pd.DataFrame({
            "distance": grouped["distance"].sum(),
            "duration_min": grouped["duration_min"].sum(),
            "duration_h": grouped["duration_min"].sum() / 60.0,
            "calories": grouped["calories"].sum(),
            "runs": grouped.size(),
            "steps": grouped["steps"].sum(),
            "elevation": grouped["elevation_gain"].sum(),
            "heart_rate": grouped["heart_rate"].mean(),
            "cadence": grouped["cadence"].mean(),
            "vo2_max": grouped["vo2_max"].mean(),
        }).reindex(periods, fill_value=0)
        has_data = table["distance"] > 0
        table["speed"] = (table["distance"] / table["duration_h"]).where(has_data)
        table["pace"] = (table["duration_min"] / table["distance"]).where(has_data)
        return table, labels, x_title

    def _period_stats(self, year, month, table):
        """Period title plus total run time / average pace for activity plots."""
        period = f"Year {year}" if month is None else \
            f"{calendar.month_name[month]} {year}"
        if table.empty:
            return period, "0:00:00", "-"
        distance = float(table["distance"].sum())
        duration_min = float(table["duration_min"].sum())
        total_time = fmt_hhmmss(duration_min)
        avg_pace = (f"{fmt_pace(duration_min / distance)} min/km"
                    if distance > 0 else "-")
        return period, total_time, avg_pace

    def activity_single(self, metric_key, year, month):
        title, ylabel, unit, color, agg_kind, column, fmt_kind = ACTIVITY_METRICS[metric_key]
        table, labels, x_title = self.activity_table(year, month)
        fig, ax = new_figure(16 if month is None else 18, 8)
        if table.empty:
            ax.axis("off")
            ax.text(0.5, 0.5, "No activities in this period", ha="center",
                    va="center", fontsize=14, color=TEXT_SECONDARY)
            base = f"activity_{year}_{metric_key}_histogram_plot"
            period, _time, _pace = self._period_stats(year, month, table)
            return base, f"{title} — {period}", fig
        x = np.arange(len(table))
        values = table[column].astype(float)
        period_label = f"{year}" if month is None else f"{year}-{month:02d}"

        if agg_kind == "rate":
            mask = table["runs"] > 0
            xv = x[mask.to_numpy()]
            yv = values[mask]
            ax.plot(xv, yv, color=color,
                    linewidth=2.1, marker="o", markersize=5,
                    markeredgecolor=SURFACE, markeredgewidth=1.2)
            if metric_key != "vo2_max":
                for xi, yi, (_, trow) in zip(xv, yv, table.loc[mask].iterrows()):
                    if pd.isna(yi):
                        continue
                    ax.text(xi, yi,
                            _activity_label(metric_key, yi, trow["duration_min"],
                                            trow["pace"]),
                            ha="center", va="bottom",
                            fontsize=6.5 if len(labels) > 15 else 7.5,
                            color=TEXT_PRIMARY, fontweight="bold")
            if metric_key == "pace":
                ax.invert_yaxis()
                ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _p: fmt_pace(v)))
        else:
            bars = ax.bar(x, values, width=0.74, color=color, edgecolor=SURFACE,
                          linewidth=0.9, alpha=0.92)
            if month is None:
                drill_periods = [(year, m, None) for m in range(1, 13)]
            else:
                drill_periods = [(year, month, d)
                                 for d in range(1, len(table) + 1)]
            for patch in bars:
                patch.set_picker(6)
            fig._drill = {"bars": list(bars), "periods": drill_periods}
            nonzero = int((values > 0).sum())
            compact = nonzero > 18
            for xi, value in zip(x, values):
                if value <= 0:
                    continue
                label = _activity_label(
                    metric_key, value,
                    table.iloc[xi]["duration_min"], table.iloc[xi]["pace"])
                ax.text(xi, value + max(values.max() * 0.03, values.max() * 0.01 + 0.1),
                        label, ha="center", va="bottom",
                        fontsize=6.5 if compact else 7.5, color=TEXT_PRIMARY,
                        fontweight="bold",
                        rotation=60 if len(labels) > 15 else 0)
            ax.set_ylim(0, values.max() * 1.32 if values.max() else 1)
        step = 1 if len(labels) <= 15 else (2 if len(labels) <= 24 else 5)
        ax.set_xticks(x[::step])
        ax.set_xticklabels(labels[::step], rotation=45 if len(labels) > 15 else 0,
                           ha="right" if len(labels) > 15 else "center")
        ax.set_xlim(-0.6, len(table) - 0.4)
        ax.set_xlabel(x_title, color=TEXT_SECONDARY)
        ax.set_ylabel(f"{ylabel} [{unit}]", color=TEXT_SECONDARY)
        total_value = fmt_number(
            float(values.sum() if agg_kind == "sum" else values.mean()), fmt_kind
        )
        period, total_time, avg_pace = self._period_stats(year, month, table)
        ax.set_title(f"{title} — {period}\n"
                     f"Total: {total_value} · Time {total_time} · Pace {avg_pace}",
                     loc="left", color=TEXT_PRIMARY, fontsize=13,
                     fontweight="bold")
        fig.subplots_adjust(left=0.08, right=0.98, top=0.86, bottom=0.16)
        if metric_key == "distance" and month is None:
            base = f"{year}_running_activities"
        elif metric_key == "distance":
            base = f"{year}-{month:02d}_running_activities"
        else:
            base = f"activity_{period_label}_{metric_key}_histogram_plot"
        return base, f"{title} — {x_title}", fig

    def activity_multi(self, metric_keys, year, month):
        table, labels, x_title = self.activity_table(year, month)
        n = len(metric_keys)
        fig, axes = plt.subplots(n, 1, sharex=True,
                                 figsize=(15, 1.8 * n + 1.6), facecolor=SURFACE,
                                 squeeze=False)
        axes = axes[:, 0]
        x = np.arange(len(table)) if not table.empty else np.array([])
        for ax, key in zip(axes, metric_keys):
            style_ax(ax)
            title, ylabel, unit, color, kind, column, fmt_kind = ACTIVITY_METRICS[key]
            ax.set_title(title, loc="left", color=TEXT_PRIMARY, fontsize=10)
            ax.set_ylabel(f"{ylabel}\n[{unit}]", color=TEXT_PRIMARY, fontsize=8,
                          rotation=0, ha="right", va="center", labelpad=8)
            if table.empty:
                continue
            values = table[column].astype(float)
            mask = table["runs"] > 0
            xv = x[mask.to_numpy()]
            yv = values[mask]
            ax.plot(xv, yv, color=color,
                    linewidth=2.0, marker="o", markersize=4,
                    markeredgecolor=SURFACE, markeredgewidth=1.0)
            if key != "vo2_max":
                for xi, yi, (_, trow) in zip(xv, yv, table.loc[mask].iterrows()):
                    if pd.isna(yi):
                        continue
                    ax.text(xi, yi,
                            _activity_label(key, yi, trow["duration_min"], trow["pace"]),
                            ha="center", va="bottom",
                            fontsize=6.5 if len(labels) > 15 else 7,
                            color=TEXT_PRIMARY, fontweight="bold")
            if key == "pace":
                ax.invert_yaxis()
                ax.yaxis.set_major_formatter(
                    plt.FuncFormatter(lambda v, _p: fmt_pace(v)))
        if not table.empty:
            step = 1 if len(labels) <= 15 else (2 if len(labels) <= 24 else 5)
            axes[-1].set_xticks(x[::step])
            axes[-1].set_xticklabels([labels[i] for i in range(0, len(labels), step)],
                                     rotation=45 if len(labels) > 15 else 0,
                                     ha="right" if len(labels) > 15 else "center")
            axes[-1].set_xlabel(x_title, color=TEXT_SECONDARY)
        period_label = f"{year}" if month is None else f"{year}-{month:02d}"
        period, total_time, avg_pace = self._period_stats(year, month, table)
        fig.suptitle(f"Activity metrics — {period} — line charts\n"
                     f"Total time {total_time} · Avg pace {avg_pace}",
                     color=TEXT_PRIMARY, fontsize=14, fontweight="bold")
        fig.subplots_adjust(left=0.13, right=0.98, top=0.90, bottom=0.08,
                            hspace=0.35)
        return f"activity_{period_label}_metrics_chart", "Activity metrics (multi)", fig

    # ------------------------------------------------------------- heatmap
    def _period_daily_values(self, sub, metric_key, column):
        if sub.empty:
            return pd.Series(dtype=float)
        daily = sub.groupby(sub["start"].dt.normalize())
        if metric_key == "runs":
            return daily.size().astype(float)
        values = daily[column].sum().astype(float)
        if metric_key == "duration":
            values = values / 60.0  # minutes -> hours
        return values

    @staticmethod
    def _heat_label(metric_key, value):
        if metric_key == "distance":
            return f"{value:,.1f}"
        if metric_key == "duration":
            return fmt_hm(value * 60)
        if metric_key == "calories":
            return f"{value:,.0f}"
        return f"{int(round(value)):,}"

    def activity_heatmap(self, metric_key, granularity, start_year, end_year):
        title, unit, column = HEATMAP_METRICS[metric_key]
        start = pd.Timestamp(start_year, 1, 1)
        end = pd.Timestamp(end_year, 12, 31)
        sub = self.runs[(self.runs["start"] >= start)
                        & (self.runs["start"] <= end)]
        if granularity == "month":
            return self._heatmap_monthly(metric_key, title, unit, column,
                                         sub, start_year, end_year)
        # Daily cells overlap across multiple years; show a single year —
        # the latest ("to") year of the selected range.
        return self._heatmap_daily(metric_key, title, unit, column,
                                   sub[sub["start"].dt.year == end_year],
                                   end_year, end_year)

    def _heatmap_monthly(self, metric_key, title, unit, column, sub,
                         start_year, end_year):
        years = list(range(start_year, end_year + 1))
        if sub.empty:
            table = pd.DataFrame(0.0, index=years, columns=range(1, 13))
        else:
            tmp = sub.copy()
            tmp["year"] = tmp["start"].dt.year
            tmp["month"] = tmp["start"].dt.month
            if metric_key == "runs":
                grouped = tmp.groupby(["year", "month"]).size().astype(float)
            else:
                grouped = tmp.groupby(["year", "month"])[column] \
                    .sum().astype(float)
                if metric_key == "duration":
                    grouped = grouped / 60.0
            table = grouped.unstack("month").reindex(
                index=years, columns=range(1, 13), fill_value=0.0
            ).fillna(0.0)
        fig, ax = new_figure(12, max(4.5, 0.85 * len(years) + 2.0))
        image = ax.imshow(table.to_numpy(), aspect="auto", cmap="YlOrRd")
        for y, year in enumerate(years):
            for m in range(1, 13):
                value = float(table.loc[year, m])
                if value > 0:
                    ax.text(m - 1, y, self._heat_label(metric_key, value),
                            ha="center", va="center", fontsize=8,
                            fontweight="bold", color=TEXT_PRIMARY)
        ax.set_xticks(range(12))
        ax.set_xticklabels(MONTH_NAMES, fontsize=9, color=TEXT_SECONDARY)
        ax.set_yticks(range(len(years)))
        ax.set_yticklabels([str(y) for y in years], fontsize=9,
                           color=TEXT_SECONDARY)
        colorbar = fig.colorbar(image, ax=ax, fraction=0.03, pad=0.02)
        colorbar.set_label(unit, color=TEXT_SECONDARY)
        ax.set_title(f"{title} — monthly totals ({start_year}–{end_year})",
                     loc="left", color=TEXT_PRIMARY, fontsize=13,
                     fontweight="bold")
        fig.subplots_adjust(left=0.08, right=0.92, top=0.90, bottom=0.10)
        return (f"heatmap_{metric_key}_monthly_plot",
                f"{title} heatmap (monthly)", fig)

    def _heatmap_daily(self, metric_key, title, unit, column, sub,
                       start_year, end_year):
        start = pd.Timestamp(start_year, 1, 1)
        end = pd.Timestamp(end_year, 12, 31)
        dates = pd.date_range(start, end, freq="D")
        values = self._period_daily_values(sub, metric_key, column) \
            .reindex(dates, fill_value=0.0).to_numpy()
        offset = int(dates[0].dayofweek)  # Monday = 0
        ncols = int(np.ceil((len(dates) + offset) / 7))
        matrix = np.zeros((7, ncols))
        for i, value in enumerate(values):
            matrix[dates[i].dayofweek, (i + offset) // 7] = value
        fig, ax = new_figure(max(13.0, ncols * 0.30), 4.8)
        image = ax.imshow(matrix, aspect="auto", cmap="YlOrRd")
        vmax = float(values.max()) if len(values) else 0.0
        for i, value in enumerate(values):
            if value > 0:
                label_color = "#ffffff" if vmax and value > 0.55 * vmax \
                    else TEXT_PRIMARY
                ax.text((i + offset) // 7, dates[i].dayofweek,
                        self._heat_label(metric_key, value),
                        ha="center", va="center", fontsize=6.5,
                        fontweight="bold", color=label_color)
        month_ticks, month_labels = [], []
        for i, day in enumerate(dates):
            if day.day == 1:
                month_ticks.append((i + offset) // 7)
                month_labels.append(
                    f"{day.year}\n{day.strftime('%b')}"
                    if day.month == 1 else day.strftime("%b"))
        ax.set_xticks(month_ticks)
        ax.set_xticklabels(month_labels, rotation=90, fontsize=6.5,
                           color=TEXT_SECONDARY)
        ax.set_yticks(range(7))
        ax.set_yticklabels(WEEKDAY_NAMES, fontsize=8, color=TEXT_SECONDARY)
        ax.tick_params(length=0)
        for side in ax.spines.values():
            side.set_visible(False)
        colorbar = fig.colorbar(image, ax=ax, fraction=0.02, pad=0.02)
        colorbar.set_label(f"{title} [{unit}]", color=TEXT_SECONDARY)
        period = str(start_year) if start_year == end_year \
            else f"{start_year}–{end_year}"
        ax.set_title(f"{title} — daily totals ({period})",
                     loc="left", color=TEXT_PRIMARY, fontsize=13,
                     fontweight="bold")
        fig.subplots_adjust(left=0.05, right=0.93, top=0.90, bottom=0.20)
        return (f"heatmap_{metric_key}_daily_plot",
                f"{title} heatmap (daily)", fig)

    # ---------------------------------------------------------- correlations
    def correlation_plots(self, keys, start_year, end_year):
        sub = self.runs[(self.runs["start"].dt.year >= start_year)
                        & (self.runs["start"].dt.year <= end_year)].copy()
        sub["pace"] = sub["duration_min"] / sub["distance"]
        date_min = sub["start"].min() if not sub.empty else pd.NaT
        total_days = ((sub["start"].max() - date_min).total_seconds() / 86400.0
                      if not sub.empty else 0.0)
        n = len(keys)
        rows = int(np.ceil(n / 2))
        fig, axes = plt.subplots(rows, 2, figsize=(13, 4.3 * rows),
                                 facecolor=SURFACE, squeeze=False)
        mappable = None
        for index, key in enumerate(keys):
            ax = axes[index // 2, index % 2]
            style_ax(ax)
            title, x_col, y_col, x_unit, y_unit = CORR_PAIRS[key]
            ax.set_title(title, loc="left", color=TEXT_PRIMARY, fontsize=11)
            x = pd.to_numeric(sub[x_col], errors="coerce")
            y = pd.to_numeric(sub[y_col], errors="coerce")
            mask = x.notna() & y.notna() & (x > 0) & (y > 0)
            if x_col == "pace":
                # Walks misclassified as runs produce 8+ min/km outliers that
                # compress the real running data; cap at 6:30 min/km.
                mask &= x <= 6.5
            if not mask.any():
                ax.text(0.5, 0.5, "Not enough data", ha="center", va="center",
                        fontsize=12, color=TEXT_SECONDARY)
                ax.set_xticks([])
                ax.set_yticks([])
                continue
            days = (sub.loc[mask, "start"] - date_min) \
                .dt.total_seconds() / 86400.0
            scatter = ax.scatter(x[mask], y[mask], c=days, cmap="viridis",
                                 s=16, alpha=0.75, edgecolors="none")
            if mappable is None:
                mappable = scatter
            ax.set_xlabel(f"{x_col} [{x_unit}]", color=TEXT_SECONDARY)
            ax.set_ylabel(f"{y_col} [{y_unit}]", color=TEXT_SECONDARY)
            if x_col == "pace":
                ax.xaxis.set_major_formatter(
                    plt.FuncFormatter(lambda v, _p: fmt_pace(v)))
            if y_col == "pace":
                ax.yaxis.set_major_formatter(
                    plt.FuncFormatter(lambda v, _p: fmt_pace(v)))
                ax.invert_yaxis()
        for index in range(n, rows * 2):
            axes[index // 2, index % 2].axis("off")
        fig.suptitle(f"Correlations — {start_year}–{end_year}",
                     color=TEXT_PRIMARY, fontsize=14, fontweight="bold")
        fig.subplots_adjust(left=0.08, right=0.90, top=0.90, bottom=0.10,
                            hspace=0.5, wspace=0.28)
        if mappable is not None and pd.notna(date_min):
            colorbar = fig.colorbar(mappable, ax=axes, location="right",
                                    shrink=0.8, pad=0.03)
            colorbar.set_label("Date", color=TEXT_SECONDARY)
            ticks = np.linspace(0, total_days, 5)
            colorbar.set_ticks(ticks)
            colorbar.set_ticklabels([
                (date_min + pd.Timedelta(days=float(t))).strftime("%Y-%m-%d")
                for t in ticks])
        return "correlations_plot", "Correlations", fig

    def longest_period(self, year, month, count):
        if month is None:
            sub = self.runs[self.runs["start"].dt.year == year]
            period_label = f"{year}"
            base = f"longest_running_{year}_histogram_plot"
            title = f"Longest {count} runs in {year}"
        else:
            sub = self.runs[(self.runs["start"].dt.year == year)
                            & (self.runs["start"].dt.month == month)]
            period_label = f"{year}-{month:02d}"
            base = f"longest_running_{year}-{month:02d}_histogram_plot"
            title = f"Longest {count} runs in {calendar.month_name[month]} {year}"
        frame = sub.nlargest(min(count, len(sub)), "distance").sort_values("start") \
            if not sub.empty else pd.DataFrame()
        fig, ax = new_figure(max(13, len(frame) * 0.4 + 6) if not frame.empty else 12, 7.5)
        if frame.empty:
            ax.axis("off")
            ax.text(0.5, 0.5, "No activities in this period", ha="center",
                    va="center", fontsize=14, color=TEXT_SECONDARY)
        else:
            x = np.arange(len(frame))
            distances = frame["distance"].astype(float).to_numpy()
            ax.bar(x, distances, width=0.68, color="#7c3aed", edgecolor=SURFACE,
                   linewidth=1.0, alpha=0.92)
            for xi, distance in zip(x, distances):
                ax.text(xi, distance + distances.max() * 0.03, f"{distance:.1f}",
                        ha="center", va="bottom", fontsize=8, color=TEXT_PRIMARY)
            labels = frame["start"].dt.strftime("%Y-%m-%d").tolist()
            ax.set_xticks(x)
            ax.set_xticklabels(labels, rotation=45 if len(labels) > 12 else 30,
                               ha="right" if len(labels) > 12 else "center")
            ax.set_xlim(-0.6, len(frame) - 0.4)
            ax.set_ylim(0, distances.max() * 1.18)
            ax.set_xlabel("Activity date", color=TEXT_SECONDARY)
            ax.set_ylabel("Distance [km]", color=TEXT_SECONDARY)
        ax.set_title(title, loc="left", color=TEXT_PRIMARY, fontsize=13,
                     fontweight="bold")
        fig.subplots_adjust(left=0.08, right=0.98, top=0.88, bottom=0.16)
        return base, title, fig


class GarminPlotDesignerGui(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Garmin Plot Designer")
        self.geometry("1350x950")
        self.minsize(1050, 750)
        self.runs = pd.DataFrame()
        self.factory = None
        self.preview_specs = []
        self.preview_figs = []
        self.preview_index = 0
        self.preview_canvas = None
        self.preview_fig = None
        self._shown_fig = None
        self._orig_sizes = {}
        self._build_controls()
        self._load(lambda: load_csv(DEFAULT_CSV), DEFAULT_CSV)
        # Freeze the toplevel's requested size so plot redraws never make the
        # window manager re-assert the geometry (the drag/resize snap-back).
        self.update_idletasks()
        self.pack_propagate(False)
        # Keyboard shortcuts: arrows navigate plots, Ctrl+G generates,
        # Ctrl+O opens a CSV.
        self.bind("<Left>", lambda _e: self._key_nav(-1))
        self.bind("<Right>", lambda _e: self._key_nav(1))
        self.bind("<Control-g>", lambda _e: self.generate())
        self.bind("<Control-o>", lambda _e: self._open_csv())

    # ------------------------------------------------------------------ layout
    def _apply_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=BG, foreground=INK,
                        font=("Segoe UI", 9))
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=INK)
        style.configure("TButton", padding=(10, 5), background=SURFACE,
                        foreground=INK, bordercolor=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER)
        style.map("TButton",
                  background=[("active", ACCENT_SOFT),
                              ("pressed", ACCENT_SOFT)],
                  foreground=[("disabled", MUTED)])
        style.configure("Accent.TButton", background=ACCENT,
                        foreground="#ffffff", padding=(14, 6),
                        font=("Segoe UI", 9, "bold"), bordercolor=ACCENT,
                        lightcolor=ACCENT, darkcolor=ACCENT)
        style.map("Accent.TButton",
                  background=[("active", ACCENT_HOVER),
                              ("pressed", ACCENT_HOVER)],
                  foreground=[("disabled", "#cbd5e1")])
        style.configure("TCheckbutton", background=BG, foreground=INK)
        style.map("TCheckbutton", background=[("active", BG)])
        style.configure("TRadiobutton", background=BG, foreground=INK)
        style.map("TRadiobutton", background=[("active", BG)])
        style.configure("TCombobox", padding=3, fieldbackground=SURFACE,
                        background=SURFACE, arrowcolor=INK)
        style.map("TCombobox", fieldbackground=[("readonly", SURFACE)])
        style.configure("TSpinbox", padding=3, fieldbackground=SURFACE,
                        background=SURFACE, arrowcolor=INK)
        style.configure("TEntry", padding=4, fieldbackground=SURFACE)
        style.configure("TLabelframe", background=BG, bordercolor=BORDER,
                        lightcolor=BORDER, darkcolor=BORDER, borderwidth=1)
        style.configure("TLabelframe.Label", background=BG, foreground=MUTED,
                        font=("Segoe UI", 9, "bold"))
        style.configure("TScrollbar", background="#e2e8f0", troughcolor=BG,
                        bordercolor=BORDER, arrowcolor=INK)
        style.configure("Vertical.TScrollbar", background="#e2e8f0",
                        troughcolor=BG, bordercolor=BORDER)
        style.configure("Horizontal.TScrollbar", background="#e2e8f0",
                        troughcolor=BG, bordercolor=BORDER)

    def _pushed_buttons(self, parent, variable, options, command, bold=False):
        """Radio-style selector rendered as pushed buttons."""
        holder = ttk.Frame(parent)
        holder.pack(side=tk.LEFT, fill=tk.X, expand=True)
        font = ("Segoe UI", 10, "bold") if bold else ("Segoe UI", 9)
        buttons = []
        for text, value in options:
            button = tk.Button(
                holder, text=text, font=font, bd=1, padx=14, pady=5,
                cursor="hand2",
                command=lambda v=value: self._push_select(
                    variable, v, buttons, command))
            button.pack(side=tk.LEFT, padx=(0, 6))
            buttons.append((button, value))
        self._restyle_push(variable, buttons)
        return buttons

    def _push_select(self, variable, value, buttons, command):
        variable.set(value)
        self._restyle_push(variable, buttons)
        command()

    def _restyle_push(self, variable, buttons):
        current = variable.get()
        for button, value in buttons:
            active = value == current
            button.configure(
                bg=ACCENT if active else SURFACE,
                fg="#ffffff" if active else INK,
                activebackground=ACCENT if active else ACCENT_SOFT,
                activeforeground="#ffffff" if active else INK,
                relief="sunken" if active else "raised",
                highlightthickness=0)

    def _build_controls(self):
        self.configure(bg=BG)
        self._apply_style()

        header = tk.Frame(self, bg=BG)
        header.pack(side=tk.TOP, fill=tk.X, padx=16, pady=(14, 8))
        titles = tk.Frame(header, bg=BG)
        titles.pack(side=tk.LEFT)
        tk.Label(titles, text="Garmin Plot Designer", bg=BG, fg=INK,
                 font=("Segoe UI", 16, "bold")).pack(anchor="w")
        tk.Label(titles, text="Running activity report plots",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        self.status = tk.StringVar(value="Loading…")
        tk.Label(header, textvariable=self.status, bg=ACCENT_SOFT, fg=ACCENT_DARK,
                 font=("Segoe UI", 9, "bold"), padx=12, pady=5).pack(side=tk.RIGHT)

        toolbar = ttk.Frame(self, padding=(16, 2, 16, 0))
        toolbar.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(toolbar, text="Open Garmin CSV…",
                   command=self._open_csv).pack(side=tk.LEFT)
        ttk.Button(toolbar, text="Generate plots", style="Accent.TButton",
                   command=self.generate).pack(side=tk.LEFT, padx=8)
        ttk.Button(toolbar, text="Open output folder",
                   command=self.open_output_folder).pack(side=tk.LEFT)

        out = ttk.Frame(self, padding=(16, 8, 16, 0))
        out.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(out, text="Output folder", foreground=MUTED).pack(side=tk.LEFT)
        self.output_path = tk.StringVar(value=DEFAULT_OUTPUT_DIR)
        ttk.Entry(out, textvariable=self.output_path).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 6))
        ttk.Button(out, text="Browse…", command=self.browse_output).pack(side=tk.LEFT)
        ttk.Label(out, text="Format", foreground=MUTED).pack(
            side=tk.LEFT, padx=(14, 4))
        self.file_format = tk.StringVar(value="jpg")
        ttk.Combobox(out, textvariable=self.file_format, width=5,
                     values=["jpg", "png", "svg"],
                     state="readonly").pack(side=tk.LEFT)

        modes = ttk.LabelFrame(self, text="Plot type", padding=8)
        modes.pack(side=tk.TOP, fill=tk.X, padx=16, pady=(10, 4))
        self.mode = tk.StringVar(value="yearly")
        self._mode_buttons = self._pushed_buttons(
            modes, self.mode,
            (("Yearly attributes", "yearly"),
             ("Distance results", "distance"),
             ("Activity", "activity"),
             ("Heatmap", "heatmap"),
             ("Correlations", "correlation")),
            self._on_mode, bold=True)

        self.param_frame = ttk.LabelFrame(self, text="Parameters", padding=8)
        self.param_frame.pack(side=tk.TOP, fill=tk.X, padx=16, pady=(0, 6))
        self._build_params()

        preview_frame = ttk.LabelFrame(self, text="Preview", padding=6)
        preview_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True,
                           padx=16, pady=(0, 6))
        bar = ttk.Frame(preview_frame)
        bar.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))
        self.btn_prev = ttk.Button(bar, text="‹", width=4,
                                   command=self._show_prev)
        self.btn_prev.pack(side=tk.LEFT)
        self.btn_next = ttk.Button(bar, text="›", width=4,
                                   command=self._show_next)
        self.btn_next.pack(side=tk.LEFT, padx=(4, 0))
        self.preview_title = tk.Label(bar, text="", bg=BG, fg=INK,
                                      font=("Segoe UI", 10, "bold"))
        self.preview_title.pack(side=tk.LEFT, padx=10)
        self.preview_counter = tk.Label(bar, text="", bg=BG, fg=MUTED,
                                        font=("Segoe UI", 9))
        self.preview_counter.pack(side=tk.RIGHT)
        self.preview_holder = tk.Frame(preview_frame, bg=SURFACE,
                                       highlightthickness=1,
                                       highlightbackground=BORDER,
                                       highlightcolor=ACCENT)
        self.preview_holder.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        # The fitted figure must not push the window bigger on every redraw.
        self.preview_holder.pack_propagate(False)

        status_bar = tk.Frame(self, bg="#eef1f6", height=24)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Label(status_bar, text="Garmin Plot Designer · matplotlib / Tkinter",
                 bg="#eef1f6", fg=MUTED,
                 font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=10, pady=2)

    # ------------------------------------------------------------- preview
    def _show_prev(self):
        if len(self.preview_specs) > 1:
            self.preview_index = (self.preview_index - 1) % len(self.preview_specs)
            self._show_current()

    def _show_next(self):
        if len(self.preview_specs) > 1:
            self.preview_index = (self.preview_index + 1) % len(self.preview_specs)
            self._show_current()

    def _show_current(self):
        if not self.preview_specs:
            for child in self.preview_holder.winfo_children():
                child.destroy()
            self.preview_canvas = None
            self._shown_fig = None
            return
        self.preview_index %= len(self.preview_specs)
        base, title, fig = self.preview_specs[self.preview_index]
        self.preview_title.configure(text=title)
        self.preview_counter.configure(
            text=f"{self.preview_index + 1} / {len(self.preview_specs)}")
        state = "normal" if len(self.preview_specs) > 1 else "disabled"
        self.btn_prev.configure(state=state)
        self.btn_next.configure(state=state)
        if self.preview_canvas is not None and self._shown_fig is fig:
            self.preview_canvas.draw_idle()
            return
        for child in self.preview_holder.winfo_children():
            child.destroy()
        self._orig_sizes.setdefault(fig, fig.get_size_inches())
        canvas = FigureCanvasTkAgg(fig, master=self.preview_holder)
        # fill/expand + TkAgg's <Configure> handler stretch the figure to the
        # available space, so the plot always fills the preview area.
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        canvas.draw()
        canvas.mpl_connect("pick_event", self._on_pick)
        self.preview_canvas = canvas
        self.preview_fig = fig
        self._shown_fig = fig

    # ------------------------------------------------------------- drill-down
    def _on_pick(self, event):
        fig = self.preview_fig
        drill = getattr(fig, "_drill", None) if fig is not None else None
        if not drill or event.artist not in drill["bars"]:
            return
        year, month, day = drill["periods"][drill["bars"].index(event.artist)]
        mask = (self.runs["start"].dt.year == year) \
            & (self.runs["start"].dt.month == month)
        label = f"{calendar.month_name[month]} {year}"
        if day is not None:
            mask &= self.runs["start"].dt.day == day
            label = f"{label}-{day:02d}"
        runs = self.runs[mask].sort_values("start", ascending=False)
        self._show_drilldown(label, runs)

    def _show_drilldown(self, title, runs):
        win = tk.Toplevel(self)
        win.title(f"Activities — {title}")
        win.geometry("860x440")
        win.transient(self)
        columns = ("date", "name", "km", "time", "pace", "kcal", "bpm")
        headings = ("Date", "Activity", "km", "Time", "Pace min/km",
                    "kcal", "bpm")
        widths = (130, 220, 70, 90, 100, 80, 70)
        tree = ttk.Treeview(win, columns=columns, show="headings")
        for col, heading, width in zip(columns, headings, widths):
            tree.heading(col, text=heading)
            tree.column(col, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(win, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 0), pady=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=10, padx=(0, 10))
        if runs.empty:
            tree.insert("", "end", values=("No activities", "", "", "", "",
                                          "", ""))
        for _, row in runs.iterrows():
            pace = (row["duration_min"] / row["distance"]
                    if row["distance"] > 0 else np.nan)
            tree.insert("", "end", values=(
                row["start"].strftime("%Y-%m-%d %H:%M"),
                str(row.get("activity", ""))[:32],
                f"{row['distance']:.2f}",
                fmt_hhmmss(row["duration_min"]),
                fmt_pace(pace) if pd.notna(pace) and pace > 0 else "-",
                f"{row['calories']:.0f}" if pd.notna(row["calories"]) else "-",
                f"{row['heart_rate']:.0f}"
                if pd.notna(row["heart_rate"]) else "-",
            ))
        tk.Label(win, text=f"{len(runs)} activit"
                 f"{'y' if len(runs) == 1 else 'ies'}",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(
            side=tk.BOTTOM, pady=6)

    def _key_nav(self, step):
        focused = self.focus_get()
        if focused is not None and focused.winfo_class() in (
                "TEntry", "TSpinbox", "TCombobox", "Entry", "Spinbox"):
            return
        if step < 0:
            self._show_prev()
        else:
            self._show_next()

    def _build_params(self):
        for child in self.param_frame.winfo_children():
            child.destroy()
        mode = self.mode.get()
        if mode == "yearly":
            self._build_yearly_params()
        elif mode == "distance":
            self._build_distance_params()
        elif mode == "heatmap":
            self._build_heatmap_params()
        elif mode == "correlation":
            self._build_correlation_params()
        else:
            self._build_activity_params()
        self.refresh_preview()

    def _year_combos(self, parent):
        ttk.Label(parent, text="Years").pack(side=tk.LEFT)
        if not hasattr(self, "start_year"):
            self.start_year = tk.StringVar()
        if not hasattr(self, "end_year"):
            self.end_year = tk.StringVar()
        values = self._year_values()
        start_box = ttk.Combobox(parent, textvariable=self.start_year, width=6,
                                 values=values, state="readonly")
        end_box = ttk.Combobox(parent, textvariable=self.end_year, width=6,
                               values=values, state="readonly")
        self._year_boxes = (start_box, end_box)
        start_box.pack(side=tk.LEFT, padx=(4, 2))
        ttk.Label(parent, text="to").pack(side=tk.LEFT)
        end_box.pack(side=tk.LEFT, padx=(2, 10))
        start_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh_preview())
        end_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh_preview())

    def _year_values(self):
        if self.runs.empty:
            return [str(datetime.now().year)]
        years = sorted(self.runs["start"].dt.year.unique())
        return [str(y) for y in range(years[0], years[-1] + 1)]

    def _build_yearly_params(self):
        row = ttk.Frame(self.param_frame)
        row.pack(fill=tk.X)
        self._year_combos(row)
        checks = ttk.Frame(row)
        checks.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.yearly_checks = {}
        for index, key in enumerate(YEARLY_METRICS):
            var = tk.BooleanVar(value=key in {"distance", "calories", "duration", "speed"})
            self.yearly_checks[key] = var
            cell = ttk.Frame(checks)
            cell.grid(row=index // 4, column=index % 4, sticky="w", padx=5, pady=2)
            color = YEARLY_METRICS[key][4]
            tk.Label(cell, text="■", fg=color, font=("Segoe UI", 9)).pack(side=tk.LEFT)
            ttk.Checkbutton(cell, text=YEARLY_METRICS[key][0], variable=var,
                            command=self.refresh_preview).pack(side=tk.LEFT)
        ttk.Label(row, text="One metric = histogram; multiple = line-chart panels",
                  foreground=TEXT_SECONDARY).pack(side=tk.LEFT, padx=10)

    def _build_distance_params(self):
        top = ttk.Frame(self.param_frame)
        top.pack(fill=tk.X)
        self._year_combos(top)
        ttk.Label(top, text="Scope", foreground=MUTED).pack(side=tk.LEFT, padx=(8, 2))
        self.best_scope = tk.StringVar(value="all")
        self._scope_buttons = self._pushed_buttons(
            top, self.best_scope,
            (("All-time", "all"), ("Per year", "year")),
            self.refresh_preview)
        ttk.Label(top, text="Top N all / year").pack(side=tk.LEFT, padx=(8, 2))
        self.top_n_all = tk.StringVar(value="10")
        self.top_n_year = tk.StringVar(value="3")
        for var in (self.top_n_all, self.top_n_year):
            spin = ttk.Spinbox(top, from_=1, to=MAX_TOP_N, width=4, textvariable=var)
            spin.pack(side=tk.LEFT, padx=(2, 8))
            spin.bind("<Return>", lambda _e: self.refresh_preview())
            spin.bind("<FocusOut>", lambda _e: self.refresh_preview())
            self._watch_spin(var)

        checks = ttk.Frame(self.param_frame)
        checks.pack(fill=tk.X, pady=(6, 0))
        self.best_checks = {}
        for index, key in enumerate(BEST):
            var = tk.BooleanVar(value=key in {"best_10k", "best_21k", "best_42k"})
            self.best_checks[key] = var
            cell = ttk.Frame(checks)
            cell.grid(row=0, column=index, sticky="w", padx=8)
            color = BEST[key][2]
            tk.Label(cell, text="■", fg=color, font=("Segoe UI", 10)).pack(side=tk.LEFT)
            ttk.Checkbutton(cell, text=BEST[key][0], variable=var,
                            command=self.refresh_preview).pack(side=tk.LEFT)
        ttk.Label(self.param_frame,
                  text="One distance = one plot · multiple = stacked histograms",
                  foreground=MUTED).pack(anchor="w", pady=(4, 0))

    def _build_activity_params(self):
        row = ttk.Frame(self.param_frame)
        row.pack(fill=tk.X)
        self.activity_granularity = tk.StringVar(value="year")
        self._granularity_buttons = self._pushed_buttons(
            row, self.activity_granularity,
            (("Yearly months", "year"), ("Monthly days", "month")),
            self._on_activity_granularity)

        ttk.Label(row, text="Year").pack(side=tk.LEFT)
        self.activity_year = tk.StringVar()
        year_box = ttk.Combobox(row, textvariable=self.activity_year, width=6,
                                values=self._year_values(), state="readonly")
        year_box.pack(side=tk.LEFT, padx=(4, 8))
        year_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh_preview())
        self._activity_year_box = year_box
        year_values = self._year_values()
        if year_values:
            self.activity_year.set(year_values[-1])

        ttk.Label(row, text="Month").pack(side=tk.LEFT)
        self.activity_month = tk.StringVar(value=MONTH_NAMES[datetime.now().month - 1])
        self.activity_month_box = ttk.Combobox(
            row, textvariable=self.activity_month, width=6, values=MONTH_NAMES,
            state="readonly")
        self.activity_month_box.pack(side=tk.LEFT, padx=(4, 10))
        self.activity_month_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh_preview())

        ttk.Label(row, text="Period").pack(side=tk.LEFT)
        ttk.Button(row, text="‹", width=3,
                   command=lambda: self._activity_step(-1)).pack(side=tk.LEFT)
        ttk.Button(row, text="›", width=3,
                   command=lambda: self._activity_step(1)).pack(side=tk.LEFT, padx=(2, 12))

        ttk.Label(row, text="Longest N").pack(side=tk.LEFT)
        self.longest_n = tk.StringVar(value="5")
        spin = ttk.Spinbox(row, from_=1, to=50, width=4, textvariable=self.longest_n)
        spin.pack(side=tk.LEFT, padx=(4, 4))
        spin.bind("<Return>", lambda _e: self.refresh_preview())
        spin.bind("<FocusOut>", lambda _e: self.refresh_preview())
        self._watch_spin(self.longest_n)
        self.include_longest = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Include longest-runs histogram", variable=self.include_longest,
                        command=self.refresh_preview).pack(side=tk.LEFT, padx=(6, 14))

        checks = ttk.Frame(self.param_frame)
        checks.pack(fill=tk.X, pady=(6, 0))
        self.activity_checks = {}
        for index, key in enumerate(ACTIVITY_METRICS):
            var = tk.BooleanVar(value=key in DEFAULT_ACTIVITY_METRICS)
            self.activity_checks[key] = var
            cell = ttk.Frame(checks)
            cell.grid(row=index // 4, column=index % 4, sticky="w", padx=5, pady=2)
            color = ACTIVITY_METRICS[key][3]
            tk.Label(cell, text="■", fg=color, font=("Segoe UI", 9)).pack(side=tk.LEFT)
            ttk.Checkbutton(cell, text=ACTIVITY_METRICS[key][0], variable=var,
                            command=self.refresh_preview).pack(side=tk.LEFT)
        ttk.Label(self.param_frame,
                  text="One metric = histogram; multiple = line charts",
                  foreground=MUTED).pack(anchor="w", pady=(4, 0))
        self._on_activity_granularity()

    def _build_heatmap_params(self):
        row = ttk.Frame(self.param_frame)
        row.pack(fill=tk.X)
        self._year_combos(row)
        self.heatmap_granularity = tk.StringVar(value="day")
        self._pushed_buttons(
            row, self.heatmap_granularity,
            (("Daily", "day"), ("Monthly", "month")),
            self.refresh_preview)
        ttk.Label(row, text="Metric", foreground=MUTED).pack(
            side=tk.LEFT, padx=(10, 4))
        self.heatmap_metric = tk.StringVar(value="distance")
        self._pushed_buttons(
            row, self.heatmap_metric,
            tuple((HEATMAP_METRICS[key][0], key) for key in HEATMAP_METRICS),
            self.refresh_preview)
        ttk.Label(self.param_frame,
                  text="Daily view shows the latest ('to') year only",
                  foreground=MUTED).pack(anchor="w", pady=(4, 0))

    def _build_correlation_params(self):
        row = ttk.Frame(self.param_frame)
        row.pack(fill=tk.X)
        self._year_combos(row)
        checks = ttk.Frame(self.param_frame)
        checks.pack(fill=tk.X, pady=(6, 0))
        self.corr_checks = {}
        for index, key in enumerate(CORR_PAIRS):
            var = tk.BooleanVar(value=key in {"pace_hr", "pace_cadence"})
            self.corr_checks[key] = var
            cell = ttk.Frame(checks)
            cell.grid(row=0, column=index, sticky="w", padx=8)
            ttk.Checkbutton(cell, text=CORR_PAIRS[key][0], variable=var,
                            command=self.refresh_preview).pack(side=tk.LEFT)
        ttk.Label(self.param_frame,
                  text="One point per activity, coloured by date",
                  foreground=MUTED).pack(anchor="w", pady=(4, 0))

    # ------------------------------------------------------------------ data
    def _open_csv(self):
        path = filedialog.askopenfilename(
            title="Select Garmin running activities CSV",
            initialdir=os.path.dirname(DEFAULT_CSV),
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if path:
            self._load(lambda: load_csv(path), path)

    def _load(self, loader, source):
        self.status.set("Loading Garmin activities…")
        self.update_idletasks()
        try:
            runs = loader()
            if runs.empty:
                raise ValueError("No running activities found.")
        except Exception as exc:
            messagebox.showerror("Could not load Garmin data", f"{source}\n\n{exc}")
            self.status.set("Load failed.")
            return
        self.runs = runs
        self.factory = FigureFactory(runs)
        years = sorted(runs["start"].dt.year.unique())
        values = self._year_values()
        if hasattr(self, "start_year"):
            self.start_year.set(values[0])
            self.end_year.set(values[-1])
        if getattr(self, "_year_boxes", None):
            for box in self._year_boxes:
                if box.winfo_exists():
                    box.configure(values=values)
        if hasattr(self, "activity_year"):
            self.activity_year.set(values[-1])
            if getattr(self, "_activity_year_box", None) \
                    and self._activity_year_box.winfo_exists():
                self._activity_year_box.configure(values=values)
        self.status.set(f"{len(runs):,} activities · {years[0]}–{years[-1]}")
        self.refresh_preview()

    def _selected_years(self):
        try:
            start = int(self.start_year.get())
            end = int(self.end_year.get())
        except (ValueError, tk.TclError, AttributeError):
            years = sorted(self.runs["start"].dt.year.unique()) if not self.runs.empty else [datetime.now().year]
            start, end = years[0], years[-1]
        if start > end:
            start, end = end, start
        return start, end

    def _selected_month_number(self):
        name = self.activity_month.get()
        return MONTH_NAMES.index(name) + 1 if name in MONTH_NAMES else datetime.now().month

    def _selected_activity_year(self):
        try:
            return int(self.activity_year.get())
        except (ValueError, tk.TclError):
            return int(self.end_year.get()) if hasattr(self, "end_year") else datetime.now().year

    def _on_mode(self):
        self._build_params()

    def _watch_spin(self, var):
        """Refresh the preview when a spinbox value changes (arrow clicks included)."""
        job = {"id": None}

        def _on_change(*_args):
            if job["id"] is not None:
                self.after_cancel(job["id"])
            job["id"] = self.after(400, self.refresh_preview)

        var.trace_add("write", _on_change)

    def _on_activity_granularity(self):
        monthly = self.activity_granularity.get() == "month"
        self.activity_month_box.configure(state="readonly" if monthly else "disabled")
        self.refresh_preview()

    def _activity_step(self, delta):
        """Step the activity period: years in yearly mode, months in daily mode."""
        try:
            years = [int(y) for y in self._year_values()]
        except (ValueError, tk.TclError):
            years = []
        if not years:
            return
        if self.activity_granularity.get() == "month":
            year = self._selected_activity_year()
            month = self._selected_month_number()
            lo, hi = years[0] * 12, years[-1] * 12 + 11
            index = max(lo, min(hi, year * 12 + month - 1 + delta))
            new_year, month_index = divmod(index, 12)
            self.activity_year.set(str(new_year))
            self.activity_month.set(MONTH_NAMES[month_index])
        else:
            year = self._selected_activity_year()
            self.activity_year.set(str(max(years[0], min(years[-1], year + delta))))
        self.refresh_preview()

    def browse_output(self):
        path = filedialog.askdirectory(initialdir=self.output_path.get() or PROJECT_DIR)
        if path:
            self.output_path.set(path)

    def open_output_folder(self):
        path = self.output_path.get().strip() or DEFAULT_OUTPUT_DIR
        os.makedirs(path, exist_ok=True)
        os.startfile(path)

    # ------------------------------------------------------------------ specs
    def build_outputs(self):
        if self.factory is None or self.runs.empty:
            return []
        specs = []
        mode = self.mode.get()
        if mode == "yearly":
            keys = [k for k, v in self.yearly_checks.items() if v.get()]
            if not keys:
                return []
            start, end = self._selected_years()
            if len(keys) == 1:
                specs.append(self.factory.yearly_single(keys[0], start, end))
            else:
                specs.append(self.factory.yearly_multi(keys, start, end))
        elif mode == "distance":
            keys = [k for k, v in self.best_checks.items() if v.get()]
            if not keys:
                return []
            start, end = self._selected_years()
            n_all = self._int(self.top_n_all, 10)
            n_year = self._int(self.top_n_year, 3)
            specs = [self.factory.best_single(keys[0], self.best_scope.get(),
                                              start, end,
                                              n_all if self.best_scope.get() == "all" else n_year)
                     if len(keys) == 1 else
                     self.factory.best_multi(keys, self.best_scope.get(),
                                             start, end, n_all, n_year)]
            specs = [spec for spec in specs if spec]
        elif mode == "heatmap":
            start, end = self._selected_years()
            specs.append(self.factory.activity_heatmap(
                self.heatmap_metric.get(), self.heatmap_granularity.get(),
                start, end))
        elif mode == "correlation":
            keys = [k for k, v in self.corr_checks.items() if v.get()]
            if keys:
                start, end = self._selected_years()
                spec = self.factory.correlation_plots(keys, start, end)
                if spec:
                    specs.append(spec)
        else:
            keys = [k for k, v in self.activity_checks.items() if v.get()]
            year = self._selected_activity_year()
            month = None if self.activity_granularity.get() == "year" else self._selected_month_number()
            if keys:
                if len(keys) == 1:
                    specs.append(self.factory.activity_single(keys[0], year, month))
                else:
                    specs.append(self.factory.activity_multi(keys, year, month))
            if self.include_longest.get():
                n = self._int(self.longest_n, 5)
                specs.append(self.factory.longest_period(year, month, n))
        return [spec for spec in specs if spec]

    def _int(self, variable, default, maximum=MAX_TOP_N):
        try:
            value = int(variable.get())
        except (ValueError, tk.TclError):
            value = default
        return max(1, min(maximum, value))

    def refresh_preview(self):
        if not hasattr(self, "preview_holder"):
            return
        for fig in self.preview_figs:
            try:
                plt.close(fig)
            except Exception:
                pass
        specs = self.build_outputs()
        if not specs:
            fig = Figure(figsize=(10, 3), facecolor=SURFACE)
            ax = fig.add_subplot(111)
            ax.axis("off")
            ax.text(0.5, 0.5, "Select at least one parameter to preview.",
                    ha="center", va="center", fontsize=13, color=TEXT_SECONDARY)
            specs = [("preview_empty", "Preview", fig)]
        self.preview_specs = specs
        self.preview_figs = [spec[2] for spec in specs]
        self.preview_index = 0
        self._show_current()

    # ------------------------------------------------------------------ actions
    def generate(self):
        if self.factory is None or self.runs.empty:
            messagebox.showwarning("No data", "Load a Garmin CSV first.")
            return
        specs = [spec for spec in self.preview_specs
                 if spec[0] != "preview_empty"]
        if not specs:
            specs = self.build_outputs()
        if not specs:
            messagebox.showwarning("Nothing selected", "Select at least one parameter first.")
            return
        output_dir = self.output_path.get().strip() or DEFAULT_OUTPUT_DIR
        os.makedirs(output_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_T_%H_%M_%S_%f")[:-3]
        file_format = self.file_format.get()
        if file_format not in ("jpg", "png", "svg"):
            file_format = "jpg"
        saved = 0
        saved_names = []
        errors = []
        used = set()
        for base, _title, fig in specs:
            path = os.path.join(output_dir, f"{base}_{stamp}.{file_format}")
            index = 2
            while path in used or os.path.exists(path):
                path = os.path.join(output_dir, f"{base}_{stamp}_{index}.{file_format}")
                index += 1
            used.add(path)
            orig_size = self._orig_sizes.get(fig)
            if orig_size is not None:
                fig.set_size_inches(orig_size)
            try:
                fig.savefig(path, bbox_inches="tight", dpi=200, facecolor=SURFACE)
                saved += 1
                saved_names.append(os.path.basename(path))
            except Exception as exc:
                errors.append(f"{base}: {exc}")
        # Figures were temporarily restored to their export size for saving;
        # drop the cached canvas so the preview re-stretches to the GUI.
        self._shown_fig = None
        self._show_current()
        self.status.set(f"Saved {saved} plot(s) to {output_dir}")
        if saved_names:
            message = (f"{saved} plot(s) saved to:\n{output_dir}\n\n"
                       + "\n".join(saved_names))
            if errors:
                message += "\n\nErrors:\n" + "\n".join(errors)
            messagebox.showinfo("Plots saved", message)


if __name__ == "__main__":
    GarminPlotDesignerGui().mainloop()
