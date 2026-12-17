# Risk Analytics & Monitoring Platform - one image for both the API and the dashboard.
FROM python:3.12-slim

# uv installs dependencies exactly as pinned in uv.lock
COPY --from=ghcr.io/astral-sh/uv:0.10 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# 1. Dependencies first, so this layer is cached until pyproject.toml / uv.lock change.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# 2. Application code.
COPY src ./src
COPY dashboard ./dashboard
COPY .streamlit ./.streamlit
COPY docs ./docs

# 3. Run the pipeline at build time: the image ships with validated data, metrics and reports,
#    so a fresh container can serve requests immediately (the data is synthetic and seeded,
#    so every build produces the same numbers).
RUN python -m src.run_pipeline

# 4. Do not run as root.
RUN useradd --create-home --uid 10001 appuser && chown -R appuser /app
USER appuser

EXPOSE 8001 8502
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8001"]
