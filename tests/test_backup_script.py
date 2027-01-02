"""Tests for backup_garmin_project.py exclusion logic."""

import backup_garmin_project as backup


def test_excluded_top_level_dirs():
    for name in ("venv", "dist", "Versions", "__pycache__", "auth",
                 ".garminconnect", "Plots", "old_garmin_code_2024"):
        assert backup.should_exclude(name), name


def test_project_dirs_are_not_excluded():
    # garmin_reports must be copied (only its plots/ subfolder is skipped
    # inside the copy loop), and source files must never be excluded.
    assert not backup.should_exclude("garmin_reports")
    assert not backup.should_exclude("garmin_running_plot_designer_gui.py")
    assert not backup.should_exclude("tests")


def test_source_dir_is_project_root():
    import os
    expected = os.path.dirname(os.path.abspath(backup.__file__))
    assert os.path.normpath(backup.SOURCE_DIR) == os.path.normpath(expected)
