# Early Warning Report - 2026-10

Reporting month: **2026-10** | Alerts: **10** (high 2, medium 6, low 2)

Every alert names an owner and the layer of the platform to look at. That is the feedback
loop: credit alerts go to Credit Risk / Collections, drift alerts go to Analytics (and back to
Data Engineering if the inputs look broken), data-quality alerts go to Data Engineering.

## Alerts this month
### `segment_deterioration`
**Owner:** Credit Risk & Partnerships | **Layer:** AI & Analytics

- **HIGH** (geography=Kano): PAR30 for geography Kano is 47.3%, up 41.6 points on its baseline level (5.7%) and 7.1x the portfolio (6.7%); it holds 5% of outstanding balance.
- **HIGH** (partner_id=P05): PAR30 for partner_id P05 is 40.0%, up 34.9 points on its baseline level (5.2%) and 6.0x the portfolio (6.7%); it holds 10% of outstanding balance.
- **MEDIUM** (geography=Abuja): PAR30 for geography Abuja is 17.8%, up 14.6 points on its baseline level (3.3%) and 2.7x the portfolio (6.7%); it holds 11% of outstanding balance.
- **MEDIUM** (partner_channel=distributor): PAR30 for partner_channel distributor is 15.3%, up 11.7 points on its baseline level (3.6%) and 2.3x the portfolio (6.7%); it holds 32% of outstanding balance.

**Next step:** Open a review with the partner or segment, tighten limits for new applications from it and prioritise its delinquent loans for collections.

### `data_quality`
**Owner:** Data Engineering | **Layer:** Data Engineering

- **MEDIUM** (table=loss_events): 1 of 65 loss_events records rejected (1.54%): impossible_value x1.
- **LOW** (table=applications): 18 of 6112 applications records rejected (0.29%): missing_decision_status x6, duplicate_id x5, invalid_date x3, missing_id x2, broken_foreign_key x2.
- **LOW** (table=scores): 20 of 9687 scores records rejected (0.21%): broken_foreign_key x20.

**Next step:** Inspect data/processed/rejected_records.csv and fix the issue at source so the next run does not drop records.

### `rising_30dpd`
**Owner:** Credit Risk & Collections | **Layer:** AI & Analytics

- **MEDIUM** (portfolio): PAR30 rose to 6.7% from 6.2% last month, against a 6-month average of 4.6% (alert level 5.5%).

**Next step:** Review the collections queue and the most recent approval cohorts; check whether one partner or segment drives the rise (see segment_deterioration).

### `score_shift`
**Owner:** Analytics (Model Monitoring) | **Layer:** AI & Analytics -> Data Engineering

- **MEDIUM** (partner_id=P07): Scores for partner_id P07 shifted: PSI 0.49 (KS p=0.0059), mean score 0.70 vs 0.61 at baseline; approval rate 85% vs 59%.

**Next step:** Compare feature drift, confirm with Data Engineering that the inputs are not broken, then decide whether the shift is real business change or a data issue.

### `writeoff_spike`
**Owner:** Collections & Finance | **Layer:** AI & Analytics

- **MEDIUM** (portfolio): 9 write-offs totalling $31,058, 2.1x the 3-month average ($14,719).

**Next step:** Confirm the write-offs are genuine, update loss provisions and review recovery actions on the written-off loans.


## Alert history (count by severity)
| reporting_month | high | low | medium |
|---|---|---|---|
| 2025-11 | 1 | 0 | 2 |
| 2025-12 | 2 | 0 | 0 |
| 2026-04 | 2 | 0 | 1 |
| 2026-07 | 2 | 0 | 2 |
| 2026-08 | 4 | 0 | 2 |
| 2026-09 | 4 | 0 | 1 |
| 2026-10 | 2 | 2 | 6 |

Thresholds: see `ALERT_THRESHOLDS` in `src/utils/definitions.py` and `docs/metrics_dictionary.md`.
