"""Append-only usage ledger and versioned model pricing tables."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from models.base import BaseModel


class ModelPrice(BaseModel):
    """Versioned per-model token pricing with effective window."""

    __tablename__ = "model_prices"

    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    input_per_1m: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    output_per_1m: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    cache_read_per_1m: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 6), nullable=True
    )
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    effective_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "provider", "model", "version", name="uq_model_prices_prov_model_ver"
        ),
        Index(
            "ix_model_prices_lookup", "provider", "model", "effective_from"
        ),
    )


class UsageEvent(BaseModel):
    """Append-only usage and cost event keyed by attempt/event id."""

    __tablename__ = "usage_events"

    event_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("execution_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    span_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("execution_spans.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # measured | estimated | unknown (missing usage is never coerced to measured 0)
    unit_status: Mapped[str] = mapped_column(String(24), nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cache_read_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cache_write_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance: Mapped[str] = mapped_column(
        String(32), nullable=False, default="live"
    )
    provider_cost_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 8), nullable=True
    )
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 8), nullable=True
    )
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    price_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("model_prices.id", ondelete="SET NULL"),
        nullable=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        Index("ix_usage_events_ws_recorded", "workspace_id", "recorded_at"),
        Index("ix_usage_events_run_recorded", "run_id", "recorded_at"),
        Index("ix_usage_events_prov_model", "provider", "model", "recorded_at"),
    )


class WorkspaceBudget(BaseModel):
    """Per-workspace budget limit, alert threshold, and reporting retention."""

    __tablename__ = "workspace_budgets"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    monthly_limit_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 6), nullable=True
    )
    alert_threshold_pct: Mapped[int] = mapped_column(
        Integer, nullable=False, default=80
    )
    hard_stop: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    retention_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=90
    )
    last_alert_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class BudgetReservation(BaseModel):
    """Atomic budget reservation and reconciliation record for concurrent runs."""

    __tablename__ = "budget_reservations"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("execution_runs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    reserved_usd: Mapped[Decimal] = mapped_column(Numeric(12, 8), nullable=False)
    actual_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 8), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="reserved"
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        Index(
            "ix_budget_res_ws_status_exp",
            "workspace_id",
            "status",
            "expires_at",
        ),
    )
