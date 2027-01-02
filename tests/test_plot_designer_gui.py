"""GUI smoke test run in a subprocess.

Tkinter needs a real display/event loop, which is fragile inside pytest, so
the GUI is exercised by a small script in a separate Python process instead.
"""

import os
import subprocess
import sys
import textwrap

import pytest

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _display_available():
    if sys.platform == "win32":
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

GUI_SCRIPT = textwrap.dedent(
    """
    import os, sys, tempfile
    sys.path.insert(0, r"%(project)s")
    os.chdir(r"%(project)s")
    import garmin_running_plot_designer_gui as g

    gui = g.GarminPlotDesignerGui()
    gui.update_idletasks()
    assert not gui.runs.empty, "no activities loaded"
    assert gui.factory is not None
    assert "activities" in gui.status.get()

    for mode in ("yearly", "distance", "activity", "yearly"):
        gui.mode.set(mode)
        gui._on_mode()
        gui.update_idletasks()
        assert gui.preview_specs, "no preview specs for mode " + mode

    gui.mode.set("distance")
    gui._on_mode()
    gui.update_idletasks()
    if len(gui.preview_specs) > 1:
        first = gui.preview_index
        gui._show_next()
        assert gui.preview_index == (first + 1) %% len(gui.preview_specs)
        gui._show_prev()
        assert gui.preview_index == first

    out = tempfile.mkdtemp()
    gui.output_path.set(out)
    gui.file_format.set("png")
    # generate() ends with a modal info popup; stub it for headless testing
    g.messagebox.showinfo = lambda *a, **k: None
    gui.generate()
    gui.update_idletasks()
    files = [f for f in os.listdir(out) if f.endswith(".png")]
    assert files, "generate() saved no files"
    assert all(os.path.getsize(os.path.join(out, f)) > 1000 for f in files)
    gui.destroy()
    print("GUI SMOKE OK")
    """
) % {"project": PROJECT_DIR.replace("\\", "\\\\")}


@pytest.mark.skipif(not _display_available(),
                    reason="no display available (headless environment)")
def test_plot_designer_gui_smoke():
    python = os.path.join(PROJECT_DIR, "venv", "Scripts", "python.exe")
    if not os.path.exists(python):
        python = sys.executable
    result = subprocess.run(
        [python, "-c", GUI_SCRIPT],
        capture_output=True, text=True, timeout=180,
        cwd=PROJECT_DIR,
    )
    assert result.returncode == 0, (
        f"GUI smoke test failed:\n{result.stdout}\n{result.stderr}"
    )
    assert "GUI SMOKE OK" in result.stdout
