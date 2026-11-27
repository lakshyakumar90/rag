# Deployment Runbook & Pilot Operations

## 1. Local / Development Startup (Windows Native API + Docker Infra)

```powershell
# 1. Start infrastructure, workers, and web (pgvector default; Qdrant is opt-in)
docker compose up -d

# 2. Apply migrations
cd apps/api
..\..\.venv\Scripts\alembic.exe upgrade head

# 3. Start native FastAPI API (required for host CLI providers & WindowsSelectorEventLoopPolicy)
cd ..\..
pwsh -File scripts/run-api-native.ps1
```

## 2. Production Stack (`docker-compose.prod.yml`)

```bash
python scripts/generate_secrets.py
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml --profile seed run --rm seed
```

- **Qdrant (optional):** `pgvector` is the default vector backend. To opt in to Qdrant, start with `--profile qdrant`, run `python scripts/backfill_qdrant.py --verify`, and set `QDRANT_ENABLED=true`.

## 3. Accounting, Budgets & Run Inspection

- `GET /api/v1/workspaces/{id}/usage/ledger` (date, `project_id`, `provider` filters)
- `GET /api/v1/workspaces/{id}/runs` & `GET /api/v1/workspaces/{id}/runs/{run_id}` (admin-only redacted traces)
- `GET/PUT /api/v1/workspaces/{id}/budget` (monthly limit, alert threshold %, `hard_stop`, `retention_days`)

## 4. Restore & Verification Drills

1. Database backup & restore: see [docs/backup.md](backup.md).
2. Application restore verification: `POST /api/v1/workspaces/{id}/restore-drill` verifies `document_versions` SHA-256 presence and active connector credential decryption.
3. Postgres integration suite (requires Docker):
   ```bash
   docker compose -f docker-compose.test.yml up -d
   TEST_DATABASE_URL=postgresql://test:test@localhost:5433/rag_test \
     .venv/Scripts/python.exe -m pytest apps/api/tests/test_postgres_integration.py -q
   ```
