"""Summary API (PRD 14.9).

Run locally:   uv run uvicorn src.api.main:app --port 8001 --reload
Interactive docs: http://localhost:8001/docs

The API never calculates metrics itself - it serves what the pipeline produced, so every
consumer (dashboards, other services, analysts) gets the same numbers.
"""

from __future__ import annotations

import time
import uuid
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse

from src import __version__
from src.api.schemas import (
    AlertsResponse,
    DelinquencySummary,
    ErrorResponse,
    FairnessDimension,
    FairnessSummary,
    HealthResponse,
    MonitoringSummary,
    MonthsResponse,
    PortfolioSummary,
    Severity,
)
from src.api.services import AnalyticsStore, DataNotReadyError, MonthNotFoundError
from src.config.settings import get_settings
from src.utils.definitions import METRICS
from src.utils.logger import get_logger

log = get_logger("api")
STARTED = time.time()
STATS = {"requests": 0, "errors": 0}

app = FastAPI(
    title="Risk Analytics & Monitoring API",
    version=__version__,
    description=(
        "Portfolio, delinquency, model-monitoring, fairness and early-warning summaries for a "
        "clinic and pharmacy lending book. All endpoints accept an optional `month=YYYY-MM`; "
        "without it they return the latest month."
    ),
)


@lru_cache
def _default_store() -> AnalyticsStore:
    return AnalyticsStore(get_settings().db_path)


def get_store() -> AnalyticsStore:
    return _default_store()


StoreDep = Annotated[AnalyticsStore, Depends(get_store)]
MonthQuery = Annotated[
    str | None,
    Query(
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Reporting month, e.g. 2026-10", examples=["2026-10"]
    ),
]
ERRORS = {
    404: {"model": ErrorResponse},
    422: {"description": "Invalid parameter"},
    503: {"model": ErrorResponse},
}


# ---------------------------------------------------------------------------
# Middleware and error handling
# ---------------------------------------------------------------------------
@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:  # last line of defence: log it, return a clean 500
        log.exception("request_id=%s unhandled error on %s", request_id, request.url.path)
        response = JSONResponse(
            status_code=500, content={"detail": "Internal server error", "request_id": request_id}
        )
    latency_ms = (time.perf_counter() - start) * 1000
    STATS["requests"] += 1
    if response.status_code >= 400:
        STATS["errors"] += 1
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-ms"] = f"{latency_ms:.1f}"
    log.info(
        "request_id=%s method=%s path=%s query=%s status=%d latency_ms=%.1f",
        request_id,
        request.method,
        request.url.path,
        request.url.query or "-",
        response.status_code,
        latency_ms,
    )
    return response


@app.exception_handler(MonthNotFoundError)
async def month_not_found(request: Request, exc: MonthNotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc), "request_id": request.state.request_id})


@app.exception_handler(DataNotReadyError)
async def data_not_ready(request: Request, exc: DataNotReadyError):
    return JSONResponse(status_code=503, content={"detail": str(exc), "request_id": request.state.request_id})


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/docs")


@app.get(
    "/health", response_model=HealthResponse, tags=["service"], responses={503: {"model": HealthResponse}}
)
def health(store: StoreDep):
    """Is the service up and is there data to serve?"""
    base = {
        "version": __version__,
        "uptime_seconds": round(time.time() - STARTED, 1),
        "requests_served": STATS["requests"],
        "request_errors": STATS["errors"],
    }
    try:
        return {"status": "ok", **base, **store.health()}
    except DataNotReadyError as exc:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "database": str(exc), **base},
        )


@app.get("/months", response_model=MonthsResponse, tags=["service"], responses=ERRORS)
def months(store: StoreDep):
    """Reporting months available."""
    m = store.months()
    return {"months": m, "latest_month": m[-1]}


@app.get("/metrics-dictionary", tags=["service"])
def metrics_dictionary():
    """Plain-English definition of every metric the API returns."""
    return {name: m.__dict__ for name, m in METRICS.items()}


@app.get("/portfolio-summary", response_model=PortfolioSummary, tags=["summaries"], responses=ERRORS)
def portfolio_summary(store: StoreDep, month: MonthQuery = None):
    """Financed volume, approvals, repayments, active book and PAR30 for one month."""
    return store.portfolio_summary(month)


@app.get("/delinquency-summary", response_model=DelinquencySummary, tags=["summaries"], responses=ERRORS)
def delinquency_summary(store: StoreDep, month: MonthQuery = None):
    """DPD buckets, roll rates, write-offs, recoveries and net loss trend."""
    return store.delinquency_summary(month)


@app.get("/monitoring-summary", response_model=MonitoringSummary, tags=["summaries"], responses=ERRORS)
def monitoring_summary(
    store: StoreDep,
    month: MonthQuery = None,
    top_segments: Annotated[int, Query(ge=1, le=100)] = 10,
):
    """Score drift (PSI, KS), feature drift, segment stability, champion vs challenger, data quality."""
    return store.monitoring_summary(month, top_segments)


@app.get("/fairness-summary", response_model=FairnessSummary, tags=["summaries"], responses=ERRORS)
def fairness_summary(store: StoreDep, month: MonthQuery = None, dimension: FairnessDimension | None = None):
    """Descriptive approval-rate and outcome comparison across borrower groups (trailing 6 months)."""
    return store.fairness_summary(month, dimension)


@app.get("/alerts", response_model=AlertsResponse, tags=["summaries"], responses=ERRORS)
def alerts(store: StoreDep, month: MonthQuery = None, severity: Severity | None = None):
    """Early-warning alerts with owner, platform layer and next step."""
    return store.alerts(month, severity)


if __name__ == "__main__":
    import uvicorn

    s = get_settings()
    uvicorn.run("src.api.main:app", host=s.api_host, port=s.api_port)
