"""Tests for durable execution runs, spans, redaction, and terminal states (1.2/1.3)."""

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from models import ExecutionRun, ExecutionSpan, MembershipRole
from providers.llm.types import Completion, Error, TextDelta, Usage
from providers.queue import ArqJobQueue
from schemas import AgentRequest, SearchResponse, SearchResult
from services.agent import AgentService
from services.chat import ChatService
from services.execution import ExecutionService, current_run_id, redact_diagnostics
from services.workspaces import WorkspaceContext


def _fake_context(workspace_id: uuid.UUID, user_id: uuid.UUID) -> WorkspaceContext:
    return WorkspaceContext(
        workspace=SimpleNamespace(id=workspace_id, name="Test WS"),
        user=SimpleNamespace(id=user_id, email="user@example.com"),
        role=MembershipRole.OWNER,
    )


def test_redact_diagnostics_strips_secrets_and_raw_text() -> None:
    cleaned = redact_diagnostics(
        {
            "api_key": "sk-secret-1234567890",
            "authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.abc.def",
            "query": "What is our Q4 budget?",
            "prompt": "System: ... Question: ...",
            "nested": {"access_token": "tok_123", "source_count": 3},
            "error_detail": "Upstream failed with key sk-abcdef1234567890",
            "source_count": 4,
        }
    )
    assert cleaned is not None
    assert cleaned["api_key"] == "[REDACTED]"
    assert cleaned["authorization"] == "[REDACTED]"
    assert cleaned["query"] == {"redacted": True, "length": 22}
    assert cleaned["prompt"] == {"redacted": True, "length": 25}
    assert cleaned["nested"] == {"access_token": "[REDACTED]", "source_count": 3}
    assert "sk-abcdef1234567890" not in cleaned["error_detail"]
    assert "[REDACTED]" in cleaned["error_detail"]
    assert cleaned["source_count"] == 4


@pytest.mark.asyncio
async def test_chat_answer_records_run_and_spans(session_factory) -> None:
    async with session_factory() as db_session:
        ws_id = uuid.uuid4()
        user_id = uuid.uuid4()
        ctx = _fake_context(ws_id, user_id)

        retrieval = SimpleNamespace(
            _session=db_session,
            search=AsyncMock(
                return_value=SearchResponse(
                    answer=None,
                    answerable=True,
                    threshold=0.15,
                    items=[
                        SearchResult(
                            chunk_id=uuid.uuid4(),
                            document_id=uuid.uuid4(),
                            filename="roadmap.md",
                            text="Launch is scheduled for May 15.",
                            score=0.9,
                            page_number=1,
                            heading_path=["Launch"],
                        )
                    ],
                    retrieval_ms=12.5,
                    reranked=False,
                    cache_hit=False,
                )
            ),
        )

        class FakeProvider:
            async def complete(self, messages, **kwargs):
                return Completion(
                    text="Launch is May 15 [1].",
                    finish_reason="stop",
                    usage=Usage(input_tokens=40, output_tokens=10),
                )

            async def close(self):
                return None

        service = ChatService(retrieval)
        service._create_provider = AsyncMock(return_value=FakeProvider())

        resp = await service.answer(ctx, "When is launch?", provider_name="ollama")
        assert resp.run_id is not None

        run = await db_session.get(ExecutionRun, resp.run_id)
        assert run is not None
        assert run.operation == "chat.complete"
        assert run.status == "succeeded"
        assert run.workspace_id == ws_id
        assert run.actor_user_id == user_id
        assert run.duration_ms is not None

        spans = (
            await db_session.execute(
                select(ExecutionSpan)
                .where(ExecutionSpan.run_id == run.id)
                .order_by(ExecutionSpan.started_at.asc())
            )
        ).scalars().all()
        ops = [s.operation for s in spans]
        assert "retrieve" in ops
        assert "memory.retrieve" in ops
        assert "generate" in ops
        assert all(s.status == "succeeded" for s in spans)


@pytest.mark.asyncio
async def test_chat_stream_propagates_run_id_and_disconnect_state(
    session_factory,
) -> None:
    async with session_factory() as db_session:
        ws_id = uuid.uuid4()
        user_id = uuid.uuid4()
        ctx = _fake_context(ws_id, user_id)

        retrieval = SimpleNamespace(
            _session=db_session,
            search=AsyncMock(
                return_value=SearchResponse(
                    answer=None,
                    answerable=True,
                    threshold=0.15,
                    items=[
                        SearchResult(
                            chunk_id=uuid.uuid4(),
                            document_id=uuid.uuid4(),
                            filename="notes.md",
                            text="Decision: use Postgres.",
                            score=0.92,
                            page_number=1,
                            heading_path=[],
                        )
                    ],
                    retrieval_ms=5.0,
                    reranked=False,
                    cache_hit=False,
                )
            ),
        )

        class DisconnectProvider:
            async def stream(self, messages, **kwargs):
                yield TextDelta("Decision: ")
                yield TextDelta("use Postgres.")

            async def close(self):
                return None

        service = ChatService(retrieval)
        service._create_provider = AsyncMock(return_value=DisconnectProvider())

        checks = 0

        async def is_disconnected() -> bool:
            nonlocal checks
            checks += 1
            # Not disconnected after sources; disconnected after first token.
            return checks >= 2

        events = [
            ev
            async for ev in service.stream_answer(
                ctx,
                "What did we decide?",
                provider_name="ollama",
                is_disconnected=is_disconnected,
            )
        ]
        sources_ev = next(e for e in events if e["type"] == "sources")
        assert "run_id" in sources_ev
        run_id = uuid.UUID(sources_ev["run_id"])
        run = await db_session.get(ExecutionRun, run_id)
        assert run is not None
        assert run.status == "disconnected"
        assert run.error_category == "client_disconnect"
        assert run.diagnostics == {"persisted_on_disconnect": False}


