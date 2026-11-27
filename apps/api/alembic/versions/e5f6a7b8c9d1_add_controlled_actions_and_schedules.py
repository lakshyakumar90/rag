"""Add action_requests and scheduled_project_updates tables.

Revision ID: e5f6a7b8c9d1
Revises: d4e5f6a7b8d0
Create Date: 2026-11-27 17:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e5f6a7b8c9d1"
down_revision: str | Sequence[str] | None = "d4e5f6a7b8d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "action_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action_type", sa.String(64), nullable=False),
        sa.Column(
            "adapter",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'internal_ticket'"),
        ),
        sa.Column("idempotency_key", sa.String(160), nullable=False, unique=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column(
            "payload_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "state",
            sa.String(24),
            nullable=False,
            server_default=sa.text("'draft'"),
        ),
        sa.Column(
            "irreversible",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "approved_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_payload_hash", sa.String(64), nullable=True),
        sa.Column("external_id", sa.String(160), nullable=True),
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
    op.create_index(
        "ix_action_requests_workspace_id", "action_requests", ["workspace_id"]
    )
    op.create_index(
        "ix_action_requests_project_id", "action_requests", ["project_id"]
    )

    op.create_table(
        "scheduled_project_updates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "schedule_expr",
            sa.String(64),
            nullable=False,
            server_default=sa.text("'0 9 * * 1'"),
        ),
        sa.Column(
            "timezone",
            sa.String(64),
            nullable=False,
            server_default=sa.text("'UTC'"),
        ),
        sa.Column("recipient_user_ids", sa.JSON(), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_digest_hash", sa.String(64), nullable=True),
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
        "ix_scheduled_project_updates_workspace_id",
        "scheduled_project_updates",
        ["workspace_id"],
    )
    op.create_index(
        "ix_scheduled_project_updates_project_id",
        "scheduled_project_updates",
        ["project_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_scheduled_project_updates_project_id",
        table_name="scheduled_project_updates",
    )
    op.drop_index(
        "ix_scheduled_project_updates_workspace_id",
        table_name="scheduled_project_updates",
    )
    op.drop_table("scheduled_project_updates")
    op.drop_index("ix_action_requests_project_id", table_name="action_requests")
    op.drop_index("ix_action_requests_workspace_id", table_name="action_requests")
    op.drop_table("action_requests")
