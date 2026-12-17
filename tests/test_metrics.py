"""AI & Analytics layer: metric maths checked against small hand-made examples with known answers."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.metrics.delinquency import bucket_distribution, delinquency_summary, roll_rates
from src.metrics.early_warning import (
    rule_falling_approval_rate,
    rule_rising_30dpd,
    rule_segment_deterioration,
    rule_writeoff_spike,
    top_risk_flag,
)
from src.metrics.fairness import group_comparison
from src.metrics.model_monitoring import auc_score, drift_status, ks_test, psi, psi_categorical
from src.metrics.portfolio import approval_rate, portfolio_at_risk, repayment_rate
from src.utils.definitions import assign_dpd_bucket


# --- portfolio -------------------------------------------------------------
def test_approval_rate_ignores_undecided():
    assert approval_rate(pd.Series(["approved", "approved", "declined", "pending"])) == pytest.approx(2 / 3)
    assert np.isnan(approval_rate(pd.Series([], dtype=str)))


def test_par30_is_balance_weighted_and_strictly_over_30_days():
    dpd = pd.Series([0, 30, 31, 95])
    bal = pd.Series([1000.0, 500.0, 300.0, 200.0])
    # only the 31 and 95 DPD loans count: (300 + 200) / 2000
    assert portfolio_at_risk(dpd, bal, 30) == pytest.approx(0.25)
    assert portfolio_at_risk(dpd, bal, 90) == pytest.approx(0.10)


def test_repayment_rate():
    assert repayment_rate(pd.Series([100.0, 100.0, 200.0]), pd.Series([100.0, 0.0, 200.0])) == pytest.approx(
        0.75
    )


def test_dpd_buckets():
    assert assign_dpd_bucket(pd.Series([0, 1, 30, 31, 60, 61, 90, 91, 400])).tolist() == [
        "current",
        "1-30",
        "1-30",
        "31-60",
        "31-60",
        "61-90",
        "61-90",
        "90+",
        "90+",
    ]


# --- delinquency -------------------------------------------------------------
@pytest.fixture()
def tiny_book():
    """Four loans over two months with known movements.
    L1 current -> current, L2 current -> 1-30 (roll), L3 1-30 -> current (cure),
    L4 90+ -> written off (roll), L5 current -> paid off (closed)."""
    flm = pd.DataFrame(
        {
            "loan_id": ["L1", "L2", "L3", "L4", "L5", "L1", "L2", "L3"],
            "snapshot_month": ["2026-01"] * 5 + ["2026-02"] * 3,
            "dpd": [0, 0, 10, 100, 0, 0, 12, 0],
            "outstanding_balance": [100.0, 100.0, 100.0, 100.0, 100.0, 50.0, 80.0, 60.0],
        }
    )
    flm["dpd_bucket"] = assign_dpd_bucket(flm["dpd"])
    losses = pd.DataFrame(
        {
            "loan_id": ["L4", "L4"],
            "event_type": ["write_off", "recovery"],
            "event_month": ["2026-02", "2026-02"],
            "amount": [100.0, 25.0],
        }
    )
    return flm, losses


def test_roll_and_cure_rates(tiny_book):
    flm, losses = tiny_book
    r = roll_rates(flm, losses).set_index("from_bucket")
    assert r.loc["current", "loans_from"] == 3  # L1, L2, L5
    assert r.loc["current", "roll_rate"] == pytest.approx(1 / 3)  # L2 only (L5 closed is not a roll)
    assert r.loc["1-30", "cure_rate"] == pytest.approx(1.0)  # L3 cured
    assert r.loc["90+", "roll_rate"] == pytest.approx(1.0)  # L4 written off
    assert r.loc["90+", "to_bucket"] == "write_off"


def test_delinquency_summary_losses(tiny_book):
    flm, losses = tiny_book
    d = delinquency_summary(flm, losses, ["2026-01", "2026-02"]).set_index("reporting_month")
    assert d.loc["2026-01", "par90"] == pytest.approx(100 / 500)
    assert d.loc["2026-02", "delinquent_balance_share"] == pytest.approx(80 / 190)
    assert d.loc["2026-02", "net_loss"] == pytest.approx(75.0)
    assert d.loc["2026-02", "cumulative_recovery_rate"] == pytest.approx(0.25)


def test_bucket_shares_sum_to_one(tiny_book):
    flm, _ = tiny_book
    b = bucket_distribution(flm, ["2026-01", "2026-02"])
    assert b.groupby("reporting_month")["balance_share"].sum().tolist() == pytest.approx([1.0, 1.0])


# --- model monitoring ----------------------------------------------------------
def test_psi_zero_for_same_distribution_and_large_for_shift():
    rng = np.random.default_rng(0)
    base = rng.normal(0.6, 0.1, 5000)
    assert psi(base, base) == pytest.approx(0.0, abs=1e-9)
    assert psi(base, rng.normal(0.6, 0.1, 5000)) < 0.02
    assert psi(base, rng.normal(0.4, 0.1, 5000)) > 0.25


def test_psi_categorical_and_drift_bands():
    a = pd.Series(["urban"] * 80 + ["rural"] * 20)
    assert psi_categorical(a, a) == pytest.approx(0.0)
    assert psi_categorical(a, pd.Series(["urban"] * 40 + ["rural"] * 60)) > 0.25
    assert [drift_status(x) for x in (0.05, 0.15, 0.4, float("nan"))] == [
        "stable",
        "monitor",
        "significant",
        "insufficient_data",
    ]


def test_ks_detects_shift():
    rng = np.random.default_rng(1)
    _, p_same = ks_test(rng.normal(0, 1, 500), rng.normal(0, 1, 500))
    stat, p_shift = ks_test(rng.normal(0, 1, 500), rng.normal(1, 1, 500))
    assert p_same > 0.01 and p_shift < 1e-6 and stat > 0.3


def test_auc_known_values():
    # perfect: every good (bad=0) scores above every bad
    assert auc_score([0.9, 0.8, 0.2, 0.1], [0, 0, 1, 1]) == pytest.approx(1.0)
    assert auc_score([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]) == pytest.approx(0.0)
    # one of four good/bad pairs is mis-ordered -> 0.75
    assert auc_score([0.9, 0.5, 0.6, 0.1], [0, 0, 1, 1]) == pytest.approx(0.75)
    assert np.isnan(auc_score([0.5, 0.6], [0, 0]))


# --- fairness ----------------------------------------------------------------
def test_fairness_ratio_and_flag():
    rows = []
    for group, n, approvals in (("urban", 100, 60), ("rural", 100, 42), ("tiny", 10, 1)):
        for i in range(n):
            rows.append(
                {
                    "application_id": f"{group}{i}",
                    "area_type": group,
                    "approved_flag": int(i < approvals),
                    "score": 0.5,
                    "matured_3m": 0,
                    "bad_3m_matured": 0,
                }
            )
    g = group_comparison(pd.DataFrame(rows), "area_type").set_index("group")
    assert g.loc["rural", "approval_ratio_vs_highest"] == pytest.approx(0.42 / 0.60)
    assert bool(g.loc["rural", "flag"]) is True  # 0.70 < 0.80
    assert bool(g.loc["urban", "flag"]) is False
    assert bool(g.loc["tiny", "flag"]) is False  # too small to flag
    assert bool(g.loc["tiny", "small_sample"]) is True


# --- early warning -------------------------------------------------------------
def _portfolio(par, ar=None):
    months = [f"2026-{m:02d}" for m in range(1, len(par) + 1)]
    return pd.DataFrame(
        {"reporting_month": months, "portfolio_at_risk_30": par, "approval_rate": ar or [0.6] * len(par)}
    )


def test_rising_30dpd_fires_only_on_a_real_rise():
    p = _portfolio([0.04, 0.04, 0.04, 0.04, 0.04, 0.04, 0.07])
    alert = rule_rising_30dpd(p, "2026-07")
    assert len(alert) == 1 and alert[0]["severity"] == "high"  # 0.07 >= 1.5 x 0.04
    assert rule_rising_30dpd(_portfolio([0.04] * 7), "2026-07") == []
    assert rule_rising_30dpd(_portfolio([0.04] * 6 + [0.039]), "2026-07") == []


def test_falling_approval_rate():
    p = _portfolio([0.04] * 4, ar=[0.62, 0.60, 0.61, 0.52])
    a = rule_falling_approval_rate(p, "2026-04")
    assert len(a) == 1 and a[0]["severity"] == "medium" and a[0]["owner"] == "Credit Risk & Product"


def test_writeoff_spike_needs_size_and_count():
    d = pd.DataFrame(
        {
            "reporting_month": ["m1", "m2", "m3", "m4"],
            "write_offs": [1000.0, 1000.0, 1000.0, 9000.0],
            "write_off_count": [1, 1, 1, 5],
            "outstanding_balance": [1e6] * 4,
        }
    )
    assert rule_writeoff_spike(d, "m4")[0]["severity"] == "high"
    d.loc[3, "write_off_count"] = 1
    assert rule_writeoff_spike(d, "m4") == []


def test_segment_deterioration_points_at_the_segment():
    months = [f"2026-{m:02d}" for m in range(1, 9)]
    rows = []
    for i, m in enumerate(months):
        rows.append(
            {
                "month": m,
                "dimension": "partner_id",
                "group": "P05",
                "par30": 0.40 if i == 7 else 0.04,
                "outstanding_share": 0.10,
            }
        )
        rows.append(
            {"month": m, "dimension": "partner_id", "group": "P01", "par30": 0.04, "outstanding_share": 0.90}
        )
    alerts = rule_segment_deterioration(pd.DataFrame(rows), _portfolio([0.04] * 7 + [0.076]), months[-1])
    assert [a["scope"] for a in alerts] == ["partner_id=P05"]
    assert alerts[0]["layer"] == "AI & Analytics"


def test_top_risk_flag_prefers_severity_then_portfolio_scope():
    alerts = pd.DataFrame(
        [
            {"reporting_month": "m", "rule": "score_shift", "severity": "medium", "scope": "partner_id=P05"},
            {"reporting_month": "m", "rule": "rising_30dpd", "severity": "medium", "scope": "portfolio"},
            {"reporting_month": "m", "rule": "data_quality", "severity": "high", "scope": "table=x"},
        ]
    )
    assert top_risk_flag(alerts, "m") == "rising_30dpd"
    assert top_risk_flag(alerts, "other") == "none"
