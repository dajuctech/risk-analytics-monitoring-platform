"""Shared fixtures. The full pipeline runs once per test session into a temporary folder,
so tests never touch (or depend on) the real data/ and reports/ folders."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.api.main import app, get_store
from src.api.services import AnalyticsStore
from src.config.settings import Settings
from src.run_pipeline import run_pipeline


@pytest.fixture(scope="session")
def pipeline_settings(tmp_path_factory) -> Settings:
    root = tmp_path_factory.mktemp("platform")
    # Explicit values (and no .env) so a developer's local overrides cannot change test results.
    return Settings(
        _env_file=None,
        data_dir=root / "data",
        reports_dir=root / "reports",
        seed=42,
        start_month="2025-05",
        n_months=18,
        baseline_months=6,
        approval_threshold=0.55,
    )


@pytest.fixture(scope="session")
def pipeline_run(pipeline_settings) -> dict:
    return run_pipeline(pipeline_settings)


@pytest.fixture(scope="session")
def store(pipeline_run, pipeline_settings) -> AnalyticsStore:
    return AnalyticsStore(pipeline_settings.db_path)


@pytest.fixture()
def client(store):
    app.dependency_overrides[get_store] = lambda: store
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
