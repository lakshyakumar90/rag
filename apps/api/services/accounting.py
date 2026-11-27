"""Append-only usage event ledger, versioned model pricing, and message backfill."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.accounting import (
    BudgetReservation,
    ModelPrice,
    UsageEvent,
    WorkspaceBudget,
)
from models.conversation import Conversation, Message
from models.execution import ExecutionRun, ExecutionSpan
from services.exceptions import BudgetExceededError

_ONE_MILLION = Decimal("1000000")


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
        price = ModelPrice(
            id=uuid.uuid4(),
            provider=provider,
            model=model,
            version=version,
            currency=currency,
            input_per_1m=Decimal(str(input_per_1m)),
            output_per_1m=Decimal(str(output_per_1m)),
            cache_read_per_1m=(
                Decimal(str(cache_read_per_1m))
                if cache_read_per_1m is not None
                else None
            ),
            effective_from=effective_from or datetime.now(UTC),
            effective_to=effective_to,
        )
        self._session.add(price)
        await self._session.flush()
        return price

    async def resolve_price(
        self,
        provider: str | None,
        model: str | None,
        *,
        at: datetime | None = None,
    ) -> ModelPrice | None:
        if not provider or not model:
            return None
        when = at or datetime.now(UTC)
        stmt = (
            select(ModelPrice)
            .where(
                ModelPrice.provider == provider,
                ModelPrice.model == model,
                ModelPrice.effective_from <= when,
                (ModelPrice.effective_to.is_(None))
                | (ModelPrice.effective_to > when),
            )
            .order_by(ModelPrice.effective_from.desc(), ModelPrice.version.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    @staticmethod
    def estimate_cost(
        price: ModelPrice | None,
        input_tokens: int | None,
        output_tokens: int | None,
        cache_read_tokens: int | None = None,
    ) -> Decimal | None:
        if price is None:
            return None
        if input_tokens is None and output_tokens is None and cache_read_tokens is None:
            return None
        total = Decimal("0")
        if input_tokens is not None:
            total += (Decimal(input_tokens) / _ONE_MILLION) * Decimal(
                price.input_per_1m
            )
        if output_tokens is not None:
            total += (Decimal(output_tokens) / _ONE_MILLION) * Decimal(
                price.output_per_1m
            )
        if cache_read_tokens is not None and price.cache_read_per_1m is not None:
            total += (Decimal(cache_read_tokens) / _ONE_MILLION) * Decimal(
                price.cache_read_per_1m
            )
        return total.quantize(Decimal("0.00000001"))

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
        existing = (
            await self._session.execute(
                select(UsageEvent).where(UsageEvent.event_key == event_key)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        # Missing usage must never be represented as measured zero.
        if unit_status == "unknown":
            input_tokens = None
            output_tokens = None
            cache_read_tokens = None
            cache_write_tokens = None

        when = recorded_at or datetime.now(UTC)
        price = await self.resolve_price(provider, model, at=when)
        estimated_cost = self.estimate_cost(
            price, input_tokens, output_tokens, cache_read_tokens
        )
        event = UsageEvent(
            id=uuid.uuid4(),
            event_key=event_key,
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            project_id=project_id,
            run_id=run_id,
            span_id=span_id,
            source_message_id=source_message_id,
            operation=operation,
            provider=provider,
            model=model,
            attempt=attempt,
            unit_status=unit_status,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cache_read_tokens,
            cache_write_tokens=cache_write_tokens,
            latency_ms=latency_ms,
            outcome=outcome,
            provenance=provenance,
            provider_cost_usd=(
                Decimal(str(provider_cost_usd))
                if provider_cost_usd is not None
                else None
            ),
            estimated_cost_usd=estimated_cost,
            currency=price.currency if price is not None else currency,
            price_id=price.id if price is not None else None,
            recorded_at=when,
        )
        self._session.add(event)
        await self._session.flush()
        return event

    async def backfill_message_usage(
        self, workspace_id: uuid.UUID | None = None
    ) -> int:
        """Idempotently backfill assistant Message rows into ``usage_events``."""
        stmt = (
            select(Message, Conversation.workspace_id)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Message.role == "assistant")
        )
        if workspace_id is not None:
            stmt = stmt.where(Conversation.workspace_id == workspace_id)
        rows = (await self._session.execute(stmt)).all()
        if not rows:
            return 0

        existing_keys = set(
            (
                await self._session.execute(
                    select(UsageEvent.event_key).where(
                        UsageEvent.provenance == "backfill"
                    )
                )
            )
            .scalars()
            .all()
        )
        created = 0
        for message, ws_id in rows:
            event_key = f"backfill:message:{message.id}"
            if event_key in existing_keys:
                continue
            has_tokens = (
                message.input_tokens is not None or message.output_tokens is not None
            )
            if not has_tokens:
                unit_status = "unknown"
            elif message.tokens_estimated:
                unit_status = "estimated"
            else:
                unit_status = "measured"
            await self.record_usage_event(
                event_key=event_key,
                operation="chat.backfill",
                outcome="succeeded",
                unit_status=unit_status,
                workspace_id=ws_id,
                source_message_id=message.id,
                provider=message.provider,
                model=message.model,
                input_tokens=message.input_tokens if has_tokens else None,
                output_tokens=message.output_tokens if has_tokens else None,
                latency_ms=message.latency_ms,
                provenance="backfill",
                recorded_at=message.created_at,
            )
            created += 1
        return created

    async def ledger_summary(
        self,
        workspace_id: uuid.UUID,
        *,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        project_id: uuid.UUID | None = None,
        provider: str | None = None,
    ) -> dict:
        """Aggregate usage_events for a workspace with optional filters."""
        conditions = [UsageEvent.workspace_id == workspace_id]
        if start_at is not None:
            conditions.append(UsageEvent.recorded_at >= start_at)
        if end_at is not None:
            conditions.append(UsageEvent.recorded_at <= end_at)
        if project_id is not None:
            conditions.append(UsageEvent.project_id == project_id)
        if provider is not None:
            conditions.append(UsageEvent.provider == provider)

        row = (
            await self._session.execute(
                select(
                    func.count(UsageEvent.id),
                    func.coalesce(func.sum(UsageEvent.input_tokens), 0),
                    func.coalesce(func.sum(UsageEvent.output_tokens), 0),
                    func.count(UsageEvent.id).filter(
                        UsageEvent.unit_status == "measured"
                    ),
                    func.count(UsageEvent.id).filter(
                        UsageEvent.unit_status == "estimated"
                    ),
                    func.count(UsageEvent.id).filter(
                        UsageEvent.unit_status == "unknown"
                    ),
                    func.count(UsageEvent.id).filter(
                        UsageEvent.outcome != "succeeded"
                    ),
                    func.count(UsageEvent.id).filter(
                        UsageEvent.provenance == "auxiliary"
                    ),
                    func.coalesce(func.sum(UsageEvent.estimated_cost_usd), 0),
                    func.coalesce(func.sum(UsageEvent.provider_cost_usd), 0),
                ).where(*conditions)
            )
        ).one()
        return {
            "events": int(row[0]),
            "input_tokens": int(row[1]),
            "output_tokens": int(row[2]),
            "measured_events": int(row[3]),
            "estimated_events": int(row[4]),
            "unknown_events": int(row[5]),
            "failed_or_incomplete_events": int(row[6]),
            "auxiliary_events": int(row[7]),
            "estimated_cost_usd": float(row[8]),
            "provider_cost_usd": float(row[9]),
        }

    async def get_budget(self, workspace_id: uuid.UUID) -> WorkspaceBudget | None:
        return (
            await self._session.execute(
                select(WorkspaceBudget).where(
                    WorkspaceBudget.workspace_id == workspace_id
                )
            )
        ).scalar_one_or_none()

    async def upsert_budget(
        self,
        workspace_id: uuid.UUID,
        *,
        monthly_limit_usd: Decimal | float | str | None = None,
        alert_threshold_pct: int = 80,
        hard_stop: bool = False,
        retention_days: int = 90,
    ) -> WorkspaceBudget:
        budget = await self.get_budget(workspace_id)
        limit_val = (
            Decimal(str(monthly_limit_usd))
            if monthly_limit_usd is not None
            else None
        )
        if budget is None:
            budget = WorkspaceBudget(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                monthly_limit_usd=limit_val,
                alert_threshold_pct=alert_threshold_pct,
                hard_stop=hard_stop,
                retention_days=retention_days,
            )
            self._session.add(budget)
        else:
            budget.monthly_limit_usd = limit_val
            budget.alert_threshold_pct = alert_threshold_pct
            budget.hard_stop = hard_stop
            budget.retention_days = retention_days
        await self._session.flush()
        return budget

    async def current_month_spend_and_reserved(
        self, workspace_id: uuid.UUID, *, now: datetime | None = None
    ) -> tuple[Decimal, Decimal]:
        when = now or datetime.now(UTC)
        month_start = when.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent_val = (
            await self._session.execute(
                select(
                    func.coalesce(
                        func.sum(
                            func.coalesce(
                                UsageEvent.provider_cost_usd,
                                UsageEvent.estimated_cost_usd,
                                Decimal("0"),
                            )
                        ),
                        Decimal("0"),
                    )
                ).where(
                    UsageEvent.workspace_id == workspace_id,
                    UsageEvent.recorded_at >= month_start,
                )
            )
        ).scalar_one()
        reserved_val = (
            await self._session.execute(
                select(
                    func.coalesce(
                        func.sum(BudgetReservation.reserved_usd), Decimal("0")
                    )
                ).where(
                    BudgetReservation.workspace_id == workspace_id,
                    BudgetReservation.status == "reserved",
                    BudgetReservation.expires_at > when,
                )
            )
        ).scalar_one()
        return Decimal(str(spent_val)), Decimal(str(reserved_val))

    async def reserve_budget(
        self,
        workspace_id: uuid.UUID,
        run_id: uuid.UUID,
        estimated_usd: Decimal | float | str,
        *,
        ttl_seconds: int = 300,
    ) -> tuple[BudgetReservation | None, bool]:
        """Atomically reserve budget; returns (reservation, alert_triggered)."""
        stmt = select(WorkspaceBudget).where(
            WorkspaceBudget.workspace_id == workspace_id
        )
        dialect_name = getattr(
            getattr(self._session.bind, "dialect", None), "name", None
        )
        if dialect_name == "postgresql":
            stmt = stmt.with_for_update()
        budget = (await self._session.execute(stmt)).scalar_one_or_none()
        if budget is None or budget.monthly_limit_usd is None:
            return None, False

        now = datetime.now(UTC)
        amount = Decimal(str(estimated_usd))
        spent, reserved = await self.current_month_spend_and_reserved(
            workspace_id, now=now
        )
        projected = spent + reserved + amount
        limit = Decimal(str(budget.monthly_limit_usd))
        if budget.hard_stop and projected > limit:
            raise BudgetExceededError()

        alert_triggered = False
        if limit > Decimal("0"):
            pct = (projected / limit) * Decimal("100")
            if pct >= Decimal(budget.alert_threshold_pct):
                alert_triggered = True
                budget.last_alert_at = now

        res = BudgetReservation(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            run_id=run_id,
            reserved_usd=amount,
            status="reserved",
            expires_at=now + timedelta(seconds=ttl_seconds),
        )
        self._session.add(res)
        await self._session.flush()
        return res, alert_triggered

    async def reconcile_budget(
        self,
        run_id: uuid.UUID,
        *,
        actual_usd: Decimal | float | str | None = None,
        release_only: bool = False,
    ) -> BudgetReservation | None:
        res = (
            await self._session.execute(
                select(BudgetReservation).where(BudgetReservation.run_id == run_id)
            )
        ).scalar_one_or_none()
        if res is None:
            return None
        if release_only:
            res.status = "released"
            res.actual_usd = Decimal("0")
        else:
            res.status = "reconciled"
            res.actual_usd = (
                Decimal(str(actual_usd)) if actual_usd is not None else res.reserved_usd
            )
        await self._session.flush()
        return res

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
        conditions = [ExecutionRun.workspace_id == workspace_id]
        if start_at is not None:
            conditions.append(ExecutionRun.started_at >= start_at)
        if end_at is not None:
            conditions.append(ExecutionRun.started_at <= end_at)
        if project_id is not None:
            conditions.append(ExecutionRun.project_id == project_id)
        if provider is not None:
            conditions.append(ExecutionRun.provider == provider)
        if status is not None:
            conditions.append(ExecutionRun.status == status)

        total = (
            await self._session.execute(
                select(func.count(ExecutionRun.id)).where(*conditions)
            )
        ).scalar_one()
        rows = (
            await self._session.execute(
                select(ExecutionRun)
                .where(*conditions)
                .order_by(ExecutionRun.started_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars().all()
        return list(rows), int(total)

    async def get_run_detail(
        self, workspace_id: uuid.UUID, run_id: uuid.UUID
    ) -> tuple[ExecutionRun, list[ExecutionSpan], list[UsageEvent]] | None:
        run = (
            await self._session.execute(
                select(ExecutionRun).where(
                    ExecutionRun.id == run_id,
                    ExecutionRun.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if run is None:
            return None
        spans = (
            await self._session.execute(
                select(ExecutionSpan)
                .where(ExecutionSpan.run_id == run_id)
                .order_by(ExecutionSpan.started_at.asc())
            )
        ).scalars().all()
        events = (
            await self._session.execute(
                select(UsageEvent)
                .where(UsageEvent.run_id == run_id)
                .order_by(UsageEvent.recorded_at.asc())
            )
        ).scalars().all()
        return run, list(spans), list(events)
