"""Add execution_runs and execution_spans tables.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-11-27 16:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3d4e5f6a7b8"
down_revision: str | Sequence[str] | None = "b2c3d4e5f6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "execution_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "user_message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "assistant_message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(64), nullable=True),
        sa.Column("model", sa.String(160), nullable=True),
        sa.Column("prompt_version", sa.String(64), nullable=True),
        sa.Column("config_version", sa.String(64), nullable=True),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'running'"),
        ),
        sa.Column("error_category", sa.String(64), nullable=True),
        sa.Column("cancel_reason", sa.String(200), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("diagnostics", sa.JSON(), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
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
        "ix_execution_runs_workspace_id", "execution_runs", ["workspace_id"]
    )
    op.create_index(
        "ix_execution_runs_actor_user_id", "execution_runs", ["actor_user_id"]
    )
    op.create_index("ix_execution_runs_project_id", "execution_runs", ["project_id"])
    op.create_index(
        "ix_execution_runs_conversation_id", "execution_runs", ["conversation_id"]
    )
    op.create_index(
        "ix_execution_runs_ws_created",
        "execution_runs",
        ["workspace_id", "created_at"],
    )
    op.create_index(
        "ix_execution_runs_status_created",
        "execution_runs",
        ["status", "created_at"],
    )
    op.create_index(
        "ix_execution_runs_conv_created",
        "execution_runs",
        ["conversation_id", "created_at"],
    )

    op.create_table(
        "execution_spans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("execution_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "parent_span_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("execution_spans.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(64), nullable=True),
        sa.Column("model", sa.String(160), nullable=True),
        sa.Column(
            "attempt",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'running'"),
        ),
        sa.Column("error_category", sa.String(64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("diagnostics", sa.JSON(), nullable=True),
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
    op.create_index("ix_execution_spans_run_id", "execution_spans", ["run_id"])
    op.create_index(
        "ix_execution_spans_parent_span_id", "execution_spans", ["parent_span_id"]
    )
    op.create_index(
        "ix_execution_spans_run_started",
        "execution_spans",
        ["run_id", "started_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_execution_spans_run_started", table_name="execution_spans")
    op.drop_index("ix_execution_spans_parent_span_id", table_name="execution_spans")
    op.drop_index("ix_execution_spans_run_id", table_name="execution_spans")
    op.drop_table("execution_spans")

    op.drop_index("ix_execution_runs_conv_created", table_name="execution_runs")
    op.drop_index("ix_execution_runs_status_created", table_name="execution_runs")
    op.drop_index("ix_execution_runs_ws_created", table_name="execution_runs")
    op.drop_index("ix_execution_runs_conversation_id", table_name="execution_runs")
    op.drop_index("ix_execution_runs_project_id", table_name="execution_runs")
    op.drop_index("ix_execution_runs_actor_user_id", table_name="execution_runs")
    op.drop_index("ix_execution_runs_workspace_id", table_name="execution_runs")
    op.drop_table("execution_runs")