@pytest.mark.asyncio
async def test_chat_stream_records_failed_and_cancelled_runs(session_factory) -> None:
    async with session_factory() as db_session:
        ws_id = uuid.uuid4()
        user_id = uuid.uuid4()
        ctx = _fake_context(ws_id, user_id)

        retrieval = SimpleNamespace(
            _session=db_session,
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
                            text="Content",
                            score=0.9,
                            page_number=1,
                            heading_path=[],
                        )
                    ],
                    retrieval_ms=3.0,
                    reranked=False,
                    cache_hit=False,
                )
            ),
        )

        class ErrorProvider:
            async def stream(self, messages, **kwargs):
                yield Error("upstream 502")

            async def close(self):
                return None

        service = ChatService(retrieval)
        service._create_provider = AsyncMock(return_value=ErrorProvider())
        events = [
            ev async for ev in service.stream_answer(ctx, "hi", provider_name="ollama")
        ]
        err_ev = next(e for e in events if e["type"] == "error")
        run_failed = await db_session.get(ExecutionRun, uuid.UUID(err_ev["run_id"]))
        assert run_failed is not None
        assert run_failed.status == "failed"

        class CancelProvider:
            async def stream(self, messages, **kwargs):
                raise asyncio.CancelledError()
                yield  # pragma: no cover

            async def close(self):
                return None

        service._create_provider = AsyncMock(return_value=CancelProvider())
        with pytest.raises(asyncio.CancelledError):
            async for _ in service.stream_answer(ctx, "hi", provider_name="ollama"):
                pass

        runs = (
            await db_session.execute(
                select(ExecutionRun)
                .where(ExecutionRun.workspace_id == ws_id)
                .order_by(ExecutionRun.created_at.desc())
            )
        ).scalars().all()
        assert any(
            r.status == "cancelled" and r.error_category == "cancelled" for r in runs
        )


@pytest.mark.asyncio
async def test_agent_run_records_run_and_tool_spans(
    session_factory, monkeypatch
) -> None:
    async with session_factory() as db_session:
        ws_id = uuid.uuid4()
        user_id = uuid.uuid4()
        ctx = _fake_context(ws_id, user_id)

        retrieval = SimpleNamespace(_session=db_session)

        class FakeAgentProvider:
            def __init__(self) -> None:
                self.calls = 0

            async def complete(self, messages, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    return Completion(
                        text=(
                            '{"tool": "calculator", '
                            '"arguments": {"expression": "2 + 3"}}'
                        ),
                        finish_reason="stop",
                    )
                return Completion(
                    text='{"answer": "The result is 5."}',
                    finish_reason="stop",
                )

            async def close(self):
                return None

        monkeypatch.setattr(
            "services.agent.create_llm_provider", lambda _name: FakeAgentProvider()
        )

        service = AgentService(db_session, retrieval)
        result = await service.run(
            ctx,
            AgentRequest(query="What is 2 + 3?", provider="ollama"),
        )
        assert result["answer"] == "The result is 5."
        assert "run_id" in result

        run = await db_session.get(ExecutionRun, uuid.UUID(result["run_id"]))
        assert run is not None
        assert run.operation == "agent.run"
        assert run.status == "succeeded"

        spans = await ExecutionService(db_session).list_spans(run.id)
        ops = [s.operation for s in spans]
        assert ops.count("generate") == 2
        assert "tool.calculator" in ops


@pytest.mark.asyncio
async def test_arq_queue_propagates_active_run_id() -> None:
    recorded: list[tuple[tuple, dict]] = []

    class FakePool:
        async def enqueue_job(self, *args, **kwargs):
            recorded.append((args, kwargs))
            return SimpleNamespace(job_id="job-1")

    queue = ArqJobQueue(FakePool())  # type: ignore[arg-type]
    run_id = uuid.uuid4()
    token = current_run_id.set(run_id)
    try:
        await queue.enqueue_ingest(uuid.uuid4())
    finally:
        current_run_id.reset(token)

    assert len(recorded) == 1
    assert recorded[0][1]["execution_run_id"] == str(run_id)
