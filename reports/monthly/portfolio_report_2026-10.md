# Monthly Portfolio Report - 2026-10

Reporting month: **2026-10** | Data cut-off: end of 2026-10 | Currency: USD (synthetic data)

## Headlines
- Financed volume was $847,300, down 12% on last month.
- Approval rate was 56.7%, down 4.2 points on last month (deterioration).
- Repayment rate was 92.1%, down 2.5 points on last month (deterioration).
- PAR30 was 6.7%, up 0.5 points on last month (deterioration).

## What needs attention
- **HIGH** `segment_deterioration` (geography=Kano): PAR30 for geography Kano is 47.3%, up 41.6 points on its baseline level (5.7%) and 7.1x the portfolio (6.7%); it holds 5% of outstanding balance.
- **HIGH** `segment_deterioration` (partner_id=P05): PAR30 for partner_id P05 is 40.0%, up 34.9 points on its baseline level (5.2%) and 6.0x the portfolio (6.7%); it holds 10% of outstanding balance.
- **MEDIUM** `rising_30dpd` (portfolio): PAR30 rose to 6.7% from 6.2% last month, against a 6-month average of 4.6% (alert level 5.5%).
- **MEDIUM** `score_shift` (partner_id=P07): Scores for partner_id P07 shifted: PSI 0.49 (KS p=0.0059), mean score 0.70 vs 0.61 at baseline; approval rate 85% vs 59%.
- **MEDIUM** `segment_deterioration` (geography=Abuja): PAR30 for geography Abuja is 17.8%, up 14.6 points on its baseline level (3.3%) and 2.7x the portfolio (6.7%); it holds 11% of outstanding balance.
- **MEDIUM** `segment_deterioration` (partner_channel=distributor): PAR30 for partner_channel distributor is 15.3%, up 11.7 points on its baseline level (3.6%) and 2.3x the portfolio (6.7%); it holds 32% of outstanding balance.
- **MEDIUM** `writeoff_spike` (portfolio): 9 write-offs totalling $31,058, 2.1x the 3-month average ($14,719).

See the [early warning report](early_warning_report_2026-10.md) for owners and next steps.

## Key metrics
| Metric | 2026-10 |
|---|---|
| Financed volume | $847,300 |
| Loans disbursed | 183 |
| Average loan size | $4,630 |
| Applications | 323 |
| Approval rate | 56.7% |
| Decline rate | 43.3% |
| Repeat borrowing rate | 66.7% |
| Repayment rate | 92.1% |
| Active portfolio (loans) | 842 |
| Outstanding balance | $2.69m |
| Portfolio at risk (PAR30) | 6.7% |
| Delinquent balance share | 10.8% |
| Write-offs / recoveries | $31,058 / $3,582 |
| Net loss (3-month avg) | $22,641 |
| Top risk flag | `segment_deterioration` |

![Portfolio trend](../charts/portfolio_trend.png)

![PAR trend](../charts/par_trend.png)

![DPD buckets](../charts/dpd_buckets.png)

![Roll rates](../charts/roll_rates.png)

![Losses](../charts/losses.png)

## Partners this month (sorted by PAR30)
| partner_id | partner_name | applications | approvals | approval_rate | mean_score | active_loans | outstanding_balance | par30 |
|---|---|---|---|---|---|---|---|---|
| P05 | Arewa Medical Supplies | 49 | 18 | 36.7% | 0.45 | 94 | $266,225 | 40.0% |
| P06 | Delta Health Distributors | 36 | 18 | 50.0% | 0.53 | 76 | $298,708 | 5.6% |
| P08 | Afya Direct | 38 | 22 | 57.9% | 0.61 | 111 | $370,417 | 4.7% |
| P07 | ClinicFirst Direct | 40 | 34 | 85.0% | 0.70 | 145 | $428,808 | 3.5% |
| P01 | Zuri Medical Distributors | 47 | 23 | 48.9% | 0.55 | 108 | $296,792 | 2.8% |
| P03 | Lake Region Clinics Programme | 31 | 9 | 29.0% | 0.48 | 53 | $178,892 | 2.1% |
| P04 | Eko Pharmacy Network | 45 | 32 | 71.1% | 0.64 | 148 | $525,100 | 1.7% |
| P02 | Pwani Pharmacy Network | 37 | 27 | 73.0% | 0.65 | 107 | $323,642 | 0.8% |

![PAR30 by partner](../charts/segment_par_partner.png)

## Notes
- Repayment rate for the latest months is lower partly because late payments are still arriving.
- Definitions: see `docs/metrics_dictionary.md`. PAR30 = sum(outstanding_balance where dpd > 30) / sum(outstanding_balance) at month end.
