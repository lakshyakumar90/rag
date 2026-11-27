"""Append-only usage event ledger, versioned model pricing, and message backfill."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.accounting import ModelPrice, UsageEvent
from models.conversation import Conversation, Message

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
