# Risk Analytics & Model Monitoring Platform

A small but complete internal analytics platform for a lender that finances stock for **clinics
and pharmacies** in Kenya and Nigeria. It answers the questions a credit risk team asks every month:

- How much did we lend this month, and what share of applicants did we approve?
- Are repayments and delinquency getting better or worse?
- Is the credit score behaving the way it did when we last checked?
- Are any groups of borrowers treated very differently?
- What needs attention right now, and who should act on it?

It covers four kinds of engineering, and they are wired together as one system rather than built
as separate exercises:

| Layer | What it does here | Main code |
|---|---|---|
| **Data Engineering** | Loads raw files, validates them, builds clean reporting tables | `src/data/` |
| **AI & Analytics Engineering** | Portfolio, delinquency, score-drift, fairness and early-warning logic | `src/metrics/` |
| **Backend Engineering** | A FastAPI service that serves the results to other tools | `src/api/` |
| **Cloud Engineering** | Docker image, compose file, CI pipeline, deployment notes | `Dockerfile`, `docker-compose.yml`, `.github/`, `src/cloud/` |

Plus a **monthly reporting pack** (Markdown + HTML with charts) and a **Streamlit dashboard**.

> All data is synthetic and generated from a fixed seed, so every run gives the same numbers.

---

## How the pieces connect

```mermaid
flowchart LR
    subgraph DE["1 · Data Engineering"]
        RAW["Raw CSVs<br/>applications, loans,<br/>repayments, DPD, losses"] --> VAL["Validate<br/>reject / correct / log"]
        VAL --> TAB["Reporting tables<br/>SQLite + CSV"]
    end
    subgraph AN["2 · AI & Analytics"]
        TAB --> MET["Portfolio & delinquency metrics"]
        TAB --> MON["Score drift (PSI, KS)<br/>champion vs challenger"]
        TAB --> FAIR["Fairness checks"]
        MET & MON & FAIR --> EWS["Early-warning rules"]
    end
    subgraph BE["3 · Backend"]
        API["FastAPI :8001"]
        DASH["Dashboard :8502"]
        REP["Monthly reports"]
    end
    subgraph CL["4 · Cloud"]
        DOCK["Docker image<br/>compose · CI · deploy notes"]
    end
    EWS --> API & DASH & REP
    DOCK -. packages & runs .-> API & DASH
    EWS -- "5 · feedback: each alert names an owner<br/>(Credit Risk, Collections, Analytics, Data Eng.)" --> VAL
```

In plain words:

1. **Data Engineering prepares the base.** Raw files come in. Every record is checked. Bad ones
   (duplicate IDs, impossible dates, negative DPD, missing decisions) are removed and logged with the
   reason. Obvious fixes (`"URBAN "` becomes `"urban"`) are made and logged too. Clean data is
   shaped into tables that are easy to analyse.
2. **AI & Analytics interprets it.** From those tables we calculate approval rates, portfolio at
   risk, roll rates and losses. We check whether the credit score has drifted, compare the live
   model with a challenger model, and compare borrower groups.
3. **Backend delivers it.** An API serves the results as JSON, so any internal tool can use them.
   The dashboard and reports read the same tables, so all three always show the same numbers.
4. **Cloud makes it repeatable.** One Docker image runs the pipeline at build time and serves the
   API or dashboard. CI runs lint, tests, the pipeline and a Docker smoke test on every change.
5. **Monitoring closes the loop.** Every alert says *who* should act and *which layer* to look at.
   A data-quality alert goes back to Data Engineering. A drift alert goes to Analytics. A
   delinquency alert goes to Credit Risk and Collections.

### The story hidden in the data

The generator plants one real problem so the platform has something to find. Partner **P05 (Arewa
Medical Supplies, Kano/Abuja)** runs into trouble in the last four months:

| Month | What the platform sees |
|---|---|
| Jul 2026 | `score_shift`: P05 applicants' scores drop (mean 0.42 vs 0.56 at baseline) and their approval rate falls to 29%. `segment_deterioration`: P05's PAR30 starts climbing (13% vs a 5% baseline). |
| Aug 2026 | P05's PAR30 jumps to 40%. `rising_30dpd`: portfolio PAR30 rises from 4.2% to 7.1%. |
| Sep-Oct 2026 | `writeoff_spike`: those loans start being written off. P05 and Kano stay flagged every month. |

Monitoring flagged P05 in July, two months **before** the write-offs arrived, and while the
whole-portfolio score still looked stable. That is the point of watching scores and segments,
not just defaults.

