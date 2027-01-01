# Testing

Pytest suite for the Garmin analysis app. Tests live in `tests/`.

## Run all tests

```powershell
venv\Scripts\python.exe -m pytest tests -q
```

## Run a single file / test

```powershell
venv\Scripts\python.exe -m pytest tests/test_plot_designer_data.py -q
venv\Scripts\python.exe -m pytest tests/test_plot_designer_gui.py::test_plot_designer_gui_smoke -q
```

## Notes

- `tests/conftest.py` adds the project root to `sys.path` and forces the matplotlib `Agg` backend for the session so figure tests don't spawn Tk windows.
- GUI tests run the app in a subprocess (Tk needs a real event loop) and take ~10 s.
- Scripts that call the live Garmin API (`garmin_running_analysis.py`, `garmin_running_2026.py`, `garmin_python_20261229_test.py`) are not covered — they need credentials in `keys/api_key.ini`.

## Coverage

| File | Covers |
|---|---|
| `test_plot_designer_data.py` | `garmin_running_plot_designer_gui.py` data layer: duration parsing, CSV normalization, `top_results`, `yearly_summary`, formatters, activity labels |
| `test_plot_designer_figures.py` | All `FigureFactory` modes — every figure type builds and saves a valid PNG |
| `test_plot_designer_gui.py` | GUI smoke test (subprocess): loads data, cycles modes, preview navigation, `generate()` output |
| `test_running_gui_data.py` | `garmin_running_gui.py` data layer: `load_csv`, `aggregate`, `summarize`, `top_results` |
| `test_backup_script.py` | `backup_garmin_project.py` exclusion logic |
