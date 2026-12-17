"""Generate a seeded, synthetic lending dataset for clinics and pharmacies.

Why synthetic? Real lending data is private. This generator produces data with the same shape
and behaviour as a real stock-financing book, so every metric, alert and API response in the
project has something realistic to work on.

What it simulates (month by month):
1. Partners (distributors, pharmacy networks, NGO programmes, direct sales) in Kenya and Nigeria.
2. Borrowers (clinics and pharmacies) who join over time and belong to segments: geography,
   rural/urban, clinic size band, partner channel.
3. Applications, each scored by the live "champion" model v1.0 and, from the 7th reporting
   month, by a
   "challenger" model v2.0 running in shadow mode. Approve when the champion score >= threshold.
4. Loans with monthly instalments. Each month a borrower pays, misses, or catches up (cures).
   Days past due (DPD) is measured at every month end. Loans over 120 DPD are written off and
   some money is later recovered.

Two things are planted on purpose so the platform has something to find:
- Dirty records (duplicates, impossible dates, invalid DPD, messy labels, missing statuses)
  that the validation step must catch.
- A real deterioration: partner P05 (Arewa Medical Supplies, Kano/Abuja) hits trouble in the
  last 4 months. Its applicants' scores fall first, then its loans start missing payments.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.utils.definitions import WRITE_OFF_DPD
from src.utils.logger import get_logger

log = get_logger(__name__)

# (partner_id, name, channel, country, geographies, share of borrowers, quality effect)
PARTNERS = [
    ("P01", "Zuri Medical Distributors", "distributor", "Kenya", ["Nairobi", "Nakuru"], 0.13, 0.05),
    ("P02", "Pwani Pharmacy Network", "pharmacy_network", "Kenya", ["Mombasa", "Nairobi"], 0.10, 0.10),
    ("P03", "Lake Region Clinics Programme", "ngo_programme", "Kenya", ["Kisumu", "Nakuru"], 0.09, -0.25),
    ("P04", "Eko Pharmacy Network", "pharmacy_network", "Nigeria", ["Lagos", "Ibadan"], 0.16, 0.15),
    ("P05", "Arewa Medical Supplies", "distributor", "Nigeria", ["Kano", "Abuja"], 0.15, 0.00),
    ("P06", "Delta Health Distributors", "distributor", "Nigeria", ["Port Harcourt", "Lagos"], 0.10, -0.10),
    ("P07", "ClinicFirst Direct", "direct", "Nigeria", ["Lagos", "Abuja", "Ibadan"], 0.15, 0.20),
    ("P08", "Afya Direct", "direct", "Kenya", ["Nairobi", "Mombasa", "Kisumu"], 0.12, 0.10),
]

RURAL_SHARE = {
    "Nairobi": 0.10,
    "Mombasa": 0.25,
    "Kisumu": 0.45,
    "Nakuru": 0.50,
    "Lagos": 0.08,
    "Ibadan": 0.35,
    "Kano": 0.50,
    "Abuja": 0.20,
    "Port Harcourt": 0.30,
}
SIZE_BANDS = ("small", "medium", "large")
SIZE_PROBS = (0.50, 0.35, 0.15)
SIZE_EFFECT = {"small": -0.20, "medium": 0.0, "large": 0.30}
SIZE_MEDIAN_AMOUNT = {"small": 2000, "medium": 5000, "large": 12000}
RURAL_EFFECT = -0.25

DETERIORATING_PARTNER = "P05"
DETERIORATION_MONTHS = 4
STRESS_QUALITY_DROP = 0.8  # applicants look weaker -> lower scores (leading indicator)
STRESS_MISS_LOGIT = 2.2  # existing loans miss more payments (lagging indicator)
MONTHLY_FEE_RATE = 0.025
CHALLENGER_START_REPORTING_MONTH = 6  # challenger runs in shadow from the 7th reporting month
WARMUP_MONTHS = 6  # simulated history before the reporting window so the book is "seasoned"

CHAMPION, CHALLENGER = "v1.0", "v2.0"


def _sigmoid(x: float) -> float:
    return float(1.0 / (1.0 + np.exp(-x)))


def _round50(x: float) -> float:
    return float(max(50, round(x / 50) * 50))


def _iso(ts: pd.Timestamp | None) -> str | None:
    return None if ts is None else ts.strftime("%Y-%m-%d")


def generate_dataset(
    seed: int = 42,
    start_month: str = "2025-05",
    n_months: int = 18,
    initial_borrowers: int = 900,
    new_borrowers_per_month: int = 90,
    approval_threshold: float = 0.55,
    inject_dirty_data: bool = True,
    warmup_months: int = WARMUP_MONTHS,
) -> dict[str, pd.DataFrame]:
    """Return a dict of raw tables (as DataFrames) ready to be written to CSV.

    The simulation starts `warmup_months` before `start_month`, so on day one of the
    reporting window there is already a mature loan book (as in a real business).
    """
    rng = np.random.default_rng(seed)
    first = pd.Period(start_month, freq="M") - warmup_months
    months = pd.period_range(start=first, periods=n_months + warmup_months, freq="M")
    det_start = len(months) - DETERIORATION_MONTHS
    challenger_start = warmup_months + CHALLENGER_START_REPORTING_MONTH

    partners = pd.DataFrame(
        [
            {
                "partner_id": pid,
                "partner_name": name,
                "partner_channel": channel,
                "country": country,
            }
            for pid, name, channel, country, *_ in PARTNERS
        ]
    )
    borrowers, state = _make_borrowers(rng, months, initial_borrowers, new_borrowers_per_month)
    applications, scores, plans = _simulate_applications(
        rng, months, borrowers, state, approval_threshold, det_start, challenger_start
    )
    loans, repayments, snapshots, losses = _simulate_loans(rng, months, plans, det_start)

    tables = {
        "partners": partners,
        "borrowers": borrowers,
        "applications": applications,
        "scores": scores,
        "loans": loans,
        "repayments": repayments,
        "delinquency_snapshots": snapshots,
        "loss_events": losses,
    }
    if inject_dirty_data:
        tables = inject_data_quality_issues(tables, rng)
    log.info(
        "generated %s",
        ", ".join(f"{name}={len(df):,}" for name, df in tables.items()),
    )
    return tables


def _make_borrowers(rng, months, initial: int, per_month: int):
    n = initial + per_month * len(months)
    shares = np.array([p[5] for p in PARTNERS])
    partner_idx = rng.choice(len(PARTNERS), size=n, p=shares / shares.sum())
    # Existing customers joined up to 3 years before the window; new ones join each month.
    onboard_idx = np.concatenate(
        [-rng.integers(1, 37, size=initial), np.repeat(np.arange(len(months)), per_month)]
    )
    start = months[0].start_time
    rows, quality = [], np.zeros(n)
    for i in range(n):
        pid, _, _, country, geos, _, partner_effect = PARTNERS[partner_idx[i]]
        geo = str(rng.choice(geos))
        rural = rng.random() < RURAL_SHARE[geo]
        size = SIZE_BANDS[rng.choice(3, p=SIZE_PROBS)]
        business_type = "pharmacy" if rng.random() < 0.55 else "clinic"
        onboarded = (
            start + pd.DateOffset(months=int(onboard_idx[i])) + pd.Timedelta(days=int(rng.integers(0, 28)))
        )
        quality[i] = rng.normal(0, 1) + partner_effect + SIZE_EFFECT[size] + (RURAL_EFFECT if rural else 0)
        rows.append(
            {
                "borrower_id": f"B{i + 1:05d}",
                "business_name": f"{business_type.title()} {i + 1:05d}",
                "business_type": business_type,
                "country": country,
                "geography": geo,
                "area_type": "rural" if rural else "urban",
                "clinic_size_band": size,
                "partner_id": pid,
                "onboarding_date": _iso(onboarded),
            }
        )
    borrowers = pd.DataFrame(rows)
    state = {
        "onboard_idx": onboard_idx,
        "quality": quality,
        "onboarded": pd.to_datetime(borrowers["onboarding_date"]).to_numpy(),
    }
    return borrowers, state


def _simulate_applications(rng, months, borrowers, state, threshold, det_start, challenger_start):
    n = len(borrowers)
    onboard_idx, quality = state["onboard_idx"], state["quality"]
    partner = borrowers["partner_id"].to_numpy()
    size = borrowers["clinic_size_band"].to_numpy()
    busy_until = np.full(n, -1)
    declines = np.zeros(n)  # declined borrowers become less likely to re-apply
    apps, scores, plans = [], [], []
    app_n = loan_n = 0

    for t, month in enumerate(months):
        p_apply = np.where(onboard_idx == t, 0.55, np.where(busy_until >= t, 0.02, 0.20 * 0.5**declines))
        applicants = np.flatnonzero((onboard_idx <= t) & (rng.random(n) < p_apply))
        for i in applicants:
            app_n += 1
            stressed = partner[i] == DETERIORATING_PARTNER and t >= det_start
            q_now = quality[i] - (STRESS_QUALITY_DROP if stressed else 0.0)
            app_date = month.start_time + pd.Timedelta(days=int(rng.integers(0, month.days_in_month)))
            app_date = max(app_date, pd.Timestamp(state["onboarded"][i]))
            score_v1 = _sigmoid(0.55 + 1.0 * (q_now + rng.normal(0, 0.55)))
            score_v2 = _sigmoid(0.60 + 1.2 * (q_now + rng.normal(0, 0.35)))
            requested = _round50(min(50000, rng.lognormal(np.log(SIZE_MEDIAN_AMOUNT[size[i]]), 0.45)))
            sales = round(
                requested * rng.uniform(2.5, 5) * np.exp(0.15 * q_now) * (0.75 if stressed else 1), -1
            )
            approved = score_v1 >= threshold
            approved_amount = (
                (requested if score_v1 >= 0.70 else _round50(requested * 0.8)) if approved else None
            )
            app_id = f"A{app_n:06d}"
            apps.append(
                {
                    "application_id": app_id,
                    "borrower_id": borrowers.at[i, "borrower_id"],
                    "partner_id": partner[i],
                    "application_date": _iso(app_date),
                    "requested_amount": requested,
                    "monthly_sales_estimate": float(sales),
                    "score": round(score_v1, 4),
                    "model_version": CHAMPION,
                    "decision": "approved" if approved else "declined",
                    "approved_amount": approved_amount,
                }
            )
            scores.append(
                {
                    "score_id": f"SC{len(scores) + 1:07d}",
                    "application_id": app_id,
                    "model_version": CHAMPION,
                    "model_role": "champion",
                    "score": round(score_v1, 4),
                    "scored_at": _iso(app_date),
                }
            )
            if t >= challenger_start:
                scores.append(
                    {
                        "score_id": f"SC{len(scores) + 1:07d}",
                        "application_id": app_id,
                        "model_version": CHALLENGER,
                        "model_role": "challenger",
                        "score": round(score_v2, 4),
                        "scored_at": _iso(app_date),
                    }
                )
            if approved:
                loan_n += 1
                tenor = 3 if approved_amount < 2500 else int(rng.choice([3, 6], p=[0.4, 0.6]))
                disb = min(app_date + pd.Timedelta(days=int(rng.integers(0, 3))), month.end_time.normalize())
                plans.append(
                    {
                        "loan_id": f"L{loan_n:06d}",
                        "application_id": app_id,
                        "borrower_id": borrowers.at[i, "borrower_id"],
                        "partner_id": partner[i],
                        "t0": t,
                        "disbursement_date": disb,
                        "principal": float(approved_amount),
                        "tenor": tenor,
                        "quality": quality[i],
                    }
                )
                busy_until[i] = t + tenor
            else:
                declines[i] += 1
    return pd.DataFrame(apps), pd.DataFrame(scores), plans


def _simulate_loans(rng, months, plans, det_start):
    n_months = len(months)
    month_ends = [m.end_time.normalize() for m in months]
    month_starts = [m.start_time for m in months]
    cutoff = month_ends[-1]
    loans, repayments, snapshots, losses = [], [], [], []

    for plan in plans:
        principal, tenor, q, disb = (
            plan["principal"],
            plan["tenor"],
            plan["quality"],
            plan["disbursement_date"],
        )
        partner_stressed = plan["partner_id"] == DETERIORATING_PARTNER
        inst_principal = principal / tenor
        inst_amount = round(principal * (1 + MONTHLY_FEE_RATE * tenor) / tenor, 2)
        due = [disb + pd.Timedelta(days=30 * (k + 1)) for k in range(tenor)]
        status = ["pending"] * tenor
        paid_on: list[pd.Timestamp | None] = [None] * tenor
        final, end_date = "active", None
        prev_end = disb - pd.Timedelta(days=1)

        for t in range(plan["t0"], n_months):
            me = month_ends[t]
            stressed = partner_stressed and t >= det_start
            p_miss = _sigmoid(-2.6 - 0.9 * q + (STRESS_MISS_LOGIT if stressed else 0.0))
            p_cure = _sigmoid(-0.2 + 0.5 * q - (1.3 if stressed else 0.0))
            due_now = [k for k in range(tenor) if prev_end < due[k] <= me]
            arrears = [k for k in range(tenor) if status[k] == "missed"]
            if due_now or arrears:
                pays = rng.random() < (p_cure if arrears else 1 - p_miss)
                if pays:
                    anchor = due[due_now[0]] if due_now else me - pd.Timedelta(days=int(rng.integers(0, 20)))
                    for k in arrears:
                        status[k] = "paid_late"
                        paid_on[k] = min(me, anchor + pd.Timedelta(days=int(rng.integers(0, 6))))
                    for k in due_now:
                        status[k] = "paid_on_time"
                        paid_on[k] = max(disb, due[k] - pd.Timedelta(days=int(rng.integers(0, 4))))
                else:
                    for k in due_now:
                        status[k] = "missed"
            prev_end = me

            if all(s.startswith("paid") for s in status):
                final, end_date = "closed", max(paid_on)
                break
            unpaid = [k for k in range(tenor) if status[k] == "missed"]
            dpd = (me - due[unpaid[0]]).days if unpaid else 0
            outstanding = round(inst_principal * sum(s in ("missed", "pending") for s in status), 2)
            if dpd > WRITE_OFF_DPD:
                final, end_date = "written_off", me
                losses.append(
                    {
                        "event_id": f"E{len(losses) + 1:05d}",
                        "loan_id": plan["loan_id"],
                        "event_type": "write_off",
                        "event_date": _iso(me),
                        "amount": outstanding,
                    }
                )
                if rng.random() < 0.40:
                    total = outstanding * rng.uniform(0.15, 0.5)
                    n_pay = int(rng.integers(1, 3))
                    for _ in range(n_pay):
                        tr = t + int(rng.integers(1, 5))
                        if tr < n_months:
                            losses.append(
                                {
                                    "event_id": f"E{len(losses) + 1:05d}",
                                    "loan_id": plan["loan_id"],
                                    "event_type": "recovery",
                                    "event_date": _iso(
                                        month_starts[tr] + pd.Timedelta(days=int(rng.integers(0, 27)))
                                    ),
                                    "amount": round(total / n_pay, 2),
                                }
                            )
                break
            snapshots.append(
                {
                    "snapshot_id": f"S{len(snapshots) + 1:07d}",
                    "loan_id": plan["loan_id"],
                    "snapshot_month": str(months[t]),
                    "dpd": int(dpd),
                    "outstanding_balance": outstanding,
                }
            )

        for k in range(tenor):
            if due[k] > cutoff or (final == "written_off" and due[k] > end_date):
                continue
            paid = status[k].startswith("paid")
            repayments.append(
                {
                    "repayment_id": f"R{len(repayments) + 1:07d}",
                    "loan_id": plan["loan_id"],
                    "instalment_number": k + 1,
                    "due_date": _iso(due[k]),
                    "amount_due": inst_amount,
                    "amount_paid": inst_amount if paid else 0.0,
                    "paid_date": _iso(paid_on[k]) if paid else None,
                    "status": status[k],
                }
            )
        loans.append(
            {
                "loan_id": plan["loan_id"],
                "application_id": plan["application_id"],
                "borrower_id": plan["borrower_id"],
                "partner_id": plan["partner_id"],
                "disbursement_date": _iso(disb),
                "principal": principal,
                "tenor_months": tenor,
                "instalment_amount": inst_amount,
                "loan_status": final,
            }
        )
    return (
        pd.DataFrame(loans),
        pd.DataFrame(repayments),
        pd.DataFrame(snapshots),
        pd.DataFrame(losses, columns=["event_id", "loan_id", "event_type", "event_date", "amount"]),
    )


def inject_data_quality_issues(tables: dict[str, pd.DataFrame], rng) -> dict[str, pd.DataFrame]:
    """Plant realistic data problems so the validation layer has something to catch."""
    t = {name: df.copy() for name, df in tables.items()}

    # Borrowers: inconsistent labels ("Urban", "urban ", "URBAN") and a few duplicate rows.
    b = t["borrowers"]
    variants = {"urban": ["Urban", "urban ", "URBAN"], "rural": ["Rural", " rural", "RURAL"]}
    idx = rng.choice(b.index, size=int(len(b) * 0.12), replace=False)
    b.loc[idx, "area_type"] = [str(rng.choice(variants[v])) for v in b.loc[idx, "area_type"]]
    idx = rng.choice(b.index, size=int(len(b) * 0.05), replace=False)
    b.loc[idx, "clinic_size_band"] = [
        v.title() if rng.random() < 0.5 else v.upper() + " " for v in b.loc[idx, "clinic_size_band"]
    ]
    t["borrowers"] = pd.concat([b, b.sample(3, random_state=1)], ignore_index=True)

    # Partners: one messy channel label.
    p = t["partners"]
    p.loc[p["partner_id"] == "P06", "partner_channel"] = "Distributor "

    # Applications: impossible dates, missing decisions, missing / unknown borrowers, duplicates.
    a = t["applications"]
    declined = rng.choice(a.index[a["decision"] == "declined"], size=13, replace=False)
    a.loc[declined[:3], "application_date"] = ["2025-02-30", "not_recorded", "2027-03-01"]
    a.loc[declined[3:9], "decision"] = None
    a.loc[declined[9:11], "borrower_id"] = None
    a.loc[declined[11:13], "borrower_id"] = "B99999"
    t["applications"] = pd.concat([a, a.sample(5, random_state=2)], ignore_index=True)

    # Delinquency snapshots: impossible DPD values.
    s = t["delinquency_snapshots"]
    s["dpd"] = s["dpd"].astype(object)
    bad = rng.choice(s.index, size=4, replace=False)
    s.loc[bad, "dpd"] = [-7, -1, 4000, 99999]

    # Repayments: missing statuses (the validator should infer them from the payment facts).
    r = t["repayments"]
    r.loc[rng.choice(r.index, size=12, replace=False), "status"] = None

    # Loss events: one negative recovery amount.
    e = t["loss_events"]
    rec = e.index[e["event_type"] == "recovery"]
    if len(rec):
        e.loc[rec[0], "amount"] = -abs(float(e.loc[rec[0], "amount"]))
    return t
