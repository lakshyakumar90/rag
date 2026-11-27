"""First-party memory ORM models: scoped memories, evidence, revisions, outbox."""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from models.base import BaseModel
from models.document import EMBEDDING_DIM
from models.types import VectorType


class WorkspaceMemory(BaseModel):
    __tablename__ = "workspace_memories"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Scope: personal | project | workspace | session
    scope: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="workspace",
        server_default=text("'workspace'"),
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    tier: Mapped[str] = mapped_column(String(24), nullable=False)
    memory_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="fact",
        server_default=text("'fact'"),
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str | None] = mapped_column(String(160), nullable=True)
    relation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    value_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # candidate | active | disputed | superseded | expired | retracted
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="active",
        server_default=text("'active'"),
    )
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspace_memories.id", ondelete="SET NULL"),
        nullable=True,
    )
    confidence: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.85, server_default=text("0.85")
    )
    confidence_provenance: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="explicit",
        server_default=text("'explicit'"),
    )
    importance: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.5, server_default=text("0.5")
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    valid_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    valid_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    legacy_review_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    source_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(
        VectorType(EMBEDDING_DIM), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "tier IN ('semantic', 'episodic', 'procedural')",
            name="ck_workspace_memories_tier",
        ),
        CheckConstraint(
            "status IN ('candidate', 'active', 'disputed', "
            "'superseded', 'expired', 'retracted')",
            name="ck_workspace_memories_status",
        ),
        CheckConstraint(
            "scope IN ('personal', 'project', 'workspace', 'session')",
            name="ck_workspace_memories_scope",
        ),
        Index(
            "ix_workspace_memories_ws_tier_status",
            "workspace_id",
            "tier",
            "status",
        ),
        Index(
            "ix_workspace_memories_scope_lookup",
            "workspace_id",
            "scope",
            "project_id",
            "owner_user_id",
            "status",
        ),
    )


class MemoryEvidence(BaseModel):
    """Provenance link between a memory and its supporting source."""

    __tablename__ = "memory_evidence"

    memory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspace_memories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    reliability: Mapped[float] = mapped_column(Float, nullable=False, default=0.8)


class MemoryRevision(BaseModel):
    """Immutable revision event log for memory lifecycle and corrections."""

    __tablename__ = "memory_revisions"

    memory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspace_memories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(String(400), nullable=True)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)

    __table_args__ = (
        Index("ix_memory_revisions_mem_created", "memory_id", "created_at"),
    )


class MemoryOutbox(BaseModel):
    """Transactional outbox for idempotent memory extraction jobs."""

    __tablename__ = "memory_outbox"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    idempotency_key: Mapped[str] = mapped_column(
        String(160), nullable=False, unique=True
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending"
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(400), nullable=True)


class MemoryTombstone(BaseModel):
    """Prevents removed-source backfills from resurrecting forgotten facts."""

    __tablename__ = "memory_tombstones"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_key: Mapped[str] = mapped_column(String(160), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "source_key",
            "content_hash",
            name="uq_memory_tombstones_ws_src_hash",
        ),
    )
