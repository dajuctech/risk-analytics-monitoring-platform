"""Data Engineering layer: each validation rule catches what it should, and nothing else."""

from __future__ import annotations

import pandas as pd
import pytest

from src.data.generate import generate_dataset
from src.data.load import load_raw, save_raw
from src.data.validate import (
    SchemaError,
    ValidationLog,
    check_dates,
    check_foreign_key,
    check_missing_ids,
    check_numeric,
    check_required_columns,
    drop_duplicate_ids,
    infer_repayment_status,
    normalise_labels,
    validate_all,
)

LO, HI = pd.Timestamp("2020-01-01"), pd.Timestamp("2026-10-31")


def test_missing_required_column_stops_the_pipeline():
    with pytest.raises(SchemaError, match="partner_channel"):
        check_required_columns(pd.DataFrame({"partner_id": ["P01"]}), "partners")


def test_missing_ids_rejected():
    log = ValidationLog()
    df = pd.DataFrame({"application_id": ["A1", "A2", None, "A4"], "borrower_id": ["B1", " ", "B3", "B4"]})
    out = check_missing_ids(df, "applications", ["application_id", "borrower_id"], "application_id", log)
    assert out["application_id"].tolist() == ["A1", "A4"]
    assert {r["rule"] for r in log.rejected} == {"missing_id"}
    assert len(log.rejected) == 2


def test_duplicate_ids_keep_first():
    log = ValidationLog()
    df = pd.DataFrame({"borrower_id": ["B1", "B2", "B1"], "x": [1, 2, 3]})
    out = drop_duplicate_ids(df, "borrowers", "borrower_id", log)
    assert out["x"].tolist() == [1, 2]
    assert log.rejected[0]["rule"] == "duplicate_id"


def test_inconsistent_labels_are_corrected_and_unknown_rejected():
    log = ValidationLog()
    df = pd.DataFrame(
        {
            "borrower_id": ["B1", "B2", "B3", "B4", "B5"],
            "area_type": ["Urban", "urban ", "URBAN", " rural", "suburb"],
        }
    )
    out = normalise_labels(df, "borrowers", "area_type", {"urban", "rural"}, "borrower_id", log)
    assert out["area_type"].tolist() == ["urban", "urban", "urban", "rural"]
    assert len(log.corrections) == 4
    assert [r["record_id"] for r in log.rejected] == ["B5"]


def test_missing_decision_status_rejected():
    log = ValidationLog()
    df = pd.DataFrame({"application_id": ["A1", "A2"], "decision": ["approved", None]})
    out = normalise_labels(
        df,
        "applications",
        "decision",
        {"approved", "declined"},
        "application_id",
        log,
        missing_rule="missing_decision_status",
    )
    assert out["application_id"].tolist() == ["A1"]
    assert log.rejected[0]["rule"] == "missing_decision_status"


@pytest.mark.parametrize("bad", ["2025-02-30", "not_recorded", "2027-03-01", "1999-01-01"])
def test_invalid_dates_rejected(bad):
    log = ValidationLog()
    df = pd.DataFrame({"id": ["ok", "bad"], "d": ["2025-06-15", bad]})
    out = check_dates(df, "t", "d", "id", log, LO, HI)
    assert out["id"].tolist() == ["ok"]
    assert out["d"].iloc[0] == pd.Timestamp("2025-06-15")
    assert log.rejected[0]["rule"] == "invalid_date"


@pytest.mark.parametrize("bad", ["-7", "99999", "abc"])
def test_invalid_dpd_rejected(bad):
    log = ValidationLog()
    df = pd.DataFrame({"snapshot_id": ["S1", "S2"], "dpd": ["45", bad]})
    out = check_numeric(df, "delinquency_snapshots", "dpd", "snapshot_id", log, 0, 720, rule="invalid_dpd")
    assert out["dpd"].tolist() == [45]
    assert log.rejected[0]["rule"] == "invalid_dpd"


def test_broken_foreign_key_rejected():
    log = ValidationLog()
    df = pd.DataFrame({"application_id": ["A1", "A2"], "borrower_id": ["B1", "B99999"]})
    out = check_foreign_key(df, "applications", "borrower_id", ["B1"], "application_id", log, "borrowers")
    assert out["application_id"].tolist() == ["A1"]
    assert log.rejected[0]["rule"] == "broken_foreign_key"


def test_missing_repayment_status_inferred_from_payment_facts():
    log = ValidationLog()
    df = pd.DataFrame(
        {
            "repayment_id": ["R1", "R2", "R3", "R4"],
            "due_date": pd.to_datetime(["2026-01-10"] * 4),
            "paid_date": pd.to_datetime(["2026-01-08", "2026-01-20", None, None]),
            "amount_paid": [100.0, 100.0, 0.0, None],
            "status": [None, None, None, None],
        }
    )
    out = infer_repayment_status(df, "repayments", "repayment_id", log)
    assert out["status"].tolist() == ["paid_on_time", "paid_late", "missed"]
    assert [r["record_id"] for r in log.rejected] == ["R4"]  # nothing to infer from
    assert len(log.corrections) == 3


def test_planted_dirty_data_is_caught_end_to_end(tmp_path):
    save_raw(generate_dataset(seed=7), tmp_path)
    raw = load_raw(tmp_path)
    result = validate_all(raw, pd.Timestamp("2026-10-31"))
    s = result.summary.set_index("table")
    rules = result.rejected.groupby(["table", "rule"]).size()
    assert rules[("applications", "duplicate_id")] == 5
    assert rules[("applications", "invalid_date")] == 3
    assert rules[("applications", "missing_decision_status")] == 6
    assert rules[("applications", "missing_id")] == 2
    assert rules[("applications", "broken_foreign_key")] == 2
    assert rules[("borrowers", "duplicate_id")] == 3
    assert rules[("delinquency_snapshots", "invalid_dpd")] == 4
    assert rules[("loss_events", "impossible_value")] == 1
    assert (result.corrections["rule"] == "inferred_repayment_status").sum() == 12
    assert (result.corrections["rule"] == "inconsistent_label").sum() > 100
    # every row is accounted for: clean + rejected = raw
    assert ((s["rows_clean"] + s["rows_rejected"]) == s["rows_in"]).all()
    # clean data has only canonical labels
    assert set(result.clean["borrowers"]["area_type"]) == {"urban", "rural"}
    assert set(result.clean["partners"]["partner_channel"]) <= {
        "distributor",
        "pharmacy_network",
        "direct",
        "ngo_programme",
    }