---

## Quick start

You need [uv](https://docs.astral.sh/uv/) (Python package manager). Docker is optional.

```bash
make setup      # uv sync - installs Python 3.12 deps from uv.lock
make pipeline   # generate -> validate -> transform -> metrics -> alerts -> reports (~5 s)
make api        # http://localhost:8001/docs
make dashboard  # http://localhost:8502   (in a second terminal)
make test       # 60 tests
```

Without `make`:

```bash
uv sync
uv run python -m src.run_pipeline
uv run uvicorn src.api.main:app --port 8001
uv run streamlit run dashboard/app.py --server.port 8502
uv run pytest
```

### With Docker

```bash
docker compose up -d --build     # or: make docker-up
# API        -> http://localhost:8001/docs
# Dashboard  -> http://localhost:8502
docker compose down
```

The image runs the pipeline while it is being built, so the containers have data immediately.

---

## The API

Base URL `http://localhost:8001`. Interactive docs are at `/docs`. Every summary endpoint
takes an optional `?month=YYYY-MM` and defaults to the latest month.

| Endpoint | Answers |
|---|---|
| `GET /health` | Is the service up? Is there data? Row counts, uptime, request and error counts |
| `GET /months` | Which months are available? |
| `GET /portfolio-summary` | Volume, approvals, repayments, active book, PAR30, top risk flag |
| `GET /delinquency-summary` | DPD buckets, roll and cure rates, write-offs, recoveries, net loss trend |
| `GET /monitoring-summary` | Score PSI and KS, feature drift, segment stability, champion vs challenger, data quality |
| `GET /fairness-summary` | Approval rate, score and bad rate by group (optional `?dimension=area_type`) |
| `GET /alerts` | Early-warning alerts with owner and next step (optional `?severity=high`) |
| `GET /metrics-dictionary` | Plain-English definition of every metric |

Errors are clean JSON: an unknown month returns **404**
(`"No data for month 2030-01. Available: 2025-05 to 2026-10."`), a badly formatted month or an
unknown dimension returns **422**, and no data yet returns **503** (`"Run the pipeline first"`).
Every response carries `X-Request-ID` and `X-Response-Time-ms` headers, and each request is logged
with the same id.

### Examples (real output)

```bash
curl localhost:8001/portfolio-summary
```
```json
{
  "reporting_month": "2026-10",
  "financed_volume": 847300.0,
  "approval_rate": 0.5666,
  "repayment_rate": 0.921,
  "active_portfolio_count": 842,
  "top_risk_flag": "segment_deterioration",
  "applications": 323,
  "approvals": 183,
  "declines": 140,
  "decline_rate": 0.4334,
  "loans_disbursed": 183,
  "average_loan_size": 4630.0546,
  "repeat_borrowing_rate": 0.6667,
  "outstanding_balance": 2688583.34,
  "portfolio_at_risk_30": 0.0669,
  "alerts_count": 10,
  "change_vs_previous_month": {
    "financed_volume": -111500.0, "approval_rate_pp": -4.187, "repayment_rate_pp": -2.5469,
    "portfolio_at_risk_30_pp": 0.5248, "active_portfolio_count": -4.0
  }
}
```

```bash
curl "localhost:8001/alerts?severity=high"
```
```json
{
  "reporting_month": "2026-10",
  "count": 2,
  "by_severity": {"high": 2, "medium": 0, "low": 0},
  "alerts": [
    {
      "alert_id": "2026-10-segment_deterioration-partner_id-P05",
      "rule": "segment_deterioration",
      "severity": "high",
      "scope": "partner_id=P05",
      "metric": "segment_par30",
      "value": 0.4004,
      "threshold": 0.1337,
      "message": "PAR30 for partner_id P05 is 40.0%, up 34.9 points on its baseline level (5.2%) and 6.0x the portfolio (6.7%); it holds 10% of outstanding balance.",
      "owner": "Credit Risk & Partnerships",
      "layer": "AI & Analytics",
      "next_step": "Open a review with the partner or segment, tighten limits for new applications from it and prioritise its delinquent loans for collections."
    }
  ]
}
```
(The second high alert is the same problem seen through geography: Kano. Trimmed here.)

```bash
curl localhost:8001/delinquency-summary
```
```json
{
  "reporting_month": "2026-10", "active_loans": 842, "outstanding_balance": 2688583.34,
  "delinquent_balance_share": 0.1083, "par30": 0.0669, "par60": 0.0402, "par90": 0.0197,
  "dpd_buckets": [{"bucket": "current", "loans": 738, "balance": 2397333.35, "balance_share": 0.8917}, "..."],
  "roll_rates": [{"from_bucket": "current", "to_bucket": "1-30", "loans_from": 749, "roll_rate": 0.0534, "cure_rate": null}, "..."],
  "write_offs": 31058.34, "write_off_count": 9, "recoveries": 3582.42, "net_loss": 27475.92,
  "net_loss_rate": 0.0102, "net_loss_trend_3m": 22640.7667, "cumulative_recovery_rate": 0.0717
}
```

```bash
curl localhost:8001/monitoring-summary
```
```json
{
  "reporting_month": "2026-10", "model_version": "v1.0", "baseline_period": "2025-05 to 2025-10",
  "score": {"n_scored": 323, "mean_score": 0.5738, "psi": 0.0465, "ks_statistic": 0.0555,
            "ks_pvalue": 0.382, "drift_status": "stable", "...": "..."},
  "approval_rate": 0.5666, "baseline_approval_rate": 0.5861, "approval_rate_change_pp": -1.9514,
  "feature_drift": [{"feature": "score", "kind": "numeric", "psi": 0.0465, "status": "stable"}, "..."],
  "segment_stability": ["... segments sorted by PSI ..."],
  "champion_challenger": {"champion_version": "v1.0", "challenger_version": "v2.0",
                          "decision_agreement": 0.7833, "matured_cohorts": 9,
                          "avg_auc_champion": 0.6458, "avg_auc_challenger": 0.7087, "...": "..."},
  "data_quality": {"tables_checked": 8, "rows_in": 49425, "rows_rejected": 46,
                   "rows_corrected": 511, "rejection_rate": 0.0009}
}
```
Note that the whole-portfolio score is **stable** (PSI 0.05) while partner P05 has shifted a lot.
A single portfolio number can hide a problem in one segment, which is why segments are monitored too.

```bash
curl "localhost:8001/fairness-summary?dimension=area_type"
```
```json
{
  "reporting_month": "2026-10", "window_start": "2026-05", "window_months": 6,
  "ratio_threshold": 0.8, "min_group_size": 30, "flagged_count": 1,
  "dimensions": [{
    "dimension": "area_type", "flagged_groups": ["rural"],
    "groups": [
      {"group": "urban", "applications": 1421, "approval_rate": 0.658, "approval_ratio_vs_highest": 1.0,  "bad_rate_3m": 0.0877, "flag": false, "...": "..."},
      {"group": "rural", "applications": 505,  "approval_rate": 0.4792, "approval_ratio_vs_highest": 0.7283, "bad_rate_3m": 0.0424, "flag": true,  "...": "..."}
    ]
  }],
  "limitations": ["Descriptive only: ...", "..."]
}
```
Rural applicants are approved at 0.73x the urban rate, yet the rural loans that were approved
repay *better* (4.2% bad vs 8.8%). The fairness report marks this as **"not explained by
repayment, priority review"**. That is the kind of finding this check exists to surface.

```bash
curl localhost:8001/health
```
```json
{"status": "ok", "version": "1.0.0", "database": "risk_analytics.db", "latest_month": "2026-10",
 "months_available": 18, "last_pipeline_run": "2026-11-01T09:18:08+00:00",
 "tables": {"portfolio_summary": 18, "alerts": 33, "...": "..."},
 "uptime_seconds": 12.4, "requests_served": 7, "request_errors": 0}
```

---

## Where the outputs land

| Path | What |
|---|---|
| `data/raw/*.csv` | Generated raw data (8 tables) with planted data problems |
| `data/processed/validation_report.json` | Rows in / clean / rejected / corrected per table, counted by rule |
| `data/processed/rejected_records.csv` | Every rejected record, the rule that caught it, and the original row |
| `data/processed/corrections.csv` | Every automatic fix (old value -> new value) |
| `data/processed/risk_analytics.db` | SQLite with clean tables, fact tables and every summary (what the API reads) |
| `data/processed/clean/`, `data/processed/reporting/` | The same tables as CSV |
| `reports/index.md` | Links to the whole reporting pack |
| `reports/monthly/portfolio_report_<month>.md/.html` | Monthly portfolio pack with commentary written from the numbers |
| `reports/monthly/monitoring_summary_<month>.md/.html` | Score drift, feature drift, champion vs challenger |
| `reports/monthly/early_warning_report_<month>.md/.html` | Alerts grouped by rule, with owners and next steps |
| `reports/governance/fairness_summary_<month>.md/.html` | Group comparisons, flags and limitations |
| `reports/governance/data_quality_report.md/.html` | What validation caught and why it matters downstream |
| `reports/charts/*.png` | 10 charts used by the reports |

---

## What each part checks

**Validation (`src/data/validate.py`)**: missing IDs, duplicate IDs, invalid or future dates,
inconsistent segment labels, invalid DPD (negative or over 720), missing decision statuses,
missing repayment statuses (inferred from the payment facts when possible), impossible amounts,
and broken links between tables. On the default data it rejects 46 rows and makes 511 corrections.

**Portfolio (`src/metrics/portfolio.py`)**: financed volume, approval and decline rate, repeat
borrowing rate, repayment rate, average loan size, active portfolio count, PAR30.

**Delinquency (`src/metrics/delinquency.py`)**: DPD buckets, roll and cure rates, write-offs,
recoveries, cumulative recovery rate, net loss and its 3-month trend, delinquent balance share.

**Model monitoring (`src/metrics/model_monitoring.py`)**: score PSI and KS test against a 6-month
baseline, PSI on input features, per-segment stability, AUC by loan cohort and segment, and
champion v1.0 vs challenger v2.0 (shadow scored).

**Fairness (`src/metrics/fairness.py`)**: approval rate, mean score and bad rate by geography,
rural/urban, clinic size band, partner channel and borrower tenure. The 0.80 approval-ratio flag
is a prompt to review. It is not proof of bias, and the limitations are written into every output.

**Early warning (`src/metrics/early_warning.py`)**: `rising_30dpd`, `writeoff_spike`,
`falling_approval_rate`, `score_shift` (portfolio and segment), `segment_deterioration`,
`data_quality`. Thresholds live in one place: `src/utils/definitions.py`.

Every metric is defined in plain English in [`docs/metrics_dictionary.md`](docs/metrics_dictionary.md),
which is generated from the code (`make docs`).

---

## Project layout

```text
risk-analytics-monitoring-platform/
  pyproject.toml, uv.lock     dependencies (uv)
  Makefile                    every command you need
  Dockerfile, docker-compose.yml, .env.example, .dockerignore
  .github/workflows/ci.yml    lint -> tests -> pipeline -> docker build + smoke test
  data/raw, data/processed    generated by the pipeline
  dashboard/app.py            Streamlit dashboard
  docs/                       metrics dictionary, project notes (decisions and limitations)
  notebooks/                  optional exploration notebook
  reports/                    charts, monthly and governance reports
  src/
    run_pipeline.py           one command, end to end
    config/settings.py        all settings (env vars with RA_ prefix)
    data/                     generate, load, validate, transform
    metrics/                  portfolio, delinquency, model_monitoring, fairness, early_warning
    api/                      main (FastAPI), schemas (response contracts), services (reads)
    reporting/                charts, monthly_pack
    cloud/deployment_notes.md Cloud Run, ECS, Azure Container Apps
    utils/                    logger, definitions (metric dictionary + thresholds)
  tests/                      validation, metrics, API, dashboard, end-to-end pipeline
```

## Configuration

Copy `.env.example` to `.env` to change anything: seed, months, approval threshold, baseline
length, ports and log level. All settings are read in `src/config/settings.py`.

## Tests

```bash
make test   # 60 tests, ~6 s
```

- `test_validation.py`: each rule on tiny hand-made tables, plus a check that every planted
  data problem is caught.
- `test_metrics.py`: approval rate, PAR30, roll and cure rates, PSI, KS, AUC, fairness ratio and
  every alert rule, each checked against a known answer.
- `test_api.py`: every endpoint, every `?month=`, plus the 404, 422 and 503 cases.
- `test_dashboard.py`: the Streamlit app renders all tabs without errors.
- `test_pipeline.py`: the full run, the reports written, and the planted P05 problem detected
  (score shift first, delinquency after).

## Deployment

See [`src/cloud/deployment_notes.md`](src/cloud/deployment_notes.md). It covers where data, reports
and logs live on AWS, GCP and Azure, how to run the pipeline as a scheduled job, and how CI and CD fit together.

## Limitations

See [`docs/project_notes.md`](docs/project_notes.md). In short: synthetic data, SQLite (fine for one
container; use PostgreSQL for more), no API authentication (run it on an internal network), and
fairness checks that are descriptive only.
