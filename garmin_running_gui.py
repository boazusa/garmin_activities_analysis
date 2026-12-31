"""
Garmin Running Analysis GUI
---------------------------
Loads the CSV exported by garmin_running_analysis.py.

Run:
    python garmin_running_gui.py

Expected default CSV:
    garmin_reports/garmin_all_running_activities.csv

The GUI also lets you open another Garmin CSV manually.
"""

import calendar
import glob
import os
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.ticker
import matplotlib.dates
import numpy as np
import pandas as pd

try:
    from bidi.algorithm import get_display as _bidi_get_display
except ImportError:
    _bidi_get_display = None

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure


PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV = os.path.join(
    PROJECT_DIR, "garmin_reports", "garmin_all_running_activities.csv"
)

SURFACE = "#ffffff"
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#e6e6e6"


def _fmt_hours(hours):
    if pd.isna(hours):
        return "-"
    total_minutes = int(round(float(hours) * 60))
    return f"{total_minutes // 60}:{total_minutes % 60:02d} h"


def _fmt_pace(pace):
    if pd.isna(pace) or pace <= 0:
        return "-"
    total_seconds = int(round(float(pace) * 60))
    return f"{total_seconds // 60}:{total_seconds % 60:02d} /km"


def _fmt_speed(value):
    return "-" if pd.isna(value) else f"{value:.2f} km/h"


def _rtl_display(value):
    """Return Hebrew text in visual order for Matplotlib's left-to-right renderer."""
    value = str(value or "")
    if not any("\u0590" <= char <= "\u05ff" for char in value):
        return value
    if _bidi_get_display is not None:
        return _bidi_get_display(value)
    # Fallback for simple Hebrew activity names when python-bidi is not installed.
    # Reverse the RTL string, then restore the order of numbers/Latin words.
    visual = value[::-1]
    return re.sub(r"[A-Za-z0-9][A-Za-z0-9:./_-]*",
                  lambda match: match.group(0)[::-1], visual)


def _fmt_hr(value):
    return "-" if pd.isna(value) else f"{value:.0f} bpm"


def _fmt_elevation(value):
    return "-" if pd.isna(value) else f"{value:,.0f} m"


def _fmt_cadence(value):
    return "-" if pd.isna(value) else f"{value:.1f} spm"


METRICS = {
    "distance": ("Distance", "km", "#257de0", "sum",
                 lambda v: "-" if pd.isna(v) else f"{v:,.2f} km"),
    "duration": ("Duration", "h", "#f47230", "sum", _fmt_hours),
    "calories": ("Calories", "kcal", "#00b894", "sum",
                 lambda v: "-" if pd.isna(v) else f"{v:,.0f} kcal"),
    "runs": ("Runs", "count", "#f2a600", "sum",
             lambda v: "-" if pd.isna(v) else f"{v:,.0f}"),
    "speed": ("Avg speed", "km/h", "#ee7fac", "rate", _fmt_speed),
    "pace": ("Avg pace", "min/km", "#008a17", "rate", _fmt_pace),
    "heart_rate": ("Avg heart rate", "bpm", "#6a4ce2", "rate", _fmt_hr),
    "elevation_gain": ("Elevation gain", "m", "#a65cc7", "sum", _fmt_elevation),
    "cadence": ("Avg cadence", "spm", "#d97706", "rate", _fmt_cadence),
}
DEFAULT_CHECKED = {"distance", "duration", "calories"}
MONTH_NAMES = [calendar.month_abbr[m] for m in range(1, 13)]

# Best-results are based on completed activities close to the target distance.
# A summary-only Garmin CSV cannot reveal faster sub-segments inside a longer run.
BEST = {
    "best_5k": ("5K", 5.0, "#257de0", 0.20),
    "best_10k": ("10K", 10.0, "#f47230", 0.30),
    "best_21k": ("Half marathon", 21.0975, "#00a878", 0.50),
    "best_42k": ("Marathon", 42.195, "#805ad5", 1.00),
}
DEFAULT_TOP_N = 5
MAX_TOP_N = 50


def _fmt_clock(minutes):
    if pd.isna(minutes) or minutes <= 0:
        return "-"
    seconds = int(round(float(minutes) * 60))
    hours, remainder = divmod(seconds, 3600)
    mins, secs = divmod(remainder, 60)
    return f"{hours}:{mins:02d}:{secs:02d}" if hours else f"{mins:02d}:{secs:02d}"


def top_results(selected, key, count):
    """Return fastest completed activities within the target-distance tolerance."""
    label, target_km, _color, tolerance_km = BEST[key]
    candidates = selected.copy()
    candidates = candidates[
        candidates["distance"].between(target_km - tolerance_km,
                                        target_km + tolerance_km)
        & (candidates["duration_min"] > 0)
    ].copy()
    if candidates.empty:
        return pd.DataFrame(columns=["rank", "start", "time", "pace", "distance", "activity"])
    candidates["pace"] = candidates["duration_min"] / candidates["distance"]
    candidates = candidates.nsmallest(count, "duration_min")
    name_col = "activity" if "activity" in candidates.columns else None
    activities = candidates[name_col].fillna("").astype(str) if name_col else pd.Series("", index=candidates.index)
    return pd.DataFrame({
        "rank": np.arange(1, len(candidates) + 1),
        "start": candidates["start"].values,
        "time": candidates["duration_min"].values,
        "pace": candidates["pace"].values,
        "distance": candidates["distance"].values,
        "activity": activities.values,
    })


