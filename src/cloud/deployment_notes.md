# Deployment Notes

How this platform goes from a laptop to a container platform. The same Docker image runs
everywhere; only configuration (environment variables) and storage locations change.

## 1. What gets deployed

| Piece | How it runs | Port | Command |
|---|---|---|---|
| Pipeline (batch job) | Runs once a month (or on demand), then exits | none | `python -m src.run_pipeline` |
| Summary API | Always-on web service | 8001 | `uvicorn src.api.main:app --host 0.0.0.0 --port 8001` (image default) |
| Dashboard | Always-on web service (internal users) | 8502 | `streamlit run dashboard/app.py --server.port 8502 --server.address 0.0.0.0` |

One image, three entry points. Locally, `docker compose up -d --build` starts the API and the
dashboard. The pipeline runs during `docker build`, so a new container has data straight away.

## 2. Where things live in the cloud

On a laptop everything sits in `data/` and `reports/`. In the cloud each kind of file has a home:

| Local path | What it is | AWS | GCP | Azure |
|---|---|---|---|---|
| `data/raw/` | Raw extracts from source systems | S3 `raw/` prefix | Cloud Storage bucket | Blob Storage container |
| `data/processed/risk_analytics.db` | Reporting tables | RDS PostgreSQL (or S3 + Athena) | Cloud SQL / BigQuery | Azure Database for PostgreSQL |
| `data/processed/rejected_records.csv` | Data-quality log | S3 `quality/` | Cloud Storage | Blob Storage |
| `reports/` | Monthly packs and charts | S3 (static site or shared) | Cloud Storage | Blob Storage |
| Container logs | API request logs (request id + latency) | CloudWatch Logs | Cloud Logging | Log Analytics |
| Secrets (DB password) | Not needed today | Secrets Manager | Secret Manager | Key Vault |

SQLite is right for a single-container demo. With several API replicas, move the reporting
tables to PostgreSQL: `src/data/load.py:save_tables` and `src/api/services.py` are the only two
places that touch the database.

## 3. Configuration

Every setting is an environment variable with the `RA_` prefix (see `.env.example` and
`src/config/settings.py`). Nothing is hard-coded per environment.

| Variable | Default | Notes |
|---|---|---|
| `RA_DATA_DIR` | `/app/data` | Point at a mounted volume to persist data between runs |
| `RA_REPORTS_DIR` | `/app/reports` | Same, for reports |
| `RA_APPROVAL_THRESHOLD` | `0.55` | Credit policy - change via config, not code |
| `RA_BASELINE_MONTHS` | `6` | Months used as the "normal" reference for drift |
| `RA_LOG_LEVEL` | `INFO` | `DEBUG` for troubleshooting |

## 4. Deployment paths

### GCP Cloud Run (simplest)
```bash
gcloud builds submit --tag europe-west2-docker.pkg.dev/$PROJECT/risk/risk-analytics:1.0.0
gcloud run deploy risk-analytics-api \
  --image europe-west2-docker.pkg.dev/$PROJECT/risk/risk-analytics:1.0.0 \
  --port 8001 --no-allow-unauthenticated --min-instances 1
gcloud run deploy risk-analytics-dashboard --image ... --port 8502 \
  --command streamlit --args run,dashboard/app.py,--server.port,8502,--server.address,0.0.0.0
# Monthly pipeline as a Cloud Run Job + Cloud Scheduler
gcloud run jobs create risk-analytics-pipeline --image ... --command python --args -m,src.run_pipeline
gcloud scheduler jobs create http monthly-pipeline --schedule "0 6 1 * *" ...
```

### AWS ECS on Fargate
1. Push the image to ECR (`docker build`, `docker tag`, `docker push`).
2. Task definition `risk-analytics-api`: container port 8001, health check `GET /health`,
   logs to CloudWatch (`awslogs` driver), env vars from the table above.
3. ECS service behind an internal Application Load Balancer (internal users only).
4. A second service for the dashboard (port 8502, command override).
5. Pipeline: an EventBridge Scheduler rule runs a one-off ECS task monthly with the command
   `python -m src.run_pipeline`, writing to RDS/S3.

### Azure Container Apps
```bash
az containerapp up --name risk-analytics-api --image <acr>.azurecr.io/risk-analytics:1.0.0 \
  --target-port 8001 --ingress internal
az containerapp job create --name risk-analytics-pipeline --trigger-type Schedule \
  --cron-expression "0 6 1 * *" --image ... --command python -- -m src.run_pipeline
```

## 5. Release flow (CI/CD)

1. Pull request -> `.github/workflows/ci.yml` runs ruff, pytest (unit + API + dashboard tests),
   the full pipeline, then builds the image and smoke-tests `/health` and `/portfolio-summary`.
2. Merge to main -> tag the image with the git SHA and version, push to the registry.
3. Deploy the new revision; the platform's health check (`/health` returns 503 when there is no
   data) stops a broken revision from taking traffic.
4. Roll back by redeploying the previous image tag.

## 6. Operating it

- **Is the API healthy?** `GET /health` - status, latest month, row counts, uptime, request and
  error counts. Container platforms poll it.
- **Is a request slow or failing?** Every response has an `X-Request-ID` and
  `X-Response-Time-ms` header, and each request is logged with the same id, path, status and latency.
- **Did the data arrive clean?** The `data_quality` alert and `reports/governance/data_quality_report.md`.
- **Is the portfolio or model drifting?** `GET /alerts` and `GET /monitoring-summary`.

## 7. Not in scope for this version

No authentication on the API (put it behind an internal load balancer or an identity-aware
proxy), no multi-region set-up and no automatic retraining - see the PRD non-goals.
