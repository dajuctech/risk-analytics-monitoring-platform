"""Model and score monitoring (PRD 14.6).

Questions answered here:
- Is this month's score distribution different from the baseline? (PSI and KS test)
- Are the model's inputs drifting? (feature PSI)
- Is any partner or segment's score distribution moving on its own? (segment stability)
- Is the score still separating good loans from bad ones? (AUC by cohort and segment)
- Would the challenger model (v2.0) do better than the live champion (v1.0)?
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, rankdata

from src.utils.definitions import MONITORING_DIMENSIONS, PSI_THRESHOLDS

NUMERIC_FEATURES = ["score", "requested_amount", "monthly_sales_estimate"]
CATEGORICAL_FEATURES = ["area_type", "clinic_size_band", "partner_channel", "business_type", "geography"]
MIN_SEGMENT_N = 30
# Segments have few applications a month, so use quintiles: decile PSI on ~40 records is mostly noise.
SEGMENT_PSI_BINS = 5


def psi(expected, actual, bins: int = 10, eps: float = 1e-4) -> float:
    """Population Stability Index of `actual` against `expected` using expected's deciles."""
    e = np.asarray(expected, dtype=float)
    a = np.asarray(actual, dtype=float)
    e, a = e[~np.isnan(e)], a[~np.isnan(a)]
    if len(e) == 0 or len(a) == 0:
        return float("nan")
    edges = np.unique(np.quantile(e, np.linspace(0, 1, bins + 1)))
    if len(edges) < 2:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    e_pct = np.clip(np.histogram(e, edges)[0] / len(e), eps, None)
    a_pct = np.clip(np.histogram(a, edges)[0] / len(a), eps, None)
    return float(np.sum((a_pct - e_pct) * np.log(a_pct / e_pct)))


def psi_categorical(expected: pd.Series, actual: pd.Series, eps: float = 1e-4) -> float:
    if len(expected) == 0 or len(actual) == 0:
        return float("nan")
    cats = sorted(set(expected.dropna()) | set(actual.dropna()))
    e = np.clip(expected.value_counts(normalize=True).reindex(cats, fill_value=0).to_numpy(), eps, None)
    a = np.clip(actual.value_counts(normalize=True).reindex(cats, fill_value=0).to_numpy(), eps, None)
    return float(np.sum((a - e) * np.log(a / e)))


def ks_test(expected, actual) -> tuple[float, float]:
    if len(expected) == 0 or len(actual) == 0:
        return float("nan"), float("nan")
    res = ks_2samp(np.asarray(expected, float), np.asarray(actual, float))
    return float(res.statistic), float(res.pvalue)


def drift_status(value: float) -> str:
    if value is None or np.isnan(value):
        return "insufficient_data"
    if value < PSI_THRESHOLDS["monitor"]:
        return "stable"
    if value < PSI_THRESHOLDS["significant"]:
        return "monitor"
    return "significant"


def auc_score(scores, bad) -> float:
    """Probability that a good loan scores higher than a bad loan (higher score = safer)."""
    s = np.asarray(scores, dtype=float)
    y = np.asarray(bad, dtype=int)
    keep = ~np.isnan(s)
    s, y = s[keep], y[keep]
    n_bad, n_good = int(y.sum()), int((1 - y).sum())
    if n_bad == 0 or n_good == 0:
        return float("nan")
    ranks = rankdata(s)
    return float((ranks[y == 0].sum() - n_good * (n_good + 1) / 2) / (n_good * n_bad))


def _baseline(fact_apps: pd.DataFrame, months: list[str], baseline_months: int) -> pd.DataFrame:
    return fact_apps[fact_apps["reporting_month"].isin(months[:baseline_months])]


def score_monitoring(fact_apps, months, baseline_months, model_version="v1.0") -> pd.DataFrame:
    base = _baseline(fact_apps, months, baseline_months)
    base_ar = float(base["approved_flag"].mean())
    rows = []
    for m in months:
        cur = fact_apps[fact_apps["reporting_month"] == m]
        p = psi(base["score"], cur["score"])
        ks, pval = ks_test(base["score"], cur["score"])
        ar = float(cur["approved_flag"].mean()) if len(cur) else np.nan
        rows.append(
            {
                "reporting_month": m,
                "model_version": model_version,
                "n_scored": len(cur),
                "mean_score": float(cur["score"].mean()) if len(cur) else np.nan,
                "p10_score": float(cur["score"].quantile(0.1)) if len(cur) else np.nan,
                "median_score": float(cur["score"].median()) if len(cur) else np.nan,
                "p90_score": float(cur["score"].quantile(0.9)) if len(cur) else np.nan,
                "psi": p,
                "ks_statistic": ks,
                "ks_pvalue": pval,
                "drift_status": drift_status(p),
                "approval_rate": ar,
                "baseline_approval_rate": base_ar,
                "approval_rate_change_pp": (ar - base_ar) * 100,
                "is_baseline": m in months[:baseline_months],
            }
        )
    return pd.DataFrame(rows)


