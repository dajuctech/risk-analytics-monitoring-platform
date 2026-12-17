"""Run the whole platform from raw data to reports with one command.

    uv run python -m src.run_pipeline

Steps (each one feeds the next):
 1. Generate   synthetic raw data                       -> data/raw/*.csv
 2. Load       raw CSVs (all text, nothing guessed)
 3. Validate   reject / correct bad records             -> data/processed/validation_report.json,
                                                            rejected_records.csv, corrections.csv
 4. Transform  clean tables -> fact + reporting tables  -> data/processed/risk_analytics.db (+ CSV)
 5. Metrics    portfolio, delinquency, score monitoring
 6. Fairness   descriptive group comparisons
 7. Alerts     early-warning rules
 8. Reports    markdown + HTML packs and charts         -> reports/
The API and dashboard only read what this pipeline writes.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime

import pandas as pd

from src import __version__
from src.config.settings import Settings, get_settings
from src.data.generate import generate_dataset
from src.data.load import load_raw, save_raw, save_tables
from src.data.transform import build_reporting_tables
from src.data.validate import validate_all
from src.metrics.delinquency import bucket_distribution, delinquency_summary, roll_rates
from src.metrics.early_warning import run_early_warning, top_risk_flag
from src.metrics.fairness import fairness_summary
from src.metrics.model_monitoring import (
    champion_challenger,
    cohort_performance,
    feature_drift,
    score_monitoring,
    segment_performance,
    segment_stability,
)
from src.metrics.portfolio import portfolio_summary
from src.utils.logger import get_logger

log = get_logger("pipeline")


def reporting_months(settings: Settings) -> list[str]:
    return [str(p) for p in pd.period_range(settings.start_month, periods=settings.n_months, freq="M")]


def run_pipeline(settings: Settings | None = None, generate: bool = True, reports: bool = True) -> dict:
    s = settings or get_settings()
    started = time.perf_counter()
    months = reporting_months(s)
    cutoff = pd.Period(months[-1]).end_time.normalize()
    for d in (s.raw_dir, s.processed_dir, s.clean_dir, s.reporting_dir):
        d.mkdir(parents=True, exist_ok=True)
    log.info("== pipeline start: %s to %s ==", months[0], months[-1])

    # 1-2. Data Engineering: raw data in
    if generate:
        raw = generate_dataset(
            seed=s.seed,
            start_month=s.start_month,
            n_months=s.n_months,
            initial_borrowers=s.initial_borrowers,
            new_borrowers_per_month=s.new_borrowers_per_month,
            approval_threshold=s.approval_threshold,
        )
        save_raw(raw, s.raw_dir)
    raw = load_raw(s.raw_dir)

    # 3. Data Engineering: validate and clean
    result = validate_all(raw, cutoff)
    result.rejected.to_csv(s.processed_dir / "rejected_records.csv", index=False)
    result.corrections.to_csv(s.processed_dir / "corrections.csv", index=False)
    (s.processed_dir / "validation_report.json").write_text(
        json.dumps(
            {
                "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "data_cutoff": cutoff.strftime("%Y-%m-%d"),
                "tables": result.summary.assign(
                    rejected_by_rule=result.summary["rejected_by_rule"].map(json.loads),
                    corrected_by_rule=result.summary["corrected_by_rule"].map(json.loads),
                ).to_dict(orient="records"),
            },
            indent=2,
        )
    )

    # 4. Data Engineering: reporting tables
    rep = build_reporting_tables(result.clean, months, challenger=s.challenger_model_version)

    # 5-7. AI & Analytics: metrics, monitoring, fairness, alerts
    portfolio = portfolio_summary(
        rep["fact_applications"],
        rep["fact_loans"],
        rep["fact_loan_month"],
        rep["fact_repayments"],
        months,
    )
    delinquency = delinquency_summary(rep["fact_loan_month"], rep["fact_losses"], months)
    buckets = bucket_distribution(rep["fact_loan_month"], months)
    rolls = roll_rates(rep["fact_loan_month"], rep["fact_losses"])
    score_mon = score_monitoring(
        rep["fact_applications"], months, s.baseline_months, s.champion_model_version
    )
    drift = feature_drift(rep["fact_applications"], months, s.baseline_months)
    seg_stab = segment_stability(rep["fact_applications"], months, s.baseline_months)
    cohorts = cohort_performance(rep["fact_loans"], months)
    seg_perf = segment_performance(rep["fact_loans"], months, s.baseline_months)
    champ = champion_challenger(rep["fact_applications"], cohorts, s.approval_threshold)
    fairness = fairness_summary(rep["fairness_inputs"], months, s.fairness_window_months)
    alerts = run_early_warning(
        portfolio,
        delinquency,
        score_mon,
        seg_stab,
        rep["alert_inputs"],
        result.summary,
        months,
        start_index=s.baseline_months,
    )
    portfolio["top_risk_flag"] = [top_risk_flag(alerts, m) for m in months]
    portfolio["alerts_count"] = [int((alerts["reporting_month"] == m).sum()) for m in months]

    finished = time.perf_counter() - started
    run_info = pd.DataFrame(
        [
            {
                "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "platform_version": __version__,
                "seed": s.seed,
                "first_month": months[0],
                "latest_month": months[-1],
                "baseline_months": s.baseline_months,
                "fairness_window_months": s.fairness_window_months,
                "approval_threshold": s.approval_threshold,
                "champion_model_version": s.champion_model_version,
                "challenger_model_version": s.challenger_model_version,
                "duration_seconds": round(finished, 2),
            }
        ]
    )

    # Store everything: SQLite for the API/dashboard, CSV for people and notebooks.
    if s.db_path.exists():
        s.db_path.unlink()
    save_tables({f"clean_{k}": v for k, v in result.clean.items()}, s.db_path, s.clean_dir)
    summaries = {
        "portfolio_summary": portfolio,
        "delinquency_summary": delinquency,
        "dpd_buckets": buckets,
        "roll_rates": rolls,
        "score_monitoring": score_mon,
        "feature_drift": drift,
        "segment_stability": seg_stab,
        "cohort_performance": cohorts,
        "segment_performance": seg_perf,
        "champion_challenger": champ,
        "fairness_summary": fairness,
        "alerts": alerts,
        "validation_summary": result.summary,
        "pipeline_runs": run_info,
    }
    save_tables({**rep, **summaries}, s.db_path, s.reporting_dir)

    # 8. Reports
    report_paths: list[str] = []
    if reports:
        from src.reporting.monthly_pack import build_reports

        report_paths = [str(p) for p in build_reports({**rep, **summaries}, months, s)]

    latest = portfolio.iloc[-1]
    summary = {
        "latest_month": months[-1],
        "rows_rejected": int(result.summary["rows_rejected"].sum()),
        "rows_corrected": int(result.summary["rows_corrected"].sum()),
        "financed_volume": float(latest["financed_volume"]),
        "approval_rate": float(latest["approval_rate"]),
        "par30": float(latest["portfolio_at_risk_30"]),
        "alerts_latest_month": int(latest["alerts_count"]),
        "top_risk_flag": latest["top_risk_flag"],
        "reports": len(report_paths),
        "db_path": str(s.db_path),
        "duration_seconds": round(time.perf_counter() - started, 2),
    }
    log.info("== pipeline done in %.1fs: %s ==", summary["duration_seconds"], json.dumps(summary))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the risk analytics pipeline end to end.")
    parser.add_argument("--skip-generate", action="store_true", help="reuse existing data/raw files")
    parser.add_argument("--skip-reports", action="store_true", help="do not build reports/charts")
    args = parser.parse_args()
    run_pipeline(generate=not args.skip_generate, reports=not args.skip_reports)


if __name__ == "__main__":
    main()
