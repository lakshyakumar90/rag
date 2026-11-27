"""Durable execution runs, spans, context propagation, and diagnostic redaction."""

import asyncio
import contextvars
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.execution import ExecutionRun, ExecutionSpan


@dataclass(frozen=True)
class ExecutionPolicy:
    """Controls persistence and side-effect boundaries across chat, agent, and evals."""

    persist_conversation: bool = True
    allow_external_writes: bool = True
    allow_memory_outbox: bool = True
    record_usage: bool = True

current_run_id: contextvars.ContextVar[uuid.UUID | None] = contextvars.ContextVar(
    "execution_run_id", default=None
)
current_span_id: contextvars.ContextVar[uuid.UUID | None] = contextvars.ContextVar(
    "execution_span_id", default=None
)

_SENSITIVE_KEY_PARTS = (
    "api_key",
    "apikey",
    "token",
    "secret",
    "password",
    "passwd",
    "authorization",
    "cookie",
    "credential",
    "private_key",
    "master_key",
)

_RAW_TEXT_KEYS = {
    "query",
    "question",
    "prompt",
    "content",
    "text",
    "answer",
    "messages",
    "context",
    "snippet",
    "excerpt",
    "body",
    "raw_text",
    "user_text",
    "assistant_text",
}

_SECRET_PATTERN = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._\-]+|sk-[A-Za-z0-9_\-]{8,}|ghp_[A-Za-z0-9]{10,}|xoxb-[A-Za-z0-9\-]{10,}|AIza[0-9A-Za-z_\-]{10,})",
    re.IGNORECASE,
)


def redact_text(value: str, *, max_length: int = 240) -> str:
    """Scrub known credential patterns and bound length for safe diagnostic storage."""
    cleaned = _SECRET_PATTERN.sub("[REDACTED]", value)
    if len(cleaned) > max_length:
        return f"{cleaned[:max_length]}..."
    return cleaned


