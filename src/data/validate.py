"""Validate and clean raw tables before anything is calculated from them.

Each check either:
- rejects a record (it is removed and written to the rejected-records log with the reason), or
- corrects a record (a safe, obvious fix such as "URBAN " -> "urban", logged as a correction).

Checks (PRD 14.2): missing IDs, invalid dates, duplicated records, inconsistent segment labels,
invalid DPD values, missing repayment or decision statuses - plus impossible numbers and broken
links between tables (a loan pointing to an application that does not exist).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.utils.definitions import ALLOWED_LABELS
from src.utils.logger import get_logger

log = get_logger(__name__)

REQUIRED_COLUMNS: dict[str, list[str]] = {
    "partners": ["partner_id", "partner_name", "partner_channel", "country"],
    "borrowers": [
        "borrower_id",
        "business_type",
        "country",
        "geography",
        "area_type",
        "clinic_size_band",
        "partner_id",
        "onboarding_date",
    ],
    "applications": [
        "application_id",
        "borrower_id",
        "partner_id",
        "application_date",
        "requested_amount",
        "monthly_sales_estimate",
        "score",
        "model_version",
        "decision",
        "approved_amount",
    ],
    "scores": ["score_id", "application_id", "model_version", "model_role", "score", "scored_at"],
    "loans": [
        "loan_id",
        "application_id",
        "borrower_id",
        "partner_id",
        "disbursement_date",
        "principal",
        "tenor_months",
        "instalment_amount",
    ],
    "repayments": [
        "repayment_id",
        "loan_id",
        "due_date",
        "amount_due",
        "amount_paid",
        "paid_date",
        "status",
    ],
    "delinquency_snapshots": [
        "snapshot_id",
        "loan_id",
        "snapshot_month",
        "dpd",
        "outstanding_balance",
    ],
    "loss_events": ["event_id", "loan_id", "event_type", "event_date", "amount"],
}

MAX_DPD = 720


class SchemaError(ValueError):
    """A table is missing columns the platform needs. The pipeline stops instead of guessing."""


def _plain(value):
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if value is pd.NaT:
        return None
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, np.generic):
        return value.item()
    return value


@dataclass
class ValidationLog:
    rejected: list[dict] = field(default_factory=list)
    corrections: list[dict] = field(default_factory=list)

    def reject(self, table: str, rows: pd.DataFrame, id_col: str, rule: str, detail: str) -> None:
        for _, row in rows.iterrows():
            self.rejected.append(
                {
                    "table": table,
                    "record_id": _plain(row.get(id_col)),
                    "rule": rule,
                    "detail": detail,
                    "raw_record": json.dumps({k: _plain(v) for k, v in row.items()}, default=str),
                }
            )

    def correct(self, table: str, record_id, column: str, old, new, rule: str) -> None:
        self.corrections.append(
            {
                "table": table,
                "record_id": _plain(record_id),
                "column": column,
                "old_value": _plain(old),
                "new_value": _plain(new),
                "rule": rule,
            }
        )


@dataclass
class ValidationResult:
    clean: dict[str, pd.DataFrame]
    rejected: pd.DataFrame
    corrections: pd.DataFrame
    summary: pd.DataFrame


# ---------------------------------------------------------------------------
# Individual checks. Each returns the rows that passed.
# ---------------------------------------------------------------------------
def check_required_columns(df: pd.DataFrame, table: str) -> None:
    missing = [c for c in REQUIRED_COLUMNS[table] if c not in df.columns]
    if missing:
        raise SchemaError(f"{table} is missing required columns: {missing}")


def _blank(s: pd.Series) -> pd.Series:
    return s.isna() | (s.fillna("").astype(str).str.strip() == "")


def check_missing_ids(df, table, cols, id_col, log: ValidationLog):
    mask = pd.concat([_blank(df[c]) for c in cols], axis=1).any(axis=1)
    log.reject(table, df[mask], id_col, "missing_id", f"one of {cols} is empty")
    return df.loc[~mask].copy()


def drop_duplicate_ids(df, table, id_col, log: ValidationLog):
    mask = df.duplicated(subset=[id_col], keep="first")
    log.reject(table, df[mask], id_col, "duplicate_id", f"{id_col} appears more than once")
    return df.loc[~mask].copy()


def normalise_labels(df, table, col, allowed, id_col, log: ValidationLog, missing_rule=None):
    """Trim / lower-case labels, log the fixes, reject what is still not a known label."""
    original = df[col]
    cleaned = original.fillna("").astype(str).str.strip().str.lower().str.replace(" ", "_")
    changed = original.notna() & (cleaned != original.fillna(""))
    for rid, old, new in zip(df.loc[changed, id_col], original[changed], cleaned[changed], strict=True):
        log.correct(table, rid, col, old, new, "inconsistent_label")
    df = df.assign(**{col: cleaned})
    empty = df[col] == ""
    if missing_rule:
        log.reject(table, df[empty], id_col, missing_rule, f"{col} is empty")
        df = df.loc[~empty]
    unknown = ~df[col].isin(allowed)
    log.reject(table, df[unknown], id_col, "inconsistent_label", f"{col} must be one of {sorted(allowed)}")
    return df.loc[~unknown].copy()


def check_dates(df, table, col, id_col, log, min_date, max_date, required=True, fmt="%Y-%m-%d"):
    raw = df[col]
    parsed = pd.to_datetime(raw, format=fmt, errors="coerce")
    missing = _blank(raw)
    bad = (parsed.isna() & ~missing) | (parsed < min_date) | (parsed > max_date)
    if required:
        bad |= missing
    log.reject(
        table,
        df[bad],
        id_col,
        "invalid_date",
        f"{col} must be a real date between {min_date:%Y-%m-%d} and {max_date:%Y-%m-%d}",
    )
    out = df.loc[~bad].copy()
    out[col] = parsed[~bad]
    return out


def check_numeric(
    df, table, col, id_col, log, min_value=None, max_value=None, required=True, rule="impossible_value"
):
    values = pd.to_numeric(df[col], errors="coerce")
    missing = _blank(df[col])
    bad = values.isna() & ~missing  # text where a number should be
    if required:
        bad |= missing
    if min_value is not None:
        bad |= values < min_value
    if max_value is not None:
        bad |= values > max_value
    log.reject(
        table,
        df[bad],
        id_col,
        rule,
        f"{col} must be a number between {min_value} and {max_value}",
    )
    out = df.loc[~bad].copy()
    out[col] = values[~bad]
    return out


def check_foreign_key(df, table, col, parent_ids, id_col, log, parent_table):
    bad = ~df[col].isin(set(parent_ids))
    log.reject(table, df[bad], id_col, "broken_foreign_key", f"{col} not found in {parent_table}")
    return df.loc[~bad].copy()


def infer_repayment_status(df, table, id_col, log: ValidationLog):
    """Fill a missing status from the payment facts; reject if the facts are missing too."""
    missing = _blank(df["status"])
    cannot_infer = missing & df["amount_paid"].isna()
    log.reject(
        table,
        df[cannot_infer],
        id_col,
        "missing_repayment_status",
        "status and amount_paid are both empty",
    )
    df = df.loc[~cannot_infer].copy()
    missing = _blank(df["status"])
    paid = df["amount_paid"].fillna(0) > 0
    on_time = paid & df["paid_date"].notna() & (df["paid_date"] <= df["due_date"])
    inferred = pd.Series(
        np.select([on_time, paid], ["paid_on_time", "paid_late"], default="missed"), index=df.index
    )
    for rid, new in zip(df.loc[missing, id_col], inferred[missing], strict=True):
        log.correct(table, rid, "status", None, new, "inferred_repayment_status")
    df["status"] = df["status"].where(~missing, inferred)
    df["amount_paid"] = df["amount_paid"].fillna(0.0)
    return df


# ---------------------------------------------------------------------------
# Table-by-table validation
# ---------------------------------------------------------------------------
def validate_all(
    raw: dict[str, pd.DataFrame], cutoff: pd.Timestamp, min_date: str = "2015-01-01"
) -> ValidationResult:
    lg = ValidationLog()
    lo, hi = pd.Timestamp(min_date), pd.Timestamp(cutoff)
    for name, df in raw.items():
        check_required_columns(df, name)

    # Partners
    p = check_missing_ids(raw["partners"], "partners", ["partner_id"], "partner_id", lg)
    p = drop_duplicate_ids(p, "partners", "partner_id", lg)
    p = normalise_labels(
        p, "partners", "partner_channel", ALLOWED_LABELS["partner_channel"], "partner_id", lg
    )

    # Borrowers
    t, k = "borrowers", "borrower_id"
    b = check_missing_ids(raw[t], t, [k, "partner_id"], k, lg)
    b = drop_duplicate_ids(b, t, k, lg)
    for col in ("area_type", "clinic_size_band", "business_type"):
        b = normalise_labels(b, t, col, ALLOWED_LABELS[col], k, lg)
    b["geography"] = b["geography"].str.strip().str.title()
    b = check_dates(b, t, "onboarding_date", k, lg, lo, hi)
    b = check_foreign_key(b, t, "partner_id", p["partner_id"], k, lg, "partners")

    # Applications
    t, k = "applications", "application_id"
    a = check_missing_ids(raw[t], t, [k, "borrower_id", "partner_id"], k, lg)
    a = drop_duplicate_ids(a, t, k, lg)
    a = check_dates(a, t, "application_date", k, lg, lo, hi)
    a = check_numeric(a, t, "requested_amount", k, lg, 1, 1_000_000)
    a = check_numeric(a, t, "monthly_sales_estimate", k, lg, 0, None, required=False)
    a = check_numeric(a, t, "score", k, lg, 0, 1)
    a = check_numeric(a, t, "approved_amount", k, lg, 0, 1_000_000, required=False)
    a = normalise_labels(
        a, t, "decision", ALLOWED_LABELS["decision"], k, lg, missing_rule="missing_decision_status"
    )
    a = check_foreign_key(a, t, "borrower_id", b["borrower_id"], k, lg, "borrowers")
    a = check_foreign_key(a, t, "partner_id", p["partner_id"], k, lg, "partners")

    # Scores (historical model outputs from champion and challenger)
    t, k = "scores", "score_id"
    s = check_missing_ids(raw[t], t, [k, "application_id"], k, lg)
    s = drop_duplicate_ids(s, t, k, lg)
    s = check_foreign_key(s, t, "application_id", a["application_id"], k, lg, "applications")
    s = check_numeric(s, t, "score", k, lg, 0, 1)
    s = normalise_labels(s, t, "model_version", ALLOWED_LABELS["model_version"], k, lg)
    s = normalise_labels(s, t, "model_role", ALLOWED_LABELS["model_role"], k, lg)
    s = check_dates(s, t, "scored_at", k, lg, lo, hi)

    # Loans
    t, k = "loans", "loan_id"
    ln = check_missing_ids(raw[t], t, [k, "application_id"], k, lg)
    ln = drop_duplicate_ids(ln, t, k, lg)
    ln = check_foreign_key(ln, t, "application_id", a["application_id"], k, lg, "applications")
    ln = check_dates(ln, t, "disbursement_date", k, lg, lo, hi)
    ln = check_numeric(ln, t, "principal", k, lg, 1, 1_000_000)
    ln = check_numeric(ln, t, "tenor_months", k, lg, 1, 24)
    ln = check_numeric(ln, t, "instalment_amount", k, lg, 0.01, 1_000_000)
    ln["tenor_months"] = ln["tenor_months"].astype(int)

    # Repayments
    t, k = "repayments", "repayment_id"
    r = check_missing_ids(raw[t], t, [k, "loan_id"], k, lg)
    r = drop_duplicate_ids(r, t, k, lg)
    r = check_foreign_key(r, t, "loan_id", ln["loan_id"], k, lg, "loans")
    r = check_dates(r, t, "due_date", k, lg, lo, hi)
    r = check_dates(r, t, "paid_date", k, lg, lo, hi, required=False)
    r = check_numeric(r, t, "amount_due", k, lg, 0.01, 1_000_000)
    r = check_numeric(r, t, "amount_paid", k, lg, 0, 1_000_000, required=False)
    r = infer_repayment_status(r, t, k, lg)
    r = normalise_labels(r, t, "status", ALLOWED_LABELS["repayment_status"], k, lg)

    # Delinquency snapshots (month-end DPD per loan)
    t, k = "delinquency_snapshots", "snapshot_id"
    d = check_missing_ids(raw[t], t, [k, "loan_id"], k, lg)
    d = drop_duplicate_ids(d, t, k, lg)
    d = check_foreign_key(d, t, "loan_id", ln["loan_id"], k, lg, "loans")
    d = check_dates(d, t, "snapshot_month", k, lg, lo, hi, fmt="%Y-%m")
    d["snapshot_month"] = d["snapshot_month"].dt.strftime("%Y-%m")
    d = check_numeric(d, t, "dpd", k, lg, 0, MAX_DPD, rule="invalid_dpd")
    d = check_numeric(d, t, "outstanding_balance", k, lg, 0, 1_000_000)
    d["dpd"] = d["dpd"].astype(int)

    # Write-offs and recoveries
    t, k = "loss_events", "event_id"
    e = check_missing_ids(raw[t], t, [k, "loan_id"], k, lg)
    e = drop_duplicate_ids(e, t, k, lg)
    e = check_foreign_key(e, t, "loan_id", ln["loan_id"], k, lg, "loans")
    e = normalise_labels(e, t, "event_type", ALLOWED_LABELS["event_type"], k, lg)
    e = check_dates(e, t, "event_date", k, lg, lo, hi)
    e = check_numeric(e, t, "amount", k, lg, 0.01, 1_000_000)

    clean = {
        "partners": p,
        "borrowers": b,
        "applications": a,
        "scores": s,
        "loans": ln,
        "repayments": r,
        "delinquency_snapshots": d,
        "loss_events": e,
    }
    clean = {name: df.reset_index(drop=True) for name, df in clean.items()}

    rejected = pd.DataFrame(lg.rejected, columns=["table", "record_id", "rule", "detail", "raw_record"])
    corrections = pd.DataFrame(
        lg.corrections, columns=["table", "record_id", "column", "old_value", "new_value", "rule"]
    )
    summary = _summarise(raw, clean, rejected, corrections)
    log.info(
        "validation: %d rows rejected, %d corrections across %d tables",
        len(rejected),
        len(corrections),
        len(clean),
    )
    return ValidationResult(clean, rejected, corrections, summary)


def _summarise(raw, clean, rejected, corrections) -> pd.DataFrame:
    rows = []
    for name in raw:
        rej = rejected[rejected["table"] == name]
        cor = corrections[corrections["table"] == name]
        rows.append(
            {
                "table": name,
                "rows_in": len(raw[name]),
                "rows_clean": len(clean[name]),
                "rows_rejected": len(rej),
                "rows_corrected": cor["record_id"].nunique(),
                "rejection_rate": len(rej) / len(raw[name]) if len(raw[name]) else 0.0,
                "rejected_by_rule": json.dumps(rej["rule"].value_counts().to_dict()),
                "corrected_by_rule": json.dumps(cor["rule"].value_counts().to_dict()),
            }
        )
    return pd.DataFrame(rows)
