"""Turn clean tables into reporting tables (PRD 14.3).

Two kinds of output:
- Fact tables - one row per thing, already joined with the segments analysts slice by:
  fact_applications, fact_loans, fact_loan_month, fact_repayments, fact_losses.
- Reporting datasets built from the facts: application_summary, fairness_inputs, alert_inputs.
  (Portfolio, delinquency and score-monitoring summaries are built by src/metrics.)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.utils.definitions import (
    FAIRNESS_DIMENSIONS,
    MONITORING_DIMENSIONS,
    PAR_DAYS,
    TENURE_BANDS,
    assign_dpd_bucket,
)

SEGMENT_COLUMNS = [
    "business_type",
    "country",
    "geography",
    "area_type",
    "clinic_size_band",
    "partner_channel",
    "tenure_band",
]


def month_index(months: pd.Series) -> pd.Series:
    """'2026-03' -> 2026*12 + 3, so month differences are simple subtraction."""
    s = months.astype(str)
    return s.str[:4].astype(int) * 12 + s.str[5:7].astype(int)


def tenure_band(months_on_book: pd.Series) -> pd.Series:
    bins = [-np.inf, 6, 12, 24, np.inf]
    return pd.cut(months_on_book, bins=bins, right=False, labels=TENURE_BANDS).astype(str)


def build_fact_applications(clean: dict[str, pd.DataFrame], challenger: str) -> pd.DataFrame:
    partners = clean["partners"][["partner_id", "partner_name", "partner_channel", "country"]]
    borrowers = clean["borrowers"][
        ["borrower_id", "business_type", "geography", "area_type", "clinic_size_band", "onboarding_date"]
    ]
    apps = clean["applications"].merge(borrowers, on="borrower_id", how="inner")
    apps = apps.merge(partners, on="partner_id", how="left")
    apps["reporting_month"] = apps["application_date"].dt.strftime("%Y-%m")
    tenure_months = (apps["application_date"] - apps["onboarding_date"]).dt.days / 30.44
    apps["tenure_band"] = tenure_band(tenure_months)
    scores = clean["scores"]
    chall = (
        scores.loc[scores["model_version"] == challenger, ["application_id", "score"]]
        .drop_duplicates("application_id")
        .rename(columns={"score": "score_challenger"})
    )
    apps = apps.merge(chall, on="application_id", how="left")
    apps["approved_flag"] = (apps["decision"] == "approved").astype(int)
    return apps.sort_values("application_date").reset_index(drop=True)


def build_fact_loans(clean, fact_apps: pd.DataFrame, last_month: str) -> pd.DataFrame:
    cols = ["application_id", "score", "score_challenger", *SEGMENT_COLUMNS]
    loans = clean["loans"].merge(fact_apps[cols], on="application_id", how="inner")
    loans["disbursement_month"] = loans["disbursement_date"].dt.strftime("%Y-%m")
    loans = loans.sort_values(["borrower_id", "disbursement_date", "loan_id"])
    loans["loan_sequence"] = loans.groupby("borrower_id").cumcount() + 1
    loans["is_repeat"] = (loans["loan_sequence"] > 1).astype(int)

    snaps = clean["delinquency_snapshots"].merge(loans[["loan_id", "disbursement_month"]], on="loan_id")
    snaps["mob"] = month_index(snaps["snapshot_month"]) - month_index(snaps["disbursement_month"])
    max_dpd = snaps.groupby("loan_id")["dpd"].max()
    max_dpd_3m = snaps[snaps["mob"] <= 3].groupby("loan_id")["dpd"].max()

    losses = clean["loss_events"]
    wo = losses[losses["event_type"] == "write_off"].drop_duplicates("loan_id")
    wo = wo.assign(write_off_month=wo["event_date"].dt.strftime("%Y-%m"))
    wo = wo.set_index("loan_id")
    loans["written_off"] = loans["loan_id"].isin(wo.index).astype(int)
    wo_mob = month_index(loans["loan_id"].map(wo["write_off_month"]).fillna("0000-00")) - month_index(
        loans["disbursement_month"]
    )
    written_off_3m = (loans["written_off"] == 1) & (wo_mob <= 3)

    loans["max_dpd"] = loans["loan_id"].map(max_dpd).fillna(0).astype(int)
    loans["ever_30dpd"] = ((loans["max_dpd"] > PAR_DAYS) | (loans["written_off"] == 1)).astype(int)
    loans["bad_3m"] = ((loans["loan_id"].map(max_dpd_3m).fillna(0) > PAR_DAYS) | written_off_3m).astype(int)
    loans["matured_3m"] = (
        month_index(loans["disbursement_month"]) + 3 <= month_index(pd.Series([last_month])).iloc[0]
    ).astype(int)
    return loans.reset_index(drop=True)


def build_fact_loan_month(clean, fact_loans: pd.DataFrame) -> pd.DataFrame:
    cols = ["loan_id", "borrower_id", "partner_id", "disbursement_month", *SEGMENT_COLUMNS]
    flm = clean["delinquency_snapshots"].merge(fact_loans[cols], on="loan_id", how="inner")
    flm["dpd_bucket"] = assign_dpd_bucket(flm["dpd"])
    return flm.sort_values(["snapshot_month", "loan_id"]).reset_index(drop=True)


def build_fact_repayments(clean, fact_loans) -> pd.DataFrame:
    rep = clean["repayments"].merge(fact_loans[["loan_id", "partner_id"]], on="loan_id")
    rep["due_month"] = rep["due_date"].dt.strftime("%Y-%m")
    return rep


def build_fact_losses(clean, fact_loans) -> pd.DataFrame:
    cols = ["loan_id", "partner_id", "partner_channel", "geography", "area_type", "clinic_size_band"]
    losses = clean["loss_events"].merge(fact_loans[cols], on="loan_id")
    losses["event_month"] = losses["event_date"].dt.strftime("%Y-%m")
    return losses


def build_application_summary(fact_apps: pd.DataFrame) -> pd.DataFrame:
    g = fact_apps.groupby(["reporting_month", "partner_id", "partner_name"], as_index=False).agg(
        applications=("application_id", "size"),
        approvals=("approved_flag", "sum"),
        requested_amount=("requested_amount", "sum"),
        mean_score=("score", "mean"),
    )
    g["declines"] = g["applications"] - g["approvals"]
    g["approval_rate"] = g["approvals"] / g["applications"]
    return g


def build_fairness_inputs(fact_apps, fact_loans) -> pd.DataFrame:
    cols = ["application_id", "reporting_month", "decision", "approved_flag", "score", *FAIRNESS_DIMENSIONS]
    out = fact_apps[cols].merge(
        fact_loans[["application_id", "bad_3m", "matured_3m"]], on="application_id", how="left"
    )
    out["matured_3m"] = out["matured_3m"].fillna(0).astype(int)
    out["bad_3m_matured"] = (out["bad_3m"].fillna(0) * out["matured_3m"]).astype(int)
    return out


def build_alert_inputs(fact_apps, fact_loan_month, dims=MONITORING_DIMENSIONS) -> pd.DataFrame:
    """Month x segment panel of the numbers the early-warning rules look at."""
    flm = fact_loan_month.assign(
        par30_balance=np.where(fact_loan_month["dpd"] > PAR_DAYS, fact_loan_month["outstanding_balance"], 0.0)
    )
    total = flm.groupby("snapshot_month")["outstanding_balance"].sum()
    frames = []
    for dim in dims:
        a = fact_apps.groupby(["reporting_month", dim], as_index=False).agg(
            applications=("application_id", "size"),
            approvals=("approved_flag", "sum"),
            mean_score=("score", "mean"),
        )
        a = a.rename(columns={"reporting_month": "month", dim: "group"})
        b = flm.groupby(["snapshot_month", dim], as_index=False).agg(
            active_loans=("loan_id", "nunique"),
            outstanding_balance=("outstanding_balance", "sum"),
            par30_balance=("par30_balance", "sum"),
        )
        b = b.rename(columns={"snapshot_month": "month", dim: "group"})
        m = a.merge(b, on=["month", "group"], how="outer")
        m.insert(1, "dimension", dim)
        frames.append(m)
    panel = pd.concat(frames, ignore_index=True)
    for col in ("applications", "approvals", "active_loans", "outstanding_balance", "par30_balance"):
        panel[col] = panel[col].fillna(0)
    panel["approval_rate"] = np.where(
        panel["applications"] > 0, panel["approvals"] / panel["applications"].clip(lower=1), np.nan
    )
    panel["par30"] = np.where(
        panel["outstanding_balance"] > 0,
        panel["par30_balance"] / panel["outstanding_balance"].clip(lower=1e-9),
        np.nan,
    )
    panel["outstanding_share"] = panel["outstanding_balance"] / panel["month"].map(total).fillna(np.inf)
    return panel.sort_values(["month", "dimension", "group"]).reset_index(drop=True)


def build_reporting_tables(
    clean: dict[str, pd.DataFrame], months: list[str], challenger: str = "v2.0"
) -> dict[str, pd.DataFrame]:
    """Build facts for the reporting window.

    Loans disbursed before the window are kept (they are part of the book on day one), but
    applications, snapshots, repayments and losses are limited to the reporting months.
    """
    all_apps = build_fact_applications(clean, challenger)
    fact_apps = all_apps[all_apps["reporting_month"].isin(months)].reset_index(drop=True)
    fact_loans = build_fact_loans(clean, all_apps, months[-1])
    fact_loan_month = build_fact_loan_month(clean, fact_loans)
    fact_loan_month = fact_loan_month[fact_loan_month["snapshot_month"].isin(months)]
    fact_repayments = build_fact_repayments(clean, fact_loans)
    fact_losses = build_fact_losses(clean, fact_loans)
    return {
        "fact_applications": fact_apps,
        "fact_loans": fact_loans,
        "fact_loan_month": fact_loan_month.reset_index(drop=True),
        "fact_repayments": fact_repayments[fact_repayments["due_month"].isin(months)].reset_index(drop=True),
        "fact_losses": fact_losses[fact_losses["event_month"].isin(months)].reset_index(drop=True),
        "application_summary": build_application_summary(fact_apps),
        "fairness_inputs": build_fairness_inputs(fact_apps, fact_loans),
        "alert_inputs": build_alert_inputs(fact_apps, fact_loan_month),
    }
