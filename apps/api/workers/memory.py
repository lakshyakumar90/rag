"""ARQ background job for consolidating chat turns into cognitive memories."""

from __future__ import annotations

import logging
import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from providers.embeddings import EmbeddingProvider
from providers.llm.base import LLMProvider
from services.memory import MemoryService

logger = logging.getLogger(__name__)

_FACT_CUE_RE = re.compile(
    r"\b(we deploy|we use|we migrated|our team|we switched|always|prefer|rule:)\b",
    re.I,
)


def extract_candidate_memories(
    user_text: str, assistant_text: str
) -> list[tuple[str, str]]:
    """Extract (tier, content) candidate memories from a completed chat turn."""
    candidates: list[tuple[str, str]] = []
    cleaned_user = user_text.strip()
    if cleaned_user and _FACT_CUE_RE.search(cleaned_user):
        tier = "procedural" if cleaned_user.lower().startswith("rule:") else "semantic"
        candidates.append((tier, cleaned_user[:500]))
    if len(cleaned_user) > 20 and len(assistant_text.strip()) > 30:
        summary = f"Q: {cleaned_user[:180]} | A: {assistant_text.strip()[:240]}"
        candidates.append(("episodic", summary))
    return candidates


async def consolidate_turn_memory(
    ctx: dict,
    workspace_id: str,
    user_id: str,
    conversation_id: str,
    user_text: str,
    assistant_text: str,
    llm: LLMProvider | None = None,
    execution_run_id: str | None = None,
) -> int:
    """Extract candidate facts/summaries from a turn and reconcile into memory."""
    from services.execution import ExecutionService, classify_error, current_run_id

    factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    embeddings: EmbeddingProvider | None = ctx.get("embedding_provider")
    candidates = extract_candidate_memories(user_text, assistant_text)
    if not candidates:
        return 0

    ws_id = uuid.UUID(workspace_id)
    uid = uuid.UUID(user_id)
    conv_id = uuid.UUID(conversation_id)
    saved = 0
    async with factory() as session:
        exec_svc = ExecutionService(session)
        parsed_exec_id = uuid.UUID(execution_run_id) if execution_run_id else None
        exec_run = await exec_svc.start_run(
            run_id=parsed_exec_id,
            operation="memory.consolidate",
            workspace_id=ws_id,
            actor_user_id=uid,
            conversation_id=conv_id,
            diagnostics={"candidate_count": len(candidates)},
        )
        token = current_run_id.set(exec_run.id)
        try:
            service = MemoryService(session)
            for tier, content in candidates:
                vector: list[float] | None = None
                if embeddings is not None:
                    try:
                        vector = await embeddings.embed_query(content)
                    except Exception as exc:
                        logger.debug("Memory embedding skipped: %s", exc)
                async with exec_svc.span(
                    run_id=exec_run.id,
                    operation="memory.reconcile",
                    diagnostics={"tier": tier},
                ):
                    _, created = await service.reconcile_candidate(
                        ws_id,
                        uid,
                        content,
                        tier=tier,
                        embedding=vector,
                        llm=llm,
                    )
                if created is not None:
                    saved += 1
        except Exception as exc:
            await exec_svc.finish_run(
                exec_run,
                status="failed",
                error_category=classify_error(exc),
                diagnostics={"error_type": type(exc).__name__},
            )
            await session.commit()
            raise
        else:
            await exec_svc.finish_run(
                exec_run, status="succeeded", diagnostics={"saved": saved}
            )
            await session.commit()
        finally:
            current_run_id.reset(token)
    return saved


async def process_memory_outbox(
    ctx: dict, *, limit: int = 20, llm: LLMProvider | None = None
) -> int:
    """Drain pending MemoryOutbox entries idempotently into scoped memories."""
    from sqlalchemy import select

    from models.memory import MemoryOutbox

    factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    embeddings: EmbeddingProvider | None = ctx.get("embedding_provider")
    processed = 0
    async with factory() as session:
        rows = (
            await session.execute(
                select(MemoryOutbox)
                .where(MemoryOutbox.status == "pending")
                .order_by(MemoryOutbox.created_at.asc())
                .limit(limit)
            )
        ).scalars().all()
        service = MemoryService(session)
        for item in rows:
            item.status = "processing"
            item.attempts += 1
            await session.flush()
            try:
                user_text = str(item.payload.get("user_text", ""))
                assistant_text = str(item.payload.get("assistant_text", ""))
                candidates = extract_candidate_memories(user_text, assistant_text)
                scope = "project" if item.project_id else "workspace"
                for tier, content in candidates:
                    vector: list[float] | None = None
                    if embeddings is not None:
                        try:
                            vector = await embeddings.embed_query(content)
                        except Exception:
                            vector = None
                    await service.reconcile_candidate(
                        item.workspace_id,
                        item.actor_user_id,
                        content,
                        tier=tier,
                        scope=scope,
                        project_id=item.project_id,
                        session_id=item.conversation_id,
                        source_key=item.idempotency_key,
                        source_type=item.source_type,
                        source_id=str(item.conversation_id or item.id),
                        embedding=vector,
                        llm=llm,
                    )
                item.status = "succeeded"
                processed += 1
            except Exception as exc:
                item.status = "failed"
                item.last_error = str(exc)[:400]
            await session.commit()
    return processed


async def expire_memories_job(ctx: dict) -> int:
    """Expire memories whose ``expires_at`` has passed and clear embeddings."""
    factory: async_sessionmaker[AsyncSession] = ctx["session_factory"]
    async with factory() as session:
        return await MemoryService(session).expire_stale_memories()
