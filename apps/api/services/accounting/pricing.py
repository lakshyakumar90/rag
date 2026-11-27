"""Versioned model pricing and token-to-cost estimation."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.accounting import ModelPrice

_ONE_MILLION = Decimal("1000000")


async def add_model_price(
    session: AsyncSession,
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
    """Register a versioned pricing schedule entry for a provider/model pair."""
    price = ModelPrice(
        id=uuid.uuid4(),
        provider=provider,
        model=model,
        version=version,
        currency=currency,
        input_per_1m=Decimal(str(input_per_1m)),
        output_per_1m=Decimal(str(output_per_1m)),
        cache_read_per_1m=(
            Decimal(str(cache_read_per_1m)) if cache_read_per_1m is not None else None
        ),
        effective_from=effective_from or datetime.now(UTC),
        effective_to=effective_to,
    )
    session.add(price)
    await session.flush()
    return price


async def resolve_price(
    session: AsyncSession,
    provider: str | None,
    model: str | None,
    *,
    at: datetime | None = None,
) -> ModelPrice | None:
    """Return the latest active ``ModelPrice`` effective at ``at``."""
    if not provider or not model:
        return None
    when = at or datetime.now(UTC)
    stmt = (
        select(ModelPrice)
        .where(
            ModelPrice.provider == provider,
            ModelPrice.model == model,
            ModelPrice.effective_from <= when,
            (ModelPrice.effective_to.is_(None)) | (ModelPrice.effective_to > when),
        )
        .order_by(ModelPrice.effective_from.desc(), ModelPrice.version.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def estimate_cost(
    price: ModelPrice | None,
    input_tokens: int | None,
    output_tokens: int | None,
    cache_read_tokens: int | None = None,
) -> Decimal | None:
    """Calculate USD cost from token counts and a resolved ``ModelPrice``."""
    if price is None:
        return None
    if input_tokens is None and output_tokens is None and cache_read_tokens is None:
        return None
    total = Decimal("0")
    if input_tokens is not None:
        total += (Decimal(input_tokens) / _ONE_MILLION) * Decimal(price.input_per_1m)
    if output_tokens is not None:
        total += (Decimal(output_tokens) / _ONE_MILLION) * Decimal(price.output_per_1m)
    if cache_read_tokens is not None and price.cache_read_per_1m is not None:
        total += (Decimal(cache_read_tokens) / _ONE_MILLION) * Decimal(
            price.cache_read_per_1m
        )
    return total.quantize(Decimal("0.00000001"))
