"""Workspace monthly spend budgets and atomic pre-execution reservations."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.accounting import BudgetReservation, UsageEvent, WorkspaceBudget
from services.exceptions import BudgetExceededError


async def get_budget(
    session: AsyncSession, workspace_id: uuid.UUID
) -> WorkspaceBudget | None:
    """Return the configured ``WorkspaceBudget`` for a workspace, if any."""
    return (
        await session.execute(
            select(WorkspaceBudget).where(WorkspaceBudget.workspace_id == workspace_id)
        )
    ).scalar_one_or_none()


async def upsert_budget(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    monthly_limit_usd: Decimal | float | str | None = None,
    alert_threshold_pct: int = 80,
    hard_stop: bool = False,
    retention_days: int = 90,
) -> WorkspaceBudget:
    """Create or update a workspace monthly spend budget."""
    budget = await get_budget(session, workspace_id)
    limit_val = (
        Decimal(str(monthly_limit_usd)) if monthly_limit_usd is not None else None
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
        session.add(budget)
    else:
        budget.monthly_limit_usd = limit_val
        budget.alert_threshold_pct = alert_threshold_pct
        budget.hard_stop = hard_stop
        budget.retention_days = retention_days
    await session.flush()
    return budget


async def current_month_spend_and_reserved(
    session: AsyncSession, workspace_id: uuid.UUID, *, now: datetime | None = None
) -> tuple[Decimal, Decimal]:
    """Return ``(spent_usd, active_reserved_usd)`` for the current UTC month."""
    when = now or datetime.now(UTC)
    month_start = when.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    spent_val = (
        await session.execute(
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
        await session.execute(
            select(
                func.coalesce(func.sum(BudgetReservation.reserved_usd), Decimal("0"))
            ).where(
                BudgetReservation.workspace_id == workspace_id,
                BudgetReservation.status == "reserved",
                BudgetReservation.expires_at > when,
            )
        )
    ).scalar_one()
    return Decimal(str(spent_val)), Decimal(str(reserved_val))


async def reserve_budget(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    run_id: uuid.UUID,
    estimated_usd: Decimal | float | str,
    *,
    ttl_seconds: int = 300,
) -> tuple[BudgetReservation | None, bool]:
    """Atomically reserve budget; returns ``(reservation, alert_triggered)``."""
    stmt = select(WorkspaceBudget).where(WorkspaceBudget.workspace_id == workspace_id)
    dialect_name = getattr(getattr(session.bind, "dialect", None), "name", None)
    if dialect_name == "postgresql":
        stmt = stmt.with_for_update()
    budget = (await session.execute(stmt)).scalar_one_or_none()
    if budget is None or budget.monthly_limit_usd is None:
        return None, False

    now = datetime.now(UTC)
    amount = Decimal(str(estimated_usd))
    spent, reserved = await current_month_spend_and_reserved(
        session, workspace_id, now=now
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
    session.add(res)
    await session.flush()
    return res, alert_triggered


async def reconcile_budget(
    session: AsyncSession,
    run_id: uuid.UUID,
    *,
    actual_usd: Decimal | float | str | None = None,
    release_only: bool = False,
) -> BudgetReservation | None:
    """Finalize or release a run's budget reservation after execution completes."""
    res = (
        await session.execute(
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
    await session.flush()
    return res
