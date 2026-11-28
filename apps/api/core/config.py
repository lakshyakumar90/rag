from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo-root .env (shared with docker compose). A .env in the current working
# directory takes precedence when both exist.
_REPO_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT_ENV, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Postgres
    postgres_user: str = Field(default="rag", validation_alias="POSTGRES_USER")
    postgres_password: str = Field(default="rag", validation_alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="rag", validation_alias="POSTGRES_DB")
    postgres_host: str = Field(default="localhost", validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, validation_alias="POSTGRES_PORT")

    # Redis
    redis_host: str = Field(default="localhost", validation_alias="REDIS_HOST")
    redis_port: int = Field(default=6379, validation_alias="REDIS_PORT")

    # MinIO / S3-compatible storage
    minio_root_user: str = Field(
        default="minioadmin", validation_alias="MINIO_ROOT_USER"
    )
    minio_root_password: str = Field(
        default="minioadmin", validation_alias="MINIO_ROOT_PASSWORD"
    )
    minio_host: str = Field(default="localhost", validation_alias="MINIO_HOST")
    minio_port: int = Field(default=9000, validation_alias="MINIO_PORT")
    minio_console_port: int = Field(default=9001, validation_alias="MINIO_CONSOLE_PORT")
    minio_bucket: str = Field(default="rag", validation_alias="MINIO_BUCKET")
    minio_secure: bool = Field(default=False, validation_alias="MINIO_SECURE")

    # Ollama / embeddings
    ollama_base_url: str = Field(
        default="http://localhost:11434", validation_alias="OLLAMA_BASE_URL"
    )
    ollama_port: int = Field(default=11434, validation_alias="OLLAMA_PORT")
    ollama_embedding_model: str = Field(
        default="embeddinggemma-2:440m",
        validation_alias="OLLAMA_EMBEDDING_MODEL",
    )

    # Embeddings. Global settings for v1 (per-workspace model selection later).
    embedding_dim: int = Field(default=768, validation_alias="EMBEDDING_DIM")
    embedding_batch_size: int = Field(
        default=32, validation_alias="EMBEDDING_BATCH_SIZE"
    )
    embedding_timeout_seconds: float = Field(
        default=60.0, validation_alias="EMBEDDING_TIMEOUT_SECONDS"
    )
    embedding_max_retries: int = Field(
        default=3, validation_alias="EMBEDDING_MAX_RETRIES"
    )
    embedding_retry_backoff_seconds: float = Field(
        default=1.0, validation_alias="EMBEDDING_RETRY_BACKOFF_SECONDS"
    )
    embedding_normalize: bool = Field(
        default=True, validation_alias="EMBEDDING_NORMALIZE"
    )

    # Qdrant vector storage. Reads stay on PostgreSQL until a backfill has been
    # verified; set QDRANT_ENABLED=true after the backfill check passes.
    qdrant_enabled: bool = Field(default=False, validation_alias="QDRANT_ENABLED")
    qdrant_url: str = Field(
        default="http://localhost:6333", validation_alias="QDRANT_URL"
    )
    qdrant_api_key: str | None = Field(default=None, validation_alias="QDRANT_API_KEY")
    qdrant_timeout_seconds: float = Field(
        default=30.0, validation_alias="QDRANT_TIMEOUT_SECONDS"
    )
    qdrant_collection_prefix: str = Field(
        default="rag_chunks", validation_alias="QDRANT_COLLECTION_PREFIX"
    )
    # Identity of the active embedding profile. Incompatible profiles must use
    # different ids, which also selects a different Qdrant collection.
    embedding_profile: str = Field(
        default="ollama-embeddinggemma-768-v1", validation_alias="EMBEDDING_PROFILE"
    )
    qdrant_batch_size: int = Field(default=64, validation_alias="QDRANT_BATCH_SIZE")
    qdrant_fallback_to_pgvector: bool = Field(
        default=True, validation_alias="QDRANT_FALLBACK_TO_PGVECTOR"
    )
    query_cache_enabled: bool = Field(
        default=True, validation_alias="QUERY_CACHE_ENABLED"
    )
    # Semantic cache: a hit requires cosine similarity >= this threshold, the
    # same embedding profile, workspace, authorization scope and TTL.
    semantic_cache_enabled: bool = Field(
        default=False, validation_alias="SEMANTIC_CACHE_ENABLED"
    )
    semantic_cache_threshold: float = Field(
        default=0.92, validation_alias="SEMANTIC_CACHE_THRESHOLD"
    )

    # Agent mode. Web search is opt-in: a URL template receiving {query}.
    agent_web_search_url: str | None = Field(
        default=None, validation_alias="AGENT_WEB_SEARCH_URL"
    )
    agent_web_search_timeout_seconds: float = Field(
        default=10.0, validation_alias="AGENT_WEB_SEARCH_TIMEOUT_SECONDS"
    )
    agent_max_web_chars: int = Field(
        default=4000, validation_alias="AGENT_MAX_WEB_CHARS"
    )
    agent_max_steps: int = Field(default=8, validation_alias="AGENT_MAX_STEPS")

    # LLM providers (chat/rag phase)
    llm_provider: str = Field(default="ollama", validation_alias="LLM_PROVIDER")
    ollama_llm_model: str = Field(
        default="llama3.2:latest", validation_alias="OLLAMA_LLM_MODEL"
    )
    llm_timeout_seconds: float = Field(
        default=120.0, validation_alias="LLM_TIMEOUT_SECONDS"
    )
    # Any OpenAI-compatible endpoint (OpenAI, Gemini compat, Ollama,
    # OpenRouter, Groq) can be selected with OPENAI_BASE_URL + OPENAI_MODEL.
    openai_base_url: str = Field(
        default="https://api.openai.com/v1", validation_alias="OPENAI_BASE_URL"
    )
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", validation_alias="OPENAI_MODEL")
    anthropic_base_url: str = Field(
        default="https://api.anthropic.com", validation_alias="ANTHROPIC_BASE_URL"
    )
    anthropic_api_key: str | None = Field(
        default=None, validation_alias="ANTHROPIC_API_KEY"
    )
    anthropic_model: str = Field(
        default="claude-3-5-haiku-latest", validation_alias="ANTHROPIC_MODEL"
    )
    # Fernet master key for encrypting user-supplied API keys. Generate with
    # Fernet.generate_key() from the cryptography package.
    llm_master_key: str | None = Field(default=None, validation_alias="LLM_MASTER_KEY")
    # Allow custom base_urls pointing at localhost/private ranges (local dev).
    local_mode_enabled: bool = Field(
        default=False, validation_alias="LOCAL_MODE_ENABLED"
    )

    # Local CLI providers (codex / opencode / claude), disabled by default.
    enable_cli_providers: bool = Field(
        default=False, validation_alias="ENABLE_CLI_PROVIDERS"
    )
    cli_codex_model: str = Field(
        default="gpt-6-luna", validation_alias="CLI_CODEX_MODEL"
    )
    cli_opencode_model: str | None = Field(
        default="opencode/nemotron-3.5-lightning-free",
        validation_alias="CLI_OPENCODE_MODEL",
    )
    cli_timeout_seconds: float = Field(
        default=120.0, validation_alias="CLI_TIMEOUT_SECONDS"
    )
    cli_max_concurrent: int = Field(default=2, validation_alias="CLI_MAX_CONCURRENT")

    # Per-user rate limits for metered actions (fail closed on Redis outage).
    chat_rate_limit_max: int = Field(default=30, validation_alias="CHAT_RATE_LIMIT_MAX")
    chat_rate_limit_window_seconds: int = Field(
        default=3600, validation_alias="CHAT_RATE_LIMIT_WINDOW_SECONDS"
    )
    upload_rate_limit_max: int = Field(
        default=50, validation_alias="UPLOAD_RATE_LIMIT_MAX"
    )
    upload_rate_limit_window_seconds: int = Field(
        default=3600, validation_alias="UPLOAD_RATE_LIMIT_WINDOW_SECONDS"
    )

    # Retrieval: vector + keyword fusion
    retrieval_candidate_k: int = Field(
        default=20, validation_alias="RETRIEVAL_CANDIDATE_K"
    )
    retrieval_top_k: int = Field(default=5, validation_alias="RETRIEVAL_TOP_K")
    retrieval_score_threshold: float = Field(
        default=0.15, validation_alias="RETRIEVAL_SCORE_THRESHOLD"
    )
    retrieval_cosine_threshold: float = Field(
        default=0.25, validation_alias="RETRIEVAL_COSINE_THRESHOLD"
    )
    retrieval_rrf_min_score: float = Field(
        default=0.012, validation_alias="RETRIEVAL_RRF_MIN_SCORE"
    )
    rrf_k: int = Field(default=60, validation_alias="RRF_K")
    rerank_enabled: bool = Field(default=False, validation_alias="RERANK_ENABLED")
    rerank_base_url: str = Field(default="", validation_alias="RERANK_BASE_URL")
    rerank_model: str | None = Field(
        default="BAAI/bge-reranker-v2-m3", validation_alias="RERANK_MODEL"
    )
    rerank_threshold: float = Field(default=0.35, validation_alias="RERANK_THRESHOLD")
    rerank_timeout_seconds: float = Field(
        default=30.0, validation_alias="RERANK_TIMEOUT_SECONDS"
    )

    # Prompting
    prompt_context_token_budget: int = Field(
        default=2000, validation_alias="PROMPT_CONTEXT_TOKEN_BUDGET"
    )
    chat_max_tokens: int = Field(default=512, validation_alias="CHAT_MAX_TOKENS")
    chat_default_provider: str | None = Field(
        default=None, validation_alias="CHAT_DEFAULT_PROVIDER"
    )
    chat_history_token_budget: int = Field(
        default=1200, validation_alias="CHAT_HISTORY_TOKEN_BUDGET"
    )
    chat_rewrite_enabled: bool = Field(
        default=True, validation_alias="CHAT_REWRITE_ENABLED"
    )
    chat_title_enabled: bool = Field(
        default=True, validation_alias="CHAT_TITLE_ENABLED"
    )

    # App / RAG
    database_url: str | None = Field(default=None, validation_alias="DATABASE_URL")
    api_key: str | None = Field(default=None, validation_alias="API_KEY")

    # JWT / auth. The secret default is for local development only — override
    # JWT_SECRET_KEY with a random value in any shared environment.
    jwt_secret_key: str = Field(
        default="dev-only-jwt-secret-change-me-in-non-production",
        validation_alias="JWT_SECRET_KEY",
    )
    jwt_algorithm: str = Field(default="HS256", validation_alias="JWT_ALGORITHM")
    access_token_ttl_minutes: int = Field(
        default=15, validation_alias="ACCESS_TOKEN_TTL_MINUTES"
    )
    refresh_token_ttl_days: int = Field(
        default=7, validation_alias="REFRESH_TOKEN_TTL_DAYS"
    )

    # Login rate limiting (Redis counters, per client IP and per email)
    login_rate_limit_max_attempts: int = Field(
        default=5, validation_alias="LOGIN_RATE_LIMIT_MAX_ATTEMPTS"
    )
    login_rate_limit_window_seconds: int = Field(
        default=300, validation_alias="LOGIN_RATE_LIMIT_WINDOW_SECONDS"
    )
    # Only trust X-Forwarded-For when the app sits behind a trusted proxy.
    trust_proxy_headers: bool = Field(
        default=False, validation_alias="TRUST_PROXY_HEADERS"
    )
    trusted_proxy_cidrs: str = Field(
        default="127.0.0.1/32,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16",
        validation_alias="TRUSTED_PROXY_CIDRS",
    )

    # Refresh-token cookie. HttpOnly is always on; Secure defaults on and can
    # be disabled for local plain-HTTP development.
    refresh_cookie_name: str = Field(
        default="refresh_token", validation_alias="REFRESH_COOKIE_NAME"
    )
    refresh_cookie_path: str = Field(
        default="/api/v1/auth", validation_alias="REFRESH_COOKIE_PATH"
    )
    refresh_cookie_secure: bool = Field(
        default=True, validation_alias="REFRESH_COOKIE_SECURE"
    )
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = Field(
        default="lax", validation_alias="REFRESH_COOKIE_SAMESITE"
    )

    # Invitations. The accept token is returned to the caller because there is
    # no local mail server; the base URL is used to build a clickable link for
    # the UI.
    invitation_ttl_days: int = Field(default=7, validation_alias="INVITATION_TTL_DAYS")
    invitation_accept_base_url: str = Field(
        default="http://localhost:3000/invitations/accept",
        validation_alias="INVITATION_ACCEPT_BASE_URL",
    )
    resend_api_key: str | None = Field(default=None, validation_alias="RESEND_API_KEY")
    smtp_host: str | None = Field(default=None, validation_alias="SMTP_HOST")
    smtp_port: int = Field(default=587, validation_alias="SMTP_PORT")
    smtp_username: str | None = Field(default=None, validation_alias="SMTP_USERNAME")
    smtp_password: str | None = Field(default=None, validation_alias="SMTP_PASSWORD")
    email_from: str = Field(
        default="noreply@ragworkspace.local", validation_alias="EMAIL_FROM"
    )

    # Document uploads
    max_upload_size_bytes: int = Field(
        default=25 * 1024 * 1024, validation_alias="MAX_UPLOAD_SIZE_BYTES"
    )
    presigned_url_ttl_seconds: int = Field(
        default=900, validation_alias="PRESIGNED_URL_TTL_SECONDS"
    )

    # Background ingestion worker (ARQ)
    ingest_max_tries: int = Field(default=3, validation_alias="INGEST_MAX_TRIES")
    ingest_retry_backoff_seconds: float = Field(
        default=2.0, validation_alias="INGEST_RETRY_BACKOFF_SECONDS"
    )
    ingest_job_timeout_seconds: float = Field(
        default=300.0, validation_alias="INGEST_JOB_TIMEOUT_SECONDS"
    )
    worker_max_jobs: int = Field(default=10, validation_alias="WORKER_MAX_JOBS")
    worker_ocr_max_jobs: int = Field(default=2, validation_alias="WORKER_OCR_MAX_JOBS")

    # Chunking (500 tokens with 50-token overlap by default)
    chunk_target_tokens: int = Field(
        default=500, validation_alias="CHUNK_TARGET_TOKENS"
    )
    chunk_overlap_tokens: int = Field(
        default=50, validation_alias="CHUNK_OVERLAP_TOKENS"
    )
    chunking_strategy: Literal[
        "auto", "fixed", "paragraph", "heading", "hierarchical"
    ] = Field(default="auto", validation_alias="CHUNKING_STRATEGY")
    chunk_parent_tokens: int = Field(
        default=1000, validation_alias="CHUNK_PARENT_TOKENS"
    )
    chunk_child_tokens: int = Field(default=250, validation_alias="CHUNK_CHILD_TOKENS")
    contextual_retrieval_enabled: bool = Field(
        default=False, validation_alias="CONTEXTUAL_RETRIEVAL_ENABLED"
    )
    chunk_insert_batch_size: int = Field(
        default=100, validation_alias="CHUNK_INSERT_BATCH_SIZE"
    )

    # OCR for scanned PDF pages.
    ocr_enabled: bool = Field(default=True, validation_alias="OCR_ENABLED")
    ocr_language: str = Field(default="eng", validation_alias="OCR_LANGUAGE")
    ocr_min_text_chars: int = Field(default=40, validation_alias="OCR_MIN_TEXT_CHARS")
    ocr_dpi: int = Field(default=200, validation_alias="OCR_DPI")
    ocr_min_confidence: float = Field(
        default=65.0, validation_alias="OCR_MIN_CONFIDENCE"
    )
    ocr_vision_model: str | None = Field(
        default=None, validation_alias="OCR_VISION_MODEL"
    )
    fts_config: str = Field(default="simple", validation_alias="FTS_CONFIG")

    # CORS (comma-separated origins, e.g. "http://localhost:3000,https://app.example.com")
    cors_origins: str = Field(default="", validation_alias="CORS_ORIGINS")
    cors_allow_credentials: bool = Field(
        default=False, validation_alias="CORS_ALLOW_CREDENTIALS"
    )

    # CLI mode (local only, off by default, enabled via env flag)
    cli_mode_enabled: bool = Field(default=False, validation_alias="CLI_MODE_ENABLED")

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def redis_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}/0"

    @property
    def cors_origin_list(self) -> list[str]:
        """CORS_ORIGINS as a trimmed list; empty when unset."""
        return [
            origin.strip() for origin in self.cors_origins.split(",") if origin.strip()
        ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
