"""Add usage_events and model_prices tables.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-11-27 16:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_prices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column(
            "version", sa.Integer(), nullable=False, server_default=sa.text("1")
        ),
        sa.Column(
            "currency", sa.String(8), nullable=False, server_default=sa.text("'USD'")
        ),
        sa.Column("input_per_1m", sa.Numeric(12, 6), nullable=False),
        sa.Column("output_per_1m", sa.Numeric(12, 6), nullable=False),
        sa.Column("cache_read_per_1m", sa.Numeric(12, 6), nullable=True),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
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
            "provider", "model", "version", name="uq_model_prices_prov_model_ver"
        ),
    )
    op.create_index(
        "ix_model_prices_lookup",
        "model_prices",
        ["provider", "model", "effective_from"],
    )

    op.create_table(
        "usage_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_key", sa.String(128), nullable=False, unique=True),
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
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("execution_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "span_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("execution_spans.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(64), nullable=True),
        sa.Column("model", sa.String(160), nullable=True),
        sa.Column(
            "attempt", sa.Integer(), nullable=False, server_default=sa.text("1")
        ),
        sa.Column("unit_status", sa.String(24), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=True),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column(
            "provenance",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'live'"),
        ),
        sa.Column("provider_cost_usd", sa.Numeric(12, 8), nullable=True),
        sa.Column("estimated_cost_usd", sa.Numeric(12, 8), nullable=True),
        sa.Column(
            "currency", sa.String(8), nullable=False, server_default=sa.text("'USD'")
        ),
        sa.Column(
            "price_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("model_prices.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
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
        "ix_usage_events_workspace_id", "usage_events", ["workspace_id"]
    )
    op.create_index(
        "ix_usage_events_actor_user_id", "usage_events", ["actor_user_id"]
    )
    op.create_index("ix_usage_events_project_id", "usage_events", ["project_id"])
    op.create_index("ix_usage_events_run_id", "usage_events", ["run_id"])
    op.create_index("ix_usage_events_span_id", "usage_events", ["span_id"])
    op.create_index(
        "ix_usage_events_source_message_id", "usage_events", ["source_message_id"]
    )
    op.create_index(
        "ix_usage_events_ws_recorded",
        "usage_events",
        ["workspace_id", "recorded_at"],
    )
    op.create_index(
        "ix_usage_events_run_recorded", "usage_events", ["run_id", "recorded_at"]
    )
    op.create_index(
        "ix_usage_events_prov_model",
        "usage_events",
        ["provider", "model", "recorded_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_usage_events_prov_model", table_name="usage_events")
    op.drop_index("ix_usage_events_run_recorded", table_name="usage_events")
    op.drop_index("ix_usage_events_ws_recorded", table_name="usage_events")
    op.drop_index("ix_usage_events_source_message_id", table_name="usage_events")
    op.drop_index("ix_usage_events_span_id", table_name="usage_events")
    op.drop_index("ix_usage_events_run_id", table_name="usage_events")
    op.drop_index("ix_usage_events_project_id", table_name="usage_events")
    op.drop_index("ix_usage_events_actor_user_id", table_name="usage_events")
    op.drop_index("ix_usage_events_workspace_id", table_name="usage_events")
    op.drop_table("usage_events")

    op.drop_index("ix_model_prices_lookup", table_name="model_prices")
    op.drop_table("model_prices")
