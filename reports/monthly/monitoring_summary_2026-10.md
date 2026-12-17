# Model & Score Monitoring Summary - 2026-10

Reporting month: **2026-10** | Live model: **v1.0** | Baseline: first 6 reporting months

## Summary
- The overall score distribution is stable against the baseline. PSI **0.047** (stable), KS statistic 0.056 (p = 0.382).
- Mean score 0.574; approval rate 56.7% vs 58.6% at baseline (-2.0 points).
- Segment view: partner_id P03 (PSI 1.77); partner_channel ngo_programme (PSI 1.77); partner_id P07 (PSI 0.49); partner_id P05 (PSI 0.35); geography Ibadan (PSI 0.27) moved away from their own baseline - a whole-portfolio PSI can hide this.
- Across 9 matured cohorts the challenger v2.0 separates good and bad loans better than the live champion v1.0 (average AUC 0.71 vs 0.65). Decision agreement this month: 78.3%.

![Score distribution](../charts/score_distribution.png)

![PSI trend](../charts/psi_trend.png)

## Input (feature) drift
| feature | kind | psi | status |
|---|---|---|---|
| monthly_sales_estimate | numeric | 0.057 | stable |
| score | numeric | 0.047 | stable |
| requested_amount | numeric | 0.037 | stable |
| partner_channel | categorical | 0.022 | stable |
| geography | categorical | 0.018 | stable |
| clinic_size_band | categorical | 0.009 | stable |
| business_type | categorical | 0.003 | stable |
| area_type | categorical | 0.003 | stable |

## Most-shifted segments
| dimension | group | n_scored | mean_score | baseline_mean_score | psi | ks_pvalue | approval_rate | baseline_approval_rate |
|---|---|---|---|---|---|---|---|---|
| partner_id | P03 | 31 | 0.48 | 0.55 | 1.77 | 0.0110 | 29.0% | 50.9% |
| partner_channel | ngo_programme | 31 | 0.48 | 0.55 | 1.77 | 0.0110 | 29.0% | 50.9% |
| partner_id | P07 | 40 | 0.70 | 0.61 | 0.49 | 0.0059 | 85.0% | 59.1% |
| partner_id | P05 | 49 | 0.45 | 0.56 | 0.35 | 0.0242 | 36.7% | 56.5% |
| geography | Ibadan | 33 | 0.66 | 0.61 | 0.27 | 0.2414 | 75.8% | 60.8% |
| geography | Nakuru | 37 | 0.49 | 0.59 | 0.23 | 0.0135 | 35.1% | 55.2% |
| geography | Nairobi | 54 | 0.64 | 0.61 | 0.20 | 0.2249 | 68.5% | 59.8% |
| partner_id | P08 | 38 | 0.61 | 0.59 | 0.20 | 0.8182 | 57.9% | 61.0% |

## Champion vs challenger
![Champion vs challenger](../charts/champion_challenger.png)

| reporting_month | approval_rate_champion | approval_rate_challenger | decision_agreement | auc_champion | auc_challenger |
|---|---|---|---|---|---|
| 2025-11 | 56.7% | 61.8% | 75.6% | 0.634 | 0.798 |
| 2025-12 | 65.0% | 66.9% | 80.9% | 0.711 | 0.704 |
| 2026-01 | 61.8% | 62.9% | 81.1% | 0.616 | 0.743 |
| 2026-02 | 66.8% | 62.8% | 86.0% | 0.678 | 0.798 |
| 2026-03 | 64.2% | 65.9% | 78.5% | 0.674 | 0.687 |
| 2026-04 | 56.5% | 60.8% | 81.3% | 0.649 | 0.755 |
| 2026-05 | 62.1% | 63.7% | 82.3% | 0.525 | 0.587 |
| 2026-06 | 65.1% | 66.8% | 84.7% | 0.578 | 0.532 |
| 2026-07 | 59.1% | 60.9% | 85.0% | 0.747 | 0.775 |
| 2026-08 | 63.2% | 64.6% | 85.8% |  |  |
| 2026-09 | 60.8% | 61.7% | 85.2% |  |  |
| 2026-10 | 56.7% | 56.0% | 78.3% |  |  |

## How to read this
- PSI below 0.10 = stable, 0.10-0.25 = monitor, above 0.25 = significant shift.
- AUC needs 3 months of repayment history, so the most recent cohorts are blank.
- AUC is measured on approved loans only (we never see how declined applicants would have repaid).
