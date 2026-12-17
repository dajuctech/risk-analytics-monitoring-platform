"""Central configuration.

Every setting has a sensible default so the project runs with no setup. Any value can be
overridden with an environment variable prefixed ``RA_`` (for example ``RA_SEED=7``) or a
``.env`` file in the project root. See ``.env.example``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RA_", env_file=PROJECT_ROOT / ".env", extra="ignore")

    # Where things live
    data_dir: Path = PROJECT_ROOT / "data"
    reports_dir: Path = PROJECT_ROOT / "reports"
    db_filename: str = "risk_analytics.db"

    # Synthetic data generator
    seed: int = 42
    start_month: str = "2025-05"
    n_months: int = 18
    initial_borrowers: int = 900
    new_borrowers_per_month: int = 90

    # Credit policy and monitoring
    approval_threshold: float = 0.55
    champion_model_version: str = "v1.0"
    challenger_model_version: str = "v2.0"
    baseline_months: int = 6
    fairness_window_months: int = 6

    # Services
    api_host: str = "0.0.0.0"
    api_port: int = 8001
    log_level: str = "INFO"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def clean_dir(self) -> Path:
        return self.processed_dir / "clean"

    @property
    def reporting_dir(self) -> Path:
        return self.processed_dir / "reporting"

    @property
    def db_path(self) -> Path:
        return self.processed_dir / self.db_filename

    @property
    def charts_dir(self) -> Path:
        return self.reports_dir / "charts"

    @property
    def monthly_dir(self) -> Path:
        return self.reports_dir / "monthly"

    @property
    def governance_dir(self) -> Path:
        return self.reports_dir / "governance"


@lru_cache
def get_settings() -> Settings:
    return Settings()
