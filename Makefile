# Risk Analytics & Monitoring Platform - common commands. Run `make help`.
.PHONY: help setup pipeline api dashboard test lint format docs docker-build docker-up docker-down docker-logs clean all

help:
	@echo "make setup        install dependencies with uv"
	@echo "make pipeline     generate data -> validate -> metrics -> alerts -> reports"
	@echo "make api          run the API on http://localhost:8001/docs"
	@echo "make dashboard    run the dashboard on http://localhost:8502"
	@echo "make test         run the test suite"
	@echo "make lint         ruff lint + format check"
	@echo "make docker-up    build and start API + dashboard in Docker"
	@echo "make all          setup, lint, test and run the pipeline"

setup:
	uv sync

pipeline:
	uv run python -m src.run_pipeline

api:
	uv run uvicorn src.api.main:app --host 0.0.0.0 --port 8001 --reload

dashboard:
	uv run streamlit run dashboard/app.py --server.port 8502

test:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check . --fix

docs:
	uv run python -m src.utils.definitions

docker-build:
	docker compose build

docker-up:
	docker compose up -d --build
	@echo "API:       http://localhost:8001/docs"
	@echo "Dashboard: http://localhost:8502"

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f

clean:
	rm -rf data/raw/*.csv data/processed/* reports/charts/*.png reports/monthly/* reports/governance/* reports/index.*

all: setup lint test pipeline
