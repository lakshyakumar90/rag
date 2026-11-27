"""Document metadata and chunks (embeddings come in a later phase)."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from models.base import BaseModel
from models.enums import DocumentStatus, StrEnumType
from models.types import TSVectorType, VectorType

if TYPE_CHECKING:
    from models.user import User
    from models.workspace import Workspace

MAX_FILENAME_LENGTH = 255
MAX_SHA256_LENGTH = 64
MAX_STORAGE_KEY_LENGTH = 512
MAX_ERROR_LENGTH = 2000
# Must match Settings.embedding_dim; the migration hard-codes vector(768).
EMBEDDING_DIM = 768

_status_enum = StrEnumType(DocumentStatus)


class Document(BaseModel):
    __tablename__ = "documents"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("document_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    filename: Mapped[str] = mapped_column(String(MAX_FILENAME_LENGTH), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(MAX_SHA256_LENGTH), nullable=False)
    storage_key: Mapped[str] = mapped_column(
        String(MAX_STORAGE_KEY_LENGTH), nullable=False
    )
    status: Mapped[DocumentStatus] = mapped_column(
        _status_enum,
        nullable=False,
        default=DocumentStatus.PENDING,
        server_default=DocumentStatus.PENDING.value,
    )
    error: Mapped[str | None] = mapped_column(String(MAX_ERROR_LENGTH), nullable=True)
    # Provenance for uploads and external sources (URL, GitHub, Notion export).
    source_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    source_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # False keeps the v1 default: workspace roles are the only permission rule.
    # True switches the document to an explicit per-user grant allow-list.
    restricted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Embedding provenance. ``embedding_profile`` selects the Qdrant collection;
    # model/dim are the concrete values used for this document's vectors.
    embedding_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    embedding_dim: Mapped[int | None] = mapped_column(Integer, nullable=True)
    embedding_profile: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Monotonic version bumped on every re-index. Points carry it in their
    # payload so a superseded index can never be returned as current.
    index_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    # Persistent progress. Every value is written by the worker in its own
    # committed transaction, so a reload or reconnect shows real work done.
    upload_bytes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    upload_total: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    ingestion_stage: Mapped[str | None] = mapped_column(String(24), nullable=True)
    pages_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pages_done: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    ocr_pages_done: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    ocr_pages_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unreadable_pages: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    sections_done: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    sections_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunks_embedded: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    chunks_total: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    chunks_done: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    chunks_indexed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    progress_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    qdrant_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    stale_reason: Mapped[str | None] = mapped_column(String(240), nullable=True)

    uploader: Mapped["User"] = relationship(
        back_populates="uploaded_documents", foreign_keys=[uploaded_by]
    )
    workspace: Mapped["Workspace"] = relationship(back_populates="documents")
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_documents_workspace_sha256", "workspace_id", "sha256"),
        UniqueConstraint(
            "workspace_id", "storage_key", name="uq_documents_storage_key"
        ),
        CheckConstraint("size >= 0", name="ck_documents_size_nonnegative"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'ready', 'failed')",
            name="ck_documents_status",
        ),
    )

    @validates("filename")
    def _validate_filename(self, key: str, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("filename is required")
        return value

    @property
    def progress_percent(self) -> float | None:
        """Derived from committed worker progress; 100 only when searchable."""
        from core.progress import progress_percent

        return progress_percent(self)


class DocumentChunk(BaseModel):
    """Text chunk belonging to a document; removed with it via ON DELETE CASCADE."""

    __tablename__ = "document_chunks"

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("document_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    # None for formats without real pages (TXT/MD/DOCX).
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    parent_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    context_header: Mapped[str | None] = mapped_column(Text, nullable=True)
    char_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    char_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Ordered headings, e.g. ["Guide", "Install"]; null for unheaded formats.
    heading_path: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    token_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    # pgvector vector(768) on Postgres; JSON on SQLite for tests.
    embedding: Mapped[list[float] | None] = mapped_column(
        VectorType(EMBEDDING_DIM), nullable=True
    )
    # Generated/managed by PostgreSQL (to_tsvector of content); Text on SQLite.
    search_vector: Mapped[str | None] = mapped_column(
        TSVectorType(), nullable=True, server_default=FetchedValue()
    )

    document: Mapped["Document"] = relationship(back_populates="chunks")

    __table_args__ = (
        UniqueConstraint(
            "document_id", "chunk_index", name="uq_document_chunks_doc_index"
        ),
        CheckConstraint("chunk_index >= 0", name="ck_document_chunks_index"),
        CheckConstraint("token_count >= 0", name="ck_document_chunks_tokens"),
        CheckConstraint(
            "page_number IS NULL OR page_number >= 1",
            name="ck_document_chunks_page_number",
        ),
    )


class DocumentVersion(BaseModel):
    """Immutable version snapshot of a document's original bytes & extraction."""

    __tablename__ = "document_versions"

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(MAX_SHA256_LENGTH), nullable=False)
    storage_key: Mapped[str] = mapped_column(
        String(MAX_STORAGE_KEY_LENGTH), nullable=False
    )
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    extraction_version: Mapped[str] = mapped_column(
        String(64), nullable=False, default="v1", server_default=text("'v1'")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "version_number",
            name="uq_document_versions_doc_ver",
        ),
    )
