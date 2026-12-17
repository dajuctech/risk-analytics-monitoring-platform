# Project Notes

Decisions and context that are not obvious from the code.

## Decisions

| Decision | Why |
|---|---|
| **uv + `pyproject.toml`** instead of `requirements.txt` | One lock file (`uv.lock`) pins every version; `uv sync` gives the same environment on a laptop, in CI and in Docker. |
| **Synthetic, seeded data** | No real customer data is allowed (PRD non-goal). The seed makes every run, test and Docker build produce identical numbers. |
| **6 warm-up months before the reporting window** | A real lender already has a mature book on day one. Without warm-up, PAR rises for months simply because loans are new, and the alerts fire falsely. |
| **One planted deterioration (partner P05, last 4 months)** | So early-warning and drift logic have something real to find, and tests can check they find it. Scores move first, delinquency follows - the order you'd expect in reality. |
| **Raw CSVs read as text** | The validation layer decides what is a valid number or date, so bad values are caught and logged rather than silently converted. |
| **Safe fixes are corrections, not rejections** | `"URBAN "` -> `"urban"` is obviously the same thing; throwing the record away would lose good data. Every correction is logged. |
| **SQLite as the serving store** | Zero set-up for a beginner. The API and dashboard only read through `src/api/services.py`, so swapping to PostgreSQL is a contained change. |
| **API never computes metrics** | It serves what the pipeline wrote. API, dashboard and reports therefore always agree. |
| **Dashboard reads through the same service class as the API** | Same reason - one code path for "what is the PAR30 for October?". |
| **Segment drift uses quintile PSI + KS p-value** | With ~40 applications per segment per month, decile PSI is mostly sampling noise (~0.3 even with no change). Requiring both PSI >= 0.25 and KS p < 0.01 removes false alarms. |
| **Segment deterioration compares against the segment's own baseline** | A trailing average slowly "absorbs" a persistent problem and the alert goes quiet; a fixed baseline keeps alerting while the problem lasts. |
| **Fairness is descriptive** | PRD risk: fairness being misunderstood. Flags start a review; the bad rate is shown next to the approval rate so reviewers can see whether a gap is explained by repayment. |

## Ports

API 8001, dashboard 8502 - chosen so this project can run next to the sibling
"AI and Data Engineer" project (8000 / 8501).

## Known limitations

- Repayment rate for the latest 1-2 months is understated because late payments are still
  arriving (stated in the report notes).
- AUC is computed on approved loans only (selection bias), and cohorts need 3 months to mature.
- The SQLite file is rebuilt on every pipeline run; there is no history of past runs beyond
  `pipeline_runs` (one row).

## Ideas for next steps (PRD stretch goals)

- Vintage / cohort curves (cumulative bad rate by months on book).
- Scheduled monthly run (cron, Cloud Scheduler or a GitHub Actions schedule).
- PostgreSQL + a SQL transformation layer (dbt) for the reporting tables.
- Feed decisions from the sibling credit-decisioning API into `scores` instead of synthetic scores.
