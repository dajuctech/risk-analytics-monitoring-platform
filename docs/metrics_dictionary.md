# Metrics Dictionary

Generated from `src/utils/definitions.py` (`uv run python -m src.utils.definitions`).
The API, reports and dashboard all use these exact definitions.

| Metric | Plain English | Formula | Why it matters | Unit |
|---|---|---|---|---|
| `financed_volume` | Total money lent out (disbursed) during the month. | `sum(principal) for loans with disbursement_date in the month` | Shows how fast the loan book is growing. | USD |
| `approval_rate` | Share of decided applications that were approved. | `approved applications / (approved + declined applications) in the month` | A sudden drop or jump usually means the applicant mix or the score has changed. | ratio 0-1 |
| `decline_rate` | Share of decided applications that were declined. | `1 - approval_rate` | Mirror of approval rate; useful for partner conversations. | ratio 0-1 |
| `repeat_borrowing_rate` | Share of loans disbursed in the month that went to a borrower who had a loan before. | `loans with loan_sequence > 1 / loans disbursed in the month` | Repeat borrowing signals customer satisfaction and a known repayment history. | ratio 0-1 |
| `repayment_rate` | How much of the money due in the month has been collected (as of the data cut-off). | `sum(amount_paid) / sum(amount_due) for instalments with due_date in the month` | The simplest health check on collections. | ratio 0-1 |
| `average_loan_size` | Average principal of loans disbursed in the month. | `financed_volume / loans disbursed` | Tracks whether the business is moving to bigger or smaller tickets. | USD |
| `active_portfolio_count` | Number of loans still open (money outstanding, not written off) at month end. | `count(loans in the month-end snapshot)` | The size of the book that collections and risk teams look after. | loans |
| `portfolio_at_risk` | PAR30: share of outstanding balance on loans more than 30 days past due. | `sum(outstanding_balance where dpd > 30) / sum(outstanding_balance) at month end` | The headline credit-quality number for a lending book. | ratio 0-1 |
| `dpd` | Days past due: days since the oldest unpaid instalment fell due. | `month_end_date - due_date(oldest unpaid instalment); 0 if nothing is overdue` | Everything in delinquency monitoring is built on DPD. | days |
| `dpd_bucket` | DPD grouped into bands: current, 1-30, 31-60, 61-90, 90+. | `current: dpd = 0; 1-30; 31-60; 61-90; 90+: dpd > 90` | Buckets make movement through delinquency easy to track. | label |
| `roll_rate` | Share of loans in a DPD bucket last month that moved to a worse bucket this month. | `loans in bucket B last month now in a worse bucket (or written off) / loans in B` | Roll rates are an early warning: they rise before losses do. | ratio 0-1 |
| `cure_rate` | Share of delinquent loans last month that are back to current this month. | `loans in bucket B (B != current) last month now current / loans in B` | Shows how effective collections are. | ratio 0-1 |
| `write_off` | Balance removed from the book because it is judged unrecoverable. | `outstanding balance of a loan when dpd first exceeds 120 days` | Write-offs are realised credit losses. | USD |
| `recovery_rate` | Share of written-off money later collected. | `cumulative recoveries / cumulative write-offs (to date)` | Recoveries reduce the true cost of losses. | ratio 0-1 |
| `net_loss` | Write-offs minus recoveries in the month. | `write_offs - recoveries` | The real money lost in the month. | USD |
| `net_loss_trend` | Three-month rolling average of net loss. | `mean(net_loss over the last 3 months)` | Smooths out lumpy write-offs so the direction is clear. | USD |
| `delinquent_balance_share` | Share of outstanding balance that is at least 1 day past due. | `sum(outstanding_balance where dpd > 0) / sum(outstanding_balance)` | Wider than PAR30 - catches problems at the very first missed payment. | ratio 0-1 |
| `score_drift` | Population Stability Index (PSI) comparing this month's scores with the baseline. | `sum((actual% - expected%) * ln(actual% / expected%)) over 10 baseline score deciles` | If the scored population changes, the model's approvals and risk change too. Below 0.10 stable, 0.10-0.25 monitor, above 0.25 significant shift. | index |
| `ks_statistic` | Kolmogorov-Smirnov statistic: biggest gap between baseline and current score curves. | `max |CDF_baseline(s) - CDF_current(s)| (scipy.stats.ks_2samp)` | A second, test-based view of drift; comes with a p-value. | 0-1 |
| `auc` | How well the score separates loans that went bad from loans that did not. | `P(score of a good loan > score of a bad loan); bad = DPD > 30 within 3 months` | 0.5 is a coin flip, 1.0 is perfect. A falling AUC means the model is weakening. | 0-1 |
| `approval_ratio` | Fairness check: a group's approval rate divided by the highest group's rate. | `approval_rate(group) / max(approval_rate of groups with >= 30 applications)` | Below 0.80 (the 'four-fifths' rule of thumb) the group is flagged for review. Descriptive only - it is not proof of bias. | ratio 0-1 |
| `alert_threshold` | The level a metric must cross before an early-warning alert is raised. | `see ALERT_THRESHOLDS in src/utils/definitions.py` | Thresholds turn monitoring numbers into decisions about who should act. | varies |

## DPD buckets

`current`, `1-30`, `31-60`, `61-90`, `90+`

A loan is written off when DPD exceeds 120 days.

## Alert thresholds

| Alert | Thresholds | Owner | Platform layer | Next step |
|---|---|---|---|---|
| `rising_30dpd` | ratio_vs_trailing_avg=1.2, high_ratio=1.5, min_par30=0.02, trailing_months=6 | Credit Risk & Collections | AI & Analytics | Review the collections queue and the most recent approval cohorts; check whether one partner or segment drives the rise (see segment_deterioration). |
| `writeoff_spike` | ratio_vs_trailing_avg=2.0, high_ratio=3.0, trailing_months=3, min_share_of_outstanding=0.004, min_count=3 | Collections & Finance | AI & Analytics | Confirm the write-offs are genuine, update loss provisions and review recovery actions on the written-off loans. |
| `falling_approval_rate` | drop_pp_medium=5.0, drop_pp_high=10.0, trailing_months=3 | Credit Risk & Product | AI & Analytics | Check whether the applicant mix or the score changed (see score_shift) before touching the approval threshold. |
| `score_shift` | psi_medium=0.1, psi_high=0.25, segment_psi=0.25, segment_ks_pvalue=0.01, segment_min_n=30 | Analytics (Model Monitoring) | AI & Analytics -> Data Engineering | Compare feature drift, confirm with Data Engineering that the inputs are not broken, then decide whether the shift is real business change or a data issue. |
| `segment_deterioration` | par30_multiple=2.0, increase_vs_own_baseline_pp=8.0, high_multiple=3.0, min_outstanding_share=0.03, baseline_months=6 | Credit Risk & Partnerships | AI & Analytics | Open a review with the partner or segment, tighten limits for new applications from it and prioritise its delinquent loans for collections. |
| `data_quality` | rejection_rate_low=0.002, rejection_rate_medium=0.01 | Data Engineering | Data Engineering | Inspect data/processed/rejected_records.csv and fix the issue at source so the next run does not drop records. |

## Drift bands (PSI)

- below 0.1: stable
- 0.1 to 0.25: monitor
- above 0.25: significant shift

## Fairness flag

A group is flagged when its approval ratio is below 0.8 and it has at least 30 applications in the window. The flag starts a review; it is not a finding of discrimination.
