"""Single source of truth for metric definitions, labels and alert thresholds.

Every module (pipeline, API, reports, dashboard) imports from here, so a metric means the same
thing everywhere. ``docs/metrics_dictionary.md`` is generated from this file with
``uv run python -m src.utils.definitions``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class MetricDefinition:
    name: str
    plain_english: str
    formula: str
    why_it_matters: str
    unit: str


METRICS: dict[str, MetricDefinition] = {
    m.name: m
    for m in [
        MetricDefinition(
            "financed_volume",
            "Total money lent out (disbursed) during the month.",
            "sum(principal) for loans with disbursement_date in the month",
            "Shows how fast the loan book is growing.",
            "USD",
        ),
        MetricDefinition(
            "approval_rate",
            "Share of decided applications that were approved.",
            "approved applications / (approved + declined applications) in the month",
            "A sudden drop or jump usually means the applicant mix or the score has changed.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "decline_rate",
            "Share of decided applications that were declined.",
            "1 - approval_rate",
            "Mirror of approval rate; useful for partner conversations.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "repeat_borrowing_rate",
            "Share of loans disbursed in the month that went to a borrower who had a loan before.",
            "loans with loan_sequence > 1 / loans disbursed in the month",
            "Repeat borrowing signals customer satisfaction and a known repayment history.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "repayment_rate",
            "How much of the money due in the month has been collected (as of the data cut-off).",
            "sum(amount_paid) / sum(amount_due) for instalments with due_date in the month",
            "The simplest health check on collections.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "average_loan_size",
            "Average principal of loans disbursed in the month.",
            "financed_volume / loans disbursed",
            "Tracks whether the business is moving to bigger or smaller tickets.",
            "USD",
        ),
        MetricDefinition(
            "active_portfolio_count",
            "Number of loans still open (money outstanding, not written off) at month end.",
            "count(loans in the month-end snapshot)",
            "The size of the book that collections and risk teams look after.",
            "loans",
        ),
        MetricDefinition(
            "portfolio_at_risk",
            "PAR30: share of outstanding balance on loans more than 30 days past due.",
            "sum(outstanding_balance where dpd > 30) / sum(outstanding_balance) at month end",
            "The headline credit-quality number for a lending book.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "dpd",
            "Days past due: days since the oldest unpaid instalment fell due.",
            "month_end_date - due_date(oldest unpaid instalment); 0 if nothing is overdue",
            "Everything in delinquency monitoring is built on DPD.",
            "days",
        ),
        MetricDefinition(
            "dpd_bucket",
            "DPD grouped into bands: current, 1-30, 31-60, 61-90, 90+.",
            "current: dpd = 0; 1-30; 31-60; 61-90; 90+: dpd > 90",
            "Buckets make movement through delinquency easy to track.",
            "label",
        ),
        MetricDefinition(
            "roll_rate",
            "Share of loans in a DPD bucket last month that moved to a worse bucket this month.",
            "loans in bucket B last month now in a worse bucket (or written off) / loans in B",
            "Roll rates are an early warning: they rise before losses do.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "cure_rate",
            "Share of delinquent loans last month that are back to current this month.",
            "loans in bucket B (B != current) last month now current / loans in B",
            "Shows how effective collections are.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "write_off",
            "Balance removed from the book because it is judged unrecoverable.",
            f"outstanding balance of a loan when dpd first exceeds {120} days",
            "Write-offs are realised credit losses.",
            "USD",
        ),
        MetricDefinition(
            "recovery_rate",
            "Share of written-off money later collected.",
            "cumulative recoveries / cumulative write-offs (to date)",
            "Recoveries reduce the true cost of losses.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "net_loss",
            "Write-offs minus recoveries in the month.",
            "write_offs - recoveries",
            "The real money lost in the month.",
            "USD",
        ),
        MetricDefinition(
            "net_loss_trend",
            "Three-month rolling average of net loss.",
            "mean(net_loss over the last 3 months)",
            "Smooths out lumpy write-offs so the direction is clear.",
            "USD",
        ),
        MetricDefinition(
            "delinquent_balance_share",
            "Share of outstanding balance that is at least 1 day past due.",
            "sum(outstanding_balance where dpd > 0) / sum(outstanding_balance)",
            "Wider than PAR30 - catches problems at the very first missed payment.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "score_drift",
            "Population Stability Index (PSI) comparing this month's scores with the baseline.",
            "sum((actual% - expected%) * ln(actual% / expected%)) over 10 baseline score deciles",
            "If the scored population changes, the model's approvals and risk change too. "
            "Below 0.10 stable, 0.10-0.25 monitor, above 0.25 significant shift.",
            "index",
        ),
        MetricDefinition(
            "ks_statistic",
            "Kolmogorov-Smirnov statistic: biggest gap between baseline and current score curves.",
            "max |CDF_baseline(s) - CDF_current(s)| (scipy.stats.ks_2samp)",
            "A second, test-based view of drift; comes with a p-value.",
            "0-1",
        ),
        MetricDefinition(
            "auc",
            "How well the score separates loans that went bad from loans that did not.",
            "P(score of a good loan > score of a bad loan); bad = DPD > 30 within 3 months",
            "0.5 is a coin flip, 1.0 is perfect. A falling AUC means the model is weakening.",
            "0-1",
        ),
        MetricDefinition(
            "approval_ratio",
            "Fairness check: a group's approval rate divided by the highest group's rate.",
            "approval_rate(group) / max(approval_rate of groups with >= 30 applications)",
            "Below 0.80 (the 'four-fifths' rule of thumb) the group is flagged for review. "
            "Descriptive only - it is not proof of bias.",
            "ratio 0-1",
        ),
        MetricDefinition(
            "alert_threshold",
            "The level a metric must cross before an early-warning alert is raised.",
            "see ALERT_THRESHOLDS in src/utils/definitions.py",
            "Thresholds turn monitoring numbers into decisions about who should act.",
            "varies",
        ),
    ]
}

# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------
DPD_BUCKETS: list[str] = ["current", "1-30", "31-60", "61-90", "90+"]
WRITE_OFF_DPD = 120
PAR_DAYS = 30

ALLOWED_LABELS: dict[str, set[str]] = {
    "area_type": {"urban", "rural"},
    "clinic_size_band": {"small", "medium", "large"},
    "business_type": {"clinic", "pharmacy"},
    "partner_channel": {"distributor", "pharmacy_network", "direct", "ngo_programme"},
    "decision": {"approved", "declined"},
    "repayment_status": {"paid_on_time", "paid_late", "missed"},
    "event_type": {"write_off", "recovery"},
    "model_version": {"v1.0", "v2.0"},
    "model_role": {"champion", "challenger"},
}

FAIRNESS_DIMENSIONS: list[str] = [
    "geography",
    "area_type",
    "clinic_size_band",
    "partner_channel",
    "tenure_band",
]
MONITORING_DIMENSIONS: list[str] = [
    "partner_id",
    "geography",
    "area_type",
    "clinic_size_band",
    "partner_channel",
]
TENURE_BANDS: list[str] = ["0-6m", "6-12m", "1-2y", "2y+"]

PSI_THRESHOLDS = {"monitor": 0.10, "significant": 0.25}
FAIRNESS_RATIO_THRESHOLD = 0.80
FAIRNESS_MIN_GROUP_SIZE = 30

ALERT_THRESHOLDS: dict[str, dict[str, float]] = {
    "rising_30dpd": {
        "ratio_vs_trailing_avg": 1.20,
        "high_ratio": 1.50,
        "min_par30": 0.02,
        "trailing_months": 6,
    },
    "writeoff_spike": {
        "ratio_vs_trailing_avg": 2.0,
        "high_ratio": 3.0,
        "trailing_months": 3,
        "min_share_of_outstanding": 0.004,
        "min_count": 3,
    },
    "falling_approval_rate": {"drop_pp_medium": 5.0, "drop_pp_high": 10.0, "trailing_months": 3},
    "score_shift": {
        "psi_medium": 0.10,
        "psi_high": 0.25,
        "segment_psi": 0.25,
        "segment_ks_pvalue": 0.01,
        "segment_min_n": 30,
    },
    "segment_deterioration": {
        "par30_multiple": 2.0,
        "increase_vs_own_baseline_pp": 8.0,
        "high_multiple": 3.0,
        "min_outstanding_share": 0.03,
        "baseline_months": 6,
    },
    "data_quality": {"rejection_rate_low": 0.002, "rejection_rate_medium": 0.01},
}

# Who should act on each alert. This is the feedback loop: every alert points back to a
# team and a layer of the platform.
ALERT_OWNERS: dict[str, dict[str, str]] = {
    "rising_30dpd": {
        "owner": "Credit Risk & Collections",
        "layer": "AI & Analytics",
        "next_step": "Review the collections queue and the most recent approval cohorts; "
        "check whether one partner or segment drives the rise (see segment_deterioration).",
    },
    "writeoff_spike": {
        "owner": "Collections & Finance",
        "layer": "AI & Analytics",
        "next_step": "Confirm the write-offs are genuine, update loss provisions and review "
        "recovery actions on the written-off loans.",
    },
    "falling_approval_rate": {
        "owner": "Credit Risk & Product",
        "layer": "AI & Analytics",
        "next_step": "Check whether the applicant mix or the score changed (see score_shift) "
        "before touching the approval threshold.",
    },
    "score_shift": {
        "owner": "Analytics (Model Monitoring)",
        "layer": "AI & Analytics -> Data Engineering",
        "next_step": "Compare feature drift, confirm with Data Engineering that the inputs are "
        "not broken, then decide whether the shift is real business change or a data issue.",
    },
    "segment_deterioration": {
        "owner": "Credit Risk & Partnerships",
        "layer": "AI & Analytics",
        "next_step": "Open a review with the partner or segment, tighten limits for new "
        "applications from it and prioritise its delinquent loans for collections.",
    },
    "data_quality": {
        "owner": "Data Engineering",
        "layer": "Data Engineering",
        "next_step": "Inspect data/processed/rejected_records.csv and fix the issue at source "
        "so the next run does not drop records.",
    },
}

SEVERITY_ORDER = {"high": 3, "medium": 2, "low": 1}


def assign_dpd_bucket(dpd: pd.Series) -> pd.Series:
    """Map days-past-due numbers to DPD bucket labels."""
    bins = [-np.inf, 0, 30, 60, 90, np.inf]
    return pd.cut(pd.Series(dpd, dtype=float), bins=bins, labels=DPD_BUCKETS).astype(str)


def render_metrics_dictionary() -> str:
    lines = [
        "# Metrics Dictionary",
        "",
        "Generated from `src/utils/definitions.py` (`uv run python -m src.utils.definitions`).",
        "The API, reports and dashboard all use these exact definitions.",
        "",
        "| Metric | Plain English | Formula | Why it matters | Unit |",
        "|---|---|---|---|---|",
    ]
    for m in METRICS.values():
        lines.append(f"| `{m.name}` | {m.plain_english} | `{m.formula}` | {m.why_it_matters} | {m.unit} |")
    lines += ["", "## DPD buckets", "", ", ".join(f"`{b}`" for b in DPD_BUCKETS), ""]
    lines += [
        f"A loan is written off when DPD exceeds {WRITE_OFF_DPD} days.",
        "",
        "## Alert thresholds",
        "",
        "| Alert | Thresholds | Owner | Platform layer | Next step |",
        "|---|---|---|---|---|",
    ]
    for rule, th in ALERT_THRESHOLDS.items():
        o = ALERT_OWNERS[rule]
        th_text = ", ".join(f"{k}={v}" for k, v in th.items())
        lines.append(f"| `{rule}` | {th_text} | {o['owner']} | {o['layer']} | {o['next_step']} |")
    lines += [
        "",
        "## Drift bands (PSI)",
        "",
        f"- below {PSI_THRESHOLDS['monitor']}: stable",
        f"- {PSI_THRESHOLDS['monitor']} to {PSI_THRESHOLDS['significant']}: monitor",
        f"- above {PSI_THRESHOLDS['significant']}: significant shift",
        "",
        "## Fairness flag",
        "",
        f"A group is flagged when its approval ratio is below {FAIRNESS_RATIO_THRESHOLD} and it "
        f"has at least {FAIRNESS_MIN_GROUP_SIZE} applications in the window. The flag starts a "
        "review; it is not a finding of discrimination.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[2] / "docs" / "metrics_dictionary.md"
    out.write_text(render_metrics_dictionary())
    print(f"wrote {out}")
