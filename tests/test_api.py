"""Backend layer: every endpoint returns the documented shape, and errors are clean."""

from __future__ import annotations

import pytest

ENDPOINTS = [
    "/portfolio-summary",
    "/delinquency-summary",
    "/monitoring-summary",
    "/fairness-summary",
    "/alerts",
]


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["latest_month"] == "2026-10"
    assert body["months_available"] == 18
    assert body["tables"]["portfolio_summary"] == 18


def test_health_reports_unavailable_without_data(tmp_path):
    from fastapi.testclient import TestClient

    from src.api.main import app, get_store
    from src.api.services import AnalyticsStore

    app.dependency_overrides[get_store] = lambda: AnalyticsStore(tmp_path / "missing.db")
    with TestClient(app) as c:
        assert c.get("/health").json()["status"] == "unavailable"
        r = c.get("/portfolio-summary")
        assert r.status_code == 503 and "pipeline" in r.json()["detail"]
    app.dependency_overrides.clear()


def test_portfolio_summary_matches_prd_shape(client):
    r = client.get("/portfolio-summary")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "reporting_month",
        "financed_volume",
        "approval_rate",
        "repayment_rate",
        "active_portfolio_count",
        "top_risk_flag",
    ):
        assert key in body
    assert body["reporting_month"] == "2026-10"
    assert 0 < body["approval_rate"] < 1
    assert body["financed_volume"] > 0
    assert r.headers["X-Request-ID"]


@pytest.mark.parametrize("path", ENDPOINTS)
def test_every_summary_endpoint_supports_month(client, path):
    r = client.get(path, params={"month": "2026-06"})
    assert r.status_code == 200
    assert r.json()["reporting_month"] == "2026-06"


@pytest.mark.parametrize("path", ENDPOINTS)
def test_unknown_month_is_404(client, path):
    r = client.get(path, params={"month": "2030-01"})
    assert r.status_code == 404
    assert "Available" in r.json()["detail"]


@pytest.mark.parametrize("month", ["2026-13", "June", "2026-6"])
def test_badly_formatted_month_is_422(client, month):
    assert client.get("/portfolio-summary", params={"month": month}).status_code == 422


def test_delinquency_summary(client):
    body = client.get("/delinquency-summary").json()
    assert [b["bucket"] for b in body["dpd_buckets"]] == ["current", "1-30", "31-60", "61-90", "90+"]
    assert sum(b["balance_share"] for b in body["dpd_buckets"]) == pytest.approx(1.0, abs=1e-3)
    assert body["roll_rates"]


def test_monitoring_summary(client):
    body = client.get("/monitoring-summary", params={"top_segments": 3}).json()
    assert body["model_version"] == "v1.0"
    assert body["score"]["drift_status"] in {"stable", "monitor", "significant"}
    assert len(body["segment_stability"]) == 3
    assert body["champion_challenger"]["challenger_version"] == "v2.0"
    assert body["data_quality"]["rows_rejected"] > 0


def test_fairness_summary_filter_and_validation(client):
    body = client.get("/fairness-summary", params={"dimension": "area_type"}).json()
    assert [d["dimension"] for d in body["dimensions"]] == ["area_type"]
    assert body["limitations"]
    assert client.get("/fairness-summary", params={"dimension": "gender"}).status_code == 422


def test_alerts_include_owner_and_next_step(client):
    body = client.get("/alerts").json()
    assert body["count"] == len(body["alerts"]) > 0
    for a in body["alerts"]:
        assert a["owner"] and a["next_step"] and a["layer"]
    high = client.get("/alerts", params={"severity": "high"}).json()
    assert all(a["severity"] == "high" for a in high["alerts"])


def test_docs_and_openapi(client):
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    for p in ["/health", *ENDPOINTS]:
        assert p in paths
