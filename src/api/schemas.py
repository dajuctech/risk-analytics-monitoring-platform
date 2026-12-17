"""Response schemas. These are the API's contract: every endpoint returns exactly these shapes,
and FastAPI publishes them at /docs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["high", "medium", "low"]
FairnessDimension = Literal["geography", "area_type", "clinic_size_band", "partner_channel", "tenure_band"]


class ErrorResponse(BaseModel):
    detail: str
    request_id: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    version: str
    database: str
    latest_month: str | None = None
    months_available: int = 0
    last_pipeline_run: str | None = None
    tables: dict[str, int] = Field(default_factory=dict)
    uptime_seconds: float
    requests_served: int
    request_errors: int


class MonthsResponse(BaseModel):
    months: list[str]
    latest_month: str


class PortfolioSummary(BaseModel):
    reporting_month: str = Field(examples=["2026-10"])
    financed_volume: float = Field(description="Principal disbursed in the month (USD)")
    approval_rate: float | None
    repayment_rate: float | None
    active_portfolio_count: int
    top_risk_flag: str = Field(description="Most important early-warning alert this month, or 'none'")
    applications: int
    approvals: int
    declines: int
    decline_rate: float | None
    loans_disbursed: int
    average_loan_size: float | None
    repeat_borrowing_rate: float | None
    outstanding_balance: float
    portfolio_at_risk_30: float | None
    alerts_count: int
    change_vs_previous_month: dict[str, float | None] = Field(
        description="Difference vs the previous month (rates in percentage points, amounts in USD)"
    )


class DpdBucket(BaseModel):
    bucket: str
    loans: int
    balance: float
    balance_share: float


class RollRate(BaseModel):
    from_bucket: str
    to_bucket: str
    loans_from: int
    roll_rate: float
    cure_rate: float | None


class DelinquencySummary(BaseModel):
    reporting_month: str
    active_loans: int
    outstanding_balance: float
    delinquent_balance_share: float | None
    par30: float | None
    par60: float | None
    par90: float | None
    dpd_buckets: list[DpdBucket]
    roll_rates: list[RollRate]
    write_offs: float
    write_off_count: int
    recoveries: float
    net_loss: float
    net_loss_rate: float | None
    net_loss_trend_3m: float
    cumulative_recovery_rate: float | None


class ScoreStats(BaseModel):
    n_scored: int
    mean_score: float | None
    p10_score: float | None
    median_score: float | None
    p90_score: float | None
    psi: float | None
    ks_statistic: float | None
    ks_pvalue: float | None
    drift_status: str


class FeatureDrift(BaseModel):
    feature: str
    kind: str
    psi: float | None
    status: str


class SegmentStability(BaseModel):
    dimension: str
    group: str
    n_scored: int
    mean_score: float | None
    baseline_mean_score: float | None
    psi: float | None
    ks_pvalue: float | None
    drift_status: str
    approval_rate: float | None
    baseline_approval_rate: float | None


class ChampionChallenger(BaseModel):
    champion_version: str
    challenger_version: str
    n_scored_both: int
    mean_score_champion: float
    mean_score_challenger: float
    approval_rate_champion: float
    approval_rate_challenger: float
    decision_agreement: float
    matured_cohorts: int
    avg_auc_champion: float | None
    avg_auc_challenger: float | None


class DataQuality(BaseModel):
    tables_checked: int
    rows_in: int
    rows_rejected: int
    rows_corrected: int
    rejection_rate: float


class MonitoringSummary(BaseModel):
    reporting_month: str
    model_version: str
    baseline_period: str
    score: ScoreStats
    approval_rate: float | None
    baseline_approval_rate: float | None
    approval_rate_change_pp: float | None
    feature_drift: list[FeatureDrift]
    segment_stability: list[SegmentStability] = Field(description="Segments sorted by PSI, highest first")
    champion_challenger: ChampionChallenger | None
    data_quality: DataQuality


class FairnessGroup(BaseModel):
    group: str
    applications: int
    approval_rate: float
    approval_ratio_vs_highest: float | None
    approval_gap_vs_overall_pp: float
    mean_score: float
    matured_loans: int
    bad_rate_3m: float | None
    small_sample: bool
    flag: bool


class FairnessDimensionResult(BaseModel):
    dimension: str
    flagged_groups: list[str]
    groups: list[FairnessGroup]


class FairnessSummary(BaseModel):
    reporting_month: str
    window_start: str
    window_months: int
    ratio_threshold: float
    min_group_size: int
    flagged_count: int
    dimensions: list[FairnessDimensionResult]
    limitations: list[str]


class Alert(BaseModel):
    alert_id: str
    reporting_month: str
    rule: str
    severity: Severity
    scope: str
    metric: str
    value: float
    threshold: float
    message: str
    owner: str
    layer: str
    next_step: str


class AlertsResponse(BaseModel):
    reporting_month: str
    count: int
    by_severity: dict[str, int]
    alerts: list[Alert]
