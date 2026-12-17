"""Read-side service layer: turns the pipeline's SQLite tables into API-ready dictionaries.

The API and the Streamlit dashboard both use this class, so they always show the same numbers.
The store notices when the pipeline rewrites the database and reloads automatically.
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd

from src.metrics.fairness import FAIRNESS_LIMITATIONS
from src.utils.definitions import (
    FAIRNESS_DIMENSIONS,
    FAIRNESS_MIN_GROUP_SIZE,
    FAIRNESS_RATIO_THRESHOLD,
    SEVERITY_ORDER,
)


class DataNotReadyError(RuntimeError):
    """The pipeline has not been run yet, so there is nothing to serve."""


class MonthNotFoundError(LookupError):
    pass


def py(value):
    """numpy/pandas scalars -> plain Python, NaN -> None, floats rounded to 4 dp (JSON-safe)."""
    if value is None:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float):
        return None if np.isnan(value) else round(value, 4)
    return value


def records(df: pd.DataFrame) -> list[dict]:
    return [{k: py(v) for k, v in row.items()} for row in df.to_dict(orient="records")]


class AnalyticsStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._cache: dict[str, pd.DataFrame] = {}
        self._mtime: float | None = None
        self._lock = threading.Lock()

    # -- raw access ---------------------------------------------------------
    def _refresh(self) -> None:
        if not self.db_path.exists():
            raise DataNotReadyError(
                f"No database at {self.db_path}. Run the pipeline first: `make pipeline`."
            )
        mtime = self.db_path.stat().st_mtime
        if mtime != self._mtime:
            self._cache.clear()
            self._mtime = mtime

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(f"{self.db_path.resolve().as_uri()}?mode=ro", uri=True)

    def table(self, name: str) -> pd.DataFrame:
        with self._lock:
            self._refresh()
            if name not in self._cache:
                with closing(self._connect()) as con:
                    self._cache[name] = pd.read_sql(f'SELECT * FROM "{name}"', con)
            return self._cache[name]

    def table_counts(self) -> dict[str, int]:
        with self._lock:
            self._refresh()
            with closing(self._connect()) as con:
                names = [
                    r[0]
                    for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                ]
                return {n: con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}

    # -- months -------------------------------------------------------------
    def months(self) -> list[str]:
        return sorted(self.table("portfolio_summary")["reporting_month"].tolist())

    def resolve_month(self, month: str | None) -> str:
        months = self.months()
        if month is None:
            return months[-1]
        if month not in months:
            raise MonthNotFoundError(f"No data for month {month}. Available: {months[0]} to {months[-1]}.")
        return month

    def _row(self, table: str, month: str) -> pd.Series:
        df = self.table(table)
        return df[df["reporting_month"] == month].iloc[0]

    # -- endpoints ----------------------------------------------------------
    def health(self) -> dict:
        counts = self.table_counts()
        run = self.table("pipeline_runs").iloc[-1]
        months = self.months()
        return {
            "database": str(self.db_path.name),
            "latest_month": months[-1],
            "months_available": len(months),
            "last_pipeline_run": run["run_at"],
            "tables": counts,
        }

    def portfolio_summary(self, month: str | None = None) -> dict:
        month = self.resolve_month(month)
        p = self.table("portfolio_summary").set_index("reporting_month")
        cur = p.loc[month]
        months = self.months()
        i = months.index(month)
        prev = p.loc[months[i - 1]] if i > 0 else None

        def diff(col: str, scale: float = 1.0):
            if prev is None or pd.isna(cur[col]) or pd.isna(prev[col]):
                return None
            return round(float(cur[col] - prev[col]) * scale, 4)

        out = {"reporting_month": month, **{k: py(v) for k, v in cur.items()}}
        out["change_vs_previous_month"] = {
            "financed_volume": diff("financed_volume"),
            "approval_rate_pp": diff("approval_rate", 100),
            "repayment_rate_pp": diff("repayment_rate", 100),
            "portfolio_at_risk_30_pp": diff("portfolio_at_risk_30", 100),
            "active_portfolio_count": diff("active_portfolio_count"),
        }
        return out

    def delinquency_summary(self, month: str | None = None) -> dict:
        month = self.resolve_month(month)
        d = self._row("delinquency_summary", month)
        b = self.table("dpd_buckets")
        r = self.table("roll_rates")
        out = {k: py(v) for k, v in d.items()}
        out["dpd_buckets"] = records(
            b[b["reporting_month"] == month][["bucket", "loans", "balance", "balance_share"]]
        )
        out["roll_rates"] = records(
            r[r["reporting_month"] == month][
                ["from_bucket", "to_bucket", "loans_from", "roll_rate", "cure_rate"]
            ]
        )
        return out

    def monitoring_summary(self, month: str | None = None, top_segments: int = 10) -> dict:
        month = self.resolve_month(month)
        sm = self._row("score_monitoring", month)
        run = self.table("pipeline_runs").iloc[-1]
        months = self.months()
        baseline = months[: int(run["baseline_months"])]
        fd = self.table("feature_drift")
        ss = self.table("segment_stability")
        ss = ss[ss["reporting_month"] == month].sort_values("psi", ascending=False, na_position="last")
        cc = self.table("champion_challenger")
        cc_row = cc[cc["reporting_month"] == month]
        champ = None
        if len(cc_row):
            c = cc_row.iloc[0]
            matured = cc.dropna(subset=["auc_champion"])
            champ = {
                "champion_version": run["champion_model_version"],
                "challenger_version": run["challenger_model_version"],
                **{
                    k: py(c[k])
                    for k in (
                        "n_scored_both",
                        "mean_score_champion",
                        "mean_score_challenger",
                        "approval_rate_champion",
                        "approval_rate_challenger",
                        "decision_agreement",
                    )
                },
                "matured_cohorts": len(matured),
                "avg_auc_champion": py(matured["auc_champion"].mean()) if len(matured) else None,
                "avg_auc_challenger": py(matured["auc_challenger"].mean()) if len(matured) else None,
            }
        v = self.table("validation_summary")
        return {
            "reporting_month": month,
            "model_version": sm["model_version"],
            "baseline_period": f"{baseline[0]} to {baseline[-1]}",
            "score": {
                k: py(sm[k])
                for k in (
                    "n_scored",
                    "mean_score",
                    "p10_score",
                    "median_score",
                    "p90_score",
                    "psi",
                    "ks_statistic",
                    "ks_pvalue",
                    "drift_status",
                )
            },
            "approval_rate": py(sm["approval_rate"]),
            "baseline_approval_rate": py(sm["baseline_approval_rate"]),
            "approval_rate_change_pp": py(sm["approval_rate_change_pp"]),
            "feature_drift": records(
                fd[fd["reporting_month"] == month][["feature", "kind", "psi", "status"]]
            ),
            "segment_stability": records(
                ss.head(top_segments)[
                    [
                        "dimension",
                        "group",
                        "n_scored",
                        "mean_score",
                        "baseline_mean_score",
                        "psi",
                        "ks_pvalue",
                        "drift_status",
                        "approval_rate",
                        "baseline_approval_rate",
                    ]
                ]
            ),
            "champion_challenger": champ,
            "data_quality": {
                "tables_checked": len(v),
                "rows_in": int(v["rows_in"].sum()),
                "rows_rejected": int(v["rows_rejected"].sum()),
                "rows_corrected": int(v["rows_corrected"].sum()),
                "rejection_rate": py(float(v["rows_rejected"].sum() / v["rows_in"].sum())),
            },
        }

    def fairness_summary(self, month: str | None = None, dimension: str | None = None) -> dict:
        month = self.resolve_month(month)
        f = self.table("fairness_summary")
        f = f[f["reporting_month"] == month]
        run = self.table("pipeline_runs").iloc[-1]
        dims = [dimension] if dimension else FAIRNESS_DIMENSIONS
        results = []
        for dim in dims:
            g = f[f["dimension"] == dim].sort_values("approval_rate", ascending=False)
            g = g.assign(small_sample=g["small_sample"].astype(bool), flag=g["flag"].astype(bool))
            results.append(
                {
                    "dimension": dim,
                    "flagged_groups": g.loc[g["flag"], "group"].tolist(),
                    "groups": records(
                        g[
                            [
                                "group",
                                "applications",
                                "approval_rate",
                                "approval_ratio_vs_highest",
                                "approval_gap_vs_overall_pp",
                                "mean_score",
                                "matured_loans",
                                "bad_rate_3m",
                                "small_sample",
                                "flag",
                            ]
                        ]
                    ),
                }
            )
        return {
            "reporting_month": month,
            "window_start": str(f["window_start"].iloc[0]),
            "window_months": int(run["fairness_window_months"]),
            "ratio_threshold": FAIRNESS_RATIO_THRESHOLD,
            "min_group_size": FAIRNESS_MIN_GROUP_SIZE,
            "flagged_count": sum(len(r["flagged_groups"]) for r in results),
            "dimensions": results,
            "limitations": FAIRNESS_LIMITATIONS,
        }

    def alerts(self, month: str | None = None, severity: str | None = None) -> dict:
        month = self.resolve_month(month)
        a = self.table("alerts")
        a = a[a["reporting_month"] == month]
        if severity:
            a = a[a["severity"] == severity]
        a = (
            a.assign(rank=a["severity"].map(SEVERITY_ORDER))
            .sort_values("rank", ascending=False)
            .drop(columns="rank")
        )
        return {
            "reporting_month": month,
            "count": len(a),
            "by_severity": {s: int((a["severity"] == s).sum()) for s in ("high", "medium", "low")},
            "alerts": records(a),
        }
