# Fairness Summary - 2026-10

Window: **2026-05 to 2026-10** (6 months of applications) | Groups flagged: **9**

This is a **descriptive** review. A flag means "look closer", not "this is bias". Each flagged
group's repayment outcome (bad rate) is shown next to its approval rate: a group that is
approved less often but repays just as well is the most important case to review.

![Approval rate by group](../charts/fairness_approval.png)

### geography
| group | applications | approval_rate | approval_ratio_vs_highest | mean_score | matured_loans | bad_rate_3m | flag |
|---|---|---|---|---|---|---|---|
| Abuja | 241 | 53.1% | 0.75 | 0.55 | 75 | 20.0% | True |
| Ibadan | 270 | 64.1% | 0.90 | 0.62 | 77 | 1.3% | False |
| Kano | 137 | 43.8% | 0.62 | 0.53 | 35 | 28.6% | True |
| Kisumu | 135 | 54.8% | 0.77 | 0.57 | 37 | 2.7% | True |
| Lagos | 325 | 71.1% | 1.00 | 0.65 | 111 | 5.4% | False |
| Mombasa | 193 | 67.4% | 0.95 | 0.63 | 64 | 3.1% | False |
| Nairobi | 303 | 68.6% | 0.97 | 0.64 | 96 | 3.1% | False |
| Nakuru | 217 | 54.4% | 0.77 | 0.57 | 53 | 7.5% | True |
| Port Harcourt | 105 | 52.4% | 0.74 | 0.54 | 26 | 11.5% | True |

- Abuja applicants are approved at 53%, 0.75x the highest group in geography. Their bad rate is also higher (20.0% vs 5.4%), so the gap is consistent with risk - still review.
- Kano applicants are approved at 44%, 0.62x the highest group in geography. Their bad rate is also higher (28.6% vs 5.4%), so the gap is consistent with risk - still review.
- Kisumu applicants are approved at 55%, 0.77x the highest group in geography. Their bad rate is no higher (2.7% vs 5.4%), so the gap is NOT explained by repayment - priority review.
- Nakuru applicants are approved at 54%, 0.77x the highest group in geography. Their bad rate is also higher (7.5% vs 5.4%), so the gap is consistent with risk - still review.
- Port Harcourt applicants are approved at 52%, 0.74x the highest group in geography. Their bad rate is also higher (11.5% vs 5.4%), so the gap is consistent with risk - still review.

### area_type
| group | applications | approval_rate | approval_ratio_vs_highest | mean_score | matured_loans | bad_rate_3m | flag |
|---|---|---|---|---|---|---|---|
| rural | 505 | 47.9% | 0.73 | 0.54 | 118 | 4.2% | True |
| urban | 1421 | 65.8% | 1.00 | 0.62 | 456 | 8.8% | False |

- rural applicants are approved at 48%, 0.73x the highest group in area_type. Their bad rate is no higher (4.2% vs 8.8%), so the gap is NOT explained by repayment - priority review.

### clinic_size_band
| group | applications | approval_rate | approval_ratio_vs_highest | mean_score | matured_loans | bad_rate_3m | flag |
|---|---|---|---|---|---|---|---|
| large | 266 | 70.3% | 1.00 | 0.68 | 101 | 4.0% | False |
| medium | 664 | 61.7% | 0.88 | 0.60 | 197 | 7.6% | False |
| small | 996 | 58.2% | 0.83 | 0.58 | 276 | 9.4% | False |

- No group flagged.

### partner_channel
| group | applications | approval_rate | approval_ratio_vs_highest | mean_score | matured_loans | bad_rate_3m | flag |
|---|---|---|---|---|---|---|---|
| direct | 524 | 69.7% | 1.00 | 0.65 | 187 | 4.3% | False |
| distributor | 720 | 51.5% | 0.74 | 0.55 | 182 | 16.5% | True |
| ngo_programme | 153 | 50.3% | 0.72 | 0.54 | 36 | 2.8% | True |
| pharmacy_network | 529 | 68.8% | 0.99 | 0.64 | 169 | 3.6% | False |

- distributor applicants are approved at 52%, 0.74x the highest group in partner_channel. Their bad rate is also higher (16.5% vs 4.3%), so the gap is consistent with risk - still review.
- ngo_programme applicants are approved at 50%, 0.72x the highest group in partner_channel. Their bad rate is no higher (2.8% vs 4.3%), so the gap is NOT explained by repayment - priority review.

### tenure_band
| group | applications | approval_rate | approval_ratio_vs_highest | mean_score | matured_loans | bad_rate_3m | flag |
|---|---|---|---|---|---|---|---|
| 0-6m | 620 | 54.4% | 0.80 | 0.57 | 167 | 7.2% | True |
| 1-2y | 538 | 68.2% | 1.00 | 0.64 | 174 | 7.5% | False |
| 2y+ | 447 | 63.1% | 0.92 | 0.62 | 137 | 11.7% | False |
| 6-12m | 321 | 59.5% | 0.87 | 0.58 | 96 | 4.2% | False |

- 0-6m applicants are approved at 54%, 0.80x the highest group in tenure_band. Their bad rate is no higher (7.2% vs 7.5%), so the gap is NOT explained by repayment - priority review.


## Limitations
- Descriptive only: differences between groups are reported, not explained. They are a starting point for review, not evidence of discrimination.
- Repayment outcomes are only seen for approved applicants, so the bad rate says nothing about how declined applicants would have repaid (selection bias).
- Bad rate uses loans with at least 3 months of history; recent months have fewer such loans.
- Groups with fewer than 30 applications are shown but never flagged - their rates are noisy.
- The 0.80 approval-ratio line is a rule of thumb (the 'four-fifths rule'), not a legal test.
- Data is synthetic. Protected characteristics (gender, ethnicity, religion) are not in the data and must never be used for scoring; geography and area type can act as proxies, which is why they are monitored here.
