"""Descriptive fairness checks (PRD 14.7).

For each group (rural vs urban, clinic size band, geography, partner channel, borrower tenure)
we compare approval rates, average scores and repayment outcomes.

This is DESCRIPTIVE. A gap in approval rates is a prompt to investigate, not proof of bias:
groups can differ in genuine repayment risk. That is why the bad rate sits next to the
approval rate - if a group is approved less often AND repays just as well, that gap matters most.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.utils.definitions import (
    FAIRNESS_DIMENSIONS,
    FAIRNESS_MIN_GROUP_SIZE,
    FAIRNESS_RATIO_THRESHOLD,
)

FAIRNESS_LIMITATIONS = [
    "Descriptive only: differences between groups are reported, not explained. They are a "
    "starting point for review, not evidence of discrimination.",
    "Repayment outcomes are only seen for approved applicants, so the bad rate says nothing "
    "about how declined applicants would have repaid (selection bias).",
    "Bad rate uses loans with at least 3 months of history; recent months have fewer such loans.",
    "Groups with fewer than 30 applications are shown but never flagged - their rates are noisy.",
    "The 0.80 approval-ratio line is a rule of thumb (the 'four-fifths rule'), not a legal test.",
    "Data is synthetic. Protected characteristics (gender, ethnicity, religion) are not in the data "
    "and must never be used for scoring; geography and area type can act as proxies, which is why "
    "they are monitored here.",
]


def group_comparison(
    df: pd.DataFrame,
    dimension: str,
    min_group_size: int = FAIRNESS_MIN_GROUP_SIZE,
    ratio_threshold: float = FAIRNESS_RATIO_THRESHOLD,
) -> pd.DataFrame:
    """Compare groups within one dimension. Needs columns: application_id, approved_flag,
    score, matured_3m, bad_3m_matured and the dimension column."""
    g = df.groupby(dimension).agg(
        applications=("application_id", "size"),
        approvals=("approved_flag", "sum"),
        mean_score=("score", "mean"),
        matured_loans=("matured_3m", "sum"),
        bad_loans=("bad_3m_matured", "sum"),
    )
    g["approval_rate"] = g["approvals"] / g["applications"]
    eligible = g["applications"] >= min_group_size
    reference = g.loc[eligible, "approval_rate"].max() if eligible.any() else np.nan
    overall = g["approvals"].sum() / g["applications"].sum()
    g["approval_ratio_vs_highest"] = g["approval_rate"] / reference
    g["approval_gap_vs_overall_pp"] = (g["approval_rate"] - overall) * 100
    g["bad_rate_3m"] = np.where(
        g["matured_loans"] > 0, g["bad_loans"] / g["matured_loans"].clip(lower=1), np.nan
    )
    g["small_sample"] = ~eligible
    g["flag"] = eligible & (g["approval_ratio_vs_highest"] < ratio_threshold)
    g = g.reset_index().rename(columns={dimension: "group"})
    g.insert(0, "dimension", dimension)
    return g


def fairness_summary(fairness_inputs: pd.DataFrame, months: list[str], window: int = 6) -> pd.DataFrame:
    """Group comparison for every month, using the trailing `window` months of applications."""
    frames = []
    for i, m in enumerate(months):
        win = months[max(0, i - window + 1) : i + 1]
        sub = fairness_inputs[fairness_inputs["reporting_month"].isin(win)]
        if sub.empty:
            continue
        for dim in FAIRNESS_DIMENSIONS:
            g = group_comparison(sub, dim)
            g.insert(0, "window_start", win[0])
            g.insert(0, "reporting_month", m)
            frames.append(g)
    return pd.concat(frames, ignore_index=True)


def describe_flag(row: pd.Series, reference_bad_rate: float | None) -> str:
    """Plain-English note for a flagged group."""
    base = (
        f"{row['group']} applicants are approved at {row['approval_rate']:.0%}, "
        f"{row['approval_ratio_vs_highest']:.2f}x the highest group in {row['dimension']}."
    )
    if reference_bad_rate is None or np.isnan(row["bad_rate_3m"]) or np.isnan(reference_bad_rate):
        return base + " Not enough matured loans to compare repayment."
    if row["bad_rate_3m"] > reference_bad_rate * 1.2:
        return base + (
            f" Their bad rate is also higher ({row['bad_rate_3m']:.1%} vs "
            f"{reference_bad_rate:.1%}), so the gap is consistent with risk - still review."
        )
    return base + (
        f" Their bad rate is no higher ({row['bad_rate_3m']:.1%} vs {reference_bad_rate:.1%}), "
        "so the gap is NOT explained by repayment - priority review."
    )
