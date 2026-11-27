"""Extend workspace_memories with scopes, temporal fields, evidence, and outbox.

Revision ID: a1b2c3d4e5f7
Revises: f6a7b8c9d0e1
Create Date: 2026-11-27 17:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a1b2c3d4e5f7"
down_revision: str | Sequence[str] | None = "f6a7b8c9d0e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workspace_memories",
        sa.Column(
            "scope",
            sa.String(24),
            nullable=False,
            server_default=sa.text("'workspace'"),
        ),
    )
    op.add_column(
        "workspace_memories",
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "workspace_memories",
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.add_column(
        "workspace_memories",
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.add_column(
        "workspace_memories",
        sa.Column(
            "memory_type",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'fact'"),
        ),
    )
    op.add_column(
        "workspace_memories",
        sa.Column("subject", sa.String(160), nullable=True),
    )
    op.add_column(
        "workspace_memories",
        sa.Column("relation", sa.String(120), nullable=True),
    )
    op.add_column(
        "workspace_memories",
        sa.Column("value_text", sa.String(500), nullable=True),
    )
    op.add_column(
        "workspace_memories",
        sa.Column(
            "confidence_provenance",
            sa.String(64),
            nullable=False,
            server_default=sa.text("'explicit'"),
        ),
    )
    op.add_column(
        "workspace_memories",
        sa.Column(
            "importance",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.5"),
        ),
    )
    op.add_column(
        "workspace_memories",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "workspace_memories",
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "workspace_memories",
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "workspace_memories",
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.add_column(
        "workspace_memories",
        sa.Column(
            "legacy_review_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "workspace_memories",
        sa.Column("source_key", sa.String(160), nullable=True),
    )

    # Conservative migration (3.2): label existing rows as legacy workspace
    # memories needing owner review rather than silently reclassifying them.
    op.execute(
        "UPDATE workspace_memories "
        "SET legacy_review_required = true, confidence_provenance = 'legacy' "
        "WHERE scope = 'workspace'"
    )

    op.drop_constraint(
        "ck_workspace_memories_status", "workspace_memories", type_="check"
    )
    op.create_check_constraint(
        "ck_workspace_memories_status",
        "workspace_memories",
        "status IN ('candidate', 'active', 'disputed', "
        "'superseded', 'expired', 'retracted')",
    )
    op.create_check_constraint(
        "ck_workspace_memories_scope",
        "workspace_memories",
        "scope IN ('personal', 'project', 'workspace', 'session')",
    )
    op.create_index(
        "ix_workspace_memories_owner_user_id",
        "workspace_memories",
        ["owner_user_id"],
    )
    op.create_index(
        "ix_workspace_memories_project_id",
        "workspace_memories",
        ["project_id"],
    )
    op.create_index(
        "ix_workspace_memories_session_id",
        "workspace_memories",
        ["session_id"],
    )
    op.create_index(
        "ix_workspace_memories_scope_lookup",
        "workspace_memories",
        ["workspace_id", "scope", "project_id", "owner_user_id", "status"],
    )

    op.create_table(
        "memory_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "memory_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspace_memories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_id", sa.String(128), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=True),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column(
            "reliability",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.8"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_memory_evidence_memory_id", "memory_evidence", ["memory_id"])
    op.create_index(
        "ix_memory_evidence_workspace_id", "memory_evidence", ["workspace_id"]
    )

    op.create_table(
        "memory_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "memory_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspace_memories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason", sa.String(400), nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_memory_revisions_memory_id", "memory_revisions", ["memory_id"]
    )
    op.create_index(
        "ix_memory_revisions_workspace_id", "memory_revisions", ["workspace_id"]
    )
    op.create_index(
        "ix_memory_revisions_mem_created",
        "memory_revisions",
        ["memory_id", "created_at"],
    )

    op.create_table(
        "memory_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("idempotency_key", sa.String(160), nullable=False, unique=True),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            sa.String(24),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "attempts", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("last_error", sa.String(400), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_memory_outbox_workspace_id", "memory_outbox", ["workspace_id"])

    op.create_table(
        "memory_tombstones",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_key", sa.String(160), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "source_key",
            "content_hash",
            name="uq_memory_tombstones_ws_src_hash",
        ),
    )
    op.create_index(
        "ix_memory_tombstones_workspace_id", "memory_tombstones", ["workspace_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_memory_tombstones_workspace_id", table_name="memory_tombstones")
    op.drop_table("memory_tombstones")
    op.drop_index("ix_memory_outbox_workspace_id", table_name="memory_outbox")
    op.drop_table("memory_outbox")
    op.drop_index("ix_memory_revisions_mem_created", table_name="memory_revisions")
    op.drop_index("ix_memory_revisions_workspace_id", table_name="memory_revisions")
    op.drop_index("ix_memory_revisions_memory_id", table_name="memory_revisions")
    op.drop_table("memory_revisions")
    op.drop_index("ix_memory_evidence_workspace_id", table_name="memory_evidence")
    op.drop_index("ix_memory_evidence_memory_id", table_name="memory_evidence")
    op.drop_table("memory_evidence")

    op.drop_index(
        "ix_workspace_memories_scope_lookup", table_name="workspace_memories"
    )
    op.drop_index(
        "ix_workspace_memories_session_id", table_name="workspace_memories"
    )
    op.drop_index(
        "ix_workspace_memories_project_id", table_name="workspace_memories"
    )
    op.drop_index(
        "ix_workspace_memories_owner_user_id", table_name="workspace_memories"
    )
    op.drop_constraint(
        "ck_workspace_memories_scope", "workspace_memories", type_="check"
    )
    op.drop_constraint(
        "ck_workspace_memories_status", "workspace_memories", type_="check"
    )
    op.create_check_constraint(
        "ck_workspace_memories_status",
        "workspace_memories",
        "status IN ('active', 'superseded')",
    )

    for col in (
        "source_key",
        "legacy_review_required",
        "recorded_at",
        "valid_to",
        "valid_from",
        "expires_at",
        "importance",
        "confidence_provenance",
        "value_text",
        "relation",
        "subject",
        "memory_type",
        "session_id",
        "project_id",
        "owner_user_id",
        "scope",
    ):
        op.drop_column("workspace_memories", col)
