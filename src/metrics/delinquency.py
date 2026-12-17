"""Delinquency and loss monitoring (PRD 14.5): DPD buckets, roll rates, write-offs, recoveries."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.metrics.portfolio import portfolio_at_risk
from src.utils.definitions import DPD_BUCKETS

BUCKET_ORDER = {"closed": -1, **{b: i for i, b in enumerate(DPD_BUCKETS)}, "write_off": len(DPD_BUCKETS)}


def bucket_distribution(fact_loan_month: pd.DataFrame, months: list[str]) -> pd.DataFrame:
    """Loans and balance in each DPD bucket at each month end."""
    g = fact_loan_month.groupby(["snapshot_month", "dpd_bucket"]).agg(
        loans=("loan_id", "nunique"), balance=("outstanding_balance", "sum")
    )
    idx = pd.MultiIndex.from_product([months, DPD_BUCKETS], names=["snapshot_month", "dpd_bucket"])
    g = g.reindex(idx, fill_value=0).reset_index()
    totals = g.groupby("snapshot_month")["balance"].transform("sum")
    g["balance_share"] = np.where(totals > 0, g["balance"] / totals.where(totals > 0, 1), 0.0)
    return g.rename(columns={"snapshot_month": "reporting_month", "dpd_bucket": "bucket"})


def _next_month(months: pd.Series) -> pd.Series:
    return (pd.PeriodIndex(months, freq="M") + 1).astype(str)


def roll_rates(fact_loan_month: pd.DataFrame, fact_losses: pd.DataFrame) -> pd.DataFrame:
    """For each month: of loans in bucket B last month, how many rolled worse or cured.

    A loan missing from this month's snapshot was either written off (counts as a roll to the
    worst state) or paid off ("closed").
    """
    cur = fact_loan_month[["loan_id", "snapshot_month", "dpd_bucket"]]
    last_month = cur["snapshot_month"].max()
    prev = cur[cur["snapshot_month"] < last_month].rename(columns={"dpd_bucket": "from_bucket"})
    prev = prev.assign(reporting_month=_next_month(prev["snapshot_month"]))
    nxt = cur.rename(columns={"snapshot_month": "reporting_month", "dpd_bucket": "to_bucket"})
    merged = prev.merge(nxt, on=["loan_id", "reporting_month"], how="left")

    wo = fact_losses.loc[fact_losses["event_type"] == "write_off", ["loan_id", "event_month"]]
    wo = wo.rename(columns={"event_month": "reporting_month"}).assign(written_off=True)
    merged = merged.merge(wo, on=["loan_id", "reporting_month"], how="left")
    merged["to_bucket"] = merged["to_bucket"].where(
        merged["to_bucket"].notna(),
        np.where(merged["written_off"].fillna(False).astype(bool), "write_off", "closed"),
    )
    merged["rolled_forward"] = merged["to_bucket"].map(BUCKET_ORDER) > merged["from_bucket"].map(BUCKET_ORDER)
    merged["cured"] = (merged["to_bucket"] == "current") & (merged["from_bucket"] != "current")
    out = merged.groupby(["reporting_month", "from_bucket"], as_index=False).agg(
        loans_from=("loan_id", "size"),
        rolled_forward=("rolled_forward", "sum"),
        cured=("cured", "sum"),
    )
    out["roll_rate"] = out["rolled_forward"] / out["loans_from"]
    out["cure_rate"] = np.where(out["from_bucket"] == "current", np.nan, out["cured"] / out["loans_from"])
    nxt_label = {
        b: (DPD_BUCKETS[i + 1] if i + 1 < len(DPD_BUCKETS) else "write_off")
        for i, b in enumerate(DPD_BUCKETS)
    }
    out.insert(2, "to_bucket", out["from_bucket"].map(nxt_label))
    out["order"] = out["from_bucket"].map(BUCKET_ORDER)
    return out.sort_values(["reporting_month", "order"]).drop(columns="order").reset_index(drop=True)


def delinquency_summary(
    fact_loan_month: pd.DataFrame, fact_losses: pd.DataFrame, months: list[str]
) -> pd.DataFrame:
    losses = fact_losses.pivot_table(
        index="event_month", columns="event_type", values="amount", aggfunc="sum", fill_value=0.0
    )
    wo_count = fact_losses[fact_losses["event_type"] == "write_off"].groupby("event_month").size()
    rows = []
    for m in months:
        snap = fact_loan_month[fact_loan_month["snapshot_month"] == m]
        bal, dpd = snap["outstanding_balance"], snap["dpd"]
        total = float(bal.sum())
        write_offs = float(losses.at[m, "write_off"]) if m in losses.index and "write_off" in losses else 0.0
        recoveries = float(losses.at[m, "recovery"]) if m in losses.index and "recovery" in losses else 0.0
        rows.append(
            {
                "reporting_month": m,
                "active_loans": int(snap["loan_id"].nunique()),
                "outstanding_balance": total,
                "delinquent_balance_share": float(bal[dpd > 0].sum() / total) if total else np.nan,
                "par30": portfolio_at_risk(dpd, bal, 30),
                "par60": portfolio_at_risk(dpd, bal, 60),
                "par90": portfolio_at_risk(dpd, bal, 90),
                "write_offs": write_offs,
                "write_off_count": int(wo_count.get(m, 0)),
                "recoveries": recoveries,
                "net_loss": write_offs - recoveries,
            }
        )
    df = pd.DataFrame(rows)
    df["net_loss_rate"] = np.where(
        df["outstanding_balance"] > 0, df["net_loss"] / df["outstanding_balance"].clip(lower=1e-9), np.nan
    )
    df["net_loss_trend_3m"] = df["net_loss"].rolling(3, min_periods=1).mean()
    df["cumulative_write_offs"] = df["write_offs"].cumsum()
    df["cumulative_recoveries"] = df["recoveries"].cumsum()
    df["cumulative_recovery_rate"] = np.where(
        df["cumulative_write_offs"] > 0,
        df["cumulative_recoveries"] / df["cumulative_write_offs"].clip(lower=1e-9),
        np.nan,
    )
    return df