def parse_duration_minutes(series):
    """
    Garmin CSV currently stores duration_minutes as HH:MM:SS text.
    Also accepts numeric minute values for compatibility with older exports.
    """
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
    """Normalize Garmin CSV columns into the internal columns used by the GUI."""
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

    # Garmin's exported distance is in km. Older Runtastic files used km as well.
    out["duration_min"] = parse_duration_minutes(df[duration_col]).fillna(0.0)

    def numeric_column(candidates):
        col = _first_existing_column(df, candidates)
        if col is None:
            return pd.Series(np.nan, index=df.index, dtype=float)
        return pd.to_numeric(df[col], errors="coerce")

    out["calories"] = numeric_column(["calories"])
    out["heart_rate"] = numeric_column(["average_hr", "ave_heart_rate", "averageHR"])
    out["heart_rate"] = out["heart_rate"].where(out["heart_rate"] > 0)
    out["elevation_gain"] = numeric_column(
        ["elevation_gain", "elevationGain", "total_elevation_gain"]
    )
    out["cadence"] = numeric_column(
        ["average_cadence", "averageRunningCadenceInStepsPerMinute", "avg_cadence"]
    )
    out["cadence"] = out["cadence"].where(out["cadence"] > 0)
    activity_col = _first_existing_column(df, ["activity_name", "name", "activityName"])
    out["activity"] = df[activity_col].fillna("").astype(str) if activity_col else ""

    # Ignore non-running rows if a mixed CSV is supplied.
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
    """Load a Garmin CSV file."""
    df = pd.read_csv(path)
    return normalize_garmin(df)


def find_latest_csv():
    candidates = []
    patterns = [
        os.path.join(PROJECT_DIR, "garmin_reports", "garmin_all_running_activities.csv"),
        os.path.join(PROJECT_DIR, "**", "garmin_all_running_activities.csv"),
    ]
    for pattern in patterns:
        candidates.extend(glob.glob(pattern, recursive=True))
    candidates = list(dict.fromkeys(p for p in candidates if os.path.isfile(p)))
    return max(candidates, key=os.path.getmtime) if candidates else None


def aggregate(runs, period, year=None, month=None):
    """Aggregate runs by year, month, or day."""
    if period == "all":
        selected = runs
        key = selected["start"].dt.year
        years = sorted(runs["start"].dt.year.unique())
        buckets = list(range(years[0], years[-1] + 1)) if years else []
        labels, x_title = [str(v) for v in buckets], "Year"
    elif period == "year":
        selected = runs[runs["start"].dt.year == year]
        key = selected["start"].dt.month
        buckets, labels, x_title = list(range(1, 13)), MONTH_NAMES, f"Month of {year}"
    else:
        selected = runs[
            (runs["start"].dt.year == year) & (runs["start"].dt.month == month)
        ]
        key = selected["start"].dt.day
        day_count = calendar.monthrange(year, month)[1]
        buckets = list(range(1, day_count + 1))
        labels = [str(day) for day in buckets]
        x_title = f"Day of {calendar.month_name[month]} {year}"

    grouped = selected.groupby(key)
    table = pd.DataFrame({
        "distance": grouped["distance"].sum(),
        "duration": grouped["duration_min"].sum() / 60.0,
        "calories": grouped["calories"].sum(min_count=1),
        "runs": grouped.size(),
        "heart_rate": grouped["heart_rate"].mean(),
        "elevation_gain": grouped["elevation_gain"].sum(min_count=1),
        "cadence": grouped["cadence"].mean(),
    }).reindex(buckets)

    for col in ("distance", "duration", "calories", "runs", "elevation_gain"):
        table[col] = table[col].fillna(0)

    has_data = table["distance"] > 0
    table["speed"] = (table["distance"] / table["duration"]).where(has_data)
    table["pace"] = (table["duration"] * 60 / table["distance"]).where(has_data)
    return table, labels, x_title, selected


def summarize(selected):
    distance = selected["distance"].sum()
    duration_hours = selected["duration_min"].sum() / 60.0
    return {
        "distance": distance,
        "duration": duration_hours,
        "calories": selected["calories"].sum(),
        "runs": len(selected),
        "speed": distance / duration_hours if duration_hours else np.nan,
        "pace": duration_hours * 60 / distance if distance else np.nan,
        "heart_rate": selected["heart_rate"].mean(),
        "elevation_gain": selected["elevation_gain"].sum(),
        "cadence": selected["cadence"].mean(),
    }


