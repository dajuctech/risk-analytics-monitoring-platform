"""Load raw files and save processed tables.

Raw CSVs are read with every column as text. That is deliberate: the validation step decides
what is a valid number or date, so nothing is silently converted on the way in.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from src.utils.logger import get_logger

log = get_logger(__name__)

RAW_TABLES = [
    "partners",
    "borrowers",
    "applications",
    "scores",
    "loans",
    "repayments",
    "delinquency_snapshots",
    "loss_events",
]


def save_raw(tables: dict[str, pd.DataFrame], raw_dir: Path) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(raw_dir / f"{name}.csv", index=False)
    log.info("wrote %d raw tables to %s", len(tables), raw_dir)


def load_raw(raw_dir: Path) -> dict[str, pd.DataFrame]:
    missing = [t for t in RAW_TABLES if not (raw_dir / f"{t}.csv").exists()]
    if missing:
        raise FileNotFoundError(
            f"Raw files missing in {raw_dir}: {missing}. Run `make pipeline` to generate them."
        )
    tables = {t: pd.read_csv(raw_dir / f"{t}.csv", dtype=str) for t in RAW_TABLES}
    log.info("loaded raw tables: %s", ", ".join(f"{t}={len(df):,}" for t, df in tables.items()))
    return tables


def _for_storage(df: pd.DataFrame) -> pd.DataFrame:
    """Dates become ISO text so SQLite, CSV and the API all see the same values."""
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].dt.strftime("%Y-%m-%d")
        elif pd.api.types.is_bool_dtype(out[col]):
            out[col] = out[col].astype(int)
    return out


def save_tables(tables: dict[str, pd.DataFrame], db_path: Path, csv_dir: Path | None = None) -> None:
    """Write tables to SQLite (replacing each table) and optionally to CSV."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if csv_dir is not None:
        csv_dir.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as con:
        for name, df in tables.items():
            stored = _for_storage(df)
            stored.to_sql(name, con, if_exists="replace", index=False)
            if csv_dir is not None:
                stored.to_csv(csv_dir / f"{name}.csv", index=False)
        con.commit()
    log.info("saved %d tables to %s", len(tables), db_path.name)


def read_table(db_path: Path, name: str) -> pd.DataFrame:
    with closing(sqlite3.connect(db_path)) as con:
        return pd.read_sql(f'SELECT * FROM "{name}"', con)