def feature_drift(fact_apps, months, baseline_months) -> pd.DataFrame:
    base = _baseline(fact_apps, months, baseline_months)
    rows = []
    for m in months:
        cur = fact_apps[fact_apps["reporting_month"] == m]
        for f in NUMERIC_FEATURES:
            v = psi(base[f], cur[f])
            rows.append(
                {
                    "reporting_month": m,
                    "feature": f,
                    "kind": "numeric",
                    "psi": v,
                    "status": drift_status(v),
                    "missing_rate": float(cur[f].isna().mean()) if len(cur) else np.nan,
                }
            )
        for f in CATEGORICAL_FEATURES:
            v = psi_categorical(base[f], cur[f])
            rows.append(
                {
                    "reporting_month": m,
                    "feature": f,
                    "kind": "categorical",
                    "psi": v,
                    "status": drift_status(v),
                    "missing_rate": float(cur[f].isna().mean()) if len(cur) else np.nan,
                }
            )
    return pd.DataFrame(rows)


def segment_stability(
    fact_apps, months, baseline_months, dims=MONITORING_DIMENSIONS, min_n=MIN_SEGMENT_N
) -> pd.DataFrame:
    """Per segment and month: score PSI and approval rate against the segment's own baseline."""
    base = _baseline(fact_apps, months, baseline_months)
    rows = []
    for dim in dims:
        base_groups = dict(tuple(base.groupby(dim)))
        for (m, group), cur in fact_apps.groupby(["reporting_month", dim]):
            b = base_groups.get(group)
            enough = b is not None and len(b) >= min_n and len(cur) >= min_n
            rows.append(
                {
                    "reporting_month": m,
                    "dimension": dim,
                    "group": group,
                    "n_scored": len(cur),
                    "mean_score": float(cur["score"].mean()),
                    "baseline_mean_score": float(b["score"].mean()) if b is not None else np.nan,
                    "psi": psi(b["score"], cur["score"], bins=SEGMENT_PSI_BINS) if enough else np.nan,
                    "ks_pvalue": ks_test(b["score"], cur["score"])[1] if enough else np.nan,
                    "approval_rate": float(cur["approved_flag"].mean()),
                    "baseline_approval_rate": float(b["approved_flag"].mean()) if b is not None else np.nan,
                }
            )
    out = pd.DataFrame(rows)
    out["drift_status"] = out["psi"].map(drift_status)
    return out.sort_values(["reporting_month", "dimension", "group"]).reset_index(drop=True)


def cohort_performance(fact_loans: pd.DataFrame, months: list[str]) -> pd.DataFrame:
    """Bad rate and AUC by disbursement month, for cohorts with 3 months of history."""
    rows = []
    for m in months:
        c = fact_loans[fact_loans["disbursement_month"] == m]
        matured = bool(len(c)) and bool(c["matured_3m"].all())
        both = c[c["score_challenger"].notna()]
        rows.append(
            {
                "cohort_month": m,
                "loans": len(c),
                "matured": matured,
                "bad_rate_3m": float(c["bad_3m"].mean()) if matured else np.nan,
                "auc_champion": auc_score(c["score"], c["bad_3m"]) if matured else np.nan,
                "auc_challenger": auc_score(both["score_challenger"], both["bad_3m"])
                if matured and len(both)
                else np.nan,
            }
        )
    return pd.DataFrame(rows)


def segment_performance(fact_loans, months, baseline_months, dims=MONITORING_DIMENSIONS):
    """Bad rate and AUC per segment: baseline cohorts vs the six most recent matured cohorts."""
    matured = fact_loans[fact_loans["matured_3m"] == 1]
    mat_months = sorted(matured["disbursement_month"].unique())
    base_m = set(months[:baseline_months])
    recent_m = set(mat_months[-6:]) - base_m
    rows = []
    for dim in dims:
        for period, ms in (("baseline", base_m), ("recent", recent_m)):
            sub = matured[matured["disbursement_month"].isin(ms)]
            for group, g in sub.groupby(dim):
                rows.append(
                    {
                        "dimension": dim,
                        "group": group,
                        "period": period,
                        "loans": len(g),
                        "bad_rate_3m": float(g["bad_3m"].mean()),
                        "auc": auc_score(g["score"], g["bad_3m"]) if len(g) >= MIN_SEGMENT_N else np.nan,
                    }
                )
    return pd.DataFrame(rows)


def champion_challenger(fact_apps, cohort_perf, threshold: float) -> pd.DataFrame:
    both = fact_apps[fact_apps["score_challenger"].notna()]
    rows = []
    for m, g in both.groupby("reporting_month"):
        champ_ok = g["score"] >= threshold
        chall_ok = g["score_challenger"] >= threshold
        rows.append(
            {
                "reporting_month": m,
                "n_scored_both": len(g),
                "mean_score_champion": float(g["score"].mean()),
                "mean_score_challenger": float(g["score_challenger"].mean()),
                "approval_rate_champion": float(champ_ok.mean()),
                "approval_rate_challenger": float(chall_ok.mean()),
                "decision_agreement": float((champ_ok == chall_ok).mean()),
            }
        )
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    perf = cohort_perf.rename(columns={"cohort_month": "reporting_month"})[
        ["reporting_month", "auc_champion", "auc_challenger", "bad_rate_3m"]
    ]
    return out.merge(perf, on="reporting_month", how="left")
