"""Tests for append-only usage_events, versioned model_prices, and backfill."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from models import (
    Conversation,
    MembershipRole,
    Message,
    UsageEvent,
    User,
    Workspace,
)
from providers.llm.types import Completion, Error, Usage
from schemas import SearchResponse, SearchResult
from services.accounting import AccountingService
from services.chat import ChatService
from services.workspaces import WorkspaceContext


async def _make_ws_and_user(
    session, name: str, slug: str, email: str
) -> tuple[Workspace, User]:
    user = User(id=uuid.uuid4(), email=email, password_hash="x")
    session.add(user)
    await session.flush()
    ws = Workspace(id=uuid.uuid4(), name=name, slug=slug, created_by=user.id)
    session.add(ws)
    await session.flush()
    return ws, user


@pytest.mark.asyncio
async def test_usage_event_idempotency_and_unknown_not_zero(session_factory) -> None:
    async with session_factory() as session:
        ws, _ = await _make_ws_and_user(
            session, "Acct WS", "acct-ws", "acct@example.com"
        )

        acct = AccountingService(session)
        first = await acct.record_usage_event(
            event_key="run:123:generate:1",
            operation="generate",
            outcome="failed",
            unit_status="unknown",
            workspace_id=ws.id,
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=0,  # must be ignored/nulled when unit_status=unknown
            output_tokens=0,
        )
        assert first.unit_status == "unknown"
        assert first.input_tokens is None
        assert first.output_tokens is None

        second = await acct.record_usage_event(
            event_key="run:123:generate:1",
            operation="generate",
            outcome="failed",
            unit_status="unknown",
            workspace_id=ws.id,
        )
        assert second.id == first.id

        count = (
            await session.execute(
                select(func.count()).where(UsageEvent.workspace_id == ws.id)
            )
        ).scalar_one()
        assert count == 1


@pytest.mark.asyncio
async def test_versioned_model_prices_and_provider_cost(session_factory) -> None:
    async with session_factory() as session:
        ws, _ = await _make_ws_and_user(
            session, "Price WS", "price-ws", "price@example.com"
        )

        acct = AccountingService(session)
        t0 = datetime(2026, 1, 1, tzinfo=UTC)
        t1 = datetime(2026, 6, 1, tzinfo=UTC)
        p1 = await acct.add_model_price(
            provider="openai",
            model="gpt-4o-mini",
            version=1,
            input_per_1m="0.15",
            output_per_1m="0.60",
            effective_from=t0,
            effective_to=t1,
        )
        p2 = await acct.add_model_price(
            provider="openai",
            model="gpt-4o-mini",
            version=2,
            input_per_1m="0.30",
            output_per_1m="1.20",
            effective_from=t1,
        )

        ev_old = await acct.record_usage_event(
            event_key="ev-old",
            operation="generate",
            outcome="succeeded",
            unit_status="measured",
            workspace_id=ws.id,
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=1_000_000,
            output_tokens=500_000,
            provider_cost_usd="0.44",
            recorded_at=t0 + timedelta(days=10),
        )
        assert ev_old.price_id == p1.id
        assert ev_old.estimated_cost_usd == Decimal("0.45000000")
        assert ev_old.provider_cost_usd == Decimal("0.44000000")

        ev_new = await acct.record_usage_event(
            event_key="ev-new",
            operation="generate",
            outcome="succeeded",
            unit_status="measured",
            workspace_id=ws.id,
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=1_000_000,
            output_tokens=500_000,
            recorded_at=t1 + timedelta(days=1),
        )
        assert ev_new.price_id == p2.id
        assert ev_new.estimated_cost_usd == Decimal("0.90000000")
        assert ev_new.provider_cost_usd is None


@pytest.mark.asyncio
async def test_backfill_message_usage_is_idempotent(session_factory) -> None:
    async with session_factory() as session:
        ws, user = await _make_ws_and_user(
            session, "BF WS", "bf-ws", "bf@example.com"
        )

        conv = Conversation(
            id=uuid.uuid4(),
            workspace_id=ws.id,
            user_id=user.id,
            title="Test",
        )
        session.add(conv)
        await session.flush()

        m_user = Message(
            id=uuid.uuid4(),
            conversation_id=conv.id,
            role="user",
            content="hi",
            sequence=1,
            input_tokens=5,
            output_tokens=0,
        )
        m_asst = Message(
            id=uuid.uuid4(),
            conversation_id=conv.id,
            role="assistant",
            content="hello",
            sequence=2,
            provider="ollama",
            model="llama3.2:latest",
            input_tokens=12,
            output_tokens=7,
            tokens_estimated=True,
        )
        session.add_all([m_user, m_asst])
        await session.flush()

        acct = AccountingService(session)
        first_count = await acct.backfill_message_usage(ws.id)
        second_count = await acct.backfill_message_usage(ws.id)
        assert first_count == 1
        assert second_count == 0

        events = (
            await session.execute(
                select(UsageEvent).where(UsageEvent.workspace_id == ws.id)
            )
        ).scalars().all()
        assert len(events) == 1
        assert events[0].provenance == "backfill"
        assert events[0].unit_status == "estimated"
        assert events[0].input_tokens == 12
        assert events[0].output_tokens == 7


@pytest.mark.asyncio
async def test_chat_records_usage_events_for_success_and_failure(
    session_factory,
) -> None:
    async with session_factory() as session:
        ws, user = await _make_ws_and_user(
            session, "Chat Acct", "chat-acct", "ca@example.com"
        )

        ctx = WorkspaceContext(
            workspace=ws,
            user=SimpleNamespace(id=user.id, email=user.email),
            role=MembershipRole.OWNER,
        )
        retrieval = SimpleNamespace(
            _session=session,
            search=AsyncMock(
                return_value=SearchResponse(
                    answer=None,
                    answerable=True,
                    threshold=0.15,
                    items=[
                        SearchResult(
                            chunk_id=uuid.uuid4(),
                            document_id=uuid.uuid4(),
                            filename="doc.md",
                            text="Fact.",
                            score=0.9,
                            page_number=1,
                            heading_path=[],
                        )
                    ],
                    retrieval_ms=4.0,
                    reranked=False,
                    cache_hit=False,
                )
            ),
        )

        class OkProvider:
            async def complete(self, messages, **kwargs):
                return Completion(
                    text="Fact [1].",
                    finish_reason="stop",
                    usage=Usage(input_tokens=30, output_tokens=8),
                )

            async def close(self):
                return None

        svc = ChatService(retrieval)
        svc._create_provider = AsyncMock(return_value=OkProvider())
        await svc.answer(ctx, "Fact?", provider_name="ollama")

        class FailProvider:
            async def stream(self, messages, **kwargs):
                yield Error("timeout")

            async def close(self):
                return None

        svc._create_provider = AsyncMock(return_value=FailProvider())
        async for _ in svc.stream_answer(ctx, "Fact?", provider_name="ollama"):
            pass

        summary = await AccountingService(session).ledger_summary(ws.id)
        assert summary["events"] == 2
        assert summary["measured_events"] == 1
        assert summary["unknown_events"] == 1
        assert summary["failed_or_incomplete_events"] == 1
        assert summary["input_tokens"] == 30
        assert summary["output_tokens"] == 8
