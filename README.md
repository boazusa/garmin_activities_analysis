# Garmin Running Analysis App

Python app for analyzing Garmin running activities and generating plots.

## Setup

Requires Python 3.9+ with a virtual environment:

```powershell
python -m venv venv
venv\Scripts\python.exe -m pip install pandas matplotlib numpy requests pytest
```

## Scripts

| Script | Purpose | Run command |
|---|---|---|
| `garmin_running_plot_designer_gui.py` | GUI plot designer — preview and export plot images (PNG/JPG/SVG) from `garmin_all_running_activities.csv` | `venv\Scripts\python.exe garmin_running_plot_designer_gui.py` |
| `garmin_running_gui.py` | Interactive dashboard GUI for browsing/analyzing the running CSV | `venv\Scripts\python.exe garmin_running_gui.py` |
| `garmin_running_analysis.py` | Fetches running activities from the Garmin Connect API and exports the CSV | `venv\Scripts\python.exe garmin_running_analysis.py` |
| `garmin_running_2026.py` | Garmin API fetch focused on 2026 activities | `venv\Scripts\python.exe garmin_running_2026.py` |
| `garmin_python_20261229_test.py` | Small Garmin API connectivity test script | `venv\Scripts\python.exe garmin_python_20261229_test.py` |
| `backup_garmin_project.py` | Copies the project into `Versions\<timestamp>` excluding venv, caches, generated plots, etc. | `venv\Scripts\python.exe backup_garmin_project.py` |

All commands are run from the project root (`Garmin_analysis_app`).

## Data

- Main dataset: `garmin_reports/garmin_all_running_activities.csv` (produced by `garmin_running_analysis.py`).
- Generated plots default to `garmin_reports/plots/<YYYY-MM-DD>/` and are excluded from backups.

## Garmin API scripts

`garmin_running_analysis.py`, `garmin_running_2026.py`, and `garmin_python_20261229_test.py` require a Garmin personal API key in `keys/api_key.ini`:

```ini
[GARMIN_API_KEY]
GARMIN_PERSONAL_API_KEY = <your-key>
```

These scripts call the live Garmin API at runtime and cannot be unit-tested without credentials.
