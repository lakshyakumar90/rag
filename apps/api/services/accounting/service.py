"""AccountingService facade composing pricing, budgets, and usage ledger."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from models.accounting import (
    BudgetReservation,
    ModelPrice,
    UsageEvent,
    WorkspaceBudget,
)
from models.execution import ExecutionRun, ExecutionSpan
from services.accounting import budgets, ledger, pricing


class AccountingService:
    """Records idempotent usage events, resolves versioned prices, and backfills."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_model_price(
        self,
        *,
        provider: str,
        model: str,
        input_per_1m: Decimal | float | str,
        output_per_1m: Decimal | float | str,
        cache_read_per_1m: Decimal | float | str | None = None,
        version: int = 1,
        currency: str = "USD",
        effective_from: datetime | None = None,
        effective_to: datetime | None = None,
    ) -> ModelPrice:
        return await pricing.add_model_price(
            self._session,
            provider=provider,
            model=model,
            input_per_1m=input_per_1m,
            output_per_1m=output_per_1m,
            cache_read_per_1m=cache_read_per_1m,
            version=version,
            currency=currency,
            effective_from=effective_from,
            effective_to=effective_to,
        )

    async def resolve_price(
        self,
        provider: str | None,
        model: str | None,
        *,
        at: datetime | None = None,
    ) -> ModelPrice | None:
        return await pricing.resolve_price(self._session, provider, model, at=at)

    @staticmethod
    def estimate_cost(
        price: ModelPrice | None,
        input_tokens: int | None,
        output_tokens: int | None,
        cache_read_tokens: int | None = None,
    ) -> Decimal | None:
        return pricing.estimate_cost(
            price, input_tokens, output_tokens, cache_read_tokens
        )

    async def record_usage_event(
        self,
        *,
        event_key: str,
        operation: str,
        outcome: str,
        unit_status: str,
        workspace_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        project_id: uuid.UUID | None = None,
        run_id: uuid.UUID | None = None,
        span_id: uuid.UUID | None = None,
        source_message_id: uuid.UUID | None = None,
        provider: str | None = None,
        model: str | None = None,
        attempt: int = 1,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cache_read_tokens: int | None = None,
        cache_write_tokens: int | None = None,
        latency_ms: int | None = None,
        provenance: str = "live",
        provider_cost_usd: Decimal | float | str | None = None,
        currency: str = "USD",
        recorded_at: datetime | None = None,
    ) -> UsageEvent:
        return await ledger.record_usage_event(
            self._session,
            event_key=event_key,
            operation=operation,
            outcome=outcome,
            unit_status=unit_status,
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            project_id=project_id,
            run_id=run_id,
            span_id=span_id,
            source_message_id=source_message_id,
            provider=provider,
            model=model,
            attempt=attempt,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cache_read_tokens,
            cache_write_tokens=cache_write_tokens,
            latency_ms=latency_ms,
            provenance=provenance,
            provider_cost_usd=provider_cost_usd,
            currency=currency,
            recorded_at=recorded_at,
        )

    async def backfill_message_usage(
        self, workspace_id: uuid.UUID | None = None
    ) -> int:
        return await ledger.backfill_message_usage(self._session, workspace_id)

    async def ledger_summary(
        self,
        workspace_id: uuid.UUID,
        *,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        project_id: uuid.UUID | None = None,
        provider: str | None = None,
    ) -> dict:
        return await ledger.ledger_summary(
            self._session,
            workspace_id,
            start_at=start_at,
            end_at=end_at,
            project_id=project_id,
            provider=provider,
        )

    async def get_budget(self, workspace_id: uuid.UUID) -> WorkspaceBudget | None:
        return await budgets.get_budget(self._session, workspace_id)

    async def upsert_budget(
        self,
        workspace_id: uuid.UUID,
        *,
        monthly_limit_usd: Decimal | float | str | None = None,
        alert_threshold_pct: int = 80,
        hard_stop: bool = False,
        retention_days: int = 90,
    ) -> WorkspaceBudget:
        return await budgets.upsert_budget(
            self._session,
            workspace_id,
            monthly_limit_usd=monthly_limit_usd,
            alert_threshold_pct=alert_threshold_pct,
            hard_stop=hard_stop,
            retention_days=retention_days,
        )

    async def current_month_spend_and_reserved(
        self, workspace_id: uuid.UUID, *, now: datetime | None = None
    ) -> tuple[Decimal, Decimal]:
        return await budgets.current_month_spend_and_reserved(
            self._session, workspace_id, now=now
        )

    async def reserve_budget(
        self,
        workspace_id: uuid.UUID,
        run_id: uuid.UUID,
        estimated_usd: Decimal | float | str,
        *,
        ttl_seconds: int = 300,
    ) -> tuple[BudgetReservation | None, bool]:
        return await budgets.reserve_budget(
            self._session,
            workspace_id,
            run_id,
            estimated_usd,
            ttl_seconds=ttl_seconds,
        )

    async def reconcile_budget(
        self,
        run_id: uuid.UUID,
        *,
        actual_usd: Decimal | float | str | None = None,
        release_only: bool = False,
    ) -> BudgetReservation | None:
        return await budgets.reconcile_budget(
            self._session,
            run_id,
            actual_usd=actual_usd,
            release_only=release_only,
        )

    async def list_runs(
        self,
        workspace_id: uuid.UUID,
        *,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        project_id: uuid.UUID | None = None,
        provider: str | None = None,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[ExecutionRun], int]:
        return await ledger.list_runs(
            self._session,
            workspace_id,
            start_at=start_at,
            end_at=end_at,
            project_id=project_id,
            provider=provider,
            status=status,
            limit=limit,
            offset=offset,
        )

    async def get_run_detail(
        self, workspace_id: uuid.UUID, run_id: uuid.UUID
    ) -> tuple[ExecutionRun, list[ExecutionSpan], list[UsageEvent]] | None:
        return await ledger.get_run_detail(self._session, workspace_id, run_id)
