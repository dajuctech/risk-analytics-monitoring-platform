"""The dashboard renders every tab against pipeline output without errors."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.config.settings import get_settings

APP = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"


def test_dashboard_renders(pipeline_run, pipeline_settings, monkeypatch):
    monkeypatch.setenv("RA_DATA_DIR", str(pipeline_settings.data_dir))
    get_settings.cache_clear()
    try:
        at = AppTest.from_file(str(APP), default_timeout=60).run()
        assert not at.exception, [e.value for e in at.exception]
        assert len(at.tabs) == 7
        assert at.metric[0].label == "Financed volume"
        # switch to an earlier month and another fairness dimension
        at.sidebar.selectbox[0].set_value("2026-06").run()
        at.radio[0].set_value("tenure_band").run()
        assert not at.exception, [e.value for e in at.exception]
    finally:
        get_settings.cache_clear()
