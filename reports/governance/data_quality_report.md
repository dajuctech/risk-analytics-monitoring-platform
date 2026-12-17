# Data Quality Report

Every raw record passes through `src/data/validate.py` before any metric is calculated.
Rejected records are removed and logged in `data/processed/rejected_records.csv` with the rule
that caught them; safe fixes (e.g. `"URBAN "` -> `"urban"`) are logged in `data/processed/corrections.csv`.

## Per table
| table | rows_in | rows_clean | rows_rejected | rows_corrected | rejection_rate |
|---|---|---|---|---|---|
| partners | 8 | 8 | 0 | 1 | 0.00% |
| borrowers | 3063 | 3060 | 3 | 498 | 0.10% |
| applications | 6112 | 6094 | 18 | 0 | 0.29% |
| scores | 9687 | 9667 | 20 | 0 | 0.21% |
| loans | 3667 | 3667 | 0 | 0 | 0.00% |
| repayments | 12788 | 12788 | 0 | 12 | 0.00% |
| delinquency_snapshots | 14035 | 14031 | 4 | 0 | 0.03% |
| loss_events | 65 | 64 | 1 | 0 | 1.54% |

## Rejections by rule
| rule | records_rejected |
|---|---|
| broken_foreign_key | 22 |
| duplicate_id | 8 |
| missing_decision_status | 6 |
| invalid_dpd | 4 |
| invalid_date | 3 |
| missing_id | 2 |
| impossible_value | 1 |

## Corrections by rule
| rule | corrections |
|---|---|
| inconsistent_label | 521 |
| inferred_repayment_status | 12 |

## Why this matters downstream
- A duplicated application would double-count approvals; a broken loan -> application link
  would put a loan in no segment; an impossible DPD would distort PAR and roll rates.
- When a table's rejection rate passes the threshold, an early-warning `data_quality` alert goes
  to Data Engineering - this is how monitoring feeds back into the data layer.
