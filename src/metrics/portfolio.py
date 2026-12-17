"""Portfolio metrics (PRD 14.4): volume, approvals, repayments and portfolio at risk."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.utils.definitions import PAR_DAYS


def approval_rate(decisions: pd.Series) -> float:
    """approved / (approved + declined). Anything else is ignored."""
    decided = decisions.isin(["approved", "declined"])
    n = int(decided.sum())
    return float((decisions == "approved").sum() / n) if n else float("nan")


def portfolio_at_risk(dpd: pd.Series, balance: pd.Series, days: int = PAR_DAYS) -> float:
    """Share of outstanding balance on loans more than `days` past due."""
    total = float(balance.sum())
    return float(balance[dpd > days].sum() / total) if total > 0 else float("nan")


def repayment_rate(amount_due: pd.Series, amount_paid: pd.Series) -> float:
    due = float(amount_due.sum())
    return float(amount_paid.sum() / due) if due > 0 else float("nan")


def repeat_borrowing_rate(is_repeat: pd.Series) -> float:
    return float(is_repeat.mean()) if len(is_repeat) else float("nan")


def portfolio_summary(
    fact_apps: pd.DataFrame,
    fact_loans: pd.DataFrame,
    fact_loan_month: pd.DataFrame,
    fact_repayments: pd.DataFrame,
    months: list[str],
) -> pd.DataFrame:
    """One row per reporting month with every headline portfolio metric."""
    rows = []
    for m in months:
        apps = fact_apps[fact_apps["reporting_month"] == m]
        loans = fact_loans[fact_loans["disbursement_month"] == m]
        snap = fact_loan_month[fact_loan_month["snapshot_month"] == m]
        rep = fact_repayments[fact_repayments["due_month"] == m]
        approvals = int((apps["decision"] == "approved").sum())
        declines = int((apps["decision"] == "declined").sum())
        financed = float(loans["principal"].sum())
        ar = approval_rate(apps["decision"])
        rows.append(
            {
                "reporting_month": m,
                "applications": len(apps),
                "approvals": approvals,
                "declines": declines,
                "approval_rate": ar,
                "decline_rate": 1 - ar if not np.isnan(ar) else np.nan,
                "loans_disbursed": len(loans),
                "financed_volume": financed,
                "average_loan_size": financed / len(loans) if len(loans) else np.nan,
                "repeat_borrowing_rate": repeat_borrowing_rate(loans["is_repeat"]),
                "repayment_rate": repayment_rate(rep["amount_due"], rep["amount_paid"]),
                "active_portfolio_count": int(snap["loan_id"].nunique()),
                "outstanding_balance": float(snap["outstanding_balance"].sum()),
                "portfolio_at_risk_30": portfolio_at_risk(snap["dpd"], snap["outstanding_balance"]),
            }
        )
    return pd.DataFrame(rows)
