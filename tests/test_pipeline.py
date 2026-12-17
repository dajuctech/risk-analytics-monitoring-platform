"""The whole system: raw data in -> validated tables -> metrics -> alerts -> reports and API."""

from __future__ import annotations

import pandas as pd

from src.data.generate import generate_dataset


def test_generator_is_reproducible():
    a = generate_dataset(seed=11, inject_dirty_data=False)
    b = generate_dataset(seed=11, inject_dirty_data=False)
    pd.testing.assert_frame_equal(a["applications"], b["applications"])
    pd.testing.assert_frame_equal(a["delinquency_snapshots"], b["delinquency_snapshots"])


def test_pipeline_runs_end_to_end(pipeline_run, pipeline_settings):
    assert pipeline_run["latest_month"] == "2026-10"
    assert pipeline_run["rows_rejected"] > 0
    assert pipeline_settings.db_path.exists()
    assert (pipeline_settings.processed_dir / "rejected_records.csv").exists()
    assert (pipeline_settings.processed_dir / "validation_report.json").exists()


def test_reports_are_written(pipeline_run, pipeline_settings):
    s = pipeline_settings
    for path in [
        s.monthly_dir / "portfolio_report_2026-10.md",
        s.monthly_dir / "portfolio_report_2026-10.html",
        s.monthly_dir / "monitoring_summary_2026-10.md",
        s.monthly_dir / "early_warning_report_2026-10.md",
        s.governance_dir / "fairness_summary_2026-10.md",
        s.governance_dir / "data_quality_report.md",
        s.charts_dir / "portfolio_trend.png",
        s.charts_dir / "fairness_approval.png",
    ]:
        assert path.exists() and path.stat().st_size > 0, path


def test_planted_deterioration_is_detected(store):
    """The generator plants trouble at partner P05 in the last months; monitoring must find it."""
    alerts = store.table("alerts")
    p05 = alerts[alerts["scope"] == "partner_id=P05"]
    assert {"score_shift", "segment_deterioration"} <= set(p05["rule"])
    latest = alerts[alerts["reporting_month"] == "2026-10"]
    assert ((latest["scope"] == "partner_id=P05") & (latest["rule"] == "segment_deterioration")).any()
    # the score moves first (leading indicator), delinquency follows
    first_shift = p05[p05["rule"] == "score_shift"]["reporting_month"].min()
    first_par = p05[p05["rule"] == "segment_deterioration"]["reporting_month"].min()
    assert first_shift <= first_par


def test_data_quality_alert_feeds_back_to_data_engineering(store):
    dq = store.table("alerts").query("rule == 'data_quality'")
    assert len(dq) > 0
    assert set(dq["owner"]) == {"Data Engineering"}


def test_api_and_tables_agree(store, client):
    """Backend serves exactly what analytics computed."""
    row = store.table("portfolio_summary").set_index("reporting_month").loc["2026-10"]
    body = client.get("/portfolio-summary").json()
    assert body["financed_volume"] == round(row["financed_volume"], 4)
    assert body["active_portfolio_count"] == row["active_portfolio_count"]
