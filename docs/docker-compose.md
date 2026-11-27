# Docker Compose (Local Development)

This stack provides local infrastructure for the RAG app.

## Services

| Service | Image | Ports | Notes |
|---|---|---:|---|
| Postgres | `pgvector/pgvector:pg16` | `5432` | Named volume `postgres_data`; pgvector extension available in image |
| Redis | `redis:7-alpine` | `6379` | AOF persistence via `redis_data` volume |
| Object storage (S3) | `localstack/localstack:3.8.0` | `9000` on host → `4566` in the network | `minio_data` volume; no console port |
| Bucket init | `localstack/localstack:3.8.0` | — | One-shot container; creates `${MINIO_BUCKET:-rag}` with `aws` after the service is healthy |
| Web | `rag-web:local` (`apps/web/Dockerfile`) | `3000` | Next.js frontend |
| Qdrant (`qdrant` profile) | `qdrant/qdrant:v1.12.1` | `6333` on loopback | `qdrant_data` volume; optional mirror (disabled by default via `QDRANT_ENABLED=false`, opt in via `--profile qdrant`) |
| Migrate | `rag-api:local` (`apps/api/Dockerfile`) | — | One-shot `alembic upgrade head` |
| API (`docker-api` profile) | `rag-api:local` | `8000` | Opt-in via `--profile docker-api`; default local dev runs the API natively on Windows via `scripts/run-api-native.ps1` |
| Worker (`worker`, `worker-ocr`) | `rag-api:local` | — | `FastWorkerSettings` (`ingest-fast`) and `OcrWorkerSettings` (`ingest-ocr`, `mem_limit: 2g`) |
| Reranker (`reranker` profile) | `ghcr.io/huggingface/text-embeddings-inference:cpu-1.6` | `8081` → `80` | Opt-in via `--profile reranker` |

All long-running services have healthchecks. Bucket creation waits for the S3 service to become healthy. MinIO's community images were retired from the public registries, so the stack uses LocalStack's S3 API (`localstack/localstack:3.8.0`); the application still talks to it with the MinIO SDK (`MINIO_HOST=minio`, container port `4566` inside Compose, `9000` on the host).

Ollama runs **on the host** in development (not as a service in `docker-compose.yml`), reached from containers via `RAG_OLLAMA_BASE_URL` (default `http://host.docker.internal:11434`). The production stack (`docker-compose.prod.yml`) runs `ollama` and a one-shot `ollama-pull` service inside Compose.

## Start

```bash
# Default local stack (infrastructure, workers, web; API runs natively on host)
docker compose up -d

# Native API on Windows (required for host CLI providers and psycopg SelectorEventLoop)
pwsh -File scripts/run-api-native.ps1

# Optional: run the API in Docker instead (CLI providers disabled)
docker compose --profile docker-api up -d

# Optional: enable Qdrant mirror (pgvector is the default)
docker compose --profile qdrant up -d
# Backfill existing chunks before setting QDRANT_ENABLED=true:
# .venv/Scripts/python.exe scripts/backfill_qdrant.py --verify
```

Check status:

```bash
docker compose ps
```

## Ollama model pull (documented)

In development, Ollama runs on the host and models are pulled directly on the host (pulls can be large/slow). Pull the embedding model used by this project (see `docs/decisions.md`):

```bash
ollama pull embeddinggemma-2:440m
```

If your Ollama registry uses a different tag for the selected model, substitute the exact tag (decision record currently specifies `embeddinggemma-2:440m`; confirm the exact Ollama tag with `ollama list` / your Ollama catalog and update the command/docs accordingly).

Verify on the host:

```bash
ollama list
curl http://localhost:11434/api/tags
```

## Environment overrides

Defaults work for local development. You can override via `.env` or shell variables (see `.env.example`): `POSTGRES_*`, `REDIS_PORT`, `MINIO_*`, `MINIO_BUCKET`, `OLLAMA_PORT`.

The app's `Settings` reads the same `.env` (repo root), so `POSTGRES_*` values stay in sync between Compose and the API.

### Port 5432 already in use

If another PostgreSQL (e.g., a native Windows service) owns 5432, Compose cannot bind it. Set a free port in `.env` instead:

```bash
# .env
POSTGRES_PORT=5433
POSTGRES_HOST=127.0.0.1
```

Then restart Compose (`docker compose up -d postgres`). `POSTGRES_HOST=127.0.0.1` also avoids a slow `::1` (IPv6) fallback, since Compose publishes the port on IPv4 only.

## Stop / reset

```bash
docker compose down
# remove volumes/data
docker compose down -v
```
