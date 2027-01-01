import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(scope="session", autouse=True)
def _headless_matplotlib_backend():
    """Use Agg for all in-process figure creation.

    The app modules call matplotlib.use("TkAgg") at import time, which would
    spawn a real Tk window per figure under pytest. The GUI itself is tested
    in a subprocess where TkAgg works normally.
    """
    import matplotlib
    matplotlib.use("Agg")
