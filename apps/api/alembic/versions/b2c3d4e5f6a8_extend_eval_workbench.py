"""Extend eval engine with versioned snapshots, slices, online evals, and calibration.

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
Create Date: 2026-11-27 17:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b2c3d4e5f6a8"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "eval_datasets",
        sa.Column(
            "version", sa.Integer(), nullable=False, server_default=sa.text("1")
        ),
    )
    op.add_column(
        "eval_cases",
        sa.Column(
            "version", sa.Integer(), nullable=False, server_default=sa.text("1")
        ),
    )
    op.add_column(
        "eval_cases",
        sa.Column("slice_name", sa.String(64), nullable=True),
    )
    op.add_column(
        "eval_cases",
        sa.Column(
            "suite_type",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'qa'"),
        ),
    )
    op.add_column(
        "eval_cases",
        sa.Column("expected_abstention", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "eval_cases",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "eval_cases",
        sa.Column("persona_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )

    op.add_column(
        "eval_runs",
        sa.Column("config_snapshot", sa.JSON(), nullable=True),
    )
    op.add_column(
        "eval_runs",
        sa.Column(
            "repetitions",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.add_column(
        "eval_runs",
        sa.Column("execution_run_id", postgresql.UUID(as_uuid=True), nullable=True),
    )

    op.add_column(
        "eval_results",
        sa.Column("correctness_score", sa.Float(), nullable=True),
    )
    op.add_column(
        "eval_results",
        sa.Column("completeness_score", sa.Float(), nullable=True),
    )
    op.add_column(
        "eval_results",
        sa.Column("abstention_score", sa.Float(), nullable=True),
    )
    op.add_column(
        "eval_results",
        sa.Column("metric_statuses", sa.JSON(), nullable=True),
    )
    op.add_column(
        "eval_results",
        sa.Column("execution_run_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "eval_results",
        sa.Column(
            "repetition", sa.Integer(), nullable=False, server_default=sa.text("1")
        ),
    )

    op.create_table(
        "online_eval_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "sample_rate",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.1"),
        ),
        sa.Column(
            "idle_seconds",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("300"),
        ),
        sa.Column(
            "daily_budget_usd",
            sa.Float(),
            nullable=False,
            server_default=sa.text("1.0"),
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

    op.create_table(
        "online_eval_samples",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "execution_run_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("redacted_summary", sa.JSON(), nullable=False),
        sa.Column("judge_score", sa.Float(), nullable=True),
        sa.Column("judge_version", sa.String(64), nullable=True),
        sa.Column("human_label", sa.String(32), nullable=True),
        sa.Column("human_score", sa.Float(), nullable=True),
        sa.Column(
            "annotated_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "promoted_case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("eval_cases.id", ondelete="SET NULL"),
            nullable=True,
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
    op.create_index(
        "ix_online_eval_samples_workspace_id",
        "online_eval_samples",
        ["workspace_id"],
    )
    op.create_index(
        "ix_online_eval_samples_execution_run_id",
        "online_eval_samples",
        ["execution_run_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_online_eval_samples_execution_run_id", table_name="online_eval_samples"
    )
    op.drop_index(
        "ix_online_eval_samples_workspace_id", table_name="online_eval_samples"
    )
    op.drop_table("online_eval_samples")
    op.drop_table("online_eval_policies")

    for col in (
        "repetition",
        "execution_run_id",
        "metric_statuses",
        "abstention_score",
        "completeness_score",
        "correctness_score",
    ):
        op.drop_column("eval_results", col)
    for col in ("execution_run_id", "repetitions", "config_snapshot"):
        op.drop_column("eval_runs", col)
    for col in (
        "persona_user_id",
        "project_id",
        "expected_abstention",
        "suite_type",
        "slice_name",
        "version",
    ):
        op.drop_column("eval_cases", col)
    op.drop_column("eval_datasets", "version")
