"""Tests for first-party scoped memory engine, outbox, lifecycle, and evals."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from models import MemoryOutbox, MemoryRevision, User, Workspace, WorkspaceMemory
from providers.llm.types import Completion
from services.memory import MemoryService
from workers.memory import expire_memories_job, process_memory_outbox


async def _mk_ws(session) -> tuple[Workspace, User, User]:
    u1 = User(
        id=uuid.uuid4(),
        email=f"u1-{uuid.uuid4().hex[:6]}@ex.com",
        password_hash="x",
    )
    u2 = User(
        id=uuid.uuid4(),
        email=f"u2-{uuid.uuid4().hex[:6]}@ex.com",
        password_hash="x",
    )
    session.add_all([u1, u2])
    await session.flush()
    ws = Workspace(
        id=uuid.uuid4(),
        name="MemEngine WS",
        slug=f"me-{uuid.uuid4().hex[:6]}",
        created_by=u1.id,
    )
    session.add(ws)
    await session.commit()
    return ws, u1, u2


@pytest.mark.asyncio
async def test_personal_scope_privacy_and_memory_disabled_ablation(
    session_factory,
) -> None:
    async with session_factory() as session:
        ws, u1, u2 = await _mk_ws(session)
        svc = MemoryService(session)
        await svc.create_memory(
            ws.id,
            u1.id,
            "semantic",
            "User 1 private API preference: concise bullets.",
            scope="personal",
            owner_user_id=u1.id,
        )
        await svc.create_memory(
            ws.id,
            u1.id,
            "semantic",
            "Team uses PostgreSQL 16.",
            scope="workspace",
        )

        # User 1 sees both personal + workspace.
        m1, _ = await svc.retrieve_for_prompt(
            ws.id, user_id=u1.id, query_text="bullets postgresql"
        )
        assert len(m1) == 2

        # User 2 must NEVER retrieve User 1's personal memory.
        m2, _ = await svc.retrieve_for_prompt(
            ws.id, user_id=u2.id, query_text="bullets postgresql"
        )
        assert len(m2) == 1
        assert "PostgreSQL 16" in m2[0].content

        # Memory-disabled mode returns empty.
        m_off, r_off = await svc.retrieve_for_prompt(
            ws.id, user_id=u1.id, memory_enabled=False
        )
        assert m_off == []
        assert r_off == []


@pytest.mark.asyncio
async def test_temporal_validity_out_of_order_and_llm_failure_candidate(
    session_factory,
) -> None:
    async with session_factory() as session:
        ws, u1, _ = await _mk_ws(session)
        svc = MemoryService(session)
        now = datetime.now(UTC)
        future = now + timedelta(days=7)

        # Future-effective change should not be retrieved as current truth yet.
        await svc.create_memory(
            ws.id,
            u1.id,
            "semantic",
            "Pricing switches to v2 next week.",
            scope="workspace",
            valid_from=future,
        )
        curr, _ = await svc.retrieve_for_prompt(ws.id, as_of=now)
        assert curr == []
        as_of_future, _ = await svc.retrieve_for_prompt(ws.id, as_of=future)
        assert len(as_of_future) == 1

        # Current active fact.
        active = await svc.create_memory(
            ws.id,
            u1.id,
            "semantic",
            "We deploy on AWS us-east-1.",
            scope="workspace",
            valid_from=now,
        )

        # Out-of-order older event must be stored as superseded, not overwrite active.
        _, older = await svc.reconcile_candidate(
            ws.id,
            u1.id,
            "We deploy on AWS eu-west-1.",
            tier="semantic",
            scope="workspace",
            valid_from=now - timedelta(days=30),
        )
        assert older is not None
        assert older.status == "superseded"
        await session.refresh(active)
        assert active.status == "active"

        # LLM failure leaves a reviewable candidate; never overwrites active fact.
        class FailingLLM:
            async def complete(self, messages, **kwargs):
                raise RuntimeError("LLM timeout")

        decision, cand = await svc.reconcile_candidate(
            ws.id,
            u1.id,
            "We deploy on AWS ap-south-1.",
            tier="semantic",
            scope="workspace",
            llm=FailingLLM(),  # type: ignore[arg-type]
        )
        assert decision.action == "CANDIDATE"
        assert cand is not None
        assert cand.status == "candidate"
        await session.refresh(active)
        assert active.status == "active"


@pytest.mark.asyncio
async def test_forget_tombstone_prevents_resurrection_and_expiry_clears_embedding(
    session_factory,
) -> None:
    async with session_factory() as session:
        ws, u1, _ = await _mk_ws(session)
        svc = MemoryService(session)

        mem = await svc.create_memory(
            ws.id,
            u1.id,
            "semantic",
            "Secret project codename is Orion.",
            scope="workspace",
            source_key="doc:orion:v1",
            embedding=[0.1, 0.2, 0.3, 0.4],
        )
        assert await svc.forget_memory(ws.id, mem.id, actor_user_id=u1.id) is True
        await session.refresh(mem)
        assert mem.status == "retracted"
        assert mem.embedding is None

        # Backfill from the same source_key must NOT resurrect forgotten fact.
        dec, resurrected = await svc.reconcile_candidate(
            ws.id,
            u1.id,
            "Secret project codename is Orion.",
            tier="semantic",
            scope="workspace",
            source_key="doc:orion:v1",
        )
        assert dec.action == "NOOP"
        assert resurrected is None

        # Expiry job marks expired and clears embedding.
        exp_mem = await svc.create_memory(
            ws.id,
            u1.id,
            "episodic",
            "Temporary sprint freeze.",
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
            embedding=[0.5, 0.5, 0.5, 0.5],
        )
        await session.commit()

    expired_count = await expire_memories_job({"session_factory": session_factory})
    assert expired_count == 1
    async with session_factory() as session:
        refreshed = await session.get(WorkspaceMemory, exp_mem.id)
        assert refreshed is not None
        assert refreshed.status == "expired"
        assert refreshed.embedding is None


@pytest.mark.asyncio
async def test_outbox_idempotency_secret_filter_and_longitudinal_eval(
    session_factory,
) -> None:
    async with session_factory() as session:
        ws, u1, _ = await _mk_ws(session)
        svc = MemoryService(session)

        # Secret content is rejected by reconciler.
        dec_sec, m_sec = await svc.reconcile_candidate(
            ws.id, u1.id, "My key is sk-1234567890abcdef"
        )
        assert dec_sec.action == "NOOP"
        assert m_sec is None

        # Outbox enqueue is idempotent.
        o1 = await svc.enqueue_outbox(
            workspace_id=ws.id,
            actor_user_id=u1.id,
            idempotency_key="turn:1:1",
            source_type="chat_turn",
            payload={
                "user_text": "We deploy on AWS us-west-2.",
                "assistant_text": "Noted deployment in us-west-2.",
            },
        )
        o2 = await svc.enqueue_outbox(
            workspace_id=ws.id,
            actor_user_id=u1.id,
            idempotency_key="turn:1:1",
            source_type="chat_turn",
            payload={
                "user_text": "We deploy on AWS us-west-2.",
                "assistant_text": "Noted deployment in us-west-2.",
            },
        )
        assert o1.id == o2.id
        await session.commit()

    processed = await process_memory_outbox({"session_factory": session_factory})
    assert processed == 1

    async with session_factory() as session:
        outbox_row = (
            await session.execute(
                select(MemoryOutbox).where(MemoryOutbox.idempotency_key == "turn:1:1")
            )
        ).scalar_one()
        assert outbox_row.status == "succeeded"

        # Longitudinal eval check: delayed correction via LLM reconciler.
        class CorrectingLLM:
            async def complete(self, messages, **kwargs):
                active = (
                    await session.execute(
                        select(WorkspaceMemory).where(
                            WorkspaceMemory.workspace_id == ws.id,
                            WorkspaceMemory.status == "active",
                        )
                    )
                ).scalars().first()
                tid = str(active.id) if active else None
                return Completion(
                    text=(
                        f'{{"action": "UPDATE", "target_id": "{tid}", '
                        '"content": "We deploy on GCP us-central1.", '
                        '"reason": "Delayed correction"}'
                    ),
                    finish_reason="stop",
                )

        svc = MemoryService(session)
        _, updated = await svc.reconcile_candidate(
            ws.id,
            u1.id,
            "Actually we deploy on GCP us-central1.",
            tier="semantic",
            scope="workspace",
            llm=CorrectingLLM(),  # type: ignore[arg-type]
        )
        assert updated is not None
        retrieved, _ = await svc.retrieve_for_prompt(
            ws.id, user_id=u1.id, query_text="Where do we deploy?"
        )
        assert len(retrieved) == 1
        assert "GCP us-central1" in retrieved[0].content

        revs = (
            await session.execute(
                select(MemoryRevision).where(MemoryRevision.workspace_id == ws.id)
            )
        ).scalars().all()
        assert len(revs) >= 2