class GarminRunningGui(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Garmin Running Analysis")
        self.geometry("1360x850")
        self.minsize(1000, 650)

        self.runs = pd.DataFrame()
        self.table = None
        self.labels = []
        self._hover = None
        self.best_results = {}
        self.best_labels = []

        self._build_controls()
        self._build_summary()
        self._build_plot()

        latest = find_latest_csv()
        if latest:
            self._load(lambda: load_csv(latest), latest)
        else:
            self.status.set(
                "No Garmin CSV found. Use 'Open Garmin CSV…' to select "
                "garmin_all_running_activities.csv."
            )

    def _build_controls(self):
        bar = ttk.Frame(self, padding=(10, 8))
        bar.pack(side=tk.TOP, fill=tk.X)

        source_row = ttk.Frame(bar)
        source_row.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(
            source_row, text="Open Garmin CSV…", command=self._open_csv
        ).pack(side=tk.LEFT)
        self.status = tk.StringVar(value="Loading…")
        ttk.Label(
            source_row, textvariable=self.status, foreground=TEXT_SECONDARY
        ).pack(side=tk.LEFT, padx=10)
        self.view = tk.StringVar(value="totals")
        ttk.Label(source_row, text="View:", font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT)
        for label, value in (("Best results", "best"), ("Totals & averages", "totals")):
            ttk.Radiobutton(source_row, text=label, value=value, variable=self.view,
                            command=self._on_view).pack(side=tk.RIGHT, padx=(6, 0))

        row = ttk.Frame(bar)
        row.pack(side=tk.TOP, fill=tk.X, pady=(8, 0))

        period_frame = ttk.LabelFrame(row, text="Period", padding=6)
        period_frame.pack(side=tk.LEFT, fill=tk.Y)
        self.period = tk.StringVar(value="year")
        for label, value in (("All years", "all"), ("Year", "year"), ("Month", "month")):
            ttk.Radiobutton(
                period_frame, text=label, value=value, variable=self.period,
                command=self._on_period
            ).pack(side=tk.LEFT)

        ttk.Label(period_frame, text="  Year").pack(side=tk.LEFT)
        self.year = tk.StringVar()
        self.year_box = ttk.Combobox(
            period_frame, textvariable=self.year, width=6, state="readonly"
        )
        self.year_box.pack(side=tk.LEFT, padx=(4, 0))
        self.year_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        ttk.Label(period_frame, text="  Month").pack(side=tk.LEFT)
        self.month = tk.StringVar(value=MONTH_NAMES[0])
        self.month_box = ttk.Combobox(
            period_frame, textvariable=self.month, values=MONTH_NAMES,
            width=5, state="readonly"
        )
        self.month_box.pack(side=tk.LEFT, padx=(4, 0))
        self.month_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        ttk.Button(
            period_frame, text="◀", width=3, command=lambda: self._step(-1)
        ).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(
            period_frame, text="▶", width=3, command=lambda: self._step(1)
        ).pack(side=tk.LEFT)

        metrics_frame = self.metrics_frame = ttk.LabelFrame(row, text="Show", padding=6)
        metrics_frame.pack(side=tk.LEFT, fill=tk.Y, padx=10)
        self.checks = {}
        for key, (label, _unit, color, _kind, _formatter) in METRICS.items():
            var = tk.BooleanVar(value=key in DEFAULT_CHECKED)
            self.checks[key] = var
            cell = ttk.Frame(metrics_frame)
            cell.pack(side=tk.LEFT, padx=(0, 5))
            tk.Label(cell, text="■", fg=color, font=("Segoe UI", 11)).pack(side=tk.LEFT)
            ttk.Checkbutton(
                cell, text=label, variable=var, command=self.refresh
            ).pack(side=tk.LEFT)
        ttk.Button(
            metrics_frame, text="All", width=4, command=lambda: self._set_all(True)
        ).pack(side=tk.LEFT, padx=(5, 0))
        ttk.Button(
            metrics_frame, text="None", width=5, command=lambda: self._set_all(False)
        ).pack(side=tk.LEFT)

        layout_frame = self.layout_frame = ttk.LabelFrame(row, text="Layout", padding=6)
        layout_frame.pack(side=tk.LEFT, fill=tk.Y)
        self.layout = tk.StringVar(value="combined")
        ttk.Radiobutton(
            layout_frame, text="One plot (% of peak)", value="combined",
            variable=self.layout, command=self.refresh
        ).pack(anchor=tk.W)
        ttk.Radiobutton(
            layout_frame, text="Stacked panels (units)", value="panels",
            variable=self.layout, command=self.refresh
        ).pack(anchor=tk.W)

        ttk.Button(row, text="Table…", command=self._show_table).pack(
            side=tk.LEFT, padx=10
        )

        self.best_controls = ttk.LabelFrame(bar, text="Best completed activities near target distance", padding=6)
        self.best_checks = {}
        for key, (label, _distance, color, _tol) in BEST.items():
            var = tk.BooleanVar(value=True)
            self.best_checks[key] = var
            ttk.Checkbutton(self.best_controls, text=label, variable=var,
                            command=self.refresh).pack(side=tk.LEFT, padx=5)
        ttk.Label(self.best_controls, text="Top:").pack(side=tk.LEFT, padx=(10, 2))
        self.top_n = tk.IntVar(value=DEFAULT_TOP_N)
        ttk.Spinbox(self.best_controls, from_=1, to=MAX_TOP_N, width=4,
                    textvariable=self.top_n, command=self.refresh).pack(side=tk.LEFT)
        ttk.Label(self.best_controls, text="Layout:").pack(side=tk.LEFT, padx=(10, 2))
        ttk.Radiobutton(self.best_controls, text="Combined", value="combined",
                        variable=self.layout, command=self.refresh).pack(side=tk.LEFT)
        ttk.Radiobutton(self.best_controls, text="Panels", value="panels",
                        variable=self.layout, command=self.refresh).pack(side=tk.LEFT)
        self.best_order = tk.StringVar(value="rank")
        ttk.Radiobutton(self.best_controls, text="Fastest first", value="rank",
                        variable=self.best_order, command=self.refresh).pack(side=tk.LEFT, padx=(10, 2))
        ttk.Radiobutton(self.best_controls, text="By date", value="date",
                        variable=self.best_order, command=self.refresh).pack(side=tk.LEFT)
        self._on_period(refresh=False)
        self._on_view(refresh=False)

    def _build_summary(self):
        self.summary_frame = ttk.Frame(self, padding=(10, 0, 10, 5))
        self.summary_frame.pack(side=tk.TOP, fill=tk.X)
        self.summary_vars = {}
        for key, (label, *_rest) in METRICS.items():
            cell = ttk.Frame(self.summary_frame, padding=(0, 0, 20, 0))
            cell.pack(side=tk.LEFT)
            ttk.Label(cell, text=label, foreground=TEXT_SECONDARY).pack(anchor=tk.W)
            value = tk.StringVar(value="-")
            ttk.Label(
                cell, textvariable=value, font=("Segoe UI", 12, "bold"),
                foreground=TEXT_PRIMARY
            ).pack(anchor=tk.W)
            self.summary_vars[key] = value

    def _build_plot(self):
        frame = ttk.Frame(self)
        frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.fig = Figure(facecolor=SURFACE)
        self.canvas = FigureCanvasTkAgg(self.fig, master=frame)
        NavigationToolbar2Tk(self.canvas, frame).update()
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)

    def _open_csv(self):
        path = filedialog.askopenfilename(
            title="Select Garmin running activities CSV",
            initialdir=os.path.dirname(DEFAULT_CSV) if os.path.isdir(
                os.path.dirname(DEFAULT_CSV)
            ) else PROJECT_DIR,
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if path:
            self._load(lambda: load_csv(path), path)

    def _load(self, loader, source):
        self.status.set("Loading Garmin activities…")
        self.update_idletasks()
        try:
            runs = loader()
            if runs.empty:
                raise ValueError("The CSV contains no running activities with valid dates and distances.")
            required = {"start", "distance", "duration_min"}
            if not required.issubset(runs.columns):
                raise ValueError(f"Missing normalized columns: {sorted(required - set(runs.columns))}")
        except Exception as exc:
            messagebox.showerror("Could not load Garmin data", f"{source}\n\n{exc}")
            self.status.set("Load failed.")
            return

        self.runs = runs
        years = sorted(runs["start"].dt.year.unique())
        self.year_box["values"] = [str(y) for y in range(years[0], years[-1] + 1)]
        last = runs["start"].iloc[-1]
        self.year.set(str(last.year))
        self.month.set(MONTH_NAMES[last.month - 1])
        self.status.set(
            f"{len(runs):,} runs, {years[0]}–{years[-1]}  ·  "
            f"{os.path.basename(source)}"
        )
        self.refresh()

    def _on_view(self, refresh=True):
        if self.view.get() == "best":
            self.metrics_frame.pack_forget()
            self.layout_frame.pack_forget()
            self.best_controls.pack(side=tk.TOP, fill=tk.X, pady=(6, 0))
        else:
            self.best_controls.pack_forget()
            self.metrics_frame.pack(side=tk.LEFT, fill=tk.Y, padx=10)
            self.layout_frame.pack(side=tk.LEFT, fill=tk.Y)
        if refresh:
            self.refresh()

    def _on_period(self, refresh=True):
        period = self.period.get()
        self.year_box.configure(state="disabled" if period == "all" else "readonly")
        self.month_box.configure(state="readonly" if period == "month" else "disabled")
        if refresh:
            self.refresh()

    def _step(self, delta):
        if self.runs.empty or self.period.get() == "all" or not self.year.get():
            return
        year = int(self.year.get())
        if self.period.get() == "year":
            year += delta
        else:
            month = MONTH_NAMES.index(self.month.get()) + delta
            year += month // 12
            self.month.set(MONTH_NAMES[month % 12])
        if str(year) not in self.year_box["values"]:
            return
        self.year.set(str(year))
        self.refresh()

    def _set_all(self, value):
        for variable in self.checks.values():
            variable.set(value)
        self.refresh()

    def selected_metrics(self):
        return [key for key, variable in self.checks.items() if variable.get()]

    def refresh(self):
        self.fig.clear()
        self._hover = None
        if self.runs.empty:
            self.canvas.draw_idle()
            return

        if self.view.get() == "best":
            self._refresh_best()
            self.canvas.draw_idle()
            return

        period = self.period.get()
        year = int(self.year.get()) if self.year.get() else None
        month = MONTH_NAMES.index(self.month.get()) + 1
        self.table, self.labels, x_title, selected = aggregate(
            self.runs, period, year, month
        )

        if period == "all":
            title = "All years"
        elif period == "year":
            title = str(year)
        else:
            title = f"{calendar.month_name[month]} {year}"

        totals = summarize(selected)
        for key, variable in self.summary_vars.items():
            variable.set(
                METRICS[key][4](totals[key]) if len(selected) else "-"
            )

        metrics = self.selected_metrics()
        if not metrics:
            self._message("Select at least one metric to plot.")
        elif selected.empty:
            self._message(f"No running activities in {title}.")
        elif self.layout.get() == "combined":
            self._draw_combined(metrics, title, x_title)
        else:
            self._draw_panels(metrics, title, x_title)
        self.canvas.draw_idle()

    def _selected_period_runs(self):
        period = self.period.get()
        if period == "all":
            return self.runs.copy(), "All years"
        year = int(self.year.get()) if self.year.get() else None
        if period == "year":
            selected = self.runs[self.runs["start"].dt.year == year]
            return selected.copy(), str(year)
        month = MONTH_NAMES.index(self.month.get()) + 1
        selected = self.runs[(self.runs["start"].dt.year == year) &
                             (self.runs["start"].dt.month == month)]
        return selected.copy(), f"{calendar.month_name[month]} {year}"

    def _refresh_best(self):
        selected, title = self._selected_period_runs()
        try:
            count = max(1, min(MAX_TOP_N, int(self.top_n.get())))
        except (ValueError, tk.TclError):
            count = DEFAULT_TOP_N
            self.top_n.set(count)
        keys = [key for key, var in self.best_checks.items() if var.get()]
        self.best_results = {key: top_results(selected, key, count) for key in keys}
        self.best_labels = [BEST[key][0] for key in keys]

        if selected.empty:
            self._message(f"No running activities in {title}.")
            return
        if not keys:
            self._message("Select at least one distance to show.")
            return
        if all(frame.empty for frame in self.best_results.values()):
            self._message("No completed activities close enough to the selected distances.\n"
                          "A summary-only CSV cannot calculate sub-run personal-best segments.")
            return
        self._draw_best(keys, title)

    def _draw_best(self, keys, title):
        """Draw ranked best activities and label every point with finish time + avg speed."""
        panels = self.layout.get() == "panels"
        available = [key for key in keys if not self.best_results[key].empty]
        if panels:
            axes = list(self.fig.subplots(len(available), 1, squeeze=False)[:, 0])
        else:
            axes = [self.fig.add_subplot(111)]

        by_date = self.best_order.get() == "date"
        all_points = []
        for index, key in enumerate(available):
            label, _target, color, _tol = BEST[key]
            frame = self.best_results[key].copy()
            if by_date:
                frame = frame.sort_values("start")
                x = matplotlib.dates.date2num(pd.to_datetime(frame["start"]))
            else:
                x = np.arange(1, len(frame) + 1)

            ax = axes[index] if panels else axes[0]
            self._style_axis(ax)
            y = frame["time"].to_numpy() if panels else frame["pace"].to_numpy()
            ax.plot(x, y, color=color, linewidth=2, marker="o", markersize=7,
                    markeredgecolor=SURFACE, markeredgewidth=1.4,
                    label=f"{label} ({len(frame)} results)")

            for xi, yi, (_, record) in zip(x, y, frame.iterrows()):
                avg_speed = (float(record["distance"]) /
                             (float(record["time"]) / 60.0)
                             if float(record["time"]) > 0 else np.nan)
                all_points.append((ax, xi, yi, [
                    f"{label} — rank #{int(record['rank'])}",
                    f"Finish time: {_fmt_clock(record['time'])}",
                    f"Average speed: {_fmt_speed(avg_speed)}",
                    f"Distance: {record['distance']:.2f} km",
                    f"Date: {pd.Timestamp(record['start']):%Y-%m-%d}",
                    f"Activity: {_rtl_display(record.get('activity', ''))}",
                ], avg_speed, int(record["rank"])))

            if panels:
                ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
                    lambda value, _pos: _fmt_clock(value)))
                ax.set_ylabel(f"{label}\nfinish time", rotation=0, ha="right",
                              va="center", labelpad=12, color=TEXT_PRIMARY)
                values = np.asarray(y, dtype=float)
                low, high = float(np.nanmin(values)), float(np.nanmax(values))
                pad = max((high - low) * 0.15, high * 0.025, 0.05)
                # Faster (shorter) times appear higher on the chart.
                ax.set_ylim(high + pad, max(0, low - pad * 3.0))
            else:
                ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
                    lambda value, _pos: _fmt_pace(value).replace(" /km", "")))
                ax.set_ylabel("Pace (min/km)", color=TEXT_SECONDARY)

        ax = axes[0]
        if by_date:
            ax.xaxis_date()
            ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%Y-%m"))
            axes[-1].set_xlabel("Date", color=TEXT_SECONDARY)
        else:
            axes[-1].set_xlabel("Rank (fastest first)", color=TEXT_SECONDARY)

        if not panels:
            handles, _ = ax.get_legend_handles_labels()
            if handles:
                ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12),
                          ncol=min(4, len(handles)), frameon=False, fontsize=8,
                          labelcolor=TEXT_PRIMARY)

        ax.set_title(f"Best completed-activity results — {title}", loc="left",
                     color=TEXT_PRIMARY, fontsize=12)
        self.fig.subplots_adjust(left=0.16 if panels else 0.09, right=0.98,
                                 top=0.90, bottom=0.16 if not panels else 0.10,
                                 hspace=0.42)

        # Place compact, always-visible labels above each result (as in the Runtastic GUI).
        self._place_best_labels(all_points)
        self._best_hover_points = all_points
        # In fastest-first mode, one tooltip represents the complete rank across
        # every selected distance (including distances with no result at that rank).
        self._best_rank_details = {}
        for rank in range(1, max((len(frame) for frame in self.best_results.values()), default=0) + 1):
            self._best_rank_details[rank] = {}
            for key in keys:
                frame = self.best_results.get(key, pd.DataFrame())
                match = frame[frame["rank"] == rank] if not frame.empty else frame
                self._best_rank_details[rank][key] = (
                    match.iloc[0].to_dict() if not match.empty else None
                )
        self._best_hover_axes = axes
        # Figure-level text is drawn above every panel and is not clipped by an
        # individual Axes (which previously hid the tooltip beneath the next panel).
        self._best_hover_tip = self.fig.text(
            0.0, 0.0, "", transform=self.fig.transFigure,
            ha="left", va="top", multialignment="left", fontsize=8.5,
            color=TEXT_PRIMARY, visible=False, zorder=10000, clip_on=False,
            bbox=dict(boxstyle="round,pad=0.55", fc=SURFACE, ec=GRID, alpha=0.98)
        )
        self._hover = (axes, [], None, None)

    def _place_best_labels(self, points):
        """Add non-overlapping two-line finish-time and average-speed labels."""
        placed = {}
        px = self.fig.dpi / 72.0
        box_w, box_h, gap = 46 * px, 21 * px, 5 * px
        # Prioritize the fastest result in each distance.
        for ax, x, y, _tip, speed, rank in sorted(points, key=lambda item: item[5]):
            xpix, ypix = ax.transData.transform((x, y))
            boxes = placed.setdefault(ax, [])
            for offset, va in ((gap, "bottom"), (-gap, "top")):
                y0 = ypix + offset if offset > 0 else ypix - offset - box_h
                candidate = (xpix - box_w / 2, y0, xpix + box_w / 2, y0 + box_h)
                overlaps = any(candidate[0] < b[2] and b[0] < candidate[2]
                               and candidate[1] < b[3] and b[1] < candidate[3]
                               for b in boxes)
                if not overlaps:
                    boxes.append(candidate)
                    record = next((p for p in points if p[0] is ax and p[1] == x and p[2] == y), None)
                    if record:
                        time_line = record[3][1].replace("Finish time: ", "")
                        ax.annotate(f"{time_line}\n{_fmt_speed(speed)}",
                                    (x, y), xytext=(0, 5 if va == "bottom" else -5),
                                    textcoords="offset points", ha="center", va=va,
                                    fontsize=7.5, color=TEXT_PRIMARY,
                                    bbox=dict(boxstyle="round,pad=0.18", fc=SURFACE,
                                              ec=GRID, alpha=0.90), zorder=5)
                    break

    def _show_best_table(self):
        window = tk.Toplevel(self)
        window.title("Garmin best results")
        columns = ("distance", "rank", "date", "time", "pace", "activity")
        tree = ttk.Treeview(window, columns=columns, show="headings", height=20)
        headings = {"distance": "Distance", "rank": "Rank", "date": "Date",
                    "time": "Time", "pace": "Pace", "activity": "Activity"}
        widths = {"distance": 130, "rank": 60, "date": 110, "time": 100,
                  "pace": 110, "activity": 260}
        for column in columns:
            tree.heading(column, text=headings[column])
            tree.column(column, width=widths[column], anchor=tk.W)
        for key, frame in self.best_results.items():
            for _, record in frame.iterrows():
                tree.insert("", tk.END, values=(BEST[key][0], int(record["rank"]),
                    pd.Timestamp(record["start"]).strftime("%Y-%m-%d"),
                    _fmt_clock(record["time"]), _fmt_pace(record["pace"]),
                    record.get("activity", "")))
        scroll = ttk.Scrollbar(window, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(fill=tk.BOTH, expand=True)

    def _message(self, message):
        ax = self.fig.add_subplot(111)
        ax.axis("off")
        ax.text(
            0.5, 0.5, message, ha="center", va="center",
            fontsize=13, color=TEXT_SECONDARY
        )

    def _style_axis(self, ax):
        ax.set_facecolor(SURFACE)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID)
        ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)

    def _set_xticks(self, ax):
        positions = np.arange(len(self.labels))
        step = 1 if len(positions) <= 16 else 2
        ax.set_xticks(positions[::step])
        ax.set_xticklabels(self.labels[::step])
        ax.set_xlim(-0.6, len(positions) - 0.4)

    def _draw_combined(self, metrics, title, x_title):
        ax = self.fig.add_subplot(111)
        self._style_axis(ax)
        x = np.arange(len(self.labels))
        for key in metrics:
            label, _unit, color, _kind, formatter = METRICS[key]
            values = self.table[key].astype(float)
            mask = (self.table["runs"] > 0) & values.notna()
            values = values[mask]
            x_plot = x[mask]
            peak = values.max(skipna=True)
            if pd.isna(peak) or peak == 0:
                continue
            scaled = values / peak * 100
            ax.plot(
                x_plot, scaled, color=color, linewidth=2, marker="o",
                markersize=5, markeredgecolor=SURFACE, markeredgewidth=1.2,
                label=f"{label} (peak {formatter(peak)})"
            )
        ax.set_ylim(0, 112)
        ax.set_ylabel("% of peak in period", color=TEXT_SECONDARY)
        ax.set_xlabel(x_title, color=TEXT_SECONDARY)
        self._set_xticks(ax)
        ax.set_title(
            f"{title} — hover a point for actual values",
            loc="left", color=TEXT_PRIMARY, fontsize=12
        )
        handles, _ = ax.get_legend_handles_labels()
        if handles:
            ax.legend(
                loc="upper center", bbox_to_anchor=(0.5, -0.12),
                ncol=min(4, len(handles)), frameon=False, fontsize=8,
                labelcolor=TEXT_PRIMARY
            )
        self.fig.subplots_adjust(left=0.07, right=0.98, top=0.93, bottom=0.22)
        self._setup_hover([ax], self._index_picker(self._totals_tip(metrics)))

    def _draw_panels(self, metrics, title, x_title):
        axes = self.fig.subplots(len(metrics), 1, sharex=True, squeeze=False)[:, 0]
        x = np.arange(len(self.labels))
        width = 0.7 if len(x) <= 16 else 0.8

        for ax, key in zip(axes, metrics):
            label, unit, color, kind, _formatter = METRICS[key]
            self._style_axis(ax)
            values = self.table[key].astype(float)

            if kind == "sum":
                ax.bar(x, values, width=width, color=color, edgecolor=SURFACE, linewidth=1)
            else:
                # Rest days are omitted, so the line connects activity buckets across gaps.
                mask = (self.table["runs"] > 0) & values.notna()
                ax.plot(
                    x[mask], values[mask], color=color, linewidth=2,
                    marker="o", markersize=5,
                    markeredgecolor=SURFACE, markeredgewidth=1.2
                )
                low, high = values.min(skipna=True), values.max(skipna=True)
                if pd.notna(low):
                    pad = max((high - low) * 0.15, 0.5)
                    ax.set_ylim(low - pad, high + pad)

            ax.set_ylabel(
                f"{label}\n[{unit}]", color=TEXT_PRIMARY, fontsize=9,
                rotation=0, ha="right", va="center", labelpad=10
            )
            ax.yaxis.set_major_locator(
                matplotlib.ticker.MaxNLocator(3, integer=(key == "runs"))
            )

        self._set_xticks(axes[-1])
        axes[-1].set_xlabel(x_title, color=TEXT_SECONDARY)
        axes[0].set_title(
            f"{title} — hover for values",
            loc="left", color=TEXT_PRIMARY, fontsize=12
        )
        self.fig.subplots_adjust(
            left=0.13, right=0.98, top=0.94, bottom=0.08, hspace=0.28
        )
        self._setup_hover(list(axes), self._index_picker(self._totals_tip(metrics)))

    def _totals_tip(self, metrics):
        def make_text(index):
            row = self.table.iloc[index]
            return [self.labels[index]] + [
                f"{METRICS[key][0]}: {METRICS[key][4](row[key])}"
                for key in metrics
            ]
        return make_text

    def _index_picker(self, text_function):
        def pick(event):
            if event.xdata is None:
                return None
            index = int(round(event.xdata))
            if not 0 <= index < len(self.labels):
                return None
            return index, text_function(index), index > len(self.labels) / 2
        return pick

    def _setup_hover(self, axes, picker):
        lines = [
            ax.axvline(
                0, color=TEXT_SECONDARY, linewidth=0.8,
                linestyle=":", visible=False
            )
            for ax in axes
        ]
        tip = axes[0].annotate(
            "", xy=(0, 0), xycoords=("data", "axes fraction"),
            xytext=(12, -12), textcoords="offset points", va="top",
            multialignment="left", fontsize=9, color=TEXT_PRIMARY,
            visible=False, zorder=10,
            bbox=dict(boxstyle="round,pad=0.5", fc=SURFACE, ec=GRID)
        )
        self._hover = (axes, lines, tip, picker)

    def _on_motion(self, event):
        if self.view.get() == "best" and hasattr(self, "_best_hover_points"):
            tip = getattr(self, "_best_hover_tip", None)
            if tip is None:
                return

            hit = None
            if self.best_order.get() == "rank":
                # Rank is shared across all distance series. Any panel can trigger
                # the same complete rank tooltip.
                rank = None
                if event.inaxes in getattr(self, "_best_hover_axes", []) and event.xdata is not None:
                    nearest = int(round(float(event.xdata)))
                    if nearest in self._best_rank_details and abs(event.xdata - nearest) <= 0.48:
                        rank = nearest
                if rank is not None:
                    lines = [f"Rank #{rank}"]
                    details = self._best_rank_details[rank]
                    for key in self.best_results:
                        label = BEST[key][0]
                        record = details.get(key)
                        if record is None:
                            lines.append(f"{label}: -")
                            continue
                        speed = (float(record["distance"]) / (float(record["time"]) / 60.0)
                                 if float(record["time"]) > 0 else np.nan)
                        lines.extend([
                            f"{label}:",
                            f"  Finish time: {_fmt_clock(record['time'])}",
                            f"  Average speed: {_fmt_speed(speed)}",
                            f"  Distance: {float(record['distance']):.2f} km",
                            f"  Date: {pd.Timestamp(record['start']):%Y-%m-%d}",
                            f"  Activity: {_rtl_display(record.get('activity', '')) or '-'}",
                        ])
                    hit = "\n".join(lines)
            else:
                # Date coordinates are Matplotlib date numbers (large floats), and
                # pace/time axes use different units. Compare actual screen pixels
                # instead of mixing data-coordinate distances.
                if event.inaxes in getattr(self, "_best_hover_axes", []) and event.x is not None and event.y is not None:
                    nearest_px = float("inf")
                    for item in self._best_hover_points:
                        point_ax, x, y = item[:3]
                        if point_ax is not event.inaxes:
                            continue
                        px, py = point_ax.transData.transform((x, y))
                        distance_px = float(np.hypot(px - event.x, py - event.y))
                        if distance_px < nearest_px:
                            nearest_px, hit_item = distance_px, item
                    if nearest_px <= 16:
                        hit = "\n".join(line for line in hit_item[3] if line)

            if hit is not None and event.x is not None and event.y is not None:
                # Position in figure coordinates so the tooltip floats above all
                # axes and stays inside the canvas, including in stacked panels.
                bbox = self.fig.bbox
                fx = min(max(float(event.x) / bbox.width, 0.02), 0.98)
                fy = min(max(float(event.y) / bbox.height, 0.02), 0.98)
                if fx > 0.68:
                    fx, ha = max(0.02, fx - 0.025), "right"
                else:
                    fx, ha = min(0.98, fx + 0.025), "left"
                if fy > 0.48:
                    fy, va = max(0.02, fy - 0.025), "top"
                else:
                    fy, va = min(0.98, fy + 0.025), "bottom"
                tip.set_position((fx, fy))
                tip.set_ha(ha)
                tip.set_va(va)
                tip.set_text(hit)
                tip.set_visible(True)
            else:
                tip.set_visible(False)
            self.canvas.draw_idle()
            return

        if not self._hover:
            return
        axes, lines, tip, picker = self._hover
        hit = (
            picker(event)
            if event.inaxes in axes and event.xdata is not None
            else None
        )
        visible = hit is not None
        if visible:
            x, text, right_half = hit
            tip.set_text("\n".join(text))
            tip.set_position((-12, -12) if right_half else (12, -12))
            tip.set_ha("right" if right_half else "left")
            tip.xy = (x, 0.98)
            for line in lines:
                line.set_xdata([x, x])
        changed = tip.get_visible() != visible or visible
        tip.set_visible(visible)
        for line in lines:
            line.set_visible(visible)
        if changed:
            self.canvas.draw_idle()

    def _show_table(self):
        if self.view.get() == "best":
            self._show_best_table()
            return
        if self.table is None:
            return
        window = tk.Toplevel(self)
        window.title("Garmin running data")
        columns = ["period"] + list(METRICS)
        tree = ttk.Treeview(
            window, columns=columns, show="headings",
            height=min(len(self.labels), 31)
        )
        for column in columns:
            heading = "Period" if column == "period" else METRICS[column][0]
            tree.heading(column, text=heading)
            tree.column(
                column, width=125,
                anchor=tk.W if column == "period" else tk.E
            )
        for label, (_, row) in zip(self.labels, self.table.iterrows()):
            values = [label] + [
                METRICS[key][4](row[key]) if row["runs"] else ""
                for key in METRICS
            ]
            tree.insert("", tk.END, values=values)
        scroll = ttk.Scrollbar(window, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(fill=tk.BOTH, expand=True)


if __name__ == "__main__":
    GarminRunningGui().mainloop()
