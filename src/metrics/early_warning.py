"""Rule-based early-warning indicators (PRD 14.8).

Every rule is a small function you can read in a minute. Each alert says what moved, by how
much, against which threshold, who should act, and which layer of the platform to look at.
Thresholds live in src/utils/definitions.py.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.utils.definitions import ALERT_OWNERS, ALERT_THRESHOLDS, SEVERITY_ORDER

ALERT_COLUMNS = [
    "alert_id",
    "reporting_month",
    "rule",
    "severity",
    "scope",
    "metric",
    "value",
    "threshold",
    "message",
    "owner",
    "layer",
    "next_step",
]


def make_alert(month, rule, severity, scope, metric, value, threshold, message) -> dict:
    owner = ALERT_OWNERS[rule]
    slug = scope.replace("=", "-").replace(" ", "_")
    return {
        "alert_id": f"{month}-{rule}-{slug}",
        "reporting_month": month,
        "rule": rule,
        "severity": severity,
        "scope": scope,
        "metric": metric,
        "value": float(value),
        "threshold": float(threshold),
        "message": message,
        **owner,
    }


def _history(df: pd.DataFrame, month: str, col: str) -> tuple[float, pd.Series]:
    """Value for `month` and the series of earlier months."""
    s = df.set_index("reporting_month")[col]
    months = list(s.index)
    i = months.index(month)
    return float(s.iloc[i]), s.iloc[:i]


def rule_rising_30dpd(portfolio: pd.DataFrame, month: str) -> list[dict]:
    th = ALERT_THRESHOLDS["rising_30dpd"]
    cur, hist = _history(portfolio, month, "portfolio_at_risk_30")
    if len(hist) < 3 or np.isnan(cur):
        return []
    prev = float(hist.iloc[-1])
    trailing = float(hist.iloc[-int(th["trailing_months"]) :].mean())
    limit = trailing * th["ratio_vs_trailing_avg"]
    if cur > prev and cur >= limit and cur >= th["min_par30"]:
        sev = "high" if cur >= trailing * th["high_ratio"] else "medium"
        return [
            make_alert(
                month,
                "rising_30dpd",
                sev,
                "portfolio",
                "portfolio_at_risk_30",
                cur,
                limit,
                f"PAR30 rose to {cur:.1%} from {prev:.1%} last month, against a "
                f"{int(th['trailing_months'])}-month average of {trailing:.1%} (alert level {limit:.1%}).",
            )
        ]
    return []


def rule_writeoff_spike(delinquency: pd.DataFrame, month: str) -> list[dict]:
    th = ALERT_THRESHOLDS["writeoff_spike"]
    cur, hist = _history(delinquency, month, "write_offs")
    if len(hist) < th["trailing_months"]:
        return []
    trailing = float(hist.iloc[-int(th["trailing_months"]) :].mean())
    outstanding, _ = _history(delinquency, month, "outstanding_balance")
    count, _ = _history(delinquency, month, "write_off_count")
    material = cur >= th["min_share_of_outstanding"] * outstanding and count >= th["min_count"]
    limit = trailing * th["ratio_vs_trailing_avg"]
    if material and cur > limit:
        sev = "high" if cur > trailing * th["high_ratio"] else "medium"
        return [
            make_alert(
                month,
                "writeoff_spike",
                sev,
                "portfolio",
                "write_offs",
                cur,
                limit,
                f"{int(count)} write-offs totalling ${cur:,.0f}, {cur / max(trailing, 1):.1f}x the "
                f"{int(th['trailing_months'])}-month average (${trailing:,.0f}).",
            )
        ]
    return []


def rule_falling_approval_rate(portfolio: pd.DataFrame, month: str) -> list[dict]:
    th = ALERT_THRESHOLDS["falling_approval_rate"]
    cur, hist = _history(portfolio, month, "approval_rate")
    if len(hist) < th["trailing_months"]:
        return []
    trailing = float(hist.iloc[-int(th["trailing_months"]) :].mean())
    drop_pp = (trailing - cur) * 100
    if drop_pp >= th["drop_pp_medium"]:
        sev = "high" if drop_pp >= th["drop_pp_high"] else "medium"
        return [
            make_alert(
                month,
                "falling_approval_rate",
                sev,
                "portfolio",
                "approval_rate",
                cur,
                trailing - th["drop_pp_medium"] / 100,
                f"Approval rate fell to {cur:.1%}, {drop_pp:.1f} points below the "
                f"{int(th['trailing_months'])}-month average ({trailing:.1%}).",
            )
        ]
    return []


def rule_score_shift(score_mon: pd.DataFrame, seg_stab: pd.DataFrame, month: str) -> list[dict]:
    th = ALERT_THRESHOLDS["score_shift"]
    alerts = []
    row = score_mon[score_mon["reporting_month"] == month].iloc[0]
    if not row["is_baseline"] and row["psi"] >= th["psi_medium"]:
        sev = "high" if row["psi"] >= th["psi_high"] else "medium"
        alerts.append(
            make_alert(
                month,
                "score_shift",
                sev,
                "portfolio",
                "score_psi",
                row["psi"],
                th["psi_medium"],
                f"Score distribution shifted vs baseline: PSI {row['psi']:.2f}, KS "
                f"{row['ks_statistic']:.2f} (p={row['ks_pvalue']:.3f}); mean score {row['mean_score']:.2f}.",
            )
        )
    if row["is_baseline"]:
        return alerts
    seg = seg_stab[
        (seg_stab["reporting_month"] == month)
        & (seg_stab["psi"] >= th["segment_psi"])
        & (seg_stab["ks_pvalue"] < th["segment_ks_pvalue"])
        & (seg_stab["n_scored"] >= th["segment_min_n"])
    ]
    for _, s in seg.iterrows():
        alerts.append(
            make_alert(
                month,
                "score_shift",
                "high" if s["psi"] >= 2 * th["segment_psi"] else "medium",
                f"{s['dimension']}={s['group']}",
                "segment_score_psi",
                s["psi"],
                th["segment_psi"],
                f"Scores for {s['dimension']} {s['group']} shifted: PSI {s['psi']:.2f} "
                f"(KS p={s['ks_pvalue']:.4f}), mean score "
                f"{s['mean_score']:.2f} vs {s['baseline_mean_score']:.2f} at baseline; approval rate "
                f"{s['approval_rate']:.0%} vs {s['baseline_approval_rate']:.0%}.",
            )
        )
    return alerts


def rule_segment_deterioration(alert_inputs: pd.DataFrame, portfolio: pd.DataFrame, month: str) -> list[dict]:
    th = ALERT_THRESHOLDS["segment_deterioration"]
    port_par, _ = _history(portfolio, month, "portfolio_at_risk_30")
    if np.isnan(port_par):
        return []
    # Compare each segment with its own "normal" level in the baseline months, so a problem
    # keeps alerting for as long as it lasts (a trailing average would slowly absorb it).
    baseline = sorted(alert_inputs["month"].unique())[: int(th["baseline_months"])]
    if month in baseline:
        return []
    own_baseline = (
        alert_inputs[alert_inputs["month"].isin(baseline)].groupby(["dimension", "group"])["par30"].mean()
    )
    cur = alert_inputs[
        (alert_inputs["month"] == month) & (alert_inputs["outstanding_share"] >= th["min_outstanding_share"])
    ]
    alerts = []
    for _, s in cur.iterrows():
        own = float(own_baseline.get((s["dimension"], s["group"]), np.nan))
        if np.isnan(s["par30"]) or np.isnan(own):
            continue
        rise_pp = (s["par30"] - own) * 100
        if s["par30"] >= port_par * th["par30_multiple"] and rise_pp >= th["increase_vs_own_baseline_pp"]:
            sev = "high" if s["par30"] >= port_par * th["high_multiple"] else "medium"
            alerts.append(
                make_alert(
                    month,
                    "segment_deterioration",
                    sev,
                    f"{s['dimension']}={s['group']}",
                    "segment_par30",
                    s["par30"],
                    port_par * th["par30_multiple"],
                    f"PAR30 for {s['dimension']} {s['group']} is {s['par30']:.1%}, up {rise_pp:.1f} points "
                    f"on its baseline level ({own:.1%}) and "
                    f"{s['par30'] / port_par:.1f}x the portfolio ({port_par:.1%}); it holds "
                    f"{s['outstanding_share']:.0%} of outstanding balance.",
                )
            )
    return alerts


def rule_data_quality(validation_summary: pd.DataFrame, month: str) -> list[dict]:
    th = ALERT_THRESHOLDS["data_quality"]
    alerts = []
    for _, r in validation_summary.iterrows():
        rate = r["rejection_rate"]
        if rate >= th["rejection_rate_low"]:
            sev = "medium" if rate >= th["rejection_rate_medium"] else "low"
            rules = json.loads(r["rejected_by_rule"])
            alerts.append(
                make_alert(
                    month,
                    "data_quality",
                    sev,
                    f"table={r['table']}",
                    "rejection_rate",
                    rate,
                    th["rejection_rate_low"],
                    f"{r['rows_rejected']} of {r['rows_in']} {r['table']} records rejected "
                    f"({rate:.2%}): " + ", ".join(f"{k} x{v}" for k, v in rules.items()) + ".",
                )
            )
    return alerts


def run_early_warning(
    portfolio: pd.DataFrame,
    delinquency: pd.DataFrame,
    score_mon: pd.DataFrame,
    seg_stab: pd.DataFrame,
    alert_inputs: pd.DataFrame,
    validation_summary: pd.DataFrame,
    months: list[str],
    start_index: int,
) -> pd.DataFrame:
    """Evaluate every rule for every month from `start_index` (after the baseline period)."""
    alerts: list[dict] = []
    for m in months[start_index:]:
        alerts += rule_rising_30dpd(portfolio, m)
        alerts += rule_writeoff_spike(delinquency, m)
        alerts += rule_falling_approval_rate(portfolio, m)
        alerts += rule_score_shift(score_mon, seg_stab, m)
        alerts += rule_segment_deterioration(alert_inputs, portfolio, m)
    alerts += rule_data_quality(validation_summary, months[-1])
    df = pd.DataFrame(alerts, columns=ALERT_COLUMNS)
    if df.empty:
        return df
    df["severity_rank"] = df["severity"].map(SEVERITY_ORDER)
    df = df.sort_values(["reporting_month", "severity_rank", "rule"], ascending=[True, False, True])
    return df.drop(columns="severity_rank").reset_index(drop=True)


def top_risk_flag(alerts: pd.DataFrame, month: str) -> str:
    """The most important alert for the month (credit alerts outrank data-quality ones)."""
    a = alerts[(alerts["reporting_month"] == month) & (alerts["rule"] != "data_quality")]
    if a.empty:
        return "none"
    a = a.assign(rank=a["severity"].map(SEVERITY_ORDER), portfolio=a["scope"] == "portfolio")
    return str(a.sort_values(["rank", "portfolio"], ascending=False).iloc[0]["rule"])