def _redact_value(key: str, value: Any) -> Any:
    lowered = key.lower()
    if any(part in lowered for part in _SENSITIVE_KEY_PARTS):
        return "[REDACTED]"
    if lowered in _RAW_TEXT_KEYS:
        if isinstance(value, str):
            return {"redacted": True, "length": len(value)}
        if isinstance(value, list):
            return {"redacted": True, "count": len(value)}
        return {"redacted": True}
    if isinstance(value, dict):
        return {str(k): _redact_value(str(k), v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(key, item) for item in value[:50]]
    if isinstance(value, str):
        return redact_text(value)
    return value


def redact_diagnostics(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a copy of ``data`` with credentials and raw text redacted."""
    if data is None:
        return None
    return {str(k): _redact_value(str(k), v) for k, v in data.items()}


def classify_error(exc: BaseException) -> str:
    """Map an exception to a stable, low-cardinality error category."""
    if isinstance(exc, asyncio.CancelledError):
        return "cancelled"
    if isinstance(exc, TimeoutError):
        return "timeout"
    name = type(exc).__name__.lower()
    if "ratelimit" in name or "rate_limit" in name:
        return "rate_limit"
    if "provider" in name or "http" in name or "llm" in name or "embedding" in name:
        return "provider_error"
    if "validation" in name or isinstance(exc, ValueError):
        return "validation"
    return "internal"


def _duration_ms(started_at: datetime, finished_at: datetime) -> int:
    start = started_at if started_at.tzinfo else started_at.replace(tzinfo=UTC)
    end = finished_at if finished_at.tzinfo else finished_at.replace(tzinfo=UTC)
    return max(0, int((end - start).total_seconds() * 1000))


class ExecutionService:
    """Creates and updates durable ``ExecutionRun`` and ``ExecutionSpan`` records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def start_run(
        self,
        *,
        operation: str,
        workspace_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        project_id: uuid.UUID | None = None,
        conversation_id: uuid.UUID | None = None,
        user_message_id: uuid.UUID | None = None,
        provider: str | None = None,
        model: str | None = None,
        prompt_version: str | None = None,
        config_version: str | None = None,
        status: str = "running",
        diagnostics: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        run_id: uuid.UUID | None = None,
    ) -> ExecutionRun:
        now = datetime.now(UTC)
        run = ExecutionRun(
            id=run_id or uuid.uuid4(),
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            project_id=project_id,
            conversation_id=conversation_id,
            user_message_id=user_message_id,
            operation=operation,
            provider=provider,
            model=model,
            prompt_version=prompt_version,
            config_version=config_version,
            status=status,
            started_at=now,
            diagnostics=redact_diagnostics(diagnostics),
            idempotency_key=idempotency_key,
        )
        self._session.add(run)
        await self._session.flush()
        return run

    async def finish_run(
        self,
        run: ExecutionRun,
        *,
        status: str,
        assistant_message_id: uuid.UUID | None = None,
        provider: str | None = None,
        model: str | None = None,
        error_category: str | None = None,
        cancel_reason: str | None = None,
        diagnostics: dict[str, Any] | None = None,
    ) -> ExecutionRun:
        now = datetime.now(UTC)
        run.status = status
        run.finished_at = now
        run.duration_ms = _duration_ms(run.started_at, now)
        if assistant_message_id is not None:
            run.assistant_message_id = assistant_message_id
        if provider is not None:
            run.provider = provider
        if model is not None:
            run.model = model
        if error_category is not None:
            run.error_category = error_category
        if cancel_reason is not None:
            run.cancel_reason = redact_text(cancel_reason, max_length=200)
        if diagnostics is not None:
            merged = dict(run.diagnostics or {})
            merged.update(redact_diagnostics(diagnostics) or {})
            run.diagnostics = merged
        await self._session.flush()
        return run

    async def start_span(
        self,
        *,
        run_id: uuid.UUID,
        operation: str,
        parent_span_id: uuid.UUID | None = None,
        provider: str | None = None,
        model: str | None = None,
        attempt: int = 1,
        diagnostics: dict[str, Any] | None = None,
    ) -> ExecutionSpan:
        span = ExecutionSpan(
            id=uuid.uuid4(),
            run_id=run_id,
            parent_span_id=parent_span_id,
            operation=operation,
            provider=provider,
            model=model,
            attempt=attempt,
            status="running",
            started_at=datetime.now(UTC),
            diagnostics=redact_diagnostics(diagnostics),
        )
        self._session.add(span)
        await self._session.flush()
        return span

    async def finish_span(
        self,
        span: ExecutionSpan,
        *,
        status: str,
        provider: str | None = None,
        model: str | None = None,
        error_category: str | None = None,
        diagnostics: dict[str, Any] | None = None,
    ) -> ExecutionSpan:
        now = datetime.now(UTC)
        span.status = status
        span.finished_at = now
        span.duration_ms = _duration_ms(span.started_at, now)
        if provider is not None:
            span.provider = provider
        if model is not None:
            span.model = model
        if error_category is not None:
            span.error_category = error_category
        if diagnostics is not None:
            merged = dict(span.diagnostics or {})
            merged.update(redact_diagnostics(diagnostics) or {})
            span.diagnostics = merged
        await self._session.flush()
        return span

    @asynccontextmanager
    async def span(
        self,
        *,
        run_id: uuid.UUID,
        operation: str,
        parent_span_id: uuid.UUID | None = None,
        provider: str | None = None,
        model: str | None = None,
        attempt: int = 1,
        diagnostics: dict[str, Any] | None = None,
    ) -> AsyncIterator[ExecutionSpan]:
        """Run an operation inside a tracked ``ExecutionSpan`` and propagate span ID."""
        active_parent = (
            parent_span_id if parent_span_id is not None else current_span_id.get()
        )
        record = await self.start_span(
            run_id=run_id,
            operation=operation,
            parent_span_id=active_parent,
            provider=provider,
            model=model,
            attempt=attempt,
            diagnostics=diagnostics,
        )
        token = current_span_id.set(record.id)
        try:
            yield record
        except asyncio.CancelledError:
            await self.finish_span(
                record,
                status="cancelled",
                error_category="cancelled",
            )
            raise
        except Exception as exc:
            await self.finish_span(
                record,
                status="failed",
                error_category=classify_error(exc),
                diagnostics={"error_type": type(exc).__name__},
            )
            raise
        else:
            await self.finish_span(record, status="succeeded")
        finally:
            current_span_id.reset(token)

    async def get_run(self, run_id: uuid.UUID) -> ExecutionRun | None:
        return await self._session.get(ExecutionRun, run_id)

    async def list_spans(self, run_id: uuid.UUID) -> list[ExecutionSpan]:
        result = await self._session.execute(
            select(ExecutionSpan)
            .where(ExecutionSpan.run_id == run_id)
            .order_by(ExecutionSpan.started_at.asc())
        )
        return list(result.scalars().all())
