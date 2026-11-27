"""Append-only usage ledger, message backfill, and execution run inspection."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.accounting import UsageEvent
from models.conversation import Conversation, Message
from models.execution import ExecutionRun, ExecutionSpan
from services.accounting.pricing import estimate_cost, resolve_price


async def record_usage_event(
    session: AsyncSession,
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
    """Idempotently record a ``UsageEvent`` keyed by ``event_key``."""
    existing = (
        await session.execute(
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
    price = await resolve_price(session, provider, model, at=when)
    estimated_cost = estimate_cost(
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
    session.add(event)
    await session.flush()
    return event


async def backfill_message_usage(
    session: AsyncSession, workspace_id: uuid.UUID | None = None
) -> int:
    """Idempotently backfill assistant ``Message`` rows into ``usage_events``."""
    stmt = (
        select(Message, Conversation.workspace_id)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.role == "assistant")
    )
    if workspace_id is not None:
        stmt = stmt.where(Conversation.workspace_id == workspace_id)
    rows = (await session.execute(stmt)).all()
    if not rows:
        return 0

    existing_keys = set(
        (
            await session.execute(
                select(UsageEvent.event_key).where(UsageEvent.provenance == "backfill")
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
        await record_usage_event(
            session,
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
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    project_id: uuid.UUID | None = None,
    provider: str | None = None,
) -> dict:
    """Aggregate ``usage_events`` for a workspace with optional filters."""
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
        await session.execute(
            select(
                func.count(UsageEvent.id),
                func.coalesce(func.sum(UsageEvent.input_tokens), 0),
                func.coalesce(func.sum(UsageEvent.output_tokens), 0),
                func.count(UsageEvent.id).filter(UsageEvent.unit_status == "measured"),
                func.count(UsageEvent.id).filter(UsageEvent.unit_status == "estimated"),
                func.count(UsageEvent.id).filter(UsageEvent.unit_status == "unknown"),
                func.count(UsageEvent.id).filter(UsageEvent.outcome != "succeeded"),
                func.count(UsageEvent.id).filter(UsageEvent.provenance == "auxiliary"),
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


async def list_runs(
    session: AsyncSession,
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
    """Return paginated ``ExecutionRun`` rows and total count for a workspace."""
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
        await session.execute(select(func.count(ExecutionRun.id)).where(*conditions))
    ).scalar_one()
    rows = (
        await session.execute(
            select(ExecutionRun)
            .where(*conditions)
            .order_by(ExecutionRun.started_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return list(rows), int(total)


async def get_run_detail(
    session: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID
) -> tuple[ExecutionRun, list[ExecutionSpan], list[UsageEvent]] | None:
    """Return a single ``ExecutionRun`` with its ordered spans and usage events."""
    run = (
        await session.execute(
            select(ExecutionRun).where(
                ExecutionRun.id == run_id,
                ExecutionRun.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if run is None:
        return None
    spans = (
        await session.execute(
            select(ExecutionSpan)
            .where(ExecutionSpan.run_id == run_id)
            .order_by(ExecutionSpan.started_at.asc())
        )
    ).scalars().all()
    events = (
        await session.execute(
            select(UsageEvent)
            .where(UsageEvent.run_id == run_id)
            .order_by(UsageEvent.recorded_at.asc())
        )
    ).scalars().all()
    return run, list(spans), list(events)
